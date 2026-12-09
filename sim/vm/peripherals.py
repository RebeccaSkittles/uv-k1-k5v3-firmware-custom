"""Minimal PY32F071 peripheral model used by the hardware-mode VM.

It covers what the firmware touches during boot and UI operation:
GPIO (buttons/LCD control lines), SPI1 + ST7565, ADC1 (battery) and a generic
register bank for the rest. External flash and the radio chip remain handled by
the VM's higher-level intercepts for F4HWN builds.
"""

from __future__ import annotations

import sys

IOPORT_BASE = 0x50000000
PERIPH_BASE = 0x40000000
SPI1_BASE = 0x40013000
ADC1_BASE = 0x40012400
LCD_WIDTH = 128

# GPIO port index in the IOPORT window.
PORT_A = 0
PORT_B = 1
PORT_C = 2
PORT_F = 5

# Host key codes (driver/keyboard.h).
KEY_0, KEY_1, KEY_2, KEY_3, KEY_4, KEY_5, KEY_6, KEY_7, KEY_8, KEY_9 = range(10)
KEY_MENU, KEY_UP, KEY_DOWN, KEY_EXIT, KEY_STAR, KEY_F = range(10, 16)
KEY_PTT, KEY_SIDE2, KEY_SIDE1, KEY_INVALID = range(16, 20)

# (column, row) in the 4x4 keyboard matrix, or None for the side keys.
KEY_CELLS = {
    KEY_MENU: (0, 0), KEY_1: (0, 1), KEY_4: (0, 2), KEY_7: (0, 3),
    KEY_UP: (1, 0), KEY_2: (1, 1), KEY_5: (1, 2), KEY_8: (1, 3),
    KEY_DOWN: (2, 0), KEY_3: (2, 1), KEY_6: (2, 2), KEY_9: (2, 3),
    KEY_EXIT: (3, 0), KEY_STAR: (3, 1), KEY_0: (3, 2), KEY_F: (3, 3),
}
COL_PINS = (6, 5, 4, 3)       # PB6, PB5, PB4, PB3
ROW_PINS = (15, 14, 13, 12)   # PB15, PB14, PB13, PB12


