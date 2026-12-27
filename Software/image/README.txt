PiSurround

1. Put the card into the Pi and switch it on.
2. Join the Wi-Fi "PiSurround-...." (the name is on the display). Password: pisurround
3. The setup wizard opens by itself, otherwise go to http://10.51.0.1 in a browser.

SSH: put a file "authorized_keys" with your public key here. Without it, SSH stays off.

Updates without a display: put an empty file "updates.txt" here and restart. For one hour the device
then accepts what otherwise has to be confirmed with the menu knob. Please delete the file afterwards.

Please don't change autoboot.txt, it decides which of the two systems on the card starts.
