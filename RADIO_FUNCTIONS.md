# UV-K5(8) V3 — Complete Function Inventory

Everything the hardware and this firmware tree can do, so we can pick what goes into
our own simplified build.

**Legend**

| Tag | Meaning |
| --- | --- |
| **CORE** | Present in the stock/upstream base firmware and every edition. |
| **F4** | Added or reworked by the F4HWN firmware (this fork). |
| **APP** | Overlay application loaded from external flash, not built into the resident firmware. |
| **FLAG** | Compiled in only when a CMake option is enabled. |

Flash budget for reference: app region is **118 KiB**, RAM **16 KiB** (~12.1–12.5 KiB
used by the full Fusion build). Every feature below costs flash, RAM, or both.

---

## 1. Hardware platform

| Item | Detail |
| --- | --- |
| MCU | PY32F071 (Arm Cortex-M0+), 16 KiB RAM, 128 KiB internal flash, 118 KiB usable for the app |
| RF transceiver | BK4819 (half-duplex FM/AM/SSB transceiver, RSSI, tone/DTMF hardware blocks) |
| Display | 128×64 monochrome ST7565 LCD, 8 pages, SPI1, software-configured contrast/inversion |
| External storage | 2 MiB PY25Q16 SPI NOR flash (assets, memory channels, settings banks, firmware slots, RF log) |
| Keypad | 4×4 matrix (0–9, `*`, `F`, `MENU`, `UP`, `DOWN`, `EXIT`) plus two side keys and PTT |
| Audio | BK4819 AF path, PWM/beep driver, optional mic bar, RX audio tap for scope/spectrum apps |
| Other | Battery ADC + charge detect, backlight PWM, flashlight LED (board dependent), USB-C (CherryUSB CDC), UART pads |

---

## 2. RF and radio core

### 2.1 Bands and tuning

- **CORE** VFO tuning across the band table: 50, 108, 137, 174, 350, 400, 470 MHz groups.
- **CORE** Frequency entry by keypad, VFO A/B, memory channel, or scan.
- **CORE** Fine frequency steps: 0.01, 0.05, 0.1, 0.25, 0.5, 1, 1.25, 2.5, 5, 6.25,
  8.33, 9, 10, 12.5, 15, 20, 25, 30, 50, 100, 125, 200, 250, 500 kHz.
- **CORE** TX offset: off / `+` / `−`, configurable offset frequency; offset reverse.
- **CORE** TX frequency lock profiles: default, FCC, CE, GB, 430, 438, all-locked,
  none (plus CA, PMR446, GMRS/FRS/MURS when those flags are on). Hidden menu item.
- **F4** Regional lock profiles for amateur bands, PMR446, FRS, GMRS and MURS.
- **CORE** 1750 Hz burst tone (TX), used for repeater access in some regions.

### 2.2 Modulation and demodulation

- **CORE** FM, wide or narrow.
- **CORE** AM (airband receive and TX where permitted).
- **CORE** USB (SSB) receive/TX per channel.
- **FLAG** `ENABLE_BYP_RAW_DEMODULATORS`: BYP and RAW raw-demodulator modes for
  sniffing/data work.
- **CORE** Per-channel modulation selection stored with the channel.
- **F4** Advanced RX audio profiles for FM and AM (filter/de-emphasis combinations,
  noise gate, compander interaction).
- **F4** 12.5 kHz or 6.25 kHz narrow-FM selection (`SetNFM`).

### 2.3 Transmit power

- **F4** Reworked levels: USER, LOW 1 (<20 mW), LOW 2 (~125 mW), LOW 3 (~250 mW),
  LOW 4 (~500 mW), LOW 5 (~1 W), MID (~2 W), HIGH (~5 W).
- **F4** `SetPwr`: configurable USER power.
- **FLAG** `ENABLE_REDUCE_LOW_MID_TX_POWER`: further tames low/mid output.
- **CORE** Per-channel power setting.

### 2.4 Squelch and tone signalling

- **CORE** Squelch level 0–9 (+ more-sensitive option via flag).
- **CORE** CTCSS encode and decode, standard tone table.
- **CORE** DCS encode and decode, standard code table.
- **CORE** Reverse tone burst / tail tone elimination.
- **F4** Repeater tail-tone elimination with adjustable delay (`RP STE`).
- **CORE** Busy channel lockout (off / TX / RX / TX+RX).
- **CORE** Compander on/off.
- **CORE** Scrambler (2600–3500 Hz, 10 tones) — stock builds only; **disabled in Fusion**.
- **CORE** Tone-burst length/phase options (`CTCSS_TAIL_PHASE_SHIFT`).
- **CORE** DTMF encode/decode, DTMF calling, ANI ID, PTT ID, side tone, live decoder.
- **F4** ToneCall overlay (five-tone selcall, ZVEI-1/2, CCIR etc.).
- **APP** `tonecall` for the full selective-call implementation.
- **CORE** VOX with level and delay.

