# Updates

An update replaces the whole system: kernel, Ubuntu packages, engine, control service. **It is switched off by default.** While it is off, the device neither looks for updates nor accepts any.

This only concerns the ready-made image. With `install.sh` on Raspberry Pi OS there is no second updater: get the new version and run `install.sh` again. Cards from before 2.0.0 have a different layout and must be written once more.

## Using it

1. Open Setup > Updates and turn on "Allow updates". The display shows a question with a number, the web page shows the same number. Press the menu knob. In the menu on the device itself, this works without the question.
2. "Look for updates" shows version and changes, "Install" does the rest. Music keeps playing until the restart.
3. Without internet: load `pisurround-update.psu` from the release and choose it under "Install from a file". This needs the knob again.
4. "Install automatically" is optional. It looks about once a day and installs between 3 and 5 at night, only if nothing has played for half an hour. After failures it waits longer each time. A version that failed to start twice is left alone.

**Without a display:** put an empty file `updates.txt` on the first partition of the card and restart. For one hour, the device then accepts what otherwise needs the knob. Delete the file afterwards. [Debug mode](diagnosis.md) does the same until it is switched off.

Home Assistant shows an update entity. Its install button only appears once updates are allowed on the device.

## How it works

| Partition | Size | Content |
|---|---|---|
| 1 `PISURROUND` | 36 MB | `autoboot.txt` (which system starts), `bootcode.bin`, `start.elf` (the Pi 3 ignores the card without it), your `authorized_keys`, `report.txt` for the [diagnosis](diagnosis.md) |
| 2, 3 | 48 MB each | boot files A and B |
| 5, 7 | 640 MB each | system A and B, read-only |
| 6 | 64 MB | settings |

1. The new system goes into the slot that is **not** running and is read back afterwards. The running one is never touched.
2. The Pi restarts with `reboot "0 tryboot"`. The firmware tries the other slot exactly once and forgets the wish right away.
3. The new system must be healthy for a whole minute within five minutes: engine, control service and network helper answer. Internet and sound card don't count, they may be missing for good reasons.
4. Only then is `autoboot.txt` changed, a single sector. If anything goes wrong before, any restart leads back to the old system: after a crash (`panic=10`), a hang (hardware watchdog), a failed check (`FailureAction=reboot`) or a pulled plug.

The settings are backed up for every version. If the old version runs again, it gets back the file it wrote itself. Changes made in between are kept next to it as `config.<version>.json`.

**Your own changes to `config.txt` are replaced by an update**, for example `steps-per-period` for the knobs.

## Security

### What protects the device

- **Signature.** A device only installs what was signed with a key from `Software/keys` (Ed25519, format of `ssh-keygen -Y sign`, checked with the system's OpenSSL). The signature covers version, device types, sizes, minimum version and a hash for every megabyte. Nothing unverified is unpacked, and nothing at all is written before signature, device and version are checked.
- **No way back unnoticed.** Older versions are refused. By file it is possible, after a second question at the device.
- **Confirmation at the device.** The web interface has no password. So everything that weakens the protection needs somebody standing in front of it: allowing updates, automatic updates, installing a file, going back. Turning off never does. Three refusals lock the question for ten minutes.
- **Connection.** Only HTTPS with normal certificate checks, only to `github.com` and its two download hosts, every size limited. No token is stored on the device.
- **Few rights.** The update service runs as its own user without root. It can write to the two partitions of the inactive slot and to its own folder. The part with root rights knows three fixed commands and takes no data.

### What it doesn't protect against

- **A stolen signing key, or somebody who can push to `main`.** The pipeline signs whatever is on `main`. That is the price of automatic releases. Protect the GitHub account with two-factor authentication or a passkey.
- **Mistakes in a new version** that the health check doesn't notice, such as wrong sound.
- **Somebody with the card in their hands.** The Pi 3 and 4 don't check the boot files here; there is no secure boot.
- **Withheld updates.** Whoever controls the network can block GitHub. The device then stays on its version.
- **Other devices in your network** can start the installation of an offered, newer, signed version once updates are allowed, and they can turn updates off. They can't install anything else.
- **A hacked control service** could skip the question at the knob, because it is the one asking. The signature still holds.
- **Privacy.** GitHub sees your IP address when the device looks for updates.

## Setting up the key

The private key is created on your own computer. It never belongs into the repo, a chat or an issue.

```sh
gh auth login                                # once, if not done yet
Software/release/setup-signing.sh            # key for the pipeline, stored as a secret for the main branch only
Software/release/setup-signing.sh --backup   # recommended: second key that stays offline
git add Software/keys/*.pub
git commit -m "feat(update): add the signing keys"
git push
```

Then move both private keys from `~/PiSurround-keys` to a USB stick or password manager and delete them from the computer. Only images built after this commit accept updates, so write the card with one of those.

## New key

Devices only trust keys they already have. That's why the backup key should be there from the start.

- **Planned:** add the new public key, release, wait until all devices have that version. Then switch the secret and remove the old public key.
- **Lost or stolen:** remove the old public key from `Software/keys`, add a new one, and sign that release on your computer with the backup key: `ssh-keygen -Y sign -f KEY -n pisurround-update manifest.json`, then `release/bundle.py join`. Devices accept it and from then on only trust the new keys. After a theft, a device that hasn't been updated still trusts the old key: turn updates off there until it is done.
- **Both gone:** write the cards again.
