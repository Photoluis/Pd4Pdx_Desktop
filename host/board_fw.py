"""v0.48.1: does an ESP32-S3 / ESP32-C5 board carry the Pd4Pdx Desktop firmware?

The ESP32-C3 runs the original ESP32-DATV firmware of SP8ESA. The S3 and the C5 need the host firmware of this
repository (`firmware_s3/`, `firmware_c5/`): the USB protocol of Pd4Pdx Desktop over the RF modulator of the IZ7PDX
beacon projects. A board that still has the beacon firmware (or anything else) does not answer INFO.

Asked only when the user clicks the S3 / C5 tile, never on air: opening the port resets the board."""

REPOS = {
    "esp32s3": "https://github.com/Photoluis/Esp32s3-cam-pdx-datv-beacon",
    "esp32c5": "https://github.com/Photoluis/ESP32-C5_13-6CM_pdx-datv-beacon",
}
FOLDERS = {"esp32s3": "firmware_s3", "esp32c5": "firmware_c5"}
INSTALLER = "https://photoluis.github.io/Pd4Pdx_Desktop/install/"     # v0.49.1: web installer (Chrome / Edge)
CHIP_NAMES = {"esp32s3": "ESP32S3", "esp32c5": "ESP32C5"}
LABELS = {"esp32s3": "ESP32-S3", "esp32c5": "ESP32-C5"}


def probe(device, chip, link_factory=None):
    """Open the port, ask INFO, close it. Returns (status, detail):
    'ok' = our firmware on the right chip, 'other_chip' = our firmware on another chip,
    'no_answer' = no Pd4Pdx answer (beacon or other firmware), 'busy' = the port cannot be opened."""
    if link_factory is None:
        import esp_link
        link_factory = esp_link.Link
    try:
        link = link_factory(device)
    except SystemExit as e:                       # Link raises SystemExit when INFO gets no answer
        return "no_answer", str(e)
    except Exception as e:                        # serial errors: port in use, unplugged
        return "busy", str(e)
    try:
        got = str(getattr(link, "chip", "") or "").upper()
    finally:
        try:
            link.s.close()
        except Exception:
            pass
    if got == CHIP_NAMES.get(chip):
        return "ok", got
    return "other_chip", got


CHECK_FIRST = ("Before installing: make sure that the board connected is really the {name}, and that {port} is "
               "its port (USB menu 🔌 of Pd4Pdx Desktop: port and MAC of every board; Windows: Device Manager → "
               "Ports). Unplug the other ESP32 boards if in doubt.")


def advice(chip, status, detail="", port=""):
    """Text for the user (English: translated by the caller)."""
    name = LABELS.get(chip, chip)
    if status == "ok":
        return ""
    if status == "busy":
        return f"{name}: the port cannot be opened ({detail}). Close the other program that uses it."
    if status == "other_chip":
        return f"{name}: the board answers as {detail}: check the board chosen for this port (USB menu)."
    return (f"{name}: this board does not have the Pd4Pdx Desktop firmware (it does not answer INFO). "
            f"Install it from the browser: {INSTALLER} (it is NOT the firmware of the PDX DATV beacon; "
            f"sources in {FOLDERS.get(chip, '')}/, RF modulator from {REPOS.get(chip, '')}). The beacon "
            f"firmware does not work with Pd4Pdx Desktop.\n\n"
            + CHECK_FIRST.format(name=name, port=port or "the port found"))