### 2.5 Audio

- **CORE** Volume 0–15, beep on/off, roger beep.
- **F4** `SetVol`: RX audio volume gain (0–63).
- **CORE** Microphone gain.
- **FLAG** `ENABLE_AUDIO_BAR`: on-screen mic level bar.
- **F4** RX audio profiles and AF noise gate (`SetRxA`, `SetRxG`).
- **F4** Audio Scope during RX and TX (waveform/frequency view).
- **APP** `afscope` — audio oscilloscope and tone tuner.
- **APP** `afspectro` — audio spectrum, sonogram, two-tone analysis.
- **FLAG** `ENABLE_VOICE`: spoken voice prompts (channel number, menu, etc.).

### 2.6 Transmit behaviour and safety

- **CORE** TX timeout timer (5–179 s).
- **F4** `SetTOT` / `SetEOT`: timeout and end-of-transmission alerts — off, sound,
  visual, or both.
- **CORE** Per-channel TX lock.
- **F4** `SetPTT`: Classic (hold to talk) or OnePush (tap to latch) PTT.
- **F4** Battery safety checks before TX (Beacon and other auto-TX apps).
- **CORE** Battery save / reduced service mode.
- **F4** RX and TX timers on screen (`SetTmr`).

---

## 3. Channel and memory model

| Capacity | Value |
| --- | --- |
| Memory channels | 1024 (`MR_CHANNELS_MAX`), cached ~10 in RAM |
| VFOs | 2 (A and B) plus cross-band behaviour |
| Scan lists | 24 named lists + `ALL` + `MIX` |
| FM broadcast presets | 48 |
| NOAA channels | Included when `ENABLE_NOAA` |
| AirCopy bank | 128 channels per transfer unit |
| Firmware config banks | Main + 4 user banks (Multiconfig) |
| Firmware slots | Main + 4 user slots (Multiboot) |

- **CORE** Channel store: frequency, modulation, power, bandwidth, CTCSS/DCS,
  offset, step, scan list, TX lock, name.
- **CORE** Channel name editing (up to 10 chars) and name-only / name+frequency display.
- **CORE** `ChSave` (store current VFO to channel), `ChDele` (delete), `ChList`
  (browse/recall), copy channel to VFO.
- **CORE** Frequency mode (VFO) and memory mode (MR) switching.
- **F4** `SetCfg` / Multiconfig: five independent settings+channel banks, switchable
  at runtime without reboot; status bar shows `CFG M` / `CFG 1..4`.
- **F4** ChannelBook browser grouping by scan list, alphabetical directory, or
  memory ranges.

---

## 4. Operating modes

- **CORE** VFO mode and Memory mode, per VFO.
- **CORE** Dual watch: off / watch A / watch B.
- **F4** `RxMode` display modes:
  - `MAIN ONLY` — TX and RX on main VFO only
  - `DUAL RX / RESPOND` — watch both, respond on the one that opened squelch
  - `CROSS BAND` — TX on main, RX on secondary
  - `MAIN TX / DUAL RX` — always TX on main, RX on both
  - `FULL RX / RESPOND` — watch A, B and two priority channels, reply on the active one
  - `MAIN TX / FULL RX` — watch everything, always TX on the selected main VFO
- **F4** Full Watch with animated chevrons showing the background watch cycle.
- **CORE** Main/secondary VFO swap, A/B switch.
- **F4** Full VFO state restoration (long press `EXIT`).
- **F4** State resume: restart in the last screen/app after power loss.

---

## 5. Scanning

- **CORE** Scan up or down across the selected range or scan list.
- **CORE** Scan resume modes: time, carrier, search (TO / CO / SE), with adjustable delay.
- **CORE** Priority channel 1 and 2 monitoring.
- **CORE** Scan-list assignment per channel: OFF, list 01–24, or ALL.
- **F4** `MIX` list — combines any subset of the 24 lists into one scan set.
- **F4** Direct list selection while scanning (`00` ALL, `01`–`24`, `25` MIX).
- **F4** Long press `MENU` while scanning excludes the current channel (up to 64 exclusions).
- **FLAG** `ENABLE_FASTER_CHANNEL_SCAN` / `ENABLE_FEAT_F4HWN_SCAN_FASTER`: up to
  ~150 frequencies per second (`SetScn` mode).
- **FLAG** `ENABLE_SCAN_RANGES`: programmable scan ranges.
- **F4** Scan progress, RSSI, detected CTCSS/DCS on screen.
- **F4** Scan state restore at startup.
- **CORE** NOAA weather-channel scan (US builds).
- **APP** `scan406`, `sigfind`, `qrmap` for specialised search work.

---

## 6. Resident menu reference

The complete on-radio menu, grouped. Items marked **F4** only exist in F4HWN builds;
several are gated by their own compile flag noted in brackets.

