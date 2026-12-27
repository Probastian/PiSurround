#!/usr/bin/env bash
# Creates the key that signs updates. Run it once on your own Mac or Linux computer, in a checkout of this repo:
#   Software/release/setup-signing.sh             key for the release pipeline: goes straight into a GitHub secret, the public half into the repo
#   Software/release/setup-signing.sh --backup    second key, kept offline only, in case the first one is lost or stolen
# The private keys never touch the repo. Needs: git, ssh-keygen, and the GitHub command line tool "gh" (brew install gh; gh auth login).
set -euo pipefail; umask 077
cd "$(dirname "$0")/.."; KEYS=$PWD/keys; ENVIRONMENT=release; SECRET=UPDATE_SIGNING_KEY
stop() { echo "$*" >&2; exit 1; }
command -v ssh-keygen >/dev/null || stop "ssh-keygen is missing"
KIND=update; [ $# = 0 ] || { [ "$1" = --backup ] && KIND=backup || { sed -n '2,5s/^# \{0,1\}//p' "$0"; exit 2; }; }
KEEP=${PISURROUND_KEY_DIR:-$HOME/PiSurround-keys}; F=$KEEP/pisurround-$KIND
[ ! -e "$KEYS/$KIND.pub" ] || stop "There already is a key: Software/keys/$KIND.pub. To replace it, see \"New key\" in Software/docs/updates.md"
[ ! -e "$F" ] || stop "There already is a file $F. Move it away first if it's no longer needed"
case $(cd "$(dirname "$KEEP")" && pwd)/ in "$(git rev-parse --show-toplevel)"/*) stop "The key folder must not be inside the repo";; esac

if [ $KIND = update ]; then
  command -v gh >/dev/null || stop "The GitHub command line tool is missing: brew install gh, then gh auth login"
  export GH_HOST=github.com; REPO=$(gh repo view --json nameWithOwner -q .nameWithOwner); echo "Repository: $REPO"
  # The secret belongs into an environment that only the main branch may use. GitHub offers that for public repos, and for private ones with a paid plan
  if gh api -X PUT "repos/$REPO/environments/$ENVIRONMENT" --input - >/dev/null <<<'{"deployment_branch_policy":{"protected_branches":false,"custom_branch_policies":true}}'; then
    names=$(gh api "repos/$REPO/environments/$ENVIRONMENT/deployment-branch-policies" -q '.branch_policies[].name')
    [ "$names" = main ] || [ -n "$names" ] || gh api -X POST "repos/$REPO/environments/$ENVIRONMENT/deployment-branch-policies" -f name=main >/dev/null
    names=$(gh api "repos/$REPO/environments/$ENVIRONMENT/deployment-branch-policies" -q '.branch_policies[].name'); [ "$names" = main ] || stop "The environment \"$ENVIRONMENT\" allows other branches than main: $names. Please fix that in the repository settings"
    WHERE=(--env "$ENVIRONMENT"); echo "Environment \"$ENVIRONMENT\": only for the main branch"
  else
    echo; echo "GitHub doesn't offer protected environments for this repository (private, on the free plan)."
    echo "A normal repository secret works too, but then a workflow on ANY branch could read the key. That is fine as long as only you can push."
    read -r -p "Use a normal repository secret? [y/N] " a; [[ $a = [yY]* ]] || stop "Stopped, nothing was created"
    WHERE=()
  fi
fi
mkdir -p "$KEEP"; mkdir -p "$KEYS"
# The secret can't have a passphrase because no human is there to type it. The offline key asks for one
if [ $KIND = update ]; then
  ssh-keygen -q -t ed25519 -N "" -C "pisurround-$KIND $(date +%Y-%m)" -f "$F"
  gh secret set "$SECRET" --repo "$REPO" ${WHERE[@]+"${WHERE[@]}"} < "$F"; echo "Secret $SECRET stored"
else echo "Please choose a passphrase for the offline key:"; ssh-keygen -q -t ed25519 -C "pisurround-$KIND $(date +%Y-%m)" -f "$F"; fi
cp "$F.pub" "$KEYS/$KIND.pub"; chmod 644 "$KEYS/$KIND.pub"
cat <<EOF

Done. Two things are left:
1. Move the private key to a USB stick or password manager, then delete it here:
     $F
   Without it, a lost GitHub secret means: a new key, and every device has to be flashed again.
2. Put the public key into the repo. Devices built from then on trust it:
     git add Software/keys/$KIND.pub && git commit -m "feat(update): add the $KIND signing key" && git push
EOF
