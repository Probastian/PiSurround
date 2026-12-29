PiSurround

1. Put the card into the Pi and switch it on.
2. Join the Wi-Fi "PiSurround-...." (the name is on the display). Password: pisurround
3. The setup wizard opens by itself, otherwise go to http://10.51.0.1 in a browser.

No hotspot? Look at the green light on the Pi, one minute after switching on:
  slow, even blinking   the hotspot is open
  steady                connected to your network
  2 flashes, pause      no Wi-Fi chip found
  3 flashes, pause      Wi-Fi chip found, but no hotspot
  4, 5 or 6 flashes     network helper, web interface or sound engine doesn't answer
For details, put an empty file "debug.txt" here, start the Pi, wait two minutes, switch it off and open "report.txt".
A screen on HDMI shows a short version. While debug mode is on, anybody in your network can do in the web
interface what otherwise needs the device: pair Bluetooth, allow updates, erase all settings. Please switch it off
afterwards under Settings > Debug mode. That deletes debug.txt.

SSH: put a file "authorized_keys" with your public key here. Without it, SSH stays off.

Updates without a display: put an empty file "updates.txt" here and restart. For one hour the device
then accepts what otherwise has to be confirmed with the menu knob. Please delete the file afterwards.

Please don't change autoboot.txt, it decides which of the two systems on the card starts.
