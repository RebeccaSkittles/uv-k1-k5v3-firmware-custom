"""Small, dependency-light tests for the UVTools2 desktop protocol port."""

from __future__ import annotations

import struct
import sys
import unittest
from pathlib import Path

from PIL import Image

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import logo  # noqa: E402
import rf_log  # noqa: E402
from i18n import I18n, LANGUAGES  # noqa: E402
from radio import MSG_DEV_INFO_REQ, RadioLink, make_packet  # noqa: E402


def write_row(target: bytearray, offset: int, row: dict) -> None:
    struct.pack_into("<IIHHBBB", target, offset,
                     row.get("frequency", 0),
                     row.get("sequence", 0),
                     row.get("durationSeconds", 0),
                     row.get("channel", 0xFFFF),
                     row.get("flags", 0),
                     row.get("meter", 0xFF),
                     row.get("battVolt", 0xFF))
    name = row.get("channelName", "").encode("ascii", errors="ignore")[:10]
    target[offset + 15:offset + 15 + len(name)] = name


def viewer_frame(frame_type: int, payload: bytes) -> bytes:
    header = bytes((0xAA, 0x55, frame_type, len(payload) >> 8, len(payload) & 0xFF))
    return header + payload + b"\x0A"


class ProtocolTests(unittest.TestCase):
    def test_packet_round_trip(self) -> None:
        packet = make_packet(MSG_DEV_INFO_REQ, b"\x01\x02\x03\x04")
        link = RadioLink()
        link._buffer.extend(packet)
        message = link.fetch_message()
        self.assertIsNotNone(message)
        assert message is not None
        self.assertEqual(message.type, MSG_DEV_INFO_REQ)
        self.assertEqual(message.data[:4], b"\x01\x02\x03\x04")

    def test_viewer_frame_is_chunked(self) -> None:
        payload = bytes((1, 2, 3))
        encoded = viewer_frame(rf_log.TYPE_RF_LOG_HISTORY, payload)
        buffer = bytearray(b"\xF0\x00" + encoded[:4])
        self.assertIsNone(rf_log.take_viewer_frame(buffer))
        buffer.extend(encoded[4:])
        frame = rf_log.take_viewer_frame(buffer)
        self.assertIsNotNone(frame)
        assert frame is not None
        self.assertEqual(frame["type"], rf_log.TYPE_RF_LOG_HISTORY)
        self.assertEqual(frame["payload"], payload)
        self.assertEqual(len(buffer), 0)

    def test_main_packet_skips_live_row(self) -> None:
        payload = bytearray(rf_log.PACKET_SIZE)
        payload[0] = 2
        payload[1] = 2
        payload[2] = 2
        write_row(payload, 4, {"frequency": 14550000, "sequence": 99})
        write_row(payload, 29, {
            "frequency": 14552500, "sequence": 42, "durationSeconds": 75,
            "channel": 0, "flags": 0, "meter": 9, "battVolt": 142,
            "channelName": "REPEATER",
        })
        write_row(payload, 54, {"sequence": 41, "flags": 8})

        packet = rf_log.parse_main_packet(bytes(payload))
        self.assertTrue(packet["hasTraffic"])
        self.assertEqual(len(packet["rows"]), 2)
        self.assertEqual(packet["rows"][0]["sequence"], 42)
        self.assertEqual(packet["rows"][0]["channelName"], "REPEATER")
        self.assertEqual(packet["rows"][1]["flags"], 8)

    def test_feature_keepalive(self) -> None:
        self.assertEqual(rf_log.feature_keepalive(True), bytes((0x55, 0xAA, 0x05, 0x83)))
        self.assertEqual(rf_log.feature_keepalive(False), bytes((0x55, 0xAA, 0x05, 0x03)))

    def test_csv_units_and_safety(self) -> None:
        rows = [
            {"frequency": 43350000, "sequence": 11, "durationSeconds": 3,
             "channel": 4, "flags": 1, "meter": 7, "battVolt": 130,
             "channelName": "=CALL"},
            {"frequency": 0, "sequence": 10, "durationSeconds": 0,
             "channel": 0xFFFF, "flags": 8, "meter": 0xFF, "battVolt": 0xFF,
             "channelName": ""},
        ]
        csv_text = rf_log.rows_to_csv(rows)
        self.assertEqual(ord(csv_text[0]), 0xFEFF)
        lines = csv_text[1:].strip().split("\r\n")
        self.assertTrue(lines[1].startswith("10,POWER_ON,"))
        self.assertEqual(
            lines[2],
            "11,TX,433.50000,43350000,3,5,'=CALL,HIGH,7.30")
        self.assertEqual(
            lines[0],
            "sequence,event,frequency_mhz,frequency_10hz,duration_seconds,"
            "channel,channel_name,signal_or_power,battery_volts")

    def test_visible_window(self) -> None:
        rows = [{"frequency": 14500000, "sequence": i, "durationSeconds": 1,
                 "channel": 0xFFFF, "flags": 0, "meter": 1, "battVolt": 100,
                 "channelName": ""} for i in range(1, 521)]
        rows.append({"frequency": 0, "sequence": 2000, "durationSeconds": 0,
                     "channel": 0xFFFF, "flags": 8, "meter": 0xFF,
                     "battVolt": 0xFF, "channelName": ""})
        visible = rf_log.limit_visible_rows(rows)
        traffic = [r for r in visible if not (r["flags"] & rf_log.FLAG_SESSION)]
        markers = [r for r in visible if r["flags"] & rf_log.FLAG_SESSION]
        self.assertEqual(len(traffic), 512)
        self.assertEqual(len(markers), 1)

    def test_logo_round_trip(self) -> None:
        image = Image.new("RGB", (32, 32), (255, 255, 255))
        for x in range(8, 24):
            image.putpixel((x, 16), (0, 0, 0))
        bitmap = logo.image_to_bitmap(image, 128, False)
        self.assertEqual(len(bitmap), 1024)
        rendered = logo.bitmap_to_image(bitmap)
        self.assertEqual(rendered.size, (128, 64))

    def test_locales_are_complete(self) -> None:
        english = I18n("en")._fallback
        self.assertIn("flashBtn", english)
        for code, _name in LANGUAGES:
            locale = I18n._load(code)
            self.assertEqual(set(locale.keys()), set(english.keys()), code)


if __name__ == "__main__":
    unittest.main()
