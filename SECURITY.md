# Security

Please report security problems privately: **Security** tab, then **Report a vulnerability**. Don't open a public issue for them.
Only the latest version gets fixes.

## What PiSurround expects

- It is made for a home network you trust. The web interface has no password, so everybody on that network can control it. Never forward its port on your router.
- Until it is set up, the image opens its own Wi-Fi. The default password is public (it's in the documentation), you can set your own.
- The image has no login and no default system password. SSH stays off until you put your own public key on the boot partition.
