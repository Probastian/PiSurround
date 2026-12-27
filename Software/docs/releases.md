# Releases

Every push to `main` becomes a release, without anybody typing a version number. The workflow is [release.yml](../../.github/workflows/release.yml), the logic is in [release.py](../release/release.py).

## Version numbers

The Git tag is the only source of truth. Nothing in the repo holds the number, and no bot commits anything back. All commits since the last tag are looked at together, the highest step wins:

| Commit | Step | Example |
|---|---|---|
| `feat!: ...`, or a footer `BREAKING CHANGE: ...` | major | 1.6.2 → 2.0.0 |
| `feat: ...` | minor | 1.6.2 → 1.7.0 |
| anything else, including messages in no format at all | patch | 1.6.2 → 1.6.3 |

- A message never makes a release fail. Without a known type, it is listed under "Other changes".
- "Breaking" means: somebody has to do something by hand, such as write the card again, or change automations in Home Assistant.
- Numbering starts after 1.5.0. Since that is already past 1.0, there are no special rules for 0.x.
- Pull requests are merged by squash, so their title becomes the commit. The check "PR title" makes sure it has the right form.
- Running a release again does nothing if the commit already belongs to a release.
- A build from a checkout calls itself `1.7.0-dev+abc1234` and counts as older than 1.7.0.

## When the device isn't affected

Only some folders end up on the device: `control`, `engine`, `image`, `keys`, `system`, `tools`. A **fingerprint** is calculated from them. If it is the same as last time (CAD, documentation, tests), the release takes over the image and update of the previous one unchanged. Devices then see that they are up to date and don't restart for nothing. This also keeps the run short.

The current month is part of the fingerprint. So the first release of a month always builds a new image, with Ubuntu's security updates in it. **Without any push there is no release, and so no security updates either.**

## Files of a release

| File | Content |
|---|---|
| `PiSurround.img.xz` (+ `.sha256`) | for a new card |
| `pisurround-update.psu` | update file for installed devices, signed |
| `pisurround-update.manifest` | its signed beginning, enough to look for updates |
| `pisurround-homeassistant.zip` | Home Assistant integration |
| `release.json`, `SHA256SUMS` | fingerprint and checksums |

Without a signing key, the two `pisurround-update` files are missing and the run shows a warning. Everything else works.

## How the workflow is locked down

- Only actions made by GitHub, pinned to a full commit SHA.
- The default is read-only. Only the job that publishes may write, and only that one sees the key. It doesn't run anything that the build downloaded.
- Texts from outside (titles, commit messages) are only passed on as environment variables.
- Runs wait for each other (`queue: max`), so none is dropped and none overtakes another.

## Settings in GitHub

- Create the signing key once: see [updates.md](updates.md#setting-up-the-key).
- Optional: a different repository for releases. Set the variable `UPDATE_REPO` (`owner/name`) and a secret `RELEASE_TOKEN`, a fine-grained token that may only write contents there. As long as this repository is public, that isn't needed.
