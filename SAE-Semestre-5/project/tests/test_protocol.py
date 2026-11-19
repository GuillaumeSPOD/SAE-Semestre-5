import struct
import unittest

from network.protocol import ProtocolError, decode_message, encode_message


class ProtocolTests(unittest.TestCase):
    def test_round_trip(self):
        message = {"type": "SCORE", "player_id": "p1", "score": 123}
        self.assertEqual(decode_message(encode_message(message)), message)

    def test_rejects_truncated_frame(self):
        with self.assertRaises(ProtocolError):
            decode_message(b"\x00\x00")

    def test_rejects_oversized_frame(self):
        with self.assertRaises(ProtocolError):
            decode_message(struct.pack("!I", 0xFFFFFFFF))

    def test_rejects_non_json_values(self):
        with self.assertRaises(ProtocolError):
            encode_message({"type": "SCORE", "score": float("nan")})