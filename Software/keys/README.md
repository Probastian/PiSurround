# Public keys for updates

Every `*.pub` file here ends up in the image. A device accepts an update if it is signed by one of these keys. Without a key, images are built with updates switched off for good.

Create them with `Software/release/setup-signing.sh`. Only public halves belong here. More in [docs/updates.md](../docs/updates.md).
