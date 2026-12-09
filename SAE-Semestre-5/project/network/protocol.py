"""Framing and basic validation for the TCP multiplayer protocol."""

import json
import struct
from typing import Any

MAX_MESSAGE_SIZE = 8 * 1024 * 1024
MESSAGE_TYPES = {
    "HELLO", "WELCOME", "LEVEL", "PLAYERS", "READY", "START",
    "SCORE", "FINISH", "RESULTS", "AUDIO_BEGIN", "AUDIO_CHUNK",
    "AUDIO_END", "AUDIO_REQUEST", "AUDIO_CACHED", "LIST_ROOMS", "ROOMS",
    "LIST_MUSIC", "MUSIC",
    "CREATE_ROOM", "CREATE_ROOM_CUSTOM", "CUSTOM_AUDIO_BEGIN",
    "CUSTOM_AUDIO_CHUNK", "CUSTOM_AUDIO_END", "JOIN_ROOM",
    "LEAVE", "ERROR",
}


class ProtocolError(ValueError):
    """Raised when a network message is malformed or unsupported."""


def encode_message(message: dict[str, Any]) -> bytes:
    if not isinstance(message, dict) or message.get("type") not in MESSAGE_TYPES:
        raise ProtocolError("Type de message inconnu.")
    try:
        payload = json.dumps(
            message, ensure_ascii=False, separators=(",", ":"), allow_nan=False
        ).encode("utf-8")
    except (TypeError, ValueError) as error:
        raise ProtocolError(f"Message JSON invalide: {error}") from error
    if not payload or len(payload) > MAX_MESSAGE_SIZE:
        raise ProtocolError("Taille de message invalide.")
    return struct.pack("!I", len(payload)) + payload


def decode_message(frame: bytes) -> dict[str, Any]:
    if len(frame) < 4:
        raise ProtocolError("Entete incomplet.")
    size = struct.unpack("!I", frame[:4])[0]
    if size == 0 or size > MAX_MESSAGE_SIZE or len(frame) != size + 4:
        raise ProtocolError("Taille de trame invalide.")
    try:
        message = json.loads(frame[4:].decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ProtocolError("JSON invalide.") from error
    if not isinstance(message, dict) or message.get("type") not in MESSAGE_TYPES:
        raise ProtocolError("Type de message inconnu.")
    return message


async def read_message(reader: Any) -> dict[str, Any]:
    header = await reader.readexactly(4)
    size = struct.unpack("!I", header)[0]
    if size == 0 or size > MAX_MESSAGE_SIZE:
        raise ProtocolError("Taille de message invalide.")
    payload = await reader.readexactly(size)
    return decode_message(header + payload)