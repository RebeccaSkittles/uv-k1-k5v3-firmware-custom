# UVTools2 for XRadio

This folder is the radio tooling side of XRadio.

- `web/` is the original [UVTools2](https://github.com/armel/armel.github.io/tree/master/uvtools2)
  browser application by Armel F4HWN, kept as the reference implementation.
- `desktop/` is our Python/Tk desktop port. It speaks the same serial protocol
  and offers the same tool set without a browser or Web Serial:
  - flash a firmware `.bin`
  - dump / restore the 512-byte calibration area
  - upload / download the 128×64 boot logo
  - export the latest RF Log activities as CSV

The desktop app talks to the radio with `pyserial` at 38,400 baud. It does not
use Web Serial and therefore works in a normal Python GUI on macOS, Linux and
Windows.

## Run the desktop app

```sh
cd uvtools2/desktop
./run.command
```

`run.command` creates a local virtual environment and installs
`pyserial` and `Pillow` the first time. On macOS, use a Python with Tk 8.6 or
newer (Homebrew `python-tk@3.13` works; the old Tk 8.5 bundled with the system
Python does not render child widgets correctly).

Or manually:

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python uvtools2.py
```

See [`desktop/README.md`](desktop/README.md) for the tool-by-tool usage and
protocol notes.

## Attribution and license

UVTools2 is Copyright 2025 Armel FAUVEAU and is licensed under the Apache
License 2.0. The original web source, `LICENSE` and `NOTICE` are preserved in
[`web/`](web/). The Python desktop port is a derivative work under the same
license; see [`../LICENSE`](../LICENSE) and [`../NOTICE`](../NOTICE).
