# UVTools2 Desktop

Python/Tk desktop port of [UVTools2](https://github.com/armel/armel.github.io/tree/master/uvtools2).
It speaks the radio's native framed serial protocol directly.

## Requirements

- Python 3.10+ with a working Tk (macOS: Tk 8.6+; Homebrew `python-tk@3.13`)
- `pyserial`
- `Pillow` (logo loading/preview)

```sh
cd uvtools2/desktop
./run.command
```

The launcher creates `.venv` and installs the dependencies. To run manually:

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python uvtools2.py
```

## Tools

### Flash Firmware

1. Put the radio in **DFU mode** (flash mode).
2. Choose a firmware `.bin`.
3. Choose the USB serial port and click **Flash firmware**.

The app waits for the bootloader's repeated device-info messages, checks the
bootloader version (7.00.07 or newer), performs the handshake, and writes the
image page by page. Keep the cable connected until it says complete.

### Dump / Restore Calibration

Keep the radio in **normal mode**.

- **Dump Calib** reads 512 bytes from the calibration area and saves a `.dat`.
- **Restore Calib** writes a 512-byte `.dat` back and reboots the radio.

The calibration address is selected from the detected firmware version
(0xB000 for v5+, 0x1E00 for older builds), matching the web tool.

### Upload / Download Logo

Keep the radio in **normal mode**.

- **Upload Logo** accepts any image Pillow can read, fits it on a white
  128×64 canvas, applies the threshold and optional inversion, and writes the
  ST7565-native bitmap to the logo area at 0xC000.
- **Download Logo** reads it back, previews it, and lets you save a PNG.

### Export RF Log

Keep the radio in **normal mode** with RF Log enabled in the firmware. The app
sends the K5Viewer feature keepalive, collects the main and history pages, and
writes the same Excel-safe CSV format as the web tool (UTF-8 BOM, CRLF).

## Serial port

The port list prefers USB serial adapters over Bluetooth ports. On macOS the
radio usually shows up as `/dev/cu.usbserial-*` or `/dev/cu.wchusbserial*`.
Click **Refresh** after plugging the cable in.

The app opens the port at **38,400 baud** and disconnects after each tool
operation, like the web application.

## Notes

- The flash counter widget from the web build is not included.
- The URL-parameter firmware loader and browser-specific UI are not included.
- The protocol framing, CRC, obfuscation, calibration offsets, logo layout and
  RF Log packet formats are ports of `web/js/flash.js` and `web/js/rf-log.js`.
- The test suite runs without a radio:

```sh
.venv/bin/python -m unittest discover -s tests -v
```

## License

Apache License 2.0. Original UVTools2 copyright 2025 Armel FAUVEAU; see
`../web/LICENSE` and `../web/NOTICE`.