### 6.1 Channel / VFO

| Menu | Function | Tag |
| --- | --- | --- |
| `Step` | Frequency step | CORE |
| `Power` | TX power level | CORE |
| `RxDCS` | RX DCS code | CORE |
| `RxCTCS` | RX CTCSS tone | CORE |
| `TxDCS` | TX DCS code | CORE |
| `TxCTCS` | TX CTCSS tone | CORE |
| `TxODir` | TX offset direction | CORE |
| `TxOffs` | TX offset frequency | CORE |
| `W/N` | Wide / narrow FM | CORE |
| `Scramb` | Voice scrambler | CORE (not Fusion) |
| `BusyCL` | Busy-channel lockout | CORE |
| `Compnd` | Compander | CORE |
| `Mode` | FM / AM / USB | CORE |
| `TXLock` | Per-channel TX lock | F4 |
| `ChList` | Channel list | CORE |
| `ChSave` | Save VFO to channel | CORE |
| `ChDele` | Delete channel | CORE |
| `ChName` | Edit channel name | CORE |

### 6.2 Scanning

| Menu | Function | Tag |
| --- | --- | --- |
| `ScList` | Default scan list | CORE |
| `ScPri` | Priority scan on/off | CORE |
| `PriCh1` | Priority channel 1 | CORE |
| `PriCh2` | Priority channel 2 | CORE |
| `ScnRev` | Scan resume mode | CORE |
| `NOAA-S` | NOAA scan | CORE [NOAA] |
| `SetScn` | Fast scan mode / behaviour | F4 [SCAN_FASTER] |

### 6.3 Keys and shortcuts

| Menu | Function | Tag |
| --- | --- | --- |
| `F1Shrt` | F1 short-press action | CORE/F4 |
| `F1Long` | F1 long-press action | CORE/F4 |
| `F2Shrt` | F2 short-press action | CORE/F4 |
| `F2Long` | F2 long-press action | CORE/F4 |
| `M Long` | Long-press MENU action | CORE/F4 |

Assignable actions include: none, power, monitor, scan restart, key lock, A/B,
VFO/MR, demodulator switch, flashlight, VOX, FM radio, 1750 Hz, RX mode,
main-only, virtual PTT, wide/narrow, mute, RX audio profile, max power,
remove offset, BEAM, RF log, Fox Hunt, Beacon, ToneCall.

### 6.4 Audio, display, power

| Menu | Function | Tag |
| --- | --- | --- |
| `KeyLck` | Auto keypad lock (off / keys / keys+PTT variants) | CORE/F4 |
| `TxTOut` | TX timeout | CORE |
| `BatSav` | Battery save | CORE |
| `BatTxt` | Battery display: none / voltage / percent | CORE |
| `Mic` | Mic gain | CORE |
| `MicBar` | Mic level bar | CORE [AUDIO_BAR] |
| `ChDisp` | Channel display: frequency / name / name+freq | CORE |
| `POnMsg` | Power-on message / logo / voltage / none | CORE/F4 |
| `BLTime` | Backlight timeout | CORE |
| `BLMin` | Minimum brightness | F4 |
| `BLMax` | Maximum brightness | F4 |
| `BLTxRx` | Backlight on TX/RX | CORE |
| `Beep` | Beep on/off | CORE |
| `Voice` | Voice prompts | CORE [VOICE] |
| `Roger` | Roger beep | CORE |
| `STE` | Tail tone elimination | CORE |
| `RP STE` | Repeater tail-tone elimination | F4 |
| `SysInf` | System info pages | F4 |
| `BatVol` | Battery voltage display | CORE |
| `Sql` | Squelch level | CORE |

### 6.5 DTMF and calling

| Menu | Function | Tag |
| --- | --- | --- |
| `1 Call` | One-touch call | CORE |
| `ANI ID` | ANI identity | CORE [DTMF_CALLING] |
| `UPCode` | DTMF up code | CORE |
| `DWCode` | DTMF down code | CORE |
| `PTT ID` | PTT ID mode (off / begin / end / both) | CORE |
| `D ST` | DTMF side tone | CORE |
| `D Resp` | DTMF decode response | CORE [DTMF_CALLING] |
| `D Hold` | DTMF auto-reset time 5–60 s | CORE [DTMF_CALLING] |
| `D Prel` | DTMF pre-load / pause length | CORE |
| `D Decd` | DTMF decode enable | CORE [DTMF_CALLING] |
| `D List` | DTMF decode list | CORE [DTMF_CALLING] |
| `D Live` | Live DTMF decoder | CORE |

### 6.6 RX and F4HWN settings

