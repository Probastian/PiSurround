#!/usr/bin/env bash
# sign.sh FOLDER WORKFOLDER: signs the update that build.sh made (FOLDER/update/) with the private key in $KEY and checks the result with the public keys
# in the repo, just like a device would. Without a key there is no update file, but the release still happens.
set -euo pipefail; umask 077
R=$(cd "$(dirname "$0")" && pwd); O=$(cd "$1" && pwd); mkdir -p "$2"; T=$(cd "$2" && pwd); shopt -s nullglob; pubs=("$R"/../keys/*.pub)
unsigned() { echo "::warning::This release is not signed: $*"; exit 0; }
[ ${#pubs[@]} -gt 0 ] || unsigned "no public key in Software/keys, see Software/release/setup-signing.sh"
[ -n "${KEY:-}" ] || unsigned "the secret UPDATE_SIGNING_KEY is missing"
trap 'rm -f "$T/key"' EXIT; printf '%s\n' "$KEY" > "$T/key"; unset KEY
rm -f "$O/update/manifest.json.sig"; ssh-keygen -q -Y sign -f "$T/key" -n pisurround-update "$O/update/manifest.json"; rm -f "$T/key"
python3 "$R/bundle.py" join "$O/update" "$O/pisurround-update" "$O/update/manifest.json.sig"
python3 "$R/bundle.py" verify "$O/pisurround-update.psu" "${pubs[@]}"
chmod 644 "$O"/pisurround-update.*
