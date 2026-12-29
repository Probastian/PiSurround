#!/usr/bin/env bash
# Builds the ready-to-flash SD card image for Raspberry Pi 3B, 3B+ and 4B (64-bit). Run as root on Ubuntu 24.04:
# On a Mac or without Ubuntu: image/build-image.sh, which runs this script in a container.
#   image/build.sh [--release] [--fresh] [--update=FOLDER] [TARGET.img.xz]
# Packages, kernel and third-party programs stay in the cache ($CACHE), so later builds are quick.
# --release compresses slower but smaller. --fresh fetches the Ubuntu packages again (security updates).
# --update also writes the unsigned parts of the update file (see release/bundle.py). PISURROUND_VERSION, _FINGERPRINT and _REPO come from release/release.py.
set -euo pipefail; umask 022   # file permissions must not depend on how the repo was checked out
S=$(cd "$(dirname "$0")/.." && pwd); I=$S/image; CACHE=${CACHE:-/var/cache/pisurround-image}; XZ=-1; OUT=; FRESH=0; UPD=
for a in "$@"; do case $a in --release) XZ=-9e;; --fresh) FRESH=1;; --update=*) UPD=$(realpath -m "${a#*=}");; -*) echo "Unknown option: $a"; exit 2;; *) OUT=$(realpath -m "$a");; esac; done
OUT=${OUT:-$PWD/PiSurround.img.xz}; [ "$(id -u)" = 0 ] || { echo "Please run as root"; exit 1; }
mkdir -p "$CACHE"; rm -rf "${CACHE:?}"/bau.* "${CACHE:?}"/build.*   # leftovers of aborted runs
W=$(mktemp -d -p "$CACHE" build.XXXX); trap 'c=$?; rm -rf "${W:?}"; [ $c = 0 ] || { echo "Aborted (error $c)."; for l in "$CACHE"/*.log; do [ -e "$l" ] && [ "$l" -nt "$CACHE/.start" ] && { echo "--- $l"; tail -n 15 "$l"; }; done; }; exit $c' EXIT; touch "$CACHE/.start"; say() { printf '%4ds  %s\n' $SECONDS "$*"; }

# Pinned versions. Official sources only: Raspberry Pi (GitHub), Ubuntu, FFmpeg, librespot
MIRROR=http://ports.ubuntu.com/ubuntu-ports; SUITE=noble
FW_TAG=1.20260915; KVER=6.18.50-v8+
WIFI_REV=323b1ec66b69c7b8f0f5cfa47e282d085b2e129e; BT_REV=924fde7d1f0613d796e4512ac44ac33e4b91c4e3
FFMPEG_TAG=n7.1.1; LIBRESPOT_TAG=v0.8.0; LIBRESPOT_REV=d36f9f1907e8cc9d68a93f8ebc6b627b1bf7267d
PKG=systemd,systemd-sysv,udev,dbus,systemd-timesyncd,wpasupplicant,iw,avahi-daemon,shairport-sync,bluez,bluez-tools,bluez-alsa-utils,libasound2-plugin-bluez,alsa-utils,kmod,e2fsprogs,mount,python3-aiohttp,python3-evdev,python3-paho-mqtt,python3-pil,python3-luma.oled,python3-spidev,python3-rpi-lgpio,dropbear-bin,ca-certificates,tzdata,libsamplerate0,fonts-dejavu-core,openssl

VERSION=${PISURROUND_VERSION:-$(python3 "$S/release/release.py" dev)}; FINGERPRINT=${PISURROUND_FINGERPRINT:-}; REPOSITORY=${PISURROUND_REPO:-Probastian/PiSurround}
[[ $VERSION =~ ^[0-9]+\.[0-9]+\.[0-9]+(-dev)?(\+[0-9A-Za-z.]+)?$ && $FINGERPRINT =~ ^([0-9a-f]{64})?$ && $REPOSITORY =~ ^[A-Za-z0-9._-]+/[A-Za-z0-9._-]+$ ]] || { echo "Bad version, fingerprint or repository"; exit 2; }