| Menu | Function | Tag |
| --- | --- | --- |
| `VOX` | VOX level / delay | CORE |
| `RxMode` | Main-only / dual / cross / full watch | CORE/F4 |
| `SetPwr` | User power calibration | F4 |
| `SetPTT` | Classic or OnePush PTT | F4 |
| `SetTOT` | TX timeout alert: off/sound/visual/both | F4 |
| `SetEOT` | End-of-TX alert: off/sound/visual/both | F4 |
| `SetCtr` | LCD contrast 1–15 | F4 |
| `SetInv` | Inverted display | F4 |
| `SetLck` | Key lock policy: keys / keys+actions / keys+PTT / all | F4 |
| `SetMet` | S-meter style: tiny / classic | F4 |
| `SetGUI` | VFO info layout: tiny / classic | F4 |
| `SetRxA` | RX audio profile | F4 [AUDIO] |
| `SetRxG` | RX AF noise gate | F4 [AUDIO] |
| `SetTmr` | RX/TX timers on screen | F4 |
| `SetOff` | Deep-sleep timeout 0–120 | F4 [SLEEP] |
| `SetNFM` | 12.5 or 6.25 kHz narrow FM | F4 [NARROWER] |
| `SetVol` | RX volume gain 0–63 | F4 [VOL] |
| `SetKey` | Rescue-ops key mapping | F4 [RESCUE_OPS] |
| `SetNWR` | NOAA weather settings | CORE [NOAA] |
| `SetScn` | Fast-scan behaviour | F4 [SCAN_FASTER] |
| `SetSav` | Boot logo save/erase | F4 [LOGO_SAV] |
| `SetCfg` | Select settings bank at runtime | F4 [MULTIBOOT] |
| `SetFnt` | Font variant | F4 [SET_FNT] |

### 6.7 Hidden menu (PTT + upper side key at power-on)

| Menu | Function | Tag |
| --- | --- | --- |
| `F Lock` | TX frequency lock profile | CORE/F4 |
| `Tx 200` | Enable 200 MHz TX | CORE (not Fusion) |
| `Tx 350` | Enable 350 MHz TX | CORE (not Fusion) |
| `Tx 500` | Enable 500 MHz TX | CORE (not Fusion) |
| `350 En` | Enable 350 MHz band | CORE |
| `ScraEn` | Enable scrambler | CORE (not Fusion) |
| `FrCali` | Reference crystal calibration | CORE [F_CAL_MENU] |
| `BatCal` | Battery voltage calibration | CORE |
| `BatTyp` | Battery profile 1600/2200/3500 mAh K5, 1400/2500 mAh K1 | CORE |
| `SetNav` | Navigation layout LEFT/RIGHT (K1) or UP/DOWN (K5) | CORE |
| `Reset` | Factory reset | CORE |

---

## 7. Display and user interface

- **CORE** 128×64 main screen with status bar (battery, signal, TX/RX, lock, etc.).
- **CORE** Fonts: 5×7 and 3×5 numeric, big frequency font, bold/small variants.
- **FLAG** `ENABLE_BIG_FREQ`, `ENABLE_SMALL_BOLD`, `ENABLE_RSSI_BAR`,
  `ENABLE_REVERSE_BAT_SYMBOL`, `ENABLE_SHOW_CHARGE_LEVEL`.
- **F4** Classic and Tiny S-meter styles, Classic and Tiny frequency layouts.
- **F4** RX activity indication, last-RX marker, RX/TX timers.
- **F4** Smooth backlight fading and quick min/max brightness toggle.
- **F4** Configurable contrast and inverted display.
- **F4** Menu index stays visible while editing; improved frequency/channel entry.
- **F4** Power-on logo support (`ENABLE_FEAT_F4HWN_LOGO`), saveable logo (`LOGO_SAV`).
- **F4** System-information pages: firmware version/build, battery, flash and SRAM
  usage, project QR code.
- **FLAG** `ENABLE_CUSTOM_MENU_LAYOUT` for reordered menus.
- **FLAG** `ENABLE_SWD` debug port, `ENABLE_NO_HEAP` (no dynamic allocation).

---

## 8. Keypad, shortcuts and controls

**Physical keys:** 0–9, `*`, `F`, `MENU`, `UP`, `DOWN`, `EXIT`, PTT, side key 1,
side key 2.

- **CORE** Short/long press on F1/F2/MENU configurable from the menu.
- **CORE** `F` + digit shortcuts (squelch, step, brightness, etc.).
- **F4** `F + UP` / `F + DOWN`: squelch.
- **F4** `F + F1` / `F + F2`: frequency step.
- **F4** `F + 8`: backlight min/max; `F + 9`: restore configured brightness.
- **F4** Long press `MENU` in scan: exclude channel.
- **F4** Long press `F`: keypad lock with arrows still active (Fox Hunt/Beacon).
- **F4** Long press `EXIT`: save full VFO state.
- **F4** Long press `*` in scan: toggle scan-list mode.
- **F4** Long press `5`: scan-list shortcut (Egzumer heritage).
- **F4** `*` in Apps menu: toggle app size/version; digits jump to slot.
- **CORE** PTT, monitor, side-key functions.
- **FLAG** `ENABLE_PWRON_PASSWORD`: power-on password.
- **FLAG** `ENABLE_BOOT_BEEPS`: boot melody.
- **APP** `vfotest` exercises the VFO staging service.

---

## 9. Storage, configuration and firmware management

- **CORE** EEPROM/settings storage in external flash with validation and defaults.
- **CORE** Channel data, VFO state, scan lists, settings, calibration.
- **CORE** Boot logo storage.
- **F4** Multiboot: protected Main firmware backup + 4 user slots in external flash;
  selector at power-on (hold `MENU`); each slot validated before restore; edition and
  version shown for each slot.
- **F4** Multiconfig: five independent configuration banks, one per slot by default;
  `SetCfg` switches live; status bar shows active bank.
- **F4** Multiboot overlay/hot-config options:
  `ENABLE_FEAT_F4HWN_MULTIBOOT_HOT_CFG`, `_OVERLAY`, `_OVERLAY_INFO`.
- **FLAG** `ENABLE_FEAT_F4HWN_EXT_FLASH_RW`: raw external-flash read/write commands.
- **FLAG** `ENABLE_AIRCOPY_FLASH`: full 2 MiB flash clone over cable.
- **CORE** AirCopy: radio-to-radio transfer of one 128-channel bank, settings, or all;
  CRC32 comparison, difference bitmap, retries, progress; air or cable (460800 baud).
- **F4** BEAM: transfer complete channel settings between compatible radios.
- **APP** `flashmap`, `sysinfo` inspect the layout and resources.
- **F4** RF Log: automatic RX/TX logging to external flash (direction, frequency,
  channel name, duration, S-meter, battery); on-radio history with filters.

---

## 10. Connectivity and PC tooling

- **CORE** USB-C CDC serial (CherryUSB).
- **CORE** UART programming/debug pads.
- **F4** UV Studio integration:
  - live K5Viewer screen mirroring,
  - screenshots,
  - remote keyboard control,
  - RF Log dashboard, analytics and CSV export,
  - firmware flashing, calibration backup/restore, boot-logo management.
- **F4** Automatic reconnect after USB disconnect.
- **FLAG** `ENABLE_EXTRA_UART_CMD`: extended serial command set.
- **FLAG** `ENABLE_FEAT_F4HWN_K5VIEWER`, `_RXTX_LOG_K5VIEWER`.
- **F4** AirCopy cable cloning at 460800 baud.
- **APP** `kisstnc`: KISS TNC over USB-C for APRSdroid and other KISS clients.
- **APP** `qrmap`: displays a position received as a QR code.
- **External tooling in this repo:** UVTools2 web and macOS desktop port for
  reading/writing codeplugs and firmware images.

---

## 11. Built-in utility features (resident, not apps)

| Feature | What it does | Tag |
| --- | --- | --- |
| Broadcast FM radio | 76–108 MHz receiver, 48 presets, RDS-less | CORE [FMRADIO] |
| Spectrum analyzer | Fagci-style spectrum with channel names, peak hold, freeze, persistent settings, restore at boot | CORE/F4 [SPECTRUM] |
| Spectrum3D | 3D waterfall view | APP |
| Fox Hunt | Calibrated S-meter, history graph, peak/min/trend, RF attenuation, silent/Geiger/audio modes | F4 [FOXHUNT] |
| Beacon | Morse beacon TX with `MOE/MOI/MOS/MOH/MO5/MO` IDs, callsign, TX/idle periods, countdowns, READY screen | F4 [BEACON] |
| Flashlight | LED on/off, assignable to a key | CORE [FLASHLIGHT] |
| Battery tools | Voltage/percent display, charge level, calibration, battery profiles | CORE |
| System info | Version, build, RAM/flash usage, QR codes | F4 [OVERLAY_INFO] |
| Power-on password | Require a key sequence at boot | CORE [PWRON_PASSWORD] |

---

## 12. Overlay application catalogue

Apps live in external flash, load into a 4 KiB RAM overlay, and are launched from
the Apps menu. They are **not part of the resident firmware image**, so adding them
costs almost no internal flash — only the loader and the menu.

### Radio and signal tools

| App | Function |
| --- | --- |
| `fm` | Broadcast FM radio receiver. |
| `foxhunt` | Fox-hunt receiver with attenuation and audio modes. |
| `beacon` | Morse beacon transmitter. |
| `beam` | BEAM channel-settings transfer. |
| `sigfind` | Signal finder (formerly EPIRB finder), signal-strength search. |
| `spectrum3d` | 3D spectrum/waterfall display. |
| `tonecall` | Five-tone selective call (ZVEI-1/2, CCIR, etc.). |
| `vfotest` | VFO staging service test tool. |

### Digital and signal decoding

| App | Function |
| --- | --- |
| `acarsrx` | ACARS 2400 bit/s AM-MSK aircraft data, parity/CRC, 3-message history. |
| `aisrx` | AIS 9600 bit/s vessel tracking, Class A/B, 8 vessels. |
| `atisrx` | ATIS inland-waterway identification. |
| `atisdscrx` | VHF DSC marine decoding (ITU-R M.493). |
| `aprsrx` | APRS AX.25 Bell 202 1200 baud receive, 5-frame history. |
| `aprstx` | APRS position beacon transmit. |
| `aprsedit` | APRS callsign/SSID/path/position/symbol/comment editor. |
| `aprsdigi` | WIDE1-1/WIDE2-1 fill-in digipeater with duplicate suppression. |
| `kisstnc` | KISS TNC over USB-C for APRSdroid. |
| `cwdecode` | CW (A1A) decoder from the RSSI envelope. |
| `cwkeyer` | Manual CW keyer transmitter. |
| `cwmem` | CW message keyer. |
| `cwmemedit` | Callsign and CW message editor. |
| `cwqsoauto` | Automated CW QSO helper. |
| `cwtrainer` | Morse practice/trainer. |
| `cwusb` | CW keyer driven from USB-C input. |
| `sstv` | SSTV: receives 14 modes (Robot, Martin, Scottie, PD50–PD290), sends the boot logo. |
| `pocsagrx` | POCSAG pager decode at 1200 baud. |
| `sondem10` | Meteomodem M10 radiosonde decoder. |
| `sondem20` | Meteomodem M20 radiosonde decoder. |
| `sondemrz` | MRZ-N1 / MP3-H1 radiosonde decoder. |
| `sonders41` | Vaisala RS41 radiosonde decoder. |
| `epirb406` | Cospas-Sarsat 406 MHz EPIRB decoder. |
| `scan406` | Scan all 406 MHz beacon channels. |

### Tools and diagnostics

| App | Function |
| --- | --- |
| `channelbook` | Visual memory browser by list, name directory, or number range. |
| `afscope` | Audio oscilloscope and tone tuner. |
| `afspectro` | Audio spectrum, sonogram, two-tone analysis. |
| `geonav` | Bearing/distance navigation using an APRS home position. |
| `qrmap` | Show a position handed over as a QR code. |
| `resistor` | Resistor colour-code calculator. |
| `sysinfo` | System information pages. |
| `flashmap` | External-flash map viewer. |
| `handoffa` | App-to-app handoff test chain (A → B → A), API-level 3 demo. |
| `handoffb` | Second half of the handoff test chain. |

### Games and demos

| App | Function |
| --- | --- |
| `breakout` | Brick breaker. |
| `cube3d` | Rotating 3D cube/shape demo. |
| `hellmaze` | First-person grid raycaster maze shooter. |
| `minesweeper` | Minesweeper. |
| `plasma` | Plasma effect demo. |
| `rapidroll` | Rapid Roll style game. |
| `snake` | Snake. |
| `sokoban` | Push-box puzzle. |
| `spaceimpact` | Space Impact style shooter. |
| `tetris` | Tetris. |

> Overlay apps are experimental and must match the installed firmware ABI/API.
> Transmitting apps (APRS TX, CW keyer, Beacon, ToneCall, SSTV TX, etc.) are
> licence- and region-restricted.

---

## 13. Build-time feature flags

From `CMakePresets.json`. Turning these off is the easiest way to shrink the
firmware without deleting code.

### RF and audio

- `ENABLE_FMRADIO` — broadcast FM receiver
- `ENABLE_SPECTRUM` — spectrum analyzer
- `ENABLE_AUDIO_BAR` — mic level bar
- `ENABLE_VOICE` — voice prompts
- `ENABLE_RSSI_BAR` — RSSI bar display
- `ENABLE_SQUELCH_MORE_SENSITIVE` — extra squelch range
- `ENABLE_CTCSS_TAIL_PHASE_SHIFT` — tone phase option
- `ENABLE_REDUCE_LOW_MID_TX_POWER` — lower low/mid power
- `ENABLE_TX1750` — 1750 Hz tone
- `ENABLE_BYP_RAW_DEMODULATORS` — BYP/RAW demod
- `ENABLE_AGC_SHOW_DATA` — AGC debug data

### Scanning and channels

- `ENABLE_FASTER_CHANNEL_SCAN`
- `ENABLE_SCAN_RANGES`
- `ENABLE_NO_CODE_SCAN_TIMEOUT`
- `ENABLE_KEEP_MEM_NAME`
- `ENABLE_COPY_CHAN_TO_VFO`
- `ENABLE_NOAA`

### UI and behaviour

