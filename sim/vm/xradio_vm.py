#!/usr/bin/env python3
"""
xradio-vm - run the real XRadio/F4HWN firmware binary on a simulated UV-K5(8) V3.

The ARM Cortex-M0+ code is executed by Unicorn. The radio-specific drivers
(display, keyboard, external flash, BK4819, backlight, SysTick) are replaced at
their function entry points with host implementations, so the actual firmware
image runs unchanged: menus, fonts, app state and beep sequencing are all the
real machine code.

Usage:
    ./xradio_vm.py firmware.bin --elf firmware.elf
    ./xradio_vm.py build/Custom/f4hwn.custom.bin      # auto-finds the .elf

The firmware must be built with LTO disabled so the driver functions remain
separate symbols (see sim/vm/README.md).
"""

from __future__ import annotations

import argparse
import json
import math
import os
import struct
import sys
import time
from dataclasses import dataclass
from typing import Callable, Optional

from elftools.elf.elffile import ELFFile
import peripherals
import sys
from unicorn import (
    Uc,
    UC_ARCH_ARM,
    UC_HOOK_CODE,
    UC_HOOK_INTR,
    UC_HOOK_MEM_WRITE,
    UC_MODE_MCLASS,
    UC_MODE_THUMB,
    UC_PROT_ALL,
    UcError,
)
from unicorn.arm_const import (
    UC_ARM_REG_R0,
    UC_ARM_REG_R1,
    UC_ARM_REG_R2,
    UC_ARM_REG_R3,
    UC_ARM_REG_R4,
    UC_ARM_REG_R5,
    UC_ARM_REG_R6,
    UC_ARM_REG_R7,
    UC_ARM_REG_R8,
    UC_ARM_REG_R9,
    UC_ARM_REG_R10,
    UC_ARM_REG_R11,
    UC_ARM_REG_R12,
    UC_ARM_REG_SP,
    UC_ARM_REG_LR,
    UC_ARM_REG_PC,
)

try:
    import pygame
except ImportError:  # pragma: no cover
    pygame = None


# ---------------------------------------------------------------------------
# Memory map
# ---------------------------------------------------------------------------

FLASH_BASE = 0x08000000
FLASH_SIZE = 0x00020000          # 128 KiB
APP_BASE = 0x08002800            # linker ORIGIN(FLASH)
RAM_BASE = 0x20000000
RAM_SIZE = 0x00004000            # 16 KiB
IOPORT_BASE = 0x50000000
IOPORT_SIZE = 0x00010000
PERIPH_BASE = 0x40000000
PERIPH_SIZE = 0x00040000
PPB_BASE = 0xE0000000
PPB_SIZE = 0x00100000
RETURN_MAGIC = 0x1FFF0000
RETURN_SIZE = 0x00001000

FLASH_BYTES = 0x00200000          # external PY25Q16, 2 MiB
FLASH_SECTOR = 0x1000

LCD_W = 128
LCD_H = 64

# driver/keyboard.h
KEY_0 = 0
KEY_1 = 1
KEY_2 = 2
KEY_3 = 3
KEY_4 = 4
KEY_5 = 5
KEY_6 = 6
KEY_7 = 7
KEY_8 = 8
KEY_9 = 9
KEY_MENU = 10
KEY_UP = 11
KEY_DOWN = 12
KEY_EXIT = 13
KEY_STAR = 14
KEY_F = 15
KEY_PTT = 16
KEY_SIDE2 = 17
KEY_SIDE1 = 18
KEY_INVALID = 19

ARG_REGS = (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3)
ALL_REGS = (
    UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3,
    UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7,
    UC_ARM_REG_R8, UC_ARM_REG_R9, UC_ARM_REG_R10, UC_ARM_REG_R11,
    UC_ARM_REG_R12, UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC,
)


class VMError(RuntimeError):
    pass


class FirmwareReset(Exception):
    pass


class VMStop(Exception):
    pass


@dataclass
class ScriptKey:
    at_ms: int
    code: int
    fired: bool = False


