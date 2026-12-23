"""Boards on the USB ports, recognised WITHOUT opening them (opening an ESP32 port resets the board).

The native USB of the ESP32-C3/S3/C5 (Espressif 303A:1001) reports the MAC as serial number; the chip of a MAC is
learnt once ("Identify": the only action that opens the port, the host sends INFO) and kept in the settings.
"""
import json

from serial.tools import list_ports

CHIPS = ("esp32c3", "esp32s3", "esp32c5")
CHIP_OF_INFO = {"ESP32C3": "esp32c3", "ESP32S3": "esp32s3", "ESP32C5": "esp32c5"}
ESPRESSIF_VID = 0x303A
UART_BRIDGES = (0x1A86, 0x10C4, 0x0403)            # CH34x, CP210x, FTDI (an S3 on its UART port)
STORE_KEY = "board_macs"


class Port:
    def __init__(self, device, serial, description, native):
        self.device, self.serial, self.description, self.native = device, serial or "", description, native
        self.chip = None
        self.key = (serial or device).upper()      # the MAC of a native USB port; the COM name of a bridge without serial

    def __repr__(self):
        return f"Port({self.device}, {self.serial}, {self.chip})"


def load_known(store):
    try:
        known = json.loads(store.value(STORE_KEY, "{}") or "{}") if store not in (None, False) else {}
    except (TypeError, ValueError):
        known = {}
    return {str(k).upper(): v for k, v in known.items() if v in CHIPS}


def save_known(store, known):
    if store not in (None, False):
        store.setValue(STORE_KEY, json.dumps(known, sort_keys=True))


def scan(known, ports=None):
    """ESP32 ports (native USB and USB-UART bridges) with the chip learnt for their serial number (None = unknown)."""
    found = []
    for p in (list_ports.comports() if ports is None else ports):
        native = p.vid == ESPRESSIF_VID
        if not native and p.vid not in UART_BRIDGES:
            continue
        port = Port(p.device, p.serial_number, p.description, native)
        port.chip = known.get(port.key)
        found.append(port)
    return sorted(found, key=lambda x: x.device)


def port_of(ports, chip):
    """The port of a chip (the first, by COM name), or None."""
    return next((p for p in ports if p.chip == chip), None)


def identify(device):
    """Open the port, ask INFO and close it: returns 'esp32c3' / 'esp32s3' / 'esp32c5'. The board is reset."""
    import esp_link
    link = esp_link.Link(device)
    try:
        return CHIP_OF_INFO.get(link.chip.upper(), None)
    finally:
        link.s.close()