need() { local m=(); for p in "$@"; do dpkg -s "$p" >/dev/null 2>&1 || m+=("$p"); done; [ ${#m[@]} = 0 ] || { apt-get update -q; apt-get install -y -q "${m[@]}"; }; }
need mmdebstrap gcc libc6-dev gcc-aarch64-linux-gnu make pkg-config git dosfstools mtools e2fsprogs fdisk xz-utils kmod python3 ca-certificates systemd >/dev/null
# On ARM64 (Apple silicon, Pi) the Pi's programs run directly, elsewhere through qemu
if [ "$(uname -m)" = aarch64 ]; then NATIVE=1; HOW="no emulation needed"; else NATIVE=0; HOW="takes a while, runs under emulation"; need qemu-user-static binfmt-support >/dev/null; fi
if [ $NATIVE = 0 ] && [ ! -e /proc/sys/fs/binfmt_misc/qemu-aarch64 ]; then
  [ -e /proc/sys/fs/binfmt_misc/register ] || mount -t binfmt_misc binfmt_misc /proc/sys/fs/binfmt_misc
  cat /usr/lib/binfmt.d/qemu-aarch64.conf > /proc/sys/fs/binfmt_misc/register
fi
REPO=("deb $MIRROR $SUITE main universe" "deb $MIRROR $SUITE-updates main universe" "deb $MIRROR $SUITE-security main universe")

# --- 1. Fill the cache -------------------------------------------------
BASE=$CACHE/base-$(echo "$PKG" | sha256sum | cut -c1-8).tar
if [ ! -e "$BASE" ] || [ $FRESH = 1 ]; then
  say "Fetching and setting up Ubuntu packages ($HOW)"
  mmdebstrap --quiet --arch=arm64 --variant=essential --dpkgopt='path-exclude=/usr/share/doc/*' --dpkgopt='path-include=/usr/share/doc/*/copyright' \
    --dpkgopt='path-exclude=/usr/share/man/*' --dpkgopt='path-exclude=/usr/share/locale/*' --dpkgopt='path-exclude=/usr/share/info/*' --include="$PKG" "$SUITE" "$W/base.tar" "${REPO[@]}"
  mv "$W/base.tar" "$BASE"
fi
SYS=$CACHE/sysroot
if [ ! -d "$SYS" ]; then
  say "Libraries for compiling"; mmdebstrap --quiet --arch=arm64 --variant=extract --include=libasound2-dev,libc6-dev,libgcc-13-dev,libasound2-plugins,fonts-inter "$SUITE" "$W/sysroot" "${REPO[@]}" 2>/dev/null
  [ -e "$W/sysroot/lib" ] || ln -s usr/lib "$W/sysroot/lib"; mv "$W/sysroot" "$SYS"
fi
if [ ! -d "$CACHE/fw" ]; then
  say "Kernel and firmware from Raspberry Pi"; git -c advice.detachedHead=false clone -q --depth 1 --branch $FW_TAG --filter=blob:none --sparse https://github.com/raspberrypi/firmware "$W/fw"
  git -C "$W/fw" sparse-checkout set --no-cone /boot "/modules/$KVER"; mv "$W/fw" "$CACHE/fw"
fi
if [ ! -d "$CACHE/radio" ]; then
  say "Firmware for Wi-Fi and Bluetooth"; T=$W/radio; mkdir "$T"
  get() { git init -q "$T/$1"; git -C "$T/$1" remote add origin "https://github.com/RPi-Distro/$1"; git -C "$T/$1" config remote.origin.promisor true; git -C "$T/$1" config remote.origin.partialclonefilter blob:none
    git -C "$T/$1" fetch -q --depth 1 --filter=blob:none origin "$2"; git -C "$T/$1" sparse-checkout set --no-cone "${@:3}"; git -C "$T/$1" checkout -q FETCH_HEAD; }
  get firmware-nonfree $WIFI_REV '/debian/added-firmware/brcm/*43430-sdio*' '/debian/added-firmware/brcm/*43455-sdio*' '/debian/added-firmware/brcm/brcmfmac43436s-sdio.*' '/debian/added-firmware/cypress/*43430*' '/debian/added-firmware/cypress/*43455*' /debian/copyright
  get bluez-firmware $BT_REV /debian/firmware/ /debian/copyright; mv "$T" "$CACHE/radio"
fi
if [ ! -d "$CACHE/av" ]; then
  say "FFmpeg: only the Dolby Digital and DTS decoders"; [ -d "$CACHE/ffmpeg" ] || git -c advice.detachedHead=false clone -q --depth 1 --branch $FFMPEG_TAG https://github.com/FFmpeg/FFmpeg "$CACHE/ffmpeg" 2>/dev/null
  mkdir "$W/avb"; (cd "$W/avb"; "$CACHE/ffmpeg/configure" --prefix="$W/av" --enable-cross-compile --cross-prefix=aarch64-linux-gnu- --arch=aarch64 --cpu=cortex-a53 --target-os=linux --disable-everything --disable-autodetect \
    --disable-programs --disable-doc --disable-avdevice --disable-avformat --disable-swscale --disable-avfilter --disable-swresample --disable-network --disable-debug --enable-decoder=ac3,eac3,dca --enable-static --disable-shared --enable-pic
    make -j"$(nproc)"; make install) >"$CACHE/ffmpeg.log" 2>&1; mv "$W/av" "$CACHE/av"
fi
if [ ! -e "$CACHE/librespot-$LIBRESPOT_TAG" ]; then
  say "librespot (Spotify Connect) from source"; need rustc-1.89 cargo-1.89 clang cmake >/dev/null; B=$CACHE/librespot
  [ -d "$B" ] || git -c advice.detachedHead=false clone -q --depth 1 --branch $LIBRESPOT_TAG https://github.com/librespot-org/librespot "$B" 2>/dev/null; [ "$(git -C "$B" rev-parse HEAD)" = $LIBRESPOT_REV ]
  L=/usr/lib/rust-1.89/lib/rustlib/aarch64-unknown-linux-gnu
  if [ ! -e $L ]; then [ -d "$CACHE/rust" ] || mmdebstrap --quiet --arch=arm64 --variant=extract --include=libstd-rust-1.89-dev "$SUITE" "$CACHE/rust" "${REPO[@]}" 2>/dev/null; ln -sfn "$CACHE/rust$L" $L; fi
  printf '#!/bin/sh\nexec aarch64-linux-gnu-gcc --sysroot=%s "$@"\n' "$SYS" > "$CACHE/ccarm"; chmod +x "$CACHE/ccarm"
  (export PATH=/usr/lib/rust-1.89/bin:$PATH CARGO_TARGET_AARCH64_UNKNOWN_LINUX_GNU_LINKER=$CACHE/ccarm CC_aarch64_unknown_linux_gnu=aarch64-linux-gnu-gcc PKG_CONFIG_ALLOW_CROSS=1 PKG_CONFIG_SYSROOT_DIR=$SYS \
     PKG_CONFIG_LIBDIR=$SYS/usr/lib/aarch64-linux-gnu/pkgconfig:$SYS/usr/share/pkgconfig CARGO_PROFILE_RELEASE_LTO=thin CARGO_PROFILE_RELEASE_STRIP=true CARGO_PROFILE_RELEASE_PANIC=abort
   cd "$B"; cargo build --quiet --locked --release --target aarch64-unknown-linux-gnu --no-default-features --features rustls-tls-webpki-roots,alsa-backend,with-libmdns) >"$CACHE/librespot.log" 2>&1
  cp "$B/target/aarch64-unknown-linux-gnu/release/librespot" "$CACHE/librespot-$LIBRESPOT_TAG"
fi

if [ ! -e "$CACHE/licenses/librespot" ]; then mkdir -p "$CACHE/licenses"; cp "$CACHE/ffmpeg/COPYING.LGPLv2.1" "$CACHE/licenses/ffmpeg"; cp "$CACHE/librespot/LICENSE" "$CACHE/licenses/librespot"; fi
# In the release pipeline, only the results are worth keeping, not a gigabyte of sources and object files
[ -z "${PISURROUND_SMALL_CACHE:-}" ] || rm -rf "${CACHE:?}/librespot" "${CACHE:?}/ffmpeg" "${CACHE:?}/rust"

# --- 2. Assemble the system --------------------------------------------------
say "Unpacking the system"; R=$W/root; mkdir "$R"; tar -C "$R" --exclude='./dev/*' -xpf "$BASE"
# Some tar builds play it safe and store links with an absolute target as text files. This is our own system:
# check every link against the package state and restore exactly the affected ones.
python3 -I - "$BASE" "$R" <<'P'
import os, sys, tarfile
base, root = sys.argv[1:]; n = fixed = 0
for m in tarfile.open(base):
    p = os.path.join(root, os.path.normpath(m.name))
    if not m.issym() or m.name.startswith("./dev/"): continue
    assert os.path.realpath(os.path.dirname(p)).startswith(os.path.realpath(root) + "/") or os.path.dirname(p) == root or os.path.realpath(os.path.dirname(p)) == os.path.realpath(root), p
    n += 1
    if os.path.islink(p) and os.readlink(p) == m.linkname: continue
    if os.path.lexists(p):
        assert os.path.isfile(p) and open(p, "rb").read(4096).decode().strip() == m.linkname, p
        os.unlink(p)
    os.symlink(m.linkname, p); fixed += 1
print(f"      {n} links checked, {fixed} restored")
P
[ -L "$R/etc/rmt" ] || [ ! -e "$R/etc/rmt" ] || ln -sf /usr/sbin/rmt "$R/etc/rmt"
say "Compiling the engine for the Pi"
aarch64-linux-gnu-gcc --sysroot="$SYS" -mcpu=cortex-a53 -O3 -ffast-math -fno-finite-math-only -std=gnu11 -Wall -Wextra -Wno-misleading-indentation -I"$CACHE/av/include" -s \
  -o "$R/usr/local/bin/pisurroundd" "$S"/engine/{main,iec61937,asrc,dsp}.c -L"$CACHE/av/lib" -lavcodec -lavutil -lasound -lm -lpthread
aarch64-linux-gnu-gcc --sysroot="$SYS" -mcpu=cortex-a53 -O3 -ffast-math -fno-finite-math-only -std=gnu11 -s -o "$R/usr/local/bin/pisurround-analyze" "$S/engine/analyze.c" -lm
install -m755 "$CACHE/librespot-$LIBRESPOT_TAG" "$R/usr/local/bin/librespot"
install -m755 "$S"/tools/pisurround-{bluetooth,cardtest,ir,mixer,pair,spotify-event} "$R/usr/local/bin/"
cp -r --no-preserve=mode "$I/root/." "$R/"; for f in net slot update diagnose; do install -D -m755 "$I/pisurround-$f" "$R/usr/local/lib/pisurround/$f"; done; install -m644 "$I/updatefile.py" "$R/usr/local/lib/pisurround/"; chmod 755 "$R"/usr/local/lib/pisurround/{data,ssh}
mkdir -p "$R"/opt/pisurround/control/{static,lang}; install -m644 "$S"/control/*.py "$R/opt/pisurround/control/"; install -m644 "$S"/control/static/* "$R/opt/pisurround/control/static/"; install -m644 "$S"/control/lang/*.json "$R/opt/pisurround/control/lang/"
echo "$VERSION" > "$R/opt/pisurround/control/version.txt"; printf '{"version": "%s", "fingerprint": "%s", "repo": "%s"}\n' "$VERSION" "$FINGERPRINT" "$REPOSITORY" > "$R/etc/pisurround-release"
# The keys this image trusts. Without one, updates can't be turned on
cat "$S"/keys/*.pub > "$R/etc/pisurround-update-keys" 2>/dev/null || rm -f "$R/etc/pisurround-update-keys"; [ -s "$R/etc/pisurround-update-keys" ] || say "No signing key in Software/keys: this image can't be updated over the network"
install -m644 "$S"/system/pisurround-{pair,poweroff}.{path,service} "$R/etc/systemd/system/"; install -m644 "$S/system/asound.conf" "$R/etc/asound.conf"
A=usr/lib/aarch64-linux-gnu/alsa-lib; cp "$SYS/$A/libasound_module_rate_samplerate.so" "$R/$A/"; for q in best medium order linear; do ln -sf libasound_module_rate_samplerate.so "$R/$A/libasound_module_rate_samplerate_$q.so"; done
for w in Medium SemiBold; do install -D -m644 "$SYS/usr/share/fonts/opentype/inter/Inter-$w.otf" -t "$R/usr/share/fonts/opentype/inter/"; done

say "Kernel modules and radio firmware"
M=$CACHE/fw/modules/$KVER; mkdir -p "$R/usr/lib/modules/$KVER"; cp "$M"/modules.{builtin,builtin.modinfo,order} "$R/usr/lib/modules/$KVER/"
MODS=(snd-usb-audio snd-aloop brcmfmac brcmfmac-wcc brcmfmac-cyw brcmfmac-bca hci_uart btbcm bluetooth rfkill rotary_encoder gpio_keys gpio-ir-recv ir-nec-decoder ir-rc5-decoder ir-rc6-decoder ir-jvc-decoder ir-sony-decoder ir-sanyo-decoder ir-sharp-decoder ir-mce_kbd-decoder ir-xmp-decoder ir-imon-decoder
  spi-bcm2835 spidev raspberrypi-hwmon bcm2835_thermal bcm2711_thermal raspberrypi-cpufreq ipv6 uhid ccm cmac ecb gcm algif_hash algif_skcipher ${EXTRA_MODS:-})
python3 -I - "$M" "$R/usr/lib/modules/$KVER" "${MODS[@]}" <<'P'
import lzma, os, re, sys
src, dst, *want = sys.argv[1:]; n = lambda p: re.sub(r"\.ko.*", "", os.path.basename(p)).replace("-", "_"); deps = {}
for l in open(f"{src}/modules.dep"): a, b = l.split(":"); deps[a] = b.split()
by = {n(k): k for k in deps}; built = {n(l.strip()) for l in open(f"{src}/modules.builtin")}; todo = []
for w in (w.replace("-", "_") for w in want):
    if w in by: todo.append(by[w])
    elif w not in built: print("      not in the kernel:", w)
done = set()
while todo:
    k = todo.pop()
    if k in done: continue
    done.add(k); todo += deps[k]; o = f"{dst}/{re.sub('.xz$', '', k)}"; os.makedirs(os.path.dirname(o), exist_ok=True)
    d = open(f"{src}/{k}", "rb").read(); open(o, "wb").write(lzma.decompress(d) if k.endswith(".xz") else d)        # uncompressed: loads faster on the Pi
print(f"      {len(done)} modules")
P
depmod -b "$R" "$KVER"
F=$R/usr/lib/firmware; mkdir -p "$F/brcm"; X=$CACHE/radio
for b in 43430-sdio.raspberrypi,3-model-b 43455-sdio.raspberrypi,3-model-b-plus 43455-sdio.raspberrypi,4-model-b; do for e in bin txt clm_blob; do
  t=$(readlink "$X/firmware-nonfree/debian/added-firmware/brcm/brcmfmac$b.$e"); case $t in *cypress/*) src=$X/firmware-nonfree/debian/added-firmware/cypress/${t##*/};; *) src=$X/firmware-nonfree/debian/added-firmware/brcm/${t##*/};; esac
  # In Raspberry Pi OS, update-alternatives picks this file; "standard" is the default there
  [ -e "$src" ] || src=${src%.*}-standard.${src##*.}
  cp -L "$src" "$F/brcm/brcmfmac$b.$e"; done; done
cp "$X"/bluez-firmware/debian/firmware/broadcom/BCM43{430A1,45C0}.hcd "$F/brcm/"; L=$R/usr/share/doc/third-party-licenses; mkdir -p "$L"
cp "$X/bluez-firmware/debian/firmware/broadcom/LICENSE.cypress" "$CACHE/fw/boot/LICENCE.broadcom" "$L/"; cp "$CACHE/licenses/ffmpeg" "$L/COPYING.LGPLv2.1"
cp "$X/bluez-firmware/debian/copyright" "$L/bluez-firmware"; cp "$CACHE/licenses/librespot" "$L/librespot"; cp "$X/firmware-nonfree/debian/copyright" "$L/firmware-nonfree"

say "Configuring and slimming down"
for g in spi gpio input bluetooth; do chroot "$R" getent group $g >/dev/null || chroot "$R" groupadd --system $g; done
chroot "$R" id pisurround >/dev/null 2>&1 || chroot "$R" useradd --system --home-dir /nonexistent --shell /usr/sbin/nologin pisurround
chroot "$R" id pisurround-update >/dev/null 2>&1 || chroot "$R" useradd --system --user-group --home-dir /nonexistent --shell /usr/sbin/nologin pisurround-update
chroot "$R" usermod -p '*' -s /bin/bash root
SD=$R/etc/systemd/system; rm -rf "${SD:?}"/*.wants "${SD:?}"/dbus-org.*; ln -sf /usr/lib/systemd/system/multi-user.target "$SD/default.target"
# Everything an appliance doesn't need
MASK="getty.target getty-static.service console-getty.service systemd-logind.service systemd-user-sessions.service systemd-update-utmp.service systemd-update-utmp-runlevel.service systemd-ask-password-wall.path systemd-ask-password-console.path systemd-firstboot.service
 systemd-random-seed.service systemd-machine-id-commit.service systemd-hwdb-update.service systemd-journal-catalog-update.service systemd-journal-flush.service systemd-update-done.service systemd-sysusers.service systemd-repart.service systemd-pstore.service
 systemd-pcrmachine.service systemd-pcrphase.service systemd-pcrphase-sysinit.service systemd-pcrextend.socket systemd-tpm2-setup.service systemd-tpm2-setup-early.service systemd-sysext.socket systemd-binfmt.service systemd-networkd-wait-online.service systemd-remount-fs.service
 systemd-rfkill.socket systemd-rfkill.service systemd-initctl.socket proc-sys-fs-binfmt_misc.automount dev-hugepages.mount dev-mqueue.mount sys-fs-fuse-connections.mount sys-kernel-config.mount sys-kernel-debug.mount sys-kernel-tracing.mount ldconfig.service
 alsa-restore.service alsa-state.service systemd-tmpfiles-clean.timer cryptsetup.target integritysetup.target veritysetup.target wpa_supplicant.service shairport-sync.service e2scrub_reap.service systemd-networkd-persistent-storage.service"
for u in $MASK; do ln -sf /dev/null "$SD/$u"; done
systemctl --root="$R" enable --quiet pisurround-{data,engine,control,net,airplay,spotify,ssh,update,trial,diagnose}.service pisurround-{pair,poweroff,try,debug-off}.path systemd-networkd.service avahi-daemon.service bluetooth.service systemd-timesyncd.service
# Bluetooth without the detour through bluetooth.target
rm -f "${SD:?}"/bluetooth.target.wants/* "${SD:?}"/sysinit.target.wants/systemd-timesyncd.service "${SD:?}"/sockets.target.wants/systemd-networkd.socket "${SD:?}"/network-online.target.wants/*
for u in bluetooth bluealsa bluealsa-aplay systemd-timesyncd; do ln -sf /usr/lib/systemd/system/$u.service "$SD/multi-user.target.wants/"; done
# Time sync waits for the network here instead of starting early. A drop-in can't remove "Before=", so use an edited copy
sed -e '/^Before=/d' -e '/^DefaultDependencies=/d' "$R/usr/lib/systemd/system/systemd-timesyncd.service" > "$SD/systemd-timesyncd.service"; chmod 644 "$SD/systemd-timesyncd.service"
ln -sf /etc/systemd/system/systemd-timesyncd.service "$SD/multi-user.target.wants/systemd-timesyncd.service"
# A cycle would silently drop a service at boot
systemd-analyze verify --root="$R" --man=no --generators=no multi-user.target 2>&1 | grep -iE "ordering cycle|not executable" && { echo "Broken units, see above"; exit 1; } || true
find "${R:?}/usr/lib/tmpfiles.d" -type f ! -name dbus.conf ! -name static-nodes-permissions.conf ! -name systemd-network.conf -delete
rm -f "${R:?}"/usr/lib/systemd/network/*.network
for f in 40-vm-hotadd 60-cdrom_id 60-dmi-id 60-drm 60-fido-id 60-infiniband 60-persistent-storage 60-persistent-storage-mtd 60-persistent-storage-tape 60-persistent-v4l 60-sensor 60-serial 61-persistent-storage-android 64-btrfs 70-camera 70-joystick 70-memory 70-mouse 70-touchpad 70-uaccess \
  71-power-switch-proliant 71-seat 73-seat-late 75-probe_mtd 78-graphics-card 81-net-dhcp 90-alsa-restore 90-iocost 96-e2scrub 97-hid2hci 70-power-switch 60-block; do rm -f "${R:?}/usr/lib/udev/rules.d/$f.rules"; done
# Our own bytecode files instead of the mix from the packages, so nothing is checked at start
find "${R:?}/usr/lib" "${R:?}/opt" -name __pycache__ -prune -exec rm -rf {} +
chroot "$R" python3 -m compileall -q -j 2 -x '/(test|idlelib|tkinter|lib2to3|pydoc_data)/' --invalidation-mode unchecked-hash /usr/lib/python3.12 /usr/lib/python3/dist-packages /opt/pisurround/control /usr/local/lib/pisurround >/dev/null 2>&1 || true
# No package manager, no Perl, no translations, no charset tables
for d in var/lib/apt var/lib/dpkg/info var/lib/dpkg/triggers var/cache/apt var/cache/debconf var/cache/ldconfig usr/lib/apt usr/lib/dpkg usr/share/perl5 usr/share/perl usr/share/debconf usr/share/X11 usr/share/sounds usr/share/bash-completion usr/share/zsh usr/share/man usr/share/info usr/share/i18n usr/share/locale \
  usr/share/lintian usr/share/pixmaps usr/share/applications usr/share/polkit-1 usr/share/bug usr/share/gcc usr/share/gdb usr/share/initramfs-tools usr/share/menu usr/lib/aarch64-linux-gnu/perl-base usr/lib/aarch64-linux-gnu/gconv usr/lib/udev/hwdb.d usr/lib/udev/hwdb.bin usr/lib/systemd/catalog \
  usr/lib/systemd/boot usr/lib/python3.12/test usr/lib/python3.12/pydoc_data usr/lib/python3.12/idlelib usr/lib/python3.12/tkinter usr/lib/python3.12/ensurepip usr/lib/python3.12/lib2to3 etc/cron.d etc/cron.daily etc/cron.weekly etc/apt etc/dpkg etc/logrotate.d etc/init.d etc/update-motd.d etc/X11 \
  etc/resolv.conf etc/localtime etc/timezone etc/dropbear etc/ca-certificates etc/ca-certificates.conf usr/share/ca-certificates usr/bin/openssl usr/lib/ssl/misc var/lib/dbus var/lib/systemd/random-seed var/lib/systemd/timesync var/lib/bluetooth var/tmp var/log var/run var/lock root/.ssh; do rm -rf "${R:?}/$d"; done
find "${R:?}/etc/ssl/certs" -mindepth 1 ! -name ca-certificates.crt -delete; [ "$(grep -c BEGIN "$R/etc/ssl/certs/ca-certificates.crt")" -gt 100 ]      # one file is enough for TLS
rm -f "${R:?}"/usr/bin/{apt,apt-*,dpkg,dpkg-*,perl,perl5*,debconf*}; find "$R/usr/lib" -name '*.a' -delete
# Unique ids are only created on the device. Empty machine-id: systemd assigns one in memory at every boot
: > "$R/etc/machine-id"; mkdir -p "$R"/var/lib/{dbus,systemd,bluealsa} "$R/var/log" "$R/data" "$R/boot/firmware"
echo pisurround > "$R/etc/hostname"; printf '127.0.0.1 localhost\n127.0.1.1 pisurround\n::1 localhost ip6-localhost\n' > "$R/etc/hosts"
l() { ln -s "$1" "$R/$2"; }; l /etc/machine-id var/lib/dbus/machine-id; l /run/pisurround-net/resolv.conf etc/resolv.conf; l /data/net/localtime etc/localtime; l /data/bluetooth var/lib/bluetooth; l /data/timesync var/lib/systemd/timesync
l /tmp var/tmp; l /run var/run; l /run/lock var/lock; l /run/pisurround-ssh root/.ssh
printf 'tmpfs /tmp tmpfs nosuid,nodev,size=64m,mode=1777 0 0\n' > "$R/etc/fstab"
cat "$S"/control/*.py "$S"/control/static/* "$S"/control/lang/*.json "$S"/engine/*.[ch] "$I"/pisurround-* "$I/updatefile.py" | sha256sum | cut -c1-12 > "$R/etc/pisurround-build"
[ -z "${HOOK:-}" ] || R=$R S=$S bash "$HOOK"                # for tests only

# --- 3. Partitions and file ---------------------------------------------------
# Two complete systems, A and B, so an update never touches the one that is running (docs/updates.md). Sizes in MB. These can't be changed by an update,
# so there is room to grow; the total stays far below a 4 GB card. Everything after the end of system A isn't in the file, that keeps writing the card quick.
#   1 selector | 2 boot A | 3 boot B | (4: extended) | 6 settings | 5 system A | 7 system B
SM=36; BM=48; DM=64; RM=640; ID=50530001
say "Writing partitions"; B=$W/boot; P1=$W/select; mkdir -p "$B/overlays" "$P1"; D=$CACHE/fw/boot
# start.elf and start4.elf aren't used, but the firmware only starts from partitions that have them
cp "$D"/{start.elf,fixup.dat,start_cd.elf,fixup_cd.dat,start4.elf,fixup4.dat,start4cd.elf,fixup4cd.dat,LICENCE.broadcom,kernel8.img,bcm2710-rpi-3-b.dtb,bcm2710-rpi-3-b-plus.dtb,bcm2711-rpi-4-b.dtb} "$B/"; cp "$D"/overlays/{overlay_map.dtb,rotary-encoder.dtbo,gpio-key.dtbo,gpio-ir.dtbo} "$B/overlays/"
# The Pi 3 looks for start.elf on the first partition. Without it, bootcode.bin gives up on the card and tries USB and network instead of reading autoboot.txt
cp "$I/config.txt" "$B/"; cp "$I/README.txt" "$D"/{bootcode.bin,start.elf,fixup.dat,LICENCE.broadcom} "$P1/"
echo "root=PARTUUID=$ID-05 rootfstype=ext4 ro rootwait panic=10 quiet loglevel=3 systemd.show_status=false console=tty3 vt.global_cursor_default=0 logo.nologo net.ifnames=0 fsck.mode=skip" > "$B/cmdline.txt"
PYTHONDONTWRITEBYTECODE=1 python3 - "$I/pisurround-slot" "$P1/autoboot.txt" <<'P'
import importlib.machinery as m, sys
open(sys.argv[2], "wb").write(m.SourceFileLoader("slot", sys.argv[1]).load_module().selector(2))
P
# Reserved space for the diagnosis, which only ever overwrites it in place (docs/diagnosis.md)
python3 - "$P1/report.txt" <<'P'
import sys
t = b"No report yet.\n\nPut an empty file debug.txt next to this one, start the Pi and wait two minutes.\nIf this text is still here afterwards, the Pi didn't start far enough: check the power supply and write the card again.\n"
open(sys.argv[1], "wb").write(t.ljust(131072, b"\n"))
P
img=$W/PiSurround.img; used=$(du -sm --apparent-size "$R" | cut -f1); FS=$((used + used / 8 + 12)); [ $FS -le $RM ] || { echo "The system is too big for its slot: $FS MB"; exit 1; }
vfat() { truncate -s "$1M" "$2"; mkfs.vfat -F 32 -s 1 -n "$3" "$2" >/dev/null; [ -z "${4:-}" ] || mcopy -i "$2" -s "$4"/* ::; fsck.vfat -n "$2" >/dev/null; }
vfat $SM "$W/p1" PISURROUND "$P1"; vfat $BM "$W/p2" SYSTEM "$B"; vfat $BM "$W/p3" SYSTEM
truncate -s ${FS}M "$W/p5"; mke2fs -q -F -t ext4 -O ^has_journal -m 0 -L system -d "$R" "$W/p5"; truncate -s ${DM}M "$W/p6"; mke2fs -q -F -t ext4 -m 0 -L data "$W/p6"
e2fsck -fn "$W/p5" >/dev/null 2>&1; e2fsck -fn "$W/p6" >/dev/null 2>&1
python3 -I - "$img" $ID $SM $BM $DM $RM <<'P'
"""Partition table. The three small tables of the logical partitions sit together at the start, so nothing has to be written behind system A."""
import struct, sys
img, ident = sys.argv[1], int(sys.argv[2], 16); sm, bm, dm, rm = (int(x) * 2048 for x in sys.argv[3:])
entry = lambda kind, start, size, active=0: struct.pack("<B3sB3sII", active, b"\xfe\xff\xff", kind, b"\xfe\xff\xff", start, size)
table = lambda *e: b"".join(e).ljust(64, b"\0") + b"\x55\xaa"
p1 = 2048; p2 = p1 + sm; p3 = p2 + bm; ext = p3 + bm; p6 = ext + 2048; p5 = p6 + dm; p7 = p5 + rm; end = p7 + rm
with open(img, "wb") as f:
    f.write(b"\0" * 440 + struct.pack("<IH", ident, 0) + table(entry(12, p1, sm, 0x80), entry(12, p2, bm), entry(12, p3, bm), entry(15, ext, end - ext)))
    for i, (start, size) in enumerate(((p5, rm), (p6, dm), (p7, rm))):
        f.seek((ext + i) * 512); f.write(b"\0" * 446 + table(entry(131, start - ext - i, size), *([entry(5, i + 1, 1)] if i < 2 else [])))
P
o=1; for p in p1 p2 p3; do dd if="$W/$p" of="$img" bs=1M seek=$o conv=notrunc,sparse status=none; o=$((o + $(stat -c %s "$W/$p") / 1048576)); done
dd if="$W/p6" of="$img" bs=1M seek=$((o + 1)) conv=notrunc,sparse status=none; dd if="$W/p5" of="$img" bs=1M seek=$((o + 1 + DM)) conv=notrunc,sparse status=none; truncate -s $(((o + 1 + DM + FS) * 1048576)) "$img"
if [ -n "$UPD" ]; then say "Update file"; PISURROUND_VERSION=$VERSION PISURROUND_FINGERPRINT=${FINGERPRINT:-$(printf 0%.0s {1..64})} python3 "$S/release/bundle.py" payload "$W/p2" "$W/p5" "$UPD"; fi
say "Compressing"; [ -z "${RAW:-}" ] || cp --sparse=always "$img" "$RAW"
xz $XZ -T0 -c "$img" > "$OUT"; (cd "$(dirname "$OUT")"; sha256sum "$(basename "$OUT")" > "$(basename "$OUT").sha256")
say "Done: $OUT, version $VERSION ($(($(stat -c %s "$OUT") / 1000000)) MB, unpacked $(($(stat -c %s "$img") / 1000000)) MB, system $used MB of $RM, needs a card of $(((SM + 2 * BM + DM + 2 * RM + 2) * 1048576 / 1000000)) MB)"
