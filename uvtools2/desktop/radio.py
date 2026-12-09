"""UVTools2 serial protocol, ported from the original js/flash.js.

The radio uses the same framed/obfuscated protocol as the browser tool:
    AB CD | size (u16) | obfuscated(message + crc) | DC BA

This module owns the serial port and exposes the high-level operations used by
the desktop GUI: flash, calibration dump/restore, boot logo, RF Log export.
"""

from __future__ import annotations

import math
import re
import struct
import threading
import time
from dataclasses import dataclass
from typing import Callable, Iterable, Optional

import serial
from serial.tools import list_ports

import rf_log

BAUDRATE = 38400

MSG_NOTIFY_DEV_INFO = 0x0518
MSG_NOTIFY_BL_VER = 0x0530
MSG_PROG_FW = 0x0519
MSG_PROG_FW_RESP = 0x051A
MSG_DEV_INFO_REQ = 0x0514
MSG_DEV_INFO_RESP = 0x0515
MSG_READ_EEPROM = 0x051B
MSG_READ_EEPROM_RESP = 0x051C
MSG_WRITE_EEPROM = 0x051D
MSG_WRITE_EEPROM_RESP = 0x051E
MSG_REBOOT = 0x05DD

OBFUS_TBL = bytes((
    0x16, 0x6C, 0x14, 0xE6, 0x2E, 0x91, 0x0D, 0x40,
    0x21, 0x35, 0xD5, 0x40, 0x13, 0x03, 0xE9, 0x80,
))

CALIB_SIZE = 512
CHUNK_SIZE = 16
DEFAULT_CALIB_OFFSET = 0x1E00
MODERN_CALIB_OFFSET = 0xB000
LOGO_EEPROM_OFFSET = 0xC000
LOGO_HEADER_SIZE = 8
LOGO_BITMAP_SIZE = 1024
LOGO_TOTAL_SIZE = LOGO_HEADER_SIZE + LOGO_BITMAP_SIZE
LOGO_PADDED_SIZE = math.ceil(LOGO_TOTAL_SIZE / CHUNK_SIZE) * CHUNK_SIZE
LOGO_MAGIC = b"F4HWNLGO"

MIN_BOOTLOADER = "7.00.07"

LogFn = Callable[[str, str], None]
ProgressFn = Callable[[int], None]


class RadioError(RuntimeError):
    pass


@dataclass
class Message:
    type: int
    data: bytes

    @property
    def payload(self) -> bytes:
        # The original JS keeps the two CRC bytes at the end of data; all
        # response offsets in flash.js are relative to this slice.
        return self.data


def timestamp32() -> int:
    return int(time.time() * 1000) & 0xFFFFFFFF


def crc16(data: bytes) -> int:
    value = 0
    for byte in data:
        value ^= (byte & 0xFF) << 8
        for _ in range(8):
            if value & 0x8000:
                value = ((value << 1) ^ 0x1021) & 0xFFFF
            else:
                value = (value << 1) & 0xFFFF
    return value


def obfuscate(buf: bytearray, off: int, size: int) -> None:
    for i in range(size):
        buf[off + i] ^= OBFUS_TBL[i % len(OBFUS_TBL)]


def make_packet(msg_type: int, data: bytes = b"") -> bytes:
    message = struct.pack("<HH", msg_type, len(data)) + data
    msg_len = len(message)
    if msg_len % 2:
        msg_len += 1

    packet = bytearray(8 + msg_len)
    struct.pack_into("<H", packet, 0, 0xCDAB)
    struct.pack_into("<H", packet, 2, msg_len)
    packet[4:4 + len(message)] = message

    crc = crc16(bytes(packet[4:4 + msg_len]))
    struct.pack_into("<H", packet, 4 + msg_len, crc)
    struct.pack_into("<H", packet, 6 + msg_len, 0xBADC)
    obfuscate(packet, 4, 2 + msg_len)
    return bytes(packet)


def parse_version(text: str) -> tuple[int, int, int]:
    m = re.search(r"(\d+)\.(\d+)\.(\d+)", text or "")
    if not m:
        return (0, 0, 0)
    return (int(m.group(1)), int(m.group(2)), int(m.group(3)))


def version_at_least(version: str, minimum: str) -> bool:
    return parse_version(version) >= parse_version(minimum)


