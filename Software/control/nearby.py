"""Is a paired Bluetooth device in range? A normal scan only finds phones whose Bluetooth settings are open right now. But every phone with Bluetooth
switched on answers whoever calls it by its address. So we ask for its name and hang up: nothing is connected, and the phone shows nothing.
Needs no special rights: the kernel lets every program send this one command (hci_sec_filter in net/bluetooth/hci_sock.c)."""
import asyncio, os, socket, struct

FAKE = os.environ.get("PISURROUND_NEARBY")                 # for tests and demo: addresses that are in range
WAIT = 12                                                  # the chip gives up after about 5 seconds by itself
NAME_REQUEST = 0x0419
PAGE_TIMEOUT = 0x04

def command(mac): return struct.pack("<BHB6sBBH", 1, NAME_REQUEST, 10, bytes.fromhex(mac.replace(":", ""))[::-1], 2, 0, 0)
def verdict(event, mac):
    """-> True: it answered, False: nobody there, None: the chip was busy or didn't like it, "" for an event that isn't ours"""
    if len(event) >= 7 and event[:2] == b"\x04\x0f" and event[5:7] == struct.pack("<H", NAME_REQUEST) and event[3]: return None
    if len(event) >= 10 and event[:2] == b"\x04\x07" and event[4:10] == command(mac)[4:10]: return True if event[3] == 0 else False if event[3] == PAGE_TIMEOUT else None
    return ""

async def ask(adapter, mac):
    """Takes up to 5 seconds if nobody answers, and keeps the radio busy that long. -> True, False, or None for "can't say"."""
    if FAKE is not None: return mac in FAKE.split(",")
    loop = asyncio.get_running_loop()
    async def talk(s):
        await loop.sock_sendall(s, command(mac))
        while True:
            v = verdict(await loop.sock_recv(s, 260), mac)
            if v != "": return v
    with socket.socket(socket.AF_BLUETOOTH, socket.SOCK_RAW, socket.BTPROTO_HCI) as s:
        s.setblocking(False); s.setsockopt(0, 2, struct.pack("<IIIHxx", 1 << 4, 1 << 0x07 | 1 << 0x0f, 0, 0)); s.bind((adapter,))      # SOL_HCI, HCI_FILTER: only these two events
        try: return await asyncio.wait_for(talk(s), WAIT)
        except asyncio.TimeoutError: return None