class HardwareBus:
    def __init__(self):
        self.regs: dict[int, int] = {}
        self.gpio_odr = {PORT_A: 0, PORT_B: 0, PORT_C: 0, PORT_F: 0}
        self.gpio_moder = {PORT_A: 0, PORT_B: 0, PORT_C: 0, PORT_F: 0}

        self.lcd_pages = [bytearray(LCD_WIDTH) for _ in range(8)]
        self.lcd_page = 0
        self.lcd_col = 0
        self.lcd_contrast_next = False
        self.lcd_invert = False
        self.lcd_display_on = False

        self.key = KEY_INVALID
        self.ptt = False
        self.battery_adc = 2175
        self.debug = False
        self.debug_count = 0

    # ------------------------------------------------------------------
    # 32-bit register helpers
    # ------------------------------------------------------------------

    def _load(self, base: int) -> int:
        return self.regs.get(base, 0)

    def _store(self, base: int, value: int) -> None:
        self.regs[base] = value & 0xFFFFFFFF

    @staticmethod
    def _slice(value: int, offset: int, size: int) -> int:
        shift = (offset & 3) * 8
        mask = (1 << (size * 8)) - 1 if size < 4 else 0xFFFFFFFF
        return (value >> shift) & mask

    # ------------------------------------------------------------------
    # GPIO (IOPORT)
    # ------------------------------------------------------------------

    def read_ioport(self, uc, offset: int, size: int, user) -> int:
        port = offset // 0x400
        reg = offset % 0x400
        if port not in self.gpio_odr:
            return 0

        if reg == 0x10:  # IDR
            value = self._idr(port)
        elif reg == 0x14:  # ODR
            value = self.gpio_odr[port]
        elif reg == 0x18 or reg == 0x28:  # BSRR / BRR are write-only
            value = 0
        else:
            base = reg & ~3
            value = self._load(IOPORT_BASE + port * 0x400 + base)
        return self._slice(value, reg, size)

    def write_ioport(self, uc, offset: int, size: int, value: int, user) -> None:
        port = offset // 0x400
        reg = offset % 0x400
        if port not in self.gpio_odr:
            return
        if self.debug and self.debug_count < 100:
            self.debug_count += 1
            print(f"[bus] IOPORT write port={port} reg=0x{reg:02X} value=0x{value:X}", file=sys.stderr)
        if reg == 0x18:  # BSRR
            low = value & 0xFFFF
            high = (value >> 16) & 0xFFFF
            self.gpio_odr[port] = (self.gpio_odr[port] | low) & ~high
            return
        if reg == 0x28:  # BRR
            self.gpio_odr[port] &= ~(value & 0xFFFF)
            return
        if reg == 0x14:  # ODR
            self.gpio_odr[port] = value & 0xFFFF
            return

        base = reg & ~3
        shift = (reg & 3) * 8
        mask = (1 << (size * 8)) - 1 if size < 4 else 0xFFFFFFFF
        old = self._load(IOPORT_BASE + port * 0x400 + base)
        merged = (old & ~(mask << shift)) | ((value & mask) << shift)
        self._store(IOPORT_BASE + port * 0x400 + base, merged)
        if reg == 0x00:
            self.gpio_moder[port] = merged

    def _idr(self, port: int) -> int:
        odr = self.gpio_odr[port]
        moder = self.gpio_moder[port]
        out_mask = 0
        for pin in range(16):
            if ((moder >> (pin * 2)) & 3) == 1:  # general purpose output
                out_mask |= 1 << pin
        # Unconfigured/input pins pull high in this simulation.
        value = (odr & out_mask) | (~out_mask & 0xFFFF)

        if port == PORT_B:
            if self.ptt:
                value &= ~(1 << 10)  # PTT is active low on PB10
            key = self.key
            cell = KEY_CELLS.get(key)
            if cell is not None:
                col, row = cell
                col_pin = COL_PINS[col]
                if (odr & (1 << col_pin)) == 0:
                    value &= ~(1 << ROW_PINS[row])
            elif key == KEY_SIDE1:
                value &= ~(1 << ROW_PINS[0])
            elif key == KEY_SIDE2:
                value &= ~(1 << ROW_PINS[1])
        return value & 0xFFFF

    # ------------------------------------------------------------------
    # Other peripherals
    # ------------------------------------------------------------------

    def read_periph(self, uc, offset: int, size: int, user) -> int:
        absolute = PERIPH_BASE + offset
        if self.debug and absolute == SPI1_BASE + 8:
            print(f"[bus] SPI1 SR read ->3 (size={size})", file=sys.stderr)
        if SPI1_BASE <= absolute < SPI1_BASE + 0x400:
            reg = absolute - SPI1_BASE
            if reg == 0x08:  # SR: transmit empty + receive not empty
                return 0x3
            if reg == 0x0C:  # DR
                return 0xFF
            return self._slice(self._load(SPI1_BASE + (reg & ~3)), reg, size)

        if ADC1_BASE <= absolute < ADC1_BASE + 0x400:
            reg = absolute - ADC1_BASE
            if reg == 0x00:  # SR: end of conversion
                return 0x2
            if reg == 0x50:  # DR
                return self.battery_adc & 0xFFF
            if reg == 0x08:  # CR2: never leave CAL set
                return self._load(ADC1_BASE + 0x08) & ~0x4
            return self._slice(self._load(ADC1_BASE + (reg & ~3)), reg, size)

        return self._slice(self._load(absolute & ~3), absolute & 3, size)

    def write_periph(self, uc, offset: int, size: int, value: int, user) -> None:
        absolute = PERIPH_BASE + offset
        if self.debug and absolute != SPI1_BASE:
            print(f"[bus] PERIPH write 0x{absolute:08X} = 0x{value:X}", file=sys.stderr)
        if SPI1_BASE <= absolute < SPI1_BASE + 0x400:
            reg = absolute - SPI1_BASE
            if self.debug and reg == 0x0C:
                print(f"[bus] SPI1 DR write 0x{value & 0xFF:02X} "
                      f"CS={bool(self.gpio_odr[PORT_B] & 4)} "
                      f"A0={bool(self.gpio_odr[PORT_A] & 0x40)}", file=sys.stderr)
            if reg == 0x0C:
                self.spi1_byte(value & 0xFF)
            self._store(SPI1_BASE + (reg & ~3), value)
            return

        if ADC1_BASE <= absolute < ADC1_BASE + 0x400:
            reg = absolute - ADC1_BASE
            if reg == 0x08:
                value &= ~0x4  # calibration completes immediately
            self._store(ADC1_BASE + (reg & ~3), value)
            return

        self._store(absolute & ~3, value)

    # ------------------------------------------------------------------
    # ST7565 over SPI1
    # ------------------------------------------------------------------

    def spi1_byte(self, value: int) -> None:
        # CS is PB2 (active low), A0 is PA6. Some LTO/board variants drive CS
        # differently around init; process the LCD stream regardless.
        a0 = bool(self.gpio_odr[PORT_A] & (1 << 6))
        if self.debug and self.debug_count < 60:
            self.debug_count += 1
            print(f"[bus] SPI1 {'DATA' if a0 else 'CMD '} {value:02X} "
                  f"page={self.lcd_page} col={self.lcd_col}", file=sys.stderr)

        if a0:
            if self.lcd_contrast_next:
                self.lcd_contrast_next = False
                return
            x = self.lcd_col - 4
            if 0 <= x < LCD_WIDTH and 0 <= self.lcd_page < 8:
                self.lcd_pages[self.lcd_page][x] = value & 0xFF
            self.lcd_col = (self.lcd_col + 1) % 132
            return

        command = value & 0xFF
        if 0x40 <= command <= 0x7F:
            return  # start line
        if 0xB0 <= command <= 0xB7:
            self.lcd_page = command & 7
            return
        if 0x10 <= command <= 0x1F:
            self.lcd_col = (self.lcd_col & 0x0F) | ((command & 0x0F) << 4)
            return
        if command <= 0x0F:
            self.lcd_col = (self.lcd_col & 0xF0) | (command & 0x0F)
            return
        if command == 0xE2:  # software reset
            self.lcd_page = 0
            self.lcd_col = 0
            return
        if command == 0x81:  # contrast data follows
            self.lcd_contrast_next = True
            return
        if command == 0xA6:
            self.lcd_invert = False
            return
        if command == 0xA7:
            self.lcd_invert = True
            return
        if command == 0xAF:
            self.lcd_display_on = True
            return
        if command == 0xAE:
            self.lcd_display_on = False
            return
