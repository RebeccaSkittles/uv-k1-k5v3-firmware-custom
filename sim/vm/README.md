# XRadio VM — run the actual firmware.bin

![XRadio VM](docs/screenshot.png)

`xradio_vm.py` loads a **real UV-K5(8) V3 application binary**, executes its ARM
Cortex-M0+ code with [Unicorn](https://www.unicorn-engine.org/), and simulates
the parts of the radio the UI needs: the 128x64 LCD, the keyboard, the external
flash/EEPROM, the BK4819 beep generator and the backlight.

This is different from `sim/` (the native simulator). The native simulator
compiles the firmware source for the Mac. The VM runs the **same machine code
that would be flashed to the radio**.

## Requirements

- Python 3.9+
- The ARM GNU toolchain (for building the firmware)
- A firmware build with **LTO disabled** — the VM replaces driver functions by
  symbol address, and LTO can inline them away.

One-time setup on macOS:

```sh
./sim/vm/install-toolchain.sh          # downloads ARM GNU 13.3 (~120 MB)
python3 -m venv sim/vm/.venv
sim/vm/.venv/bin/pip install -r sim/vm/requirements.txt
```

Build the VM firmware (this is the normal edition plus `ENABLE_LTO=OFF`):

```sh
./sim/vm/build.sh            # Custom  -> build/VM/f4hwn.custom.bin
./sim/vm/build.sh fusion     # Fusion  -> build/FusionVM/f4hwn.fusion.bin
```

Or use the CMake presets directly, if `arm-none-eabi-gcc` is already in PATH:

```sh
cmake --preset VM        && cmake --build --preset VM -j
cmake --preset FusionVM  && cmake --build --preset FusionVM -j
```

## Run

```sh
./sim/vm/run.sh
```

With no argument the VM opens a file picker every time it starts, defaulting to
`firmwares/` (all 54 images pulled from the upstream `archive/`). Choose any
image; the VM auto-finds a companion `.elf`/`.map` with the matching name.

You can still pass a firmware directly for scripts:

```sh
./sim/vm/run.sh firmwares/f4hwn.fusion.v7.0.0.bin
./sim/vm/run.sh build/VM/f4hwn.custom.bin
./sim/vm/run.sh firmware.bin --elf firmware.elf
```

Symbol files currently supplied in `firmwares/`:

- `f4hwn.fusion.v7.0.0.elf` (LTO build; runs in hardware-peripheral fallback)
- `f4hwn.fusion.v6.3.0.elf`
- `f4hwn.fusion.v5.0.1.beta.elf`

Other archive Fusion images can be paired by building the matching tag with
the standard `Fusion` preset and copying its `.elf` into `firmwares/` with the
same stem. Stock Quansheng images are copied in `firmwares/` but have no source
symbols; they still need the no-symbol hardware path.

Fusion category menu, running the real `f4hwn.fusion.bin`:

![Fusion menu](docs/fusion-menu.png)

Options:

```
--eeprom PATH       external flash image (default xradio-vm-eeprom.bin)
--headless          no window (useful for scripted screenshots)
--no-audio          disable sound
--keys "3500:menu,3900:down,4200:down"
--screenshot out.png --screenshot-at 4800
--exit-after 6000
```

A blank EEPROM is created on first run and saved between runs, exactly like the
native simulator.

## Keys

| Mac key | Radio key |
| --- | --- |
| Up / Down arrows | UP / DOWN |
| Return, M | MENU |
| Esc, Backspace | EXIT |
| F | F |
| 0-9 | 0-9 |
| `*` | STAR |
| `[` / `]` | SIDE1 / SIDE2 |
| Space | PTT |
| F1 | invert LCD |
| F2 | toggle backlight |
| F12 | screenshot (xradio-vm-shot.png) |
| Cmd+Q / close window | quit |

## What is real, what is simulated

Real, executed as ARM machine code:

- the reset handler, `.data`/`.bss` setup, `main()` and `Main()`
- every menu, screen, font renderer and key handler
- settings/channel storage logic
- `AUDIO_PlayBeep()` and the beep timing/scheduling
- the real `SysTick_Handler()`, called by the VM every 10 ms

Simulated at the driver boundary:

- `ST7565_*`: the VM's LCD framebuffer, read from the firmware's
  `gStatusLine`/`gFrameBuffer` symbols
- `KEYBOARD_Poll` / `KEYBOARD_GetKey`: Mac keyboard
- `PY25Q16_*`: a 2 MiB external-flash image
- `BK4819_*`: a register-file stub; tone calls become audio
- `BACKLIGHT_*`, `BOARD_*`, ADC, UART/USB init: safe stubs
- `SYSTEM_DelayMs` / `SYSTICK_DelayUs`: host time

It is therefore a faithful **UI/behaviour** VM, not a full RF or cycle-accurate
hardware emulator. The actual receiver, transmitter, squelch, USB stack and
DFU bootloader are not modelled.

## Notes and current limits

- The picker accepts a `.bin`; a matching `.elf` or `.map` with the same stem
  is required for the symbol path. For LTO release images the VM automatically
  uses the peripheral hardware fallback.
- Build your own image with `-DENABLE_LTO=OFF` (the `VM` and `FusionVM`
  presets do this) for the fastest, most closely intercepted path.
- Fusion asset packs are supported: a release `f4hwn.fusion.bin` is split into
  the application image and the `FWA1` asset pack automatically. The pack is
  loaded at `0x1CA000` (slot 0). Use `--assets path --assets-addr 0x...` for a
  different layout.
- Fusion multiboot is deliberately stubbed to slot 0. The VM does not back up,
  restore or switch firmware slots; it presents the loaded image as a normally
  flashed slot-0 firmware.
- Stock Quansheng images are present but need a no-symbol hardware path (flash
  DMA, radio bit-bang) that is not complete yet. The VM will currently tell you
  that no symbol file was found instead of running them.
- The simulated SysTick handler is called between CPU slices, not by a real
  NVIC. The resident scheduler (all the UI needs) works; cycle-exact timing
  does not.
- Receiver, transmitter, squelch, RSSI, USB and DFU bootloader are not modelled.
