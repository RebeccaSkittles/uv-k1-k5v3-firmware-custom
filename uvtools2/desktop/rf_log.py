"""RF Log protocol and CSV helpers, ported from js/rf-log.js."""

from __future__ import annotations

import struct
from typing import Iterable

TYPE_RF_LOG = 0x05
TYPE_RF_LOG_HISTORY = 0x06
FEATURE_RF_LOG = 0x01
FEATURE_RF_LOG_HISTORY = 0x02
FEATURE_RF_LOG_RESTART = 0x80

PACKET_VERSION = 2
CHANNEL_NAME_LENGTH = 10
ROW_SIZE = 15 + CHANNEL_NAME_LENGTH
ROW_COUNT = 64
VISIBLE_TRAFFIC_COUNT = 512
STATUS_PACKET_SIZE = 4
PACKET_SIZE = STATUS_PACKET_SIZE + ROW_SIZE * (ROW_COUNT + 1)
HISTORY_PACKET_SIZE = ROW_SIZE * ROW_COUNT
STATUS_HAS_TRAFFIC = 1 << 1
STATUS_DISABLED = 1 << 3
FLAG_TX = 1 << 0
FLAG_SESSION = 1 << 3
CHANNEL_NONE = 0xFFFF
BATT_UNKNOWN = 0xFF
BATT_OFFSET = 600
POWER_LABELS = ["USER", "LOW1", "LOW2", "LOW3", "LOW4", "LOW5", "MID", "HIGH"]
MAX_VIEWER_FRAME_SIZE = 8192