- `ENABLE_BIG_FREQ`
- `ENABLE_SMALL_BOLD`
- `ENABLE_REVERSE_BAT_SYMBOL`
- `ENABLE_SHOW_CHARGE_LEVEL`
- `ENABLE_CUSTOM_MENU_LAYOUT`
- `ENABLE_BOOT_BEEPS`
- `ENABLE_PWRON_PASSWORD`
- `ENABLE_FLASHLIGHT`
- `ENABLE_F_CAL_MENU`
- `ENABLE_DTMF_CALLING`
- `ENABLE_AIRCOPY`, `ENABLE_AIRCOPY_FLASH`, `ENABLE_AIRCOPY_UART`
- `ENABLE_EXTRA_UART_CMD`
- `ENABLE_SWD`
- `ENABLE_NO_HEAP`
- `ENABLE_LTO`

### F4HWN feature flags

- `ENABLE_FEAT_F4HWN` — master switch for the F4HWN layer
- `ENABLE_FEAT_F4HWN_ACTION_PICKER`
- `ENABLE_FEAT_F4HWN_AUDIO`, `_AUDIO_SCOPE`
- `ENABLE_FEAT_F4HWN_BEACON`, `_BEAM`, `_FOXHUNT`, `_GAME`
- `ENABLE_FEAT_F4HWN_CA`, `_PMR`, `_GMRS_FRS_MURS`
- `ENABLE_FEAT_F4HWN_CHARGING_C`
- `ENABLE_FEAT_F4HWN_CTR` — contrast menu
- `ENABLE_FEAT_F4HWN_DEBUG`
- `ENABLE_FEAT_F4HWN_EXT_FLASH_RW`
- `ENABLE_FEAT_F4HWN_FULL_WATCH`
- `ENABLE_FEAT_F4HWN_FW_ASSETS` — assets packed into the image
- `ENABLE_FEAT_F4HWN_INV` — inverted display
- `ENABLE_FEAT_F4HWN_K5VIEWER`
- `ENABLE_FEAT_F4HWN_LOGO`, `_LOGO_SAV`
- `ENABLE_FEAT_F4HWN_MEM`
- `ENABLE_FEAT_F4HWN_MENU_CAT`
- `ENABLE_FEAT_F4HWN_MULTIBOOT`, `_HOT_CFG`, `_OVERLAY`
- `ENABLE_FEAT_F4HWN_NARROWER`
- `ENABLE_FEAT_F4HWN_OVERLAY_APPS`, `_OVERLAY_BEAM`, `_OVERLAY_INFO`
- `ENABLE_FEAT_F4HWN_QRCODE`
- `ENABLE_FEAT_F4HWN_RESCUE_OPS`
- `ENABLE_FEAT_F4HWN_RESET_VFO`
- `ENABLE_FEAT_F4HWN_RESUME_STATE`
- `ENABLE_FEAT_F4HWN_RXTX_LOG`, `_K5VIEWER`, `_WRAP`
- `ENABLE_FEAT_F4HWN_RX_TX_TIMER`
- `ENABLE_FEAT_F4HWN_SCAN_FASTER`, `_SCAN_PROGRESS`, `_SCAN_RSSI`, `_SCAN_SUBAUDIBLE`
- `ENABLE_FEAT_F4HWN_SET_FNT`
- `ENABLE_FEAT_F4HWN_SLEEP`
- `ENABLE_FEAT_F4HWN_SPECTRUM`
- `ENABLE_FEAT_F4HWN_VOL`

---

## 14. Editions in this tree

| Edition | What it is |
| --- | --- |
| `Fusion` | Reference build: spectrum, FM radio, VOX, UV Studio, audio profiles, RF Log, Full Watch, Multiboot, Multiconfig, overlay apps. |
| `Custom` | Manually configured build from the hidden technical defaults. |
| `Bandscope` | Spectrum-focused build. |
| `Broadcast` | FM broadcast-focused build. |
| `Basic` | Minimal feature set. |
| `RescueOps` | Rescue-oriented key mapping and features. |
| `Game` | Games/demo oriented. |
| `Service` | Fusion + AirCopy, BEAM, external-flash service operations. |
| `FieldOps` | Field-use edition (archive images). |

---

## 15. Stock vs F4HWN vs apps — one-page summary

| Capability group | Stock | F4HWN | Overlay |
| --- | --- | --- | --- |
| FM/AM/USB TX-RX, CTCSS/DCS, offset, power | ✔ | ✔ (reworked power, bandwidth, audio) | — |
| 1024 channels, VFO A/B, scan lists, priority | ✔ | ✔ (24 lists + MIX, 150 ch/s, exclusions) | ChannelBook |
| DTMF, ANI, scrambler, compander | ✔ | scrambler removed in Fusion | ToneCall |
| Spectrum, FM radio, flashlight, voice | flags | ✔ | Spectrum3D |
| Dual watch | ✔ | ✔ Full Watch (4 channels) | — |
| Multiboot / Multiconfig | — | ✔ | — |
| AirCopy / BEAM | partial | ✔ | BEAM app |
| RF Log / UV Studio / K5Viewer | — | ✔ | — |
| APRS, AIS, ACARS, ATIS, DSC, POCSAG, CW, SSTV, sondes, EPIRB | — | — | ✔ |
| Audio scope/spectrum | — | ✔ (built-in) | AF Scope / AF Spectro |
| Games and demos | — | — | ✔ |