def ascii_prefix(data: bytes) -> str:
    out = []
    for byte in data:
        if byte in (0x00, 0xFF):
            break
        if 32 <= byte < 127:
            out.append(chr(byte))
    return "".join(out)


def list_serial_ports() -> list[str]:
    """Return usable serial ports, preferring USB adapters over Bluetooth."""
    ports = []
    for info in list_ports.comports():
        device = info.device
        if not device:
            continue
        # On macOS /dev/tty.* blocks waiting for carrier; /dev/cu.* is the
        # normal choice for USB serial adapters.
        if device.startswith("/dev/tty."):
            continue
        ports.append(device)

    def sort_key(device: str):
        low = device.lower()
        score = 0
        if "bluetooth" in low:
            score += 100
        if any(token in low for token in
               ("usb", "serial", "wch", "slab", "uart", "ch34", "cp210", "ftdi")):
            score -= 10
        return (score, device)

    return sorted(set(ports), key=sort_key)


class RadioLink:
    def __init__(self, log: Optional[LogFn] = None,
                 progress: Optional[ProgressFn] = None):
        self._log_fn = log or (lambda message, kind="info": None)
        self._progress_fn = progress or (lambda percent: None)
        self.ser: Optional[serial.Serial] = None
        self.port: Optional[str] = None
        self._buffer = bytearray()
        self._lock = threading.Lock()
        self._running = False
        self._reader: Optional[threading.Thread] = None
        self.verbose = False
        self.calib_offset = DEFAULT_CALIB_OFFSET

    # ------------------------------------------------------------------
    # Logging helpers
    # ------------------------------------------------------------------

    def log(self, message: str, kind: str = "info") -> None:
        self._log_fn(message, kind)

    def progress(self, percent: int) -> None:
        self._progress_fn(max(0, min(100, int(percent))))

    def _debug(self, message: str, kind: str = "info") -> None:
        if self.verbose:
            self.log(message, kind)

    # ------------------------------------------------------------------
    # Serial plumbing
    # ------------------------------------------------------------------

    @property
    def connected(self) -> bool:
        return bool(self.ser and self.ser.is_open)

    def open(self, port: str) -> None:
        if self.connected:
            if self.port == port:
                return
            self.close()

        if not port:
            raise RadioError("No serial port selected")

        try:
            self.ser = serial.Serial(
                port=port,
                baudrate=BAUDRATE,
                timeout=0.05,
                write_timeout=1.0,
            )
        except (serial.SerialException, OSError) as exc:
            raise RadioError(f"Cannot open {port}: {exc}") from exc

        self.port = port
        self._running = True
        self._buffer.clear()
        self._reader = threading.Thread(target=self._read_loop,
                                        name="uvtools2-reader", daemon=True)
        self._reader.start()
        self.log(f"Port opened: {port}", "success")
        # The browser tool waits half a second after opening the port.
        time.sleep(0.5)

    def close(self) -> None:
        self._running = False
        reader = self._reader
        if reader and reader is not threading.current_thread():
            reader.join(timeout=1.0)
        self._reader = None
        if self.ser:
            try:
                self.ser.close()
            except (serial.SerialException, OSError):
                pass
        self.ser = None
        if self.port:
            self.log("Port closed", "info")
        self.port = None

    def _read_loop(self) -> None:
        while self._running and self.ser:
            try:
                data = self.ser.read(4096)
            except (serial.SerialException, OSError) as exc:
                if self._running:
                    self.log(f"Serial read error: {exc}", "error")
                break
            if data:
                with self._lock:
                    self._buffer.extend(data)

    def clear_buffer(self) -> None:
        with self._lock:
            self._buffer.clear()

    def _buffer_size(self) -> int:
        with self._lock:
            return len(self._buffer)

    def write_raw(self, data: bytes) -> None:
        if not self.ser:
            raise RadioError("Serial port is not open")
        try:
            self.ser.write(data)
            self.ser.flush()
        except (serial.SerialException, OSError) as exc:
            raise RadioError(f"Serial write failed: {exc}") from exc

    def send_message(self, msg_type: int, data: bytes = b"") -> None:
        packet = make_packet(msg_type, data)
        self.write_raw(packet)
        self._debug(f"TX 0x{msg_type:04X} ({len(data)} bytes)")

    # ------------------------------------------------------------------
    # Packet extraction
    # ------------------------------------------------------------------

    def fetch_message(self) -> Optional[Message]:
        with self._lock:
            buf = self._buffer
            if len(buf) < 2:
                return None

            begin = buf.find(b"\xAB\xCD")
            if begin < 0:
                if buf and buf[-1] == 0xAB:
                    del buf[:-1]
                else:
                    buf.clear()
                return None
            if begin:
                del buf[:begin]

            if len(buf) < 8:
                return None

            msg_len = buf[2] | (buf[3] << 8)
            if msg_len > 8192:
                del buf[:2]
                return None

            packet_end = 6 + msg_len
            if len(buf) < packet_end + 2:
                return None
            if bytes(buf[packet_end:packet_end + 2]) != b"\xDC\xBA":
                del buf[:2]
                return None

            raw = bytearray(buf[4:4 + msg_len + 2])
            del buf[:packet_end + 2]

        obfuscate(raw, 0, len(raw))
        if len(raw) < 4:
            return None
        msg_type = raw[0] | (raw[1] << 8)
        # JS returns msgBuf.slice(4), which includes the trailing CRC bytes.
        return Message(msg_type, bytes(raw[4:]))

    def take_viewer_frame(self) -> Optional[dict]:
        with self._lock:
            return rf_log.take_viewer_frame(self._buffer)

    def wait_for_message(self, types: Iterable[int], timeout: float,
                         log_others: bool = False) -> Optional[Message]:
        wanted = set(types)
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            msg = self.fetch_message()
            if msg:
                if msg.type in wanted:
                    return msg
                if log_others:
                    self._debug(f"RX 0x{msg.type:04X} (ignored)")
            else:
                time.sleep(0.01)
        return None

    def drain(self) -> None:
        while True:
            msg = self.fetch_message()
            if not msg:
                break
            self._debug(f"RX 0x{msg.type:04X} (drained)")

    # ------------------------------------------------------------------
    # Device info / handshake
    # ------------------------------------------------------------------

    def wait_for_device_info(self, timeout: float = 6.0) -> tuple[bytes, str]:
        """Wait for five regular bootloader 0x0518 notifications."""
        self.log("Waiting for device messages...", "info")
        last = 0.0
        count = 0
        deadline = time.monotonic() + timeout

        while time.monotonic() < deadline:
            msg = self.fetch_message()
            if not msg:
                time.sleep(0.01)
                continue
            self._debug(f"RX 0x{msg.type:04X}")
            if msg.type != MSG_NOTIFY_DEV_INFO:
                continue

            now = time.monotonic()
            if last:
                dt = (now - last) * 1000.0
                if 5.0 <= dt <= 1000.0:
                    count += 1
                    self._debug(f"DEV_INFO interval {dt:.0f} ms ({count}/5)")
                    if count >= 5:
                        uid = msg.data[:16]
                        raw_version = msg.data[16:32]
                        bl_version = ascii_prefix(raw_version).strip()
                        if not bl_version:
                            bl_version = ascii_prefix(msg.data[16:]).strip()
                        self.log(f"UID: {uid.hex(' ')}", "info")
                        self.log(f"BL Version: {bl_version or '?'}", "info")
                        return uid, bl_version
                else:
                    self._debug(f"DEV_INFO invalid interval {dt:.0f} ms")
                    count = 0
            last = now

        raise RadioError("No device found in DFU mode. Put the radio in DFU mode and try again.")

    def handshake(self, bl_version: str, timeout: float = 5.0) -> None:
        self.log("Handshake...", "info")
        version_bytes = bl_version[:4].encode("ascii", errors="ignore").ljust(4, b"\x00")
        count = 0
        last_message = time.monotonic()
        deadline = time.monotonic() + timeout

        while count < 3 and time.monotonic() < deadline:
            time.sleep(0.05)
            msg = self.fetch_message()
            if msg is None:
                if time.monotonic() - last_message > 1.5 and count > 0:
                    self.log("No more DEV_INFO messages; continuing handshake", "warning")
                    break
                continue
            if msg.type != MSG_NOTIFY_DEV_INFO:
                continue

            last_message = time.monotonic()
            if count == 0:
                self.log("Sending BL version...", "info")
            self.send_message(MSG_NOTIFY_BL_VER, version_bytes)
            count += 1
            time.sleep(0.05)

        self.log("Waiting for DEV_INFO messages to stop...", "info")
        time.sleep(0.2)
        self.drain()
        self.log("Handshake complete", "success")

    # ------------------------------------------------------------------
    # Firmware flashing
    # ------------------------------------------------------------------

    def flash_firmware(self, firmware: bytes) -> None:
        if not firmware:
            raise RadioError("Firmware file is empty")

        self.clear_buffer()
        time.sleep(1.0)
        self.log(f"Buffer cleared ({self._buffer_size()} bytes left)", "info")

        uid, bl_version = self.wait_for_device_info()
        if not version_at_least(bl_version, MIN_BOOTLOADER):
            raise RadioError(
                f"Incompatible bootloader {bl_version or '?'}; "
                f"{MIN_BOOTLOADER} or newer is required.")

        self.handshake(bl_version)
        self._program_firmware(firmware)
        self.progress(100)
        self.log("Programming complete!", "success")

    def _program_firmware(self, firmware: bytes) -> None:
        page_count = math.ceil(len(firmware) / 256)
        if page_count > 0xFFFF:
            raise RadioError("Firmware is too large for the page protocol")
        token = timestamp32()
        self.log(f"Programming {page_count} pages...", "info")

        page = 0
        retries = 0
        max_retries = 3

        while page < page_count:
            self.progress(page * 100.0 / page_count)

            offset = page * 256
            chunk = firmware[offset:offset + 256]
            payload = bytearray(268)
            struct.pack_into("<I", payload, 0, token)
            struct.pack_into("<H", payload, 4, page)
            struct.pack_into("<H", payload, 6, page_count)
            payload[12:12 + len(chunk)] = chunk
            self.send_message(MSG_PROG_FW, bytes(payload))

            got = False
            retry_page = False
            for _ in range(300):
                time.sleep(0.01)
                msg = self.fetch_message()
                if not msg:
                    continue
                if msg.type == MSG_NOTIFY_DEV_INFO:
                    continue
                if msg.type != MSG_PROG_FW_RESP:
                    continue

                if len(msg.data) < 8:
                    self._debug(f"Short PROG_FW response: {len(msg.data)} bytes")
                    continue
                resp_page = struct.unpack_from("<H", msg.data, 4)[0]
                error = struct.unpack_from("<H", msg.data, 6)[0]

                if resp_page != page:
                    self.log(f"Page {page + 1}/{page_count}: response for {resp_page}, ignored", "warning")
                    continue
                if error:
                    self.log(f"Page {page + 1}/{page_count}: error {error}", "error")
                    retries += 1
                    if retries > max_retries:
                        raise RadioError(f"Too many errors on page {page}")
                    retry_page = True
                    break

                got = True
                retries = 0
                if (page + 1) % 10 == 0 or page == page_count - 1:
                    self.log(f"Page {page + 1}/{page_count} OK", "success")
                break

            if retry_page:
                continue
            if got:
                page += 1
                continue

            self.log(f"Page {page + 1}/{page_count}: timeout", "error")
            retries += 1
            if retries > max_retries:
                raise RadioError(f"Too many timeouts on page {page}")

    # ------------------------------------------------------------------
    # Device info request (normal firmware)
    # ------------------------------------------------------------------

    def request_device_info(self) -> int:
        self.log("Establishing contact with device...", "info")
        token = timestamp32()
        self.send_message(MSG_DEV_INFO_REQ, struct.pack("<I", token))

        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline:
            time.sleep(0.01)
            msg = self.fetch_message()
            if not msg:
                continue
            self._debug(f"RX 0x{msg.type:04X}")
            if msg.type != MSG_DEV_INFO_RESP:
                continue

            text = ascii_prefix(msg.data)
            if text:
                self.log(f"Device: {text}", "success")
                major, _, _ = parse_version(text)
                if major >= 5:
                    self.calib_offset = MODERN_CALIB_OFFSET
                else:
                    self.calib_offset = DEFAULT_CALIB_OFFSET
                self._debug(f"Calibration offset: 0x{self.calib_offset:04X}")
            else:
                self._debug(f"Device info (hex): {msg.data[:40].hex(' ')}")
            return token

        raise RadioError("No response from the device. Is it in normal mode?")

    # ------------------------------------------------------------------
    # EEPROM primitives
    # ------------------------------------------------------------------

    def read_eeprom_chunk(self, offset: int, size: int, token: int) -> bytes:
        payload = struct.pack("<HHI", offset, size, token)
        self.send_message(MSG_READ_EEPROM, payload)

        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline:
            time.sleep(0.01)
            msg = self.fetch_message()
            if not msg:
                continue
            if msg.type != MSG_READ_EEPROM_RESP:
                continue
            if len(msg.data) < 4:
                continue
            resp_offset = struct.unpack_from("<H", msg.data, 0)[0]
            resp_size = msg.data[2]
            if resp_offset != offset or resp_size != size:
                continue
            if len(msg.data) < 4 + size:
                continue
            return msg.data[4:4 + size]

        raise RadioError(f"EEPROM read timeout at 0x{offset:04X}")

    def write_eeprom_chunk(self, offset: int, chunk: bytes, token: int) -> None:
        # Matches flash.js: offset u16, size u8, allow-password flag u8
        # (overwrites size's high byte, which is zero for <= 127), timestamp.
        payload = struct.pack("<HBB", offset, len(chunk) & 0xFF, 1)
        payload += struct.pack("<I", token)
        payload += chunk
        self.send_message(MSG_WRITE_EEPROM, payload)

        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline:
            time.sleep(0.01)
            msg = self.fetch_message()
            if not msg:
                continue
            if msg.type != MSG_WRITE_EEPROM_RESP:
                continue
            if len(msg.data) < 2:
                continue
            resp_offset = struct.unpack_from("<H", msg.data, 0)[0]
            if resp_offset == offset:
                return

        raise RadioError(f"EEPROM write timeout at 0x{offset:04X}")

    def reboot(self) -> None:
        self.log("Rebooting device...", "info")
        self.send_message(MSG_REBOOT)
        time.sleep(0.5)
        self.log("Device rebooted", "success")

    # ------------------------------------------------------------------
    # Calibration
    # ------------------------------------------------------------------

    def dump_calibration(self) -> bytes:
        token = self.request_device_info()
        data = bytearray(CALIB_SIZE)
        offset = self.calib_offset
        self.log("Dumping calibration data...", "info")

        for i in range(0, CALIB_SIZE, CHUNK_SIZE):
            self.progress(i * 100.0 / CALIB_SIZE)
            chunk = self.read_eeprom_chunk(offset, CHUNK_SIZE, token)
            data[i:i + CHUNK_SIZE] = chunk
            offset += CHUNK_SIZE

        self.progress(100)
        self.log("Dump complete!", "success")
        return bytes(data)

    def restore_calibration(self, data: bytes) -> None:
        if len(data) != CALIB_SIZE:
            raise RadioError(f"Invalid calibration size {len(data)}; expected {CALIB_SIZE}")
        token = self.request_device_info()
        offset = self.calib_offset
        self.log("Restoring calibration data...", "info")

        for i in range(0, CALIB_SIZE, CHUNK_SIZE):
            self.progress(i * 100.0 / CALIB_SIZE)
            self.write_eeprom_chunk(offset, data[i:i + CHUNK_SIZE], token)
            offset += CHUNK_SIZE

        self.progress(100)
        self.log("Restore complete!", "success")
        self.reboot()

    # ------------------------------------------------------------------
    # Boot logo
    # ------------------------------------------------------------------

    @staticmethod
    def make_logo_payload(bitmap: bytes) -> bytes:
        if len(bitmap) != LOGO_BITMAP_SIZE:
            raise RadioError("Logo bitmap must be 1024 bytes")
        payload = bytearray(b"\xFF" * LOGO_PADDED_SIZE)
        payload[0:LOGO_HEADER_SIZE] = LOGO_MAGIC
        payload[LOGO_HEADER_SIZE:LOGO_HEADER_SIZE + LOGO_BITMAP_SIZE] = bitmap
        return bytes(payload)

    def upload_logo(self, bitmap: bytes) -> None:
        payload = self.make_logo_payload(bitmap)
        token = self.request_device_info()
        offset = LOGO_EEPROM_OFFSET
        self.log("Uploading boot logo...", "info")

        for i in range(0, LOGO_PADDED_SIZE, CHUNK_SIZE):
            self.progress(i * 100.0 / LOGO_PADDED_SIZE)
            self.write_eeprom_chunk(offset, payload[i:i + CHUNK_SIZE], token)
            offset += CHUNK_SIZE

        self.progress(100)
        self.log("Logo upload complete!", "success")
        self.reboot()

    def download_logo(self) -> bytes:
        token = self.request_device_info()
        data = bytearray(LOGO_PADDED_SIZE)
        offset = LOGO_EEPROM_OFFSET
        self.log("Downloading boot logo...", "info")

        for i in range(0, LOGO_PADDED_SIZE, CHUNK_SIZE):
            self.progress(i * 100.0 / LOGO_PADDED_SIZE)
            chunk = self.read_eeprom_chunk(offset, CHUNK_SIZE, token)
            data[i:i + CHUNK_SIZE] = chunk
            offset += CHUNK_SIZE

        self.progress(100)
        magic_ok = bytes(data[:LOGO_HEADER_SIZE]) == LOGO_MAGIC
        if magic_ok:
            self.log("Logo magic OK", "success")
        else:
            self.log("Logo magic missing (showing raw bitmap)", "warning")
        return bytes(data)

    # ------------------------------------------------------------------
    # RF Log
    # ------------------------------------------------------------------

    def collect_rf_log(self) -> list[dict]:
        rows: dict[int, dict] = {}
        first_main_at = 0.0
        last_history_at = 0.0
        got_history = False
        last_keepalive = 0.0
        started_at = time.monotonic()
        deadline = started_at + 20.0

        self.clear_buffer()

        def keepalive(restart: bool) -> None:
            self.write_raw(rf_log.feature_keepalive(restart))

        keepalive(True)
        last_keepalive = time.monotonic()
        self.log("Reading RF Log history...", "info")

        while time.monotonic() < deadline:
            now = time.monotonic()
            if now - last_keepalive >= 0.2:
                keepalive(not first_main_at)
                last_keepalive = now

            frame = self.take_viewer_frame()
            while frame:
                if frame["type"] == rf_log.TYPE_RF_LOG:
                    packet = rf_log.parse_main_packet(frame["payload"])
                    if packet["disabled"]:
                        raise RadioError("RF Log is disabled in the firmware settings.")
                    if packet["full"]:
                        if not first_main_at:
                            first_main_at = time.monotonic()
                        if not packet["hasTraffic"]:
                            self.progress(100)
                            return []
                        rf_log.merge_rows(rows, packet["rows"])
                        traffic = sum(1 for r in rows.values()
                                      if (r["flags"] & rf_log.FLAG_SESSION) == 0)
                        self.progress(min(99, traffic / rf_log.VISIBLE_TRAFFIC_COUNT * 100))
                        if len(packet["rows"]) < rf_log.ROW_COUNT:
                            self.progress(100)
                            return rf_log.limit_visible_rows(rows.values())
                elif frame["type"] == rf_log.TYPE_RF_LOG_HISTORY:
                    page = rf_log.parse_history_packet(frame["payload"])
                    got_history = True
                    last_history_at = time.monotonic()
                    rf_log.merge_rows(rows, page)
                    traffic = sum(1 for r in rows.values()
                                  if (r["flags"] & rf_log.FLAG_SESSION) == 0)
                    self.progress(min(99, traffic / rf_log.VISIBLE_TRAFFIC_COUNT * 100))
                    self._debug(f"RF Log: {traffic}/512 activities")
                    if len(page) < rf_log.ROW_COUNT or traffic >= rf_log.VISIBLE_TRAFFIC_COUNT:
                        self.progress(100)
                        return rf_log.limit_visible_rows(rows.values())

                frame = self.take_viewer_frame()

            quiet_since = last_history_at if got_history else first_main_at
            if quiet_since and time.monotonic() - quiet_since >= 1.5:
                self.progress(100)
                return rf_log.limit_visible_rows(rows.values())
            if not first_main_at and time.monotonic() - started_at >= 5.0:
                raise RadioError(
                    "No compatible RF Log stream was received. "
                    "Check that RF Log is enabled and the radio is in normal mode.")
            time.sleep(0.025)

        raise RadioError("RF Log export timed out.")