class RadioVM:
    def __init__(self, bin_path: str, elf_path: Optional[str], eeprom_path: str,
                 headless: bool = False, no_audio: bool = False,
                 screenshot: Optional[str] = None,
                 screenshot_at_ms: int = 0, exit_after_ms: int = 0,
                 keys: Optional[list[ScriptKey]] = None,
                 assets_path: Optional[str] = None,
                 assets_addr: int = 0x001CA000,
                 force_hw: bool = False):
        self.bin_path = bin_path
        self.elf_path = elf_path
        self.eeprom_path = eeprom_path
        self.assets_path = assets_path
        self.assets_addr = assets_addr
        self.force_hw = force_hw
        self.hw_mode = False
        self.bus: Optional[peripherals.HardwareBus] = None
        self.headless = headless
        self.no_audio = no_audio
        self.screenshot_path = screenshot
        self.screenshot_at_ms = screenshot_at_ms
        self.exit_after_ms = exit_after_ms
        self.script_keys = keys or []
        self.start_ms = 0

        self.symbols: dict[str, int] = {}
        self.missing_symbols: list[str] = []
        self.uc: Optional[Uc] = None
        self.eeprom = bytearray(b"\xFF" * FLASH_BYTES)
        self.eeprom_dirty = False
        self.eeprom_last_save = 0.0

        self.key = KEY_INVALID
        self.key_release_at = 0.0
        self.script_key = KEY_INVALID
        self.script_release_at = 0.0
        self.ptt = False

        self.backlight_on = True
        self.backlight_index = 10
        self.boot_beep_played = False
        self.host_invert = False
        self.bk_regs: dict[int, int] = {}
        self.debug_keys = False
        self.debug_audio = False
        self.debug_delays = False
        self.debug_assets = False
        self.debug_state = False
        self.debug_bus = False
        self._asset_reported = False
        self._last_state_report = 0.0
        self.app_updates = 0
        self.checkkeys_calls = 0
        self._last_key_trace = 0.0
        self.symbol_list: list[tuple[int, str]] = []

        self.screen = None
        self.clock = None
        self.font = None
        self.font_small = None
        self.audio_ready = False
        self.tone_cache: dict[tuple[int, int], object] = {}

        self.running = True
        self.frame_count = 0
        self.last_render = 0.0

    # ------------------------------------------------------------------
    # Loading
    # ------------------------------------------------------------------

    def load(self) -> None:
        with open(self.bin_path, "rb") as f:
            data = f.read()

        if len(data) < 8:
            raise VMError("firmware.bin is too small")

        # A release .bin is the application image followed by the FW_ASSET
        # pack ("FWA1" header). Split it so only the app goes into MCU flash.
        self.asset_pack: Optional[bytes] = None
        idx = data.rfind(b"FWA1")
        if idx > 0 and len(data) - idx >= 32:
            try:
                magic, ver, hsize, psize, crc = struct.unpack_from("<IHHII", data, idx)
                if magic == 0x31415746 and ver == 1 and hsize == 32 and idx + 32 + psize <= len(data):
                    self.asset_pack = data[idx:idx + 32 + psize]
                    data = data[:idx]
            except struct.error:
                pass

        if self.assets_path:
            with open(self.assets_path, "rb") as f:
                self.asset_pack = f.read()
        elif self.asset_pack is None:
            stem = os.path.splitext(self.bin_path)[0]
            for candidate in (stem + ".assets.bin",
                              os.path.join(os.path.dirname(self.bin_path), "firmware.assets.bin")):
                if os.path.exists(candidate):
                    with open(candidate, "rb") as f:
                        self.asset_pack = f.read()
                    print(f"[vm] assets: using {candidate}")
                    break

        self.image = data

        if len(self.image) < 8:
            raise VMError("firmware.bin is too small")
        if len(self.image) > FLASH_SIZE - (APP_BASE - FLASH_BASE):
            raise VMError(
                f"firmware.bin is {len(self.image)} bytes, larger than the 118 KiB app area")

        self.initial_sp = struct.unpack_from("<I", self.image, 0)[0]
        self.start_pc = struct.unpack_from("<I", self.image, 4)[0] & ~1

        if not (RAM_BASE <= self.initial_sp <= RAM_BASE + RAM_SIZE):
            raise VMError(
                f"vector[0] = 0x{self.initial_sp:08X} is not a plausible stack pointer; "
                "this does not look like a raw UV-K5 V3 application image")
        if not (APP_BASE <= self.start_pc < FLASH_BASE + FLASH_SIZE):
            raise VMError(
                f"vector[1] = 0x{self.start_pc:08X} is not inside the app flash area")

        self.load_symbols()
        self.load_eeprom()

        if self.asset_pack:
            addr = self.assets_addr
            end = addr + len(self.asset_pack)
            if end <= FLASH_BYTES:
                self.eeprom[addr:end] = self.asset_pack
                self.eeprom_dirty = True
                print(f"[vm] assets: {len(self.asset_pack)} bytes at 0x{addr:06X}")
            else:
                print(f"[vm] assets: pack does not fit at 0x{addr:06X}", file=sys.stderr)

    def load_symbols(self) -> None:
        if not self.elf_path:
            raise VMError(
                "an ELF or linker map with symbols is required (the VM needs the "
                "driver function addresses). Pass --elf, or put firmware.elf next to the bin.")
        if not os.path.exists(self.elf_path):
            raise VMError(f"symbol file not found: {self.elf_path}")

        if self.elf_path.endswith(".map"):
            self.load_symbol_map(self.elf_path)
        else:
            self.load_elf_symbols(self.elf_path)

        for required in ("SysTick_Handler",):
            if required not in self.symbols:
                raise VMError(
                    f"required symbol '{required}' missing from {self.elf_path}; "
                    "build with -DENABLE_LTO=OFF")

        # LTO builds inline the small board/LCD init functions, so the VM
        # switches to the peripheral model. Non-LTO builds keep the faster
        # function-level interception path.
        self.hw_mode = (self.force_hw or
                        "BOARD_Init" not in self.symbols or
                        "ST7565_Init" not in self.symbols)
        if self.hw_mode:
            print("[vm] mode: hardware peripheral fallback (LTO-style image)")
        else:
            for required in ("gStatusLine", "gFrameBuffer"):
                if required not in self.symbols:
                    raise VMError(
                        f"required symbol '{required}' missing from {self.elf_path}; "
                        "build with -DENABLE_LTO=OFF")

        self.symbol_list = sorted(
            ((addr, name) for name, addr in self.symbols.items()
             if FLASH_BASE <= addr < FLASH_BASE + FLASH_SIZE),
            key=lambda item: item[0])

    def symbol_for(self, addr: int) -> str:
        best = "?"
        best_addr = -1
        for value, name in self.symbol_list:
            if value > addr:
                break
            best_addr = value
            best = name
        return f"{best}+0x{addr - best_addr:X}" if best_addr >= 0 else "?"

    def load_elf_symbols(self, path: str) -> None:
        with open(path, "rb") as f:
            elf = ELFFile(f)
            symtab = elf.get_section_by_name(".symtab")
            if symtab is None:
                symtab = elf.get_section_by_name(".dynsym")
            if symtab is None:
                raise VMError(f"no symbol table in {path}")

            for sym in symtab.iter_symbols():
                name = sym.name
                if not name or name.startswith("$"):
                    continue
                value = sym["st_value"]
                if sym["st_info"]["type"] == "STT_FUNC":
                    value &= ~1
                self.symbols[name] = value

    def load_symbol_map(self, path: str) -> None:
        # GNU ld map output: "                0x0000000008001234                NAME"
        import re
        pattern = re.compile(r"^\s+0x([0-9a-fA-F]+)\s+([A-Za-z_][A-Za-z0-9_]*)\s*$")
        with open(path, "r", errors="replace") as f:
            for line in f:
                m = pattern.match(line)
                if m:
                    self.symbols[m.group(2)] = int(m.group(1), 16)

    def load_eeprom(self) -> None:
        if self.eeprom_path and os.path.exists(self.eeprom_path):
            with open(self.eeprom_path, "rb") as f:
                data = f.read()
            n = min(len(data), FLASH_BYTES)
            self.eeprom[:n] = data[:n]
            print(f"[vm] eeprom: loaded {n} bytes from {self.eeprom_path}")
        else:
            print(f"[vm] eeprom: no image at {self.eeprom_path}, starting blank")

    def save_eeprom(self) -> None:
        if not self.eeprom_dirty:
            return
        tmp = self.eeprom_path + ".tmp"
        try:
            with open(tmp, "wb") as f:
                f.write(self.eeprom)
            os.replace(tmp, self.eeprom_path)
            self.eeprom_dirty = False
        except OSError as exc:
            print(f"[vm] eeprom save failed: {exc}", file=sys.stderr)

    # ------------------------------------------------------------------
    # Unicorn setup
    # ------------------------------------------------------------------

    def build_cpu(self) -> None:
        uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
        self.uc = uc

        uc.mem_map(FLASH_BASE, FLASH_SIZE, UC_PROT_ALL)
        uc.mem_map(RAM_BASE, RAM_SIZE, UC_PROT_ALL)
        if self.hw_mode:
            self.bus = peripherals.HardwareBus()
            uc.mmio_map(IOPORT_BASE, IOPORT_SIZE,
                        self.bus.read_ioport, None, self.bus.write_ioport, None)
            uc.mmio_map(PERIPH_BASE, PERIPH_SIZE,
                        self.bus.read_periph, None, self.bus.write_periph, None)
        else:
            uc.mem_map(IOPORT_BASE, IOPORT_SIZE, UC_PROT_ALL)
            uc.mem_map(PERIPH_BASE, PERIPH_SIZE, UC_PROT_ALL)
        uc.mem_map(PPB_BASE, PPB_SIZE, UC_PROT_ALL)
        uc.mem_map(RETURN_MAGIC, RETURN_SIZE, UC_PROT_ALL)

        uc.mem_write(FLASH_BASE, b"\xFF" * FLASH_SIZE)
        uc.mem_write(APP_BASE, self.image)
        uc.mem_write(RETURN_MAGIC, b"\x00\xBE")  # BKPT #0 fallback

        # A pull-up on PTT: IDR bit 10 = 1, active low switch.
        self._set_ptt(False)

        uc.reg_write(UC_ARM_REG_SP, self.initial_sp)
        uc.reg_write(UC_ARM_REG_PC, self.start_pc)
        uc.reg_write(UC_ARM_REG_LR, RETURN_MAGIC | 1)

        uc.hook_add(UC_HOOK_INTR, self.on_interrupt)
        uc.hook_add(UC_HOOK_MEM_WRITE, self.on_system_write, self, 0xE000ED0C, 0xE000ED0F)

    def _set_ptt(self, pressed: bool) -> None:
        self.ptt = pressed
        if self.hw_mode and self.bus is not None:
            self.bus.ptt = pressed
            return
        addr = IOPORT_BASE + 0x400 + 0x10  # GPIOB->IDR
        try:
            val = struct.unpack("<I", self.uc.mem_read(addr, 4))[0]
        except UcError:
            val = 0
        if pressed:
            val &= ~(1 << 10)
        else:
            val |= (1 << 10)
        self.uc.mem_write(addr, struct.pack("<I", val))

    def on_interrupt(self, uc: Uc, intno: int, user_data) -> None:
        # Only used as a debugging fallback; normal returns use emu_start(until).
        print(f"[vm] interrupt/exception {intno} at PC=0x{uc.reg_read(UC_ARM_REG_PC):08X}",
              file=sys.stderr)

    def on_system_write(self, uc: Uc, access: int, address: int, size: int,
                        value: int, user_data) -> None:
        # CMSIS NVIC_SystemReset() is inline, so catch the AIRCR write.
        if address == 0xE000ED0C and (value & (1 << 2)):
            raise FirmwareReset()

    # ------------------------------------------------------------------
    # Interception helpers
    # ------------------------------------------------------------------

    def register(self, name: str, handler: Callable) -> bool:
        addr = self.symbols.get(name)
        if addr is None:
            self.missing_symbols.append(name)
            return False
        self.uc.hook_add(UC_HOOK_CODE, handler, self, addr, addr)
        return True

    def watch(self, name: str, handler: Callable) -> bool:
        """Install a code hook that observes the call but lets it execute."""
        addr = self.symbols.get(name)
        if addr is None:
            return False
        self.uc.hook_add(UC_HOOK_CODE, handler, self, addr, addr)
        return True

    def argument(self, n: int) -> int:
        if n < 4:
            return self.uc.reg_read(ARG_REGS[n])
        addr = self.uc.reg_read(UC_ARM_REG_SP) + (n - 4) * 4
        return struct.unpack("<I", self.uc.mem_read(addr, 4))[0]

    def finish(self, value: int = 0) -> None:
        self.uc.reg_write(UC_ARM_REG_R0, value & 0xFFFFFFFF)
        # Keep the Thumb bit in LR. Writing an even PC switches Unicorn out of
        # Thumb state, and the next 32-bit Thumb instruction faults.
        self.uc.reg_write(UC_ARM_REG_PC, self.uc.reg_read(UC_ARM_REG_LR))

    def read_mem(self, addr: int, size: int) -> bytes:
        if size == 0:
            return b""
        try:
            return bytes(self.uc.mem_read(addr, size))
        except UcError:
            return b"\x00" * size

    def write_mem(self, addr: int, data: bytes) -> None:
        try:
            self.uc.mem_write(addr, data)
        except UcError:
            pass

    def read_u8(self, addr: int) -> int:
        data = self.read_mem(addr, 1)
        return data[0]

    def _generic_stub(self, uc, address, size, user):
        self.finish(0)

    def _generic_true(self, uc, address, size, user):
        self.finish(1)

    def _generic_false(self, uc, address, size, user):
        self.finish(0)

    def _ignore(self, uc, address, size, user):
        self.finish(0)

    # ------------------------------------------------------------------
    # Interceptors: board and timing
    # ------------------------------------------------------------------

    def setup_intercepts(self) -> None:
        s = self.symbols

        # Pure convenience: functions that only touch memory are allowed to run.
        # We only replace the ones that reach real hardware.

        if not self.hw_mode:
            self.register("SYSTICK_Init", self._ignore)
        self.register("SYSTICK_DelayUs", self.hook_systick_delay_us)
        self.register("SYSTEM_DelayMs", self.hook_system_delay_ms)
        self.register("SYSTEM_ConfigureClocks", self._ignore)

        if not self.hw_mode:
            self.register("BOARD_Init", self._ignore)
            self.register("BOARD_FLASH_Init", self._ignore)
            self.register("BOARD_GPIO_Init", self._ignore)
            self.register("BOARD_ADC_Init", self._ignore)
            self.register("BOARD_ADC_GetBatteryInfo", self.hook_battery_adc)

        self.register("KEYBOARD_Poll", self.hook_keyboard_poll)
        self.register("KEYBOARD_GetKey", self.hook_keyboard_get_key)

        if not self.hw_mode:
            for name in (
                "ST7565_Init", "ST7565_HardwareReset", "ST7565_FixInterfGlitch",
                "ST7565_SelectColumnAndLine", "ST7565_WriteByte",
                "ST7565_BlitFullScreen", "ST7565_BlitLine", "ST7565_BlitStatusLine",
                "ST7565_ContrastAndInv",
            ):
                self.register(name, self._ignore)
            self.register("ST7565_DrawLine", self.hook_lcd_draw_line)
            self.register("ST7565_FillScreen", self.hook_lcd_fill)

        if not self.hw_mode:
            self.register("BACKLIGHT_InitHardware", self._ignore)
        self.register("BACKLIGHT_UpdateTickless", self._ignore)
        self.register("BACKLIGHT_Update", self._ignore)
        self.register("BACKLIGHT_TurnOn", self.hook_backlight_on)
        self.register("BACKLIGHT_TurnOff", self.hook_backlight_off)
        self.register("BACKLIGHT_IsOn", self.hook_backlight_is_on)
        self.register("BACKLIGHT_SetBrightness", self.hook_backlight_set)
        self.register("BACKLIGHT_GetBrightness", self.hook_backlight_get)

        self.register("NVIC_SystemReset", self.hook_system_reset)

        if self.debug_keys:
            self.watch("ProcessKey", self.watch_process_key)
            self.watch("MENU_ProcessKeys", self.watch_menu_keys)
            self.watch("APP_Update", self.watch_app_update)
            self.watch("CheckKeys", self.watch_checkkeys)

        # Multiboot state: the VM presents a normally flashed slot-0 image.
        # Resolving the real external-flash marker would halt on a blank image.
        for name in ("MB_BootResolveState", "MB_BankBase", "MB_GetRunningSlot",
                     "MB_GetActiveBank"):
            self.register(name, self._generic_stub)
        if self.hw_mode:
            self.register("MB_ReadActiveState", self.hook_mb_read_valid_state)
            self.register("MB_InternalMatchesState", self._generic_true)
            self.register("MB_AssetValidate", self._generic_stub)
        else:
            self.register("MB_AssetValidate", self._generic_stub)

        # External flash: our own 2 MiB image.
        if not self.hw_mode:
            self.register("PY25Q16_Init", self._ignore)
        self.register("PY25Q16_InvalidateCache", self._ignore)
        self.register("PY25Q16_SetBankBase", self._ignore)
        self.register("PY25Q16_ReadBuffer", self.hook_flash_read)
        self.register("PY25Q16_ReadBufferSafe", self.hook_flash_read)
        self.register("PY25Q16_ReadBufferPhysical", self.hook_flash_read)
        self.register("PY25Q16_WriteBuffer", self.hook_flash_write)
        self.register("PY25Q16_WriteBufferPhysical", self.hook_flash_write)
        self.register("PY25Q16_SectorErase", self.hook_flash_erase)
        self.register("PY25Q16_SectorErasePhysical", self.hook_flash_erase)
        self.register("FW_ASSETS_Read", self.hook_assets_read)
        self.register("FW_ASSETS_ReadStr", self.hook_assets_read_str)

        # Radio chip stubs. Specific handlers first, then everything else with
        # a zero/no-op implementation.
        self.register("BK4819_ReadRegister", self.hook_bk_read)
        self.register("BK4819_WriteRegister", self.hook_bk_write)
        self.register("BK4819_PlayToneRaw", self.hook_bk_tone_raw)
        self.register("BK4819_PlaySingleTone", self.hook_bk_single_tone)
        self.register("BK4819_PlayTone", self.hook_bk_tone)
        self.register("BK4819_TransmitTone", self.hook_bk_transmit_tone)
        self.register("BK4819_PlayDTMFEx", self.hook_bk_dtmf_ex)
        self.register("BK4819_PlayDTMF", self.hook_bk_dtmf)
        self.register("BK4819_PlayRoger", self.hook_bk_roger)
        self.register("BK4819_GetRSSI_dBm", self.hook_bk_rssi_dbm)
        self.register("BK4819_GetDTMF_5TONE_Code", self.hook_bk_dtmf_code)
        self.register("BK4819_GetCxCSSScanResult", self._generic_stub)
        self.register("BK4819_GetFrequencyScanResult", self._generic_false)
        self.register("BK4819_CompanderEnabled", self._generic_false)
        self.register("BK4819_IsGpioOutSet", self._generic_false)
        self.register("BK4819_GetVoxAmp", self.hook_bk_vox_amp)

        for name, addr in s.items():
            if name.startswith("BK4819_") and name not in self._registered_names():
                self.register(name, self._generic_stub)
            elif name.startswith("BK1080_"):
                self.register(name, self._generic_stub)
            elif name.startswith(("UART_", "VCP_", "USB_", "usbd_", "USBD_", "CDC_", "HAL_PCD_")):
                self.register(name, self._generic_false)
            elif name.startswith(("I2C_", "FLASH_")):
                self.register(name, self._generic_stub)

    def _registered_names(self) -> set[str]:
        # We cannot easily query hooks; keep an explicit set for radio names.
        return {
            "BK4819_ReadRegister", "BK4819_WriteRegister",
            "BK4819_PlayToneRaw", "BK4819_PlaySingleTone",
            "BK4819_PlayTone", "BK4819_TransmitTone",
            "BK4819_PlayDTMFEx", "BK4819_PlayDTMF", "BK4819_PlayRoger",
            "BK4819_GetRSSI_dBm", "BK4819_GetDTMF_5TONE_Code",
            "BK4819_GetCxCSSScanResult", "BK4819_GetFrequencyScanResult",
            "BK4819_CompanderEnabled", "BK4819_IsGpioOutSet",
            "BK4819_GetVoxAmp",
        }

    # ------------------------------------------------------------------
    # Interceptor implementations
    # ------------------------------------------------------------------

    def deadline_reached(self) -> bool:
        if not self.exit_after_ms or not self.start_ms:
            return False
        return (time.monotonic() - self.start_ms) * 1000.0 >= self.exit_after_ms

    def hook_system_delay_ms(self, uc, address, size, user):
        ms = self.argument(0)
        if self.debug_delays:
            lr = uc.reg_read(UC_ARM_REG_LR)
            print(f"[vm] delay {ms} ms from {self.symbol_for(lr)}", file=sys.stderr)
        remaining = min(ms / 1000.0, 2.0)
        while remaining > 0.0:
            if self.deadline_reached():
                raise VMStop()
            chunk = min(remaining, 0.05)
            time.sleep(chunk)
            remaining -= chunk
        self.finish()

    def hook_systick_delay_us(self, uc, address, size, user):
        us = self.argument(0)
        if self.deadline_reached():
            raise VMStop()
        if us:
            time.sleep(min(us / 1_000_000.0, 0.01))
        self.finish()

    def hook_battery_adc(self, uc, address, size, user):
        p_voltage = self.argument(0)
        p_current = self.argument(1)
        if p_voltage:
            self.write_mem(p_voltage, struct.pack("<H", 2175))
        if p_current:
            self.write_mem(p_current, struct.pack("<H", 0))
        self.finish()

    def hook_keyboard_poll(self, uc, address, size, user):
        if self.key != KEY_INVALID and self.debug_keys:
            print(f"[vm] poll -> key {self.key}", file=sys.stderr)
        self.finish(self.key)

    def watch_process_key(self, uc, address, size, user):
        key = uc.reg_read(UC_ARM_REG_R0)
        pressed = uc.reg_read(UC_ARM_REG_R1)
        held = uc.reg_read(UC_ARM_REG_R2)
        if key != KEY_INVALID:
            print(f"[vm] ProcessKey key={key} pressed={pressed} held={held}", file=sys.stderr)

    def watch_menu_keys(self, uc, address, size, user):
        print(f"[vm] MENU_ProcessKeys key={uc.reg_read(UC_ARM_REG_R0)} "
              f"pressed={uc.reg_read(UC_ARM_REG_R1)} held={uc.reg_read(UC_ARM_REG_R2)}",
              file=sys.stderr)

    def watch_app_update(self, uc, address, size, user):
        self.app_updates += 1

    def watch_checkkeys(self, uc, address, size, user):
        self.checkkeys_calls += 1

    def hook_keyboard_get_key(self, uc, address, size, user):
        key = self.key
        if key == KEY_INVALID and self.ptt:
            key = KEY_PTT
        self.finish(key)

    def hook_lcd_draw_line(self, uc, address, size, user):
        column = self.argument(0)
        line = self.argument(1)
        bitmap = self.argument(2)
        length = self.argument(3)

        if length > 256:
            self.finish()
            return

        data = self.read_mem(bitmap, length) if bitmap else bytes([length & 0xFF]) * length

        if line == 0:
            base = self.symbols["gStatusLine"]
        elif 1 <= line <= 7:
            base = self.symbols["gFrameBuffer"] + (line - 1) * LCD_W
        else:
            self.finish()
            return

        start = max(0, column)
        end = min(LCD_W, column + length)
        if start < end:
            self.write_mem(base + start, data[start - column:end - column])
        self.finish()

    def hook_lcd_fill(self, uc, address, size, user):
        value = self.argument(0) & 0xFF
        self.write_mem(self.symbols["gStatusLine"], bytes([value]) * LCD_W)
        self.write_mem(self.symbols["gFrameBuffer"], bytes([value]) * (7 * LCD_W))
        self.finish()

    def hook_backlight_on(self, uc, address, size, user):
        self.backlight_on = True
        self.backlight_index = 10
        if not self.boot_beep_played:
            self.boot_beep_played = True
            # The stock boot beep is a 880 Hz triple beep; keep it simple.
            self.play_tone(880, 160, 0.25)
        self.finish()

    def hook_backlight_off(self, uc, address, size, user):
        self.backlight_on = False
        self.backlight_index = 0
        self.finish()

    def hook_backlight_is_on(self, uc, address, size, user):
        self.finish(1 if self.backlight_on else 0)

    def hook_backlight_set(self, uc, address, size, user):
        index = self.argument(0)
        self.backlight_index = max(0, min(10, index))
        self.finish()

    def hook_backlight_get(self, uc, address, size, user):
        self.finish(self.backlight_index)

    def hook_system_reset(self, uc, address, size, user):
        raise FirmwareReset()

    def hook_flash_read(self, uc, address, size, user):
        addr = self.argument(0)
        ptr = self.argument(1)
        length = self.argument(2)
        if length > FLASH_BYTES:
            length = FLASH_BYTES
        data = bytearray(b"\xFF" * length)
        if addr < FLASH_BYTES:
            n = min(length, FLASH_BYTES - addr)
            data[:n] = self.eeprom[addr:addr + n]
        self.write_mem(ptr, bytes(data))
        self.finish()

    def hook_flash_write(self, uc, address, size, user):
        addr = self.argument(0)
        ptr = self.argument(1)
        length = self.argument(2)
        data = self.read_mem(ptr, length)
        if addr < FLASH_BYTES:
            n = min(length, FLASH_BYTES - addr)
            self.eeprom[addr:addr + n] = data[:n]
            self.eeprom_dirty = True
        self.finish()

    def hook_flash_erase(self, uc, address, size, user):
        addr = self.argument(0) & ~(FLASH_SECTOR - 1)
        if addr < FLASH_BYTES:
            n = min(FLASH_SECTOR, FLASH_BYTES - addr)
            self.eeprom[addr:addr + n] = b"\xFF" * n
            self.eeprom_dirty = True
        self.finish()

    def hook_mb_read_valid_state(self, uc, address, size, user):
        ptr = self.argument(0)
        if ptr:
            # firmware_slot=0, slot_inv=0xFF, config_bank=0, bank_inv=0xFF,
            # then a 32-bit CRC that MB_BootResolveState does not re-check on
            # this already-validated path.
            self.write_mem(ptr, struct.pack("<BBBBI", 0, 0xFF, 0, 0xFF, 0))
        self.finish(0)  # MB_MARK_VALID

    def hook_assets_read(self, uc, address, size, user):
        src = self.argument(0)
        dst = self.argument(1)
        length = self.argument(2)
        if length > 0x10000:
            length = 0x10000
        offset = (src - 0x90000000) & 0xFFFFFFFF
        addr = self.assets_addr + 32 + offset
        data = bytearray(b"\x00" * length)
        if addr < FLASH_BYTES:
            n = min(length, FLASH_BYTES - addr)
            data[:n] = self.eeprom[addr:addr + n]
        self.write_mem(dst, bytes(data))
        self.finish()

    def hook_assets_read_str(self, uc, address, size, user):
        dst = self.argument(0)
        src = self.argument(1)
        length = self.argument(2)
        if length == 0:
            self.finish()
            return
        if length > 0x10000:
            length = 0x10000
        offset = (src - 0x90000000) & 0xFFFFFFFF
        addr = self.assets_addr + 32 + offset
        data = bytearray(b"\x00" * length)
        if addr < FLASH_BYTES:
            n = min(length, FLASH_BYTES - addr)
            data[:n] = self.eeprom[addr:addr + n]
        data[length - 1] = 0
        self.write_mem(dst, bytes(data))
        self.finish()

    # BK4819 register file and tones
    def hook_bk_read(self, uc, address, size, user):
        reg = self.argument(0) & 0xFF
        self.finish(self.bk_regs.get(reg, 0))

    def hook_bk_write(self, uc, address, size, user):
        reg = self.argument(0) & 0xFF
        value = self.argument(1) & 0xFFFF
        self.bk_regs[reg] = value
        self.finish()

    def hook_bk_tone_raw(self, uc, address, size, user):
        tone = self.argument(0) & 0xFFFF
        delay = self.argument(1) & 0xFFFF
        self.play_tone(tone, delay, 0.30)
        time.sleep(min(delay / 1000.0, 0.5))
        self.finish()

    def hook_bk_tone(self, uc, address, size, user):
        tone = self.argument(0) & 0xFFFF
        self.play_tone(tone or 1000, 100, 0.25)
        self.finish()

    def hook_bk_single_tone(self, uc, address, size, user):
        tone = self.argument(0) & 0xFFFF
        delay = self.argument(1) & 0xFFFF
        play = self.argument(3)
        if play:
            self.play_tone(tone, delay, 0.30)
            time.sleep(min(delay / 1000.0, 0.5))
        self.finish()

    def hook_bk_transmit_tone(self, uc, address, size, user):
        local = self.argument(0)
        tone = self.argument(1) & 0xFFFF
        if local:
            self.play_tone(tone, 250, 0.22)
        self.finish()

    def hook_bk_dtmf_ex(self, uc, address, size, user):
        local = self.argument(0)
        if local:
            self.play_tone(950, 60, 0.22)
        self.finish()

    def hook_bk_dtmf(self, uc, address, size, user):
        self.play_tone(950, 60, 0.22)
        self.finish()

    def hook_bk_roger(self, uc, address, size, user):
        self.play_tone(880, 50, 0.18)
        self.finish()

    def hook_bk_rssi_dbm(self, uc, address, size, user):
        self.finish((-120) & 0xFFFFFFFF)

    def hook_bk_dtmf_code(self, uc, address, size, user):
        self.finish(0xFF)

    def hook_bk_vox_amp(self, uc, address, size, user):
        ptr = self.argument(0)
        if ptr:
            self.write_mem(ptr, b"\x00\x00")
        self.finish()

    # ------------------------------------------------------------------
    # Function calls into emulated code (SysTick handler)
    # ------------------------------------------------------------------

    def call_function(self, addr: int, max_instructions: int = 4_000_000) -> None:
        uc = self.uc
        saved = {reg: uc.reg_read(reg) for reg in ALL_REGS}
        try:
            uc.reg_write(UC_ARM_REG_LR, (RETURN_MAGIC | 1) & 0xFFFFFFFF)
            uc.reg_write(UC_ARM_REG_PC, addr & ~1)
            uc.emu_start(addr | 1, RETURN_MAGIC, count=max_instructions)
            pc = uc.reg_read(UC_ARM_REG_PC)
            if (pc & ~1) != RETURN_MAGIC:
                print(f"[vm] call to 0x{addr:08X} stopped at 0x{pc:08X}",
                      file=sys.stderr)
        finally:
            for reg, value in saved.items():
                uc.reg_write(reg, value)

    # ------------------------------------------------------------------
    # Audio
    # ------------------------------------------------------------------

    def play_tone(self, freq: int, ms: int, amplitude: float = 0.3) -> None:
        if self.debug_audio:
            print(f"[vm] tone {freq} Hz, {ms} ms", file=sys.stderr)
        if not self.audio_ready or self.no_audio:
            return
        freq = max(40, min(freq, 8000))
        ms = max(10, min(ms, 1000))
        key = (freq, ms)
        sound = self.tone_cache.get(key)
        if sound is None:
            rate = 48000
            n = int(rate * ms / 1000)
            buf = bytearray(n * 2)
            attack = max(1, int(rate * 0.003))
            release = max(1, int(rate * 0.006))
            for i in range(n):
                env = 1.0
                if i < attack:
                    env = i / attack
                if n - i < release:
                    env = min(env, (n - i) / release)
                val = int(math.sin(2 * math.pi * freq * i / rate) * amplitude * 32767 * env)
                struct.pack_into("<h", buf, i * 2, max(-32768, min(32767, val)))
            try:
                sound = pygame.mixer.Sound(buffer=bytes(buf))
            except pygame.error:
                return
            self.tone_cache[key] = sound
        try:
            sound.play()
        except pygame.error:
            pass

    # ------------------------------------------------------------------
    # Input
    # ------------------------------------------------------------------

    def key_name(self, name: str) -> int:
        table = {
            "up": KEY_UP, "down": KEY_DOWN, "menu": KEY_MENU, "enter": KEY_MENU,
            "exit": KEY_EXIT, "esc": KEY_EXIT, "f": KEY_F, "star": KEY_STAR,
            "ptt": KEY_PTT,
        }
        if name in table:
            return table[name]
        if len(name) == 1 and name.isdigit():
            return KEY_0 + int(name)
        return KEY_INVALID

    def handle_event(self, event) -> None:
        if event.type == pygame.QUIT:
            self.running = False
            return
        if event.type not in (pygame.KEYDOWN, pygame.KEYUP):
            return
        if (event.type == pygame.KEYDOWN and event.key == pygame.K_q
                and (event.mod & pygame.KMOD_META)):
            self.running = False
            return
        if event.key == pygame.K_ESCAPE and event.type == pygame.KEYDOWN:
            # For an embedded UI ESC is EXIT; use Cmd+Q / window close to quit.
            pass
        if event.key == pygame.K_F1 and event.type == pygame.KEYDOWN:
            self.host_invert = not self.host_invert
            return
        if event.key == pygame.K_F2 and event.type == pygame.KEYDOWN:
            self.backlight_on = not self.backlight_on
            self.backlight_index = 10 if self.backlight_on else 0
            return
        if event.key == pygame.K_F12 and event.type == pygame.KEYDOWN:
            self.save_screenshot("xradio-vm-shot.png")
            return

        if event.key == pygame.K_SPACE:
            self._set_ptt(event.type == pygame.KEYDOWN)
            return

        code = self.map_key(event)
        if code == KEY_INVALID:
            return

        if event.type == pygame.KEYDOWN:
            self.key = code
            self.key_release_at = 0.0
            self.key_down_since = time.monotonic()
        else:
            self.key_release_at = time.monotonic() + 0.120
            self.key = code

    def map_key(self, event) -> int:
        k = event.key
        table = {
            pygame.K_UP: KEY_UP, pygame.K_DOWN: KEY_DOWN,
            pygame.K_LEFT: KEY_UP, pygame.K_RIGHT: KEY_DOWN,
            pygame.K_RETURN: KEY_MENU, pygame.K_KP_ENTER: KEY_MENU,
            pygame.K_m: KEY_MENU, pygame.K_ESCAPE: KEY_EXIT,
            pygame.K_BACKSPACE: KEY_EXIT, pygame.K_f: KEY_F,
            pygame.K_LEFTBRACKET: KEY_SIDE1, pygame.K_RIGHTBRACKET: KEY_SIDE2,
            pygame.K_KP_MULTIPLY: KEY_STAR, pygame.K_ASTERISK: KEY_STAR,
        }
        if k in table:
            return table[k]
        if pygame.K_0 <= k <= pygame.K_9:
            return KEY_0 + (k - pygame.K_0)
        if pygame.K_KP0 <= k <= pygame.K_KP9:
            return KEY_0 + (k - pygame.K_KP0)
        return KEY_INVALID

    def tick_inputs(self) -> None:
        now = time.monotonic()
        if self.key != KEY_INVALID and self.key_release_at and now >= self.key_release_at:
            self.key = KEY_INVALID
            self.key_release_at = 0.0

        if self.script_key != KEY_INVALID and now >= self.script_release_at:
            if self.key == self.script_key:
                self.key = KEY_INVALID
            self.script_key = KEY_INVALID

        elapsed_ms = (now - self.start_ms) * 1000.0
        for item in self.script_keys:
            if not item.fired and elapsed_ms >= item.at_ms:
                item.fired = True
                self.script_key = item.code
                self.script_release_at = now + 0.250
                self.key = item.code
                self.key_release_at = 0.0
                break

        if self.script_key != KEY_INVALID:
            self.key = self.script_key

        if self.bus is not None:
            self.bus.key = self.key
            self.bus.ptt = self.ptt

    # ------------------------------------------------------------------
    # Rendering
    # ------------------------------------------------------------------

    def setup_gui(self) -> None:
        if pygame is None:
            raise VMError("pygame is not installed; pip install -r sim/vm/requirements.txt")

        if self.headless:
            os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
            os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

        pygame.init()
        if not self.no_audio:
            try:
                pygame.mixer.pre_init(48000, -16, 1, 512)
                pygame.mixer.init()
                self.audio_ready = True
            except pygame.error as exc:
                print(f"[vm] audio unavailable: {exc}", file=sys.stderr)

        if not self.headless:
            pygame.display.set_caption("XRadio VM - real firmware.bin")
            self.screen = pygame.display.set_mode((640, 400))
            self.font = pygame.font.SysFont("Menlo", 13)
            self.font_small = pygame.font.SysFont("Menlo", 11)
        self.clock = pygame.time.Clock()

    def _read_lcd(self):
        status = self.read_mem(self.symbols["gStatusLine"], LCD_W)
        frame = self.read_mem(self.symbols["gFrameBuffer"], 7 * LCD_W)
        return status, frame

    def _lcd_pages(self) -> list[bytes]:
        if self.hw_mode and self.bus is not None:
            return self.bus.lcd_pages
        status = self.read_mem(self.symbols["gStatusLine"], LCD_W)
        frame = self.read_mem(self.symbols["gFrameBuffer"], 7 * LCD_W)
        return [status] + [frame[i * LCD_W:(i + 1) * LCD_W] for i in range(7)]

    def render(self) -> None:
        if self.screen is None:
            return

        pages = self._lcd_pages()
        invert = self.host_invert
        if self.hw_mode and self.bus is not None:
            invert = invert or self.bus.lcd_invert
        else:
            sym = self.symbols.get("gSetting_set_inv")
            if sym is not None:
                invert = invert or (self.read_u8(sym) != 0)

        bright = self.backlight_index / 10.0 if self.backlight_on else 0.30
        bright = max(0.30, bright)
        lit = (int(198 * bright), int(255 * bright), int(208 * bright))
        off = (int(10 * bright), int(18 * bright), int(14 * bright))

        buf = bytearray(LCD_W * LCD_H * 3)
        o = 0
        for y in range(LCD_H):
            page = y >> 3
            mask = 1 << (y & 7)
            row = pages[page]
            for x in range(LCD_W):
                on = (row[x] & mask) != 0
                if invert:
                    on = not on
                c = lit if on else off
                buf[o] = c[0]
                buf[o + 1] = c[1]
                buf[o + 2] = c[2]
                o += 3

        lcd = pygame.image.frombuffer(bytes(buf), (LCD_W, LCD_H), "RGB")
        self.screen.fill((10, 13, 16))
        pygame.draw.rect(self.screen, (42, 48, 44), (56, 40, 528, 272))
        pygame.draw.rect(self.screen, (18, 24, 20), (64, 48, 512, 256))
        self.screen.blit(pygame.transform.scale(lcd, (512, 256)), (64, 48))

        led = (80, 220, 120) if self.backlight_on else (30, 45, 38)
        pygame.draw.rect(self.screen, led, (604, 330, 6, 6))

        if self.font is not None:
            line1 = "arrows: up/down   enter: menu   esc: exit   F: function"
            line2 = "space: PTT   F1/F2: invert/light   F12: screenshot"
            self.screen.blit(self.font.render(line1, True, (150, 165, 155)), (64, 330))
            self.screen.blit(self.font_small.render(line2, True, (95, 110, 100)), (64, 352))

        pygame.display.flip()

    def save_screenshot(self, path: str) -> None:
        pages = self._lcd_pages()
        if self.hw_mode and self.bus is not None:
            invert = self.host_invert or self.bus.lcd_invert
        else:
            sym = self.symbols.get("gSetting_set_inv")
            invert = self.host_invert or (self.read_u8(sym) != 0 if sym is not None else False)

        lit = (198, 255, 208)
        off = (10, 18, 14)
        buf = bytearray(LCD_W * LCD_H * 3)
        o = 0
        for y in range(LCD_H):
            page = y >> 3
            mask = 1 << (y & 7)
            row = pages[page]
            for x in range(LCD_W):
                on = (row[x] & mask) != 0
                if invert:
                    on = not on
                c = lit if on else off
                buf[o:o + 3] = bytes(c)
                o += 3
        surf = pygame.image.frombuffer(bytes(buf), (LCD_W, LCD_H), "RGB")
        pygame.image.save(surf, path)
        print(f"[vm] screenshot: {path}")

    # ------------------------------------------------------------------
    # Main loop
    # ------------------------------------------------------------------

    def run(self) -> None:
        self.build_cpu()
        if self.bus is not None:
            self.bus.debug = self.debug_bus
        self.setup_intercepts()
        self.setup_gui()
        self.start_ms = time.monotonic()

        if self.missing_symbols:
            print(f"[vm] note: {len(self.missing_symbols)} optional symbols not found")
            for name in self.missing_symbols[:12]:
                print(f"[vm]   missing: {name}")

        print(f"[vm] running {self.bin_path} ({len(self.image)} bytes) from "
              f"0x{APP_BASE:08X}, entry 0x{self.start_pc:08X}")
        print("[vm] keys: arrows=UP/DOWN  Enter=MENU  Esc=EXIT  F=F  digits  "
              "Space=PTT  F2=backlight  F12=screenshot")

        next_tick = time.monotonic() + 0.010
        shot_taken = False

        while self.running:
            now = time.monotonic()

            if pygame is not None:
                for event in pygame.event.get():
                    self.handle_event(event)

            self.tick_inputs()

            elapsed_ms = (now - self.start_ms) * 1000.0
            if self.debug_assets and not self._asset_reported and elapsed_ms >= 2000:
                self._asset_reported = True
                valid_sym = self.symbols.get("gAssetsValid")
                valid = self.read_u8(valid_sym) if valid_sym else None
                hdr = self.read_mem(self.assets_addr, 32) if self.asset_pack else b""
                print(f"[vm] assets valid={valid} header={hdr[:16].hex()}", file=sys.stderr)
            if self.debug_state and now - self._last_state_report >= 1.0:
                self._last_state_report = now
                screen = self.read_u8(self.symbols.get("gScreenToDisplay", 0)) if "gScreenToDisplay" in self.symbols else -1
                func = self.read_u8(self.symbols.get("gCurrentFunction", 0)) if "gCurrentFunction" in self.symbols else -1
                upd = self.read_u8(self.symbols.get("gUpdateDisplay", 0)) if "gUpdateDisplay" in self.symbols else -1
                print(f"[vm] state t={elapsed_ms/1000:.1f}s screen={screen} func={func} update={upd} key={self.key} "
                      f"app={self.app_updates} ck={self.checkkeys_calls} "
                      f"reduced={self.read_u8(self.symbols['gReducedService']) if 'gReducedService' in self.symbols else -1} "
                      f"pc={self.symbol_for(self.uc.reg_read(UC_ARM_REG_PC))}",
                      file=sys.stderr)
            if self.screenshot_path and not shot_taken and elapsed_ms >= self.screenshot_at_ms:
                self.save_screenshot(self.screenshot_path)
                shot_taken = True
            if self.exit_after_ms and elapsed_ms >= self.exit_after_ms:
                break

            # Run the CPU for a frame budget, then render.
            frame_start = time.monotonic()
            while time.monotonic() - frame_start < 0.012:
                pc = self.uc.reg_read(UC_ARM_REG_PC)
                try:
                    self.uc.emu_start(pc | 1, 0, count=200_000)
                except UcError as exc:
                    fault_pc = self.uc.reg_read(UC_ARM_REG_PC)
                    print(f"[vm] CPU error at PC=0x{fault_pc:08X} "
                          f"(slice began 0x{pc:08X}): {exc}", file=sys.stderr)
                    self.running = False
                    break
                except FirmwareReset:
                    print("[vm] firmware requested reset", file=sys.stderr)
                    self.running = False
                    break
                except VMStop:
                    self.running = False
                    break

                now = time.monotonic()
                # Deliver the 10 ms scheduler tick, catching up after a delay.
                catch_up = 0
                while now >= next_tick and catch_up < 10:
                    try:
                        self.call_function(self.symbols["SysTick_Handler"])
                    except UcError as exc:
                        print(f"[vm] SysTick handler error: {exc}", file=sys.stderr)
                        self.running = False
                        break
                    except VMStop:
                        self.running = False
                        break
                    next_tick += 0.010
                    catch_up += 1
                    now = time.monotonic()
                if now - next_tick > 0.5:
                    next_tick = now + 0.010

                if not self.running:
                    break

                if self.debug_keys and self.key != KEY_INVALID:
                    trace_now = time.monotonic()
                    if trace_now - self._last_key_trace >= 0.02:
                        self._last_key_trace = trace_now
                        print(f"[vm] keytrace key={self.key} k0={self.read_u8(self.symbols.get('gKeyReading0', 0)) if 'gKeyReading0' in self.symbols else -1} "
                              f"k1={self.read_u8(self.symbols.get('gKeyReading1', 0)) if 'gKeyReading1' in self.symbols else -1} "
                              f"db={struct.unpack('<H', self.read_mem(self.symbols['gDebounceCounter'], 2))[0] if 'gDebounceCounter' in self.symbols else -1} "
                              f"reduced={self.read_u8(self.symbols['gReducedService']) if 'gReducedService' in self.symbols else -1}",
                              file=sys.stderr)

            if self.screen is not None:
                self.render()
                self.clock.tick(60)

            if self.eeprom_dirty and time.monotonic() - self.eeprom_last_save > 3.0:
                self.eeprom_last_save = time.monotonic()
                self.save_eeprom()

        self.save_eeprom()


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def find_elf(bin_path: str, explicit: Optional[str]) -> Optional[str]:
    if explicit:
        return explicit
    stem, _ = os.path.splitext(bin_path)
    directory = os.path.dirname(bin_path)
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    candidates = [
        stem + ".elf",
        os.path.join(directory, "firmware.elf"),
        stem + ".map",
        os.path.join(directory, "firmware.map"),
        os.path.join(root, "firmwares", os.path.basename(stem) + ".elf"),
        os.path.join(root, "firmwares", os.path.basename(stem) + ".map"),
        os.path.join(root, "archive", os.path.basename(stem) + ".elf"),
        os.path.join(root, "archive", os.path.basename(stem) + ".map"),
    ]
    for candidate in candidates:
        if os.path.exists(candidate):
            return candidate
    return None