---

## 16. Decision worksheet

Tick what we want. Suggested grouping is only a starting point — move anything.

### Tier A — core radio (I would keep all of this)

- [ ] VFO A/B, frequency entry, memory channels
- [ ] FM / AM / USB modulation
- [ ] TX power levels and per-channel power
- [ ] Wide/narrow bandwidth
- [ ] CTCSS / DCS encode + decode
- [ ] TX offset and reverse
- [ ] Squelch + busy-channel lockout
- [ ] Scan (up/down), scan lists, priority channel
- [ ] Channel save/delete/name/list
- [ ] Battery display, backlight, beep, key lock
- [ ] TX timeout
- [ ] Settings persistence

### Tier B — everyday usability

- [ ] Dual watch / Full Watch
- [ ] Spectrum analyzer
- [ ] Broadcast FM radio
- [ ] VOX
- [ ] DTMF calling / ANI / PTT ID
- [ ] Voice prompts
- [ ] Mic bar / RSSI bar
- [ ] Roger beep / tail tone elimination
- [ ] Fast scan + scan progress/RSSI
- [ ] RX/TX timers
- [ ] Custom fonts / S-meter styles / inverted display
- [ ] Power-on message or logo
- [ ] 1750 Hz tone
- [ ] Flashlight
- [ ] Battery calibration and battery profiles

### Tier C — advanced / niche

- [ ] Multiboot (4 extra firmware slots)
- [ ] Multiconfig (5 settings banks)
- [ ] RF Log
- [ ] UV Studio / K5Viewer
- [ ] AirCopy
- [ ] BEAM
- [ ] Fox Hunt
- [ ] Morse Beacon
- [ ] Audio Scope
- [ ] RX audio profiles + noise gate
- [ ] OnePush PTT
- [ ] Deep sleep
- [ ] Per-channel TX lock
- [ ] Regional TX lock profiles
- [ ] Scrambler
- [ ] BYP/RAW demodulators
- [ ] Power-on password
- [ ] Boot beeps
- [ ] SWD debug

### Tier D — overlay apps (choose individually)

- [ ] APRS RX / TX / Edit / DIGI
- [ ] KISS TNC
- [ ] AIS RX
- [ ] ACARS RX
- [ ] ATIS RX / ATIS DSC RX
- [ ] POCSAG RX
- [ ] SSTV
- [ ] CW Decode / Keyer / Mem / Trainer / USB
- [ ] Sonde M10 / M20 / RS41 / MRZ
- [ ] EPIRB 406 / Scan 406
- [ ] GeoNav / QR Map
- [ ] ToneCall
- [ ] ChannelBook
- [ ] AF Scope / AF Spectro
- [ ] Signal Finder / Spectrum3D
- [ ] Resistor / System Info / Flash Map
- [ ] Games (Breakout, Cube3D, Hell Maze, Minesweeper, Plasma, Rapid Roll, Snake, Sokoban, Space Impact, Tetris)

### Explicit non-goals

- [ ] No overlay-app platform at all (smallest possible firmware)
- [ ] No spectrum / no FM radio
- [ ] No DTMF
- [ ] No scanning (single channel only)
- [ ] No external-flash features (no Multiboot, no logs, no apps)

---

## 17. Suggested minimum builds

**A. Smallest usable radio (~60–70 KiB):**
VFO A/B, memory channels, FM/AM/USB, CTCSS/DCS, offset, power, bandwidth,
squelch, basic scan, channel save/name, battery/backlight/beep, TX timeout,
settings persistence. Everything in Tier A only.

**B. Everyday handheld (~90 KiB):**
A + dual watch, spectrum analyzer, FM radio, VOX, DTMF calling, fast scan,
RX/TX timers, RSSI/mic bar, custom S-meter/font, power-on message, 1750 Hz.

**C. Full-featured without apps (~110 KiB):**
B + Full Watch, Multiconfig, RF Log, AirCopy, Fox Hunt, Beacon, Audio Scope,
RX audio profiles, OnePush PTT, deep sleep, UV Studio. This is close to the
current Fusion build minus the overlay loader.

**D. Fusion-equivalent:**
C + Multiboot + overlay-app platform + the apps we tick in Tier D.

---

*Source of truth for this inventory: `App/ui/menu_list.def`, `App/ui/menu.c`,
`App/app/menu_settings.def`, `App/app/action.c`, `App/radio.c`, `App/settings.h`,
`App/misc.h`, `App/apps/*/README.md`, `CMakePresets.json`, and `README.md`.*