class RfLogError(RuntimeError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def feature_keepalive(restart: bool = False) -> bytes:
    features = FEATURE_RF_LOG | FEATURE_RF_LOG_HISTORY
    if restart:
        features |= FEATURE_RF_LOG_RESTART
    return bytes((0x55, 0xAA, TYPE_RF_LOG, features))


def take_viewer_frame(buffer: bytearray) -> dict | None:
    """Extract one AA 55 framed K5Viewer packet from a mutable byte array."""
    while len(buffer) >= 2:
        header = buffer.find(b"\xAA\x55")
        if header < 0:
            keep = 1 if buffer and buffer[-1] == 0xAA else 0
            del buffer[:len(buffer) - keep]
            return None

        if header > 0:
            del buffer[:header]
        if len(buffer) < 5:
            return None

        frame_type = buffer[2]
        size = (buffer[3] << 8) | buffer[4]
        if size > MAX_VIEWER_FRAME_SIZE:
            del buffer[:1]
            continue

        total = 5 + size + 1
        if len(buffer) < total:
            return None
        if buffer[total - 1] != 0x0A:
            del buffer[:1]
            continue

        payload = bytes(buffer[5:5 + size])
        del buffer[:total]
        return {"type": frame_type, "payload": payload}

    return None


def _parse_channel_name(data: bytes, offset: int) -> str:
    out = []
    name_offset = offset + 15
    for i in range(CHANNEL_NAME_LENGTH):
        if name_offset + i >= len(data):
            break
        code = data[name_offset + i]
        if code == 0:
            break
        if 32 <= code <= 126:
            out.append(chr(code))
    return "".join(out).strip()


def _parse_row(data: bytes, offset: int) -> dict:
    frequency, sequence, duration, channel, flags, meter, batt = struct.unpack_from(
        "<IIHHBBB", data, offset)
    return {
        "frequency": frequency,
        "sequence": sequence,
        "durationSeconds": duration,
        "channel": channel,
        "flags": flags,
        "meter": meter,
        "battVolt": batt,
        "channelName": _parse_channel_name(data, offset),
    }


def _is_stored_row(row: dict) -> bool:
    return row["frequency"] > 0 or (row["flags"] & FLAG_SESSION) != 0


def parse_main_packet(payload: bytes) -> dict:
    if len(payload) not in (PACKET_SIZE, STATUS_PACKET_SIZE):
        raise RfLogError("RF_LOG_PACKET_SIZE", "Unexpected RF Log packet size")

    version = payload[0]
    if version != PACKET_VERSION:
        raise RfLogError("RF_LOG_VERSION", f"Unsupported RF Log packet version {version}")

    status_flags = payload[1]
    result = {
        "version": version,
        "statusFlags": status_flags,
        "disabled": bool(status_flags & STATUS_DISABLED),
        "hasTraffic": bool(status_flags & STATUS_HAS_TRAFFIC),
        "full": len(payload) == PACKET_SIZE,
        "rows": [],
    }
    if not result["full"]:
        return result

    row_count = min(payload[2], ROW_COUNT)
    offset = STATUS_PACKET_SIZE + ROW_SIZE  # skip the non-persistent live row
    for _ in range(row_count):
        if offset + ROW_SIZE > len(payload):
            break
        row = _parse_row(payload, offset)
        if _is_stored_row(row):
            result["rows"].append(row)
        offset += ROW_SIZE
    return result


def parse_history_packet(payload: bytes) -> list[dict]:
    if len(payload) != HISTORY_PACKET_SIZE:
        raise RfLogError("RF_LOG_HISTORY_SIZE", "Unexpected RF Log history packet size")

    rows = []
    for i in range(ROW_COUNT):
        row = _parse_row(payload, i * ROW_SIZE)
        if _is_stored_row(row):
            rows.append(row)
    return rows


def merge_rows(target: dict[int, dict], rows: Iterable[dict]) -> None:
    for row in rows:
        target[row["sequence"]] = row


def limit_visible_rows(rows: Iterable[dict]) -> list[dict]:
    """Match K5Viewer's visible-window semantics."""
    ordered = sorted(rows, key=lambda r: r["sequence"], reverse=True)
    traffic = [r for r in ordered if (r["flags"] & FLAG_SESSION) == 0]
    traffic = traffic[:VISIBLE_TRAFFIC_COUNT]
    if not traffic:
        return []
    oldest = traffic[-1]["sequence"]
    return [r for r in ordered
            if (r["flags"] & FLAG_SESSION) == 0 and r["sequence"] >= oldest
            or (r["flags"] & FLAG_SESSION) != 0 and r["sequence"] > oldest]


def format_meter(row: dict) -> str:
    if row["meter"] == 0xFF:
        return ""
    if row["flags"] & FLAG_TX:
        return POWER_LABELS[row["meter"]] if row["meter"] < len(POWER_LABELS) else f"P{row['meter']}"
    meter = max(1, row["meter"])
    return f"S9+{meter - 9:02d}" if meter > 9 else f"S{meter}"


def _spreadsheet_safe(value) -> str:
    text = str(value if value is not None else "")
    if text and text[0] in "=+-@\t\r":
        return "'" + text
    return text


def _csv_cell(value) -> str:
    text = _spreadsheet_safe(value)
    if any(ch in text for ch in '",\r\n'):
        return '"' + text.replace('"', '""') + '"'
    return text


def rows_to_csv(rows: Iterable[dict]) -> str:
    headers = [
        "sequence", "event", "frequency_mhz", "frequency_10hz",
        "duration_seconds", "channel", "channel_name",
        "signal_or_power", "battery_volts",
    ]
    lines = [",".join(headers)]

    for row in sorted(rows, key=lambda r: r["sequence"]):
        session = bool(row["flags"] & FLAG_SESSION)
        values = [
            row["sequence"],
            "POWER_ON" if session else ("TX" if row["flags"] & FLAG_TX else "RX"),
            "" if session or not row["frequency"] else f"{row['frequency'] / 100000:.5f}",
            "" if session else row["frequency"],
            "" if session else row["durationSeconds"],
            "" if session or row["channel"] == CHANNEL_NONE else row["channel"] + 1,
            "" if session else row["channelName"],
            "" if session else format_meter(row),
            "" if session or row["battVolt"] == BATT_UNKNOWN
            else f"{(BATT_OFFSET + row['battVolt']) / 100:.2f}",
        ]
        lines.append(",".join(_csv_cell(v) for v in values))

    # UTF-8 BOM makes accented channel names open correctly in desktop Excel.
    return "\uFEFF" + "\r\n".join(lines) + "\r\n"