def _repo_root() -> str:
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def pick_firmware() -> Optional[str]:
    """Ask for the firmware image each time the VM starts."""
    import tkinter as tk
    from tkinter import filedialog

    root = _repo_root()
    initial = os.path.join(root, "firmwares")
    if not os.path.isdir(initial):
        initial = os.path.join(root, "archive")
    if not os.path.isdir(initial):
        initial = os.getcwd()

    config_path = os.path.expanduser("~/.xradio-vm.json")
    try:
        with open(config_path, "r", encoding="utf-8") as f:
            last_dir = json.load(f).get("last_dir")
        if last_dir and os.path.isdir(last_dir):
            initial = last_dir
    except (OSError, ValueError):
        pass

    window = tk.Tk()
    window.withdraw()
    path = filedialog.askopenfilename(
        parent=window,
        title="XRadio VM - choose a firmware image",
        initialdir=initial,
        filetypes=[("Firmware image", "*.bin"), ("All files", "*.*")],
    )
    window.destroy()
    if path:
        try:
            with open(config_path, "w", encoding="utf-8") as f:
                json.dump({"last_dir": os.path.dirname(path)}, f)
        except OSError:
            pass
    return path or None


def parse_keys(value: str) -> list[ScriptKey]:
    keys: list[ScriptKey] = []
    table = {
        "up": KEY_UP, "down": KEY_DOWN, "menu": KEY_MENU, "enter": KEY_MENU,
        "exit": KEY_EXIT, "esc": KEY_EXIT, "f": KEY_F, "star": KEY_STAR,
        "ptt": KEY_PTT,
    }
    for part in value.split(","):
        part = part.strip()
        if not part or ":" not in part:
            continue
        at, name = part.split(":", 1)
        name = name.strip().lower()
        code = table.get(name, KEY_INVALID)
        if code == KEY_INVALID and len(name) == 1 and name.isdigit():
            code = KEY_0 + int(name)
        if code == KEY_INVALID:
            continue
        keys.append(ScriptKey(int(at), code))
    return keys


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Run a real UV-K5(8) V3 firmware.bin on macOS")
    ap.add_argument("firmware", nargs="?",
                    help="firmware.bin (raw application image); omit to open the picker")
    ap.add_argument("--elf", help="ELF or linker .map with symbols (default: next to the bin)")
    ap.add_argument("--assets", default=None,
                    help="firmware asset pack (.assets.bin) for Fusion builds")
    ap.add_argument("--assets-addr", default="0x1CA000",
                    help="external-flash address of the asset pack (default 0x1CA000)")
    ap.add_argument("--eeprom", default="xradio-vm-eeprom.bin",
                    help="external flash image (default: xradio-vm-eeprom.bin)")
    ap.add_argument("--headless", action="store_true", help="no window")
    ap.add_argument("--no-audio", action="store_true", help="no sound")
    ap.add_argument("--keys", default=os.environ.get("XRADIO_VM_KEYS", ""),
                    help='scripted presses: "3500:menu,3900:down"')
    ap.add_argument("--screenshot", default=None, help="save the LCD to this PNG")
    ap.add_argument("--screenshot-at", type=int, default=0,
                    help="when to take --screenshot, in ms")
    ap.add_argument("--exit-after", type=int, default=0,
                    help="stop after this many ms")
    ap.add_argument("--debug-keys", action="store_true", help="log polled key codes")
    ap.add_argument("--debug-audio", action="store_true", help="log generated tones")
    ap.add_argument("--debug-delays", action="store_true", help="log delay calls")
    ap.add_argument("--debug-assets", action="store_true", help="log asset validation")
    ap.add_argument("--debug-state", action="store_true", help="log screen/function state")
    ap.add_argument("--debug-bus", action="store_true", help="log SPI1 LCD traffic")
    ap.add_argument("--hw", action="store_true",
                    help="force the peripheral hardware fallback (automatic for LTO images)")
    args = ap.parse_args(argv)

    firmware = args.firmware
    if not firmware:
        firmware = pick_firmware()
        if not firmware:
            print("No firmware selected.")
            return 0

    elf = find_elf(firmware, args.elf)
    if elf is None:
        print("error: no matching ELF/map with symbols found for this image.", file=sys.stderr)
        print("       Supported archive images ship a companion .elf in firmwares/.",
              file=sys.stderr)
        print("       Use --elf path/to/firmware.elf if you built the firmware yourself.",
              file=sys.stderr)
        return 2

    vm = RadioVM(
        bin_path=firmware,
        elf_path=elf,
        eeprom_path=args.eeprom,
        headless=args.headless,
        no_audio=args.no_audio,
        screenshot=args.screenshot,
        screenshot_at_ms=args.screenshot_at,
        exit_after_ms=args.exit_after,
        keys=parse_keys(args.keys),
        assets_path=args.assets,
        assets_addr=int(args.assets_addr, 0),
        force_hw=args.hw,
    )
    vm.debug_keys = args.debug_keys
    vm.debug_audio = args.debug_audio
    vm.debug_delays = args.debug_delays
    vm.debug_assets = args.debug_assets
    vm.debug_state = args.debug_state
    vm.debug_bus = args.debug_bus
    try:
        vm.load()
        vm.run()
    except VMError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        pass
    finally:
        vm.save_eeprom()
    return 0


if __name__ == "__main__":
    sys.exit(main())
