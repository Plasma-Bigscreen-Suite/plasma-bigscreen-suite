"""docs/contracts.md section 4, "Input from Couchloom Cast", as data: requests, state and stream.

Used by the checks and by the fake Assist, like `spec.py`, so they cannot disagree about it.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from types import MappingProxyType

from .spec import ERROR_CODES, MAX_ID_LENGTH, Arg, object_problem

INTERFACE = "org.bigscreen.Assist.Input"
CALLER = "org.bigscreen.Cast"  # the only name whose owner may call Open
DESTINATIONS = ("tv", "silent")
MAX_TEXT = 500

AUDIO = 0x01
JSON = 0x02
MAX_AUDIO = 3200
MAX_JSON = 32768
HEADER = 3  # one byte type, two bytes length, big-endian

_COMMON = (
    Arg("destination", "str", required=True, example="tv", choices=DESTINATIONS),
    Arg("conversation_id", "str", nullable=True, max_length=MAX_ID_LENGTH),
    Arg("label", "str", required=True, example="Pixel 8", min_length=1, max_length=40),
)
INPUTS: Mapping[str, tuple[Arg, ...]] = MappingProxyType(
    {
        "audio": (Arg("mode", "str", required=True, example="hold", choices=("listen", "hold")), *_COMMON),
        "text": (
            Arg("text", "str", required=True, example="what time is it", min_length=1, max_length=MAX_TEXT),
            *_COMMON,
        ),
    }
)


def open_problem(request: Mapping[str, object]) -> str | None:
    """Why an `Open` request (without its id) breaks the table, or None."""
    fields = dict(request)
    kind = fields.pop("input", None)
    if not isinstance(kind, str) or kind not in INPUTS:
        return "input must be audio or text"
    problem = object_problem(INPUTS[kind], fields)
    for key in ("text", "label"):
        # Section 1 lets a notification have several lines; a request and a name have one.
        if problem is None and key in fields and (not str(fields[key]).strip() or "\n" in str(fields[key])):
            return f"{key} must be one line that is not blank"
    return problem


def _flag(value: object) -> bool:
    return isinstance(value, bool)


def _whole(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _seconds(value: object) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool) and value >= 0


def _text(value: object) -> bool:
    return isinstance(value, str)


def _one_of(*values: str) -> Callable[[object], bool]:
    return lambda value: value in values


def _destinations(value: object) -> bool:
    return isinstance(value, list) and set(DESTINATIONS) <= set(value)


def _keys_problem(rules: Mapping[str, Callable[[object], bool]], value: Mapping[str, object]) -> str | None:
    for key, rule in rules.items():
        if key not in value:
            return f"lacks {key!r}"
        if not rule(value[key]):
            return f"{key!r} has the wrong shape: {value[key]!r}"
    return None


REMOTE_INPUT: Mapping[str, Callable[[object], bool]] = MappingProxyType(
    {
        "protocol": lambda v: v == 1,
        "audio": _flag,
        "text": _flag,
        "busy": _flag,
        "destinations": _destinations,
        "live_transcription": _flag,
        "listen_timeout": _seconds,
        "max_hold": _seconds,
        "reply_window": _seconds,
        "conversation_window": _seconds,
        "max_text": _whole,
    }
)

EVENTS: Mapping[str, Mapping[str, Callable[[object], bool]]] = MappingProxyType(
    {
        "state": {"state": _one_of("listening", "processing", "executing", "responding")},
        "transcript": {"text": _text, "final": _flag},
        "response": {"text": _text, "final": _flag},
        "result": {
            "transcript": _text,
            "response": _text,
            "action": _flag,
            "follow_up": _flag,
            "conversation_id": lambda v: v is None or isinstance(v, str),
            "spoken": _one_of("tv", "none"),
        },
        "cancelled": {"reason": _one_of("caller", "tv", "locked", "shutdown")},
        "error": {
            "code": lambda v: v in ERROR_CODES,
            "reason": _one_of(
                "no_speech", "timeout", "speech", "intent", "overflow", "disconnected", "internal"
            ),
            "message": _text,
            "sent": _flag,
        },
    }
)
LAST = frozenset({"result", "cancelled", "error"})


def remote_input_problem(value: object) -> str | None:
    if not isinstance(value, dict):
        return "is not an object"
    return _keys_problem(REMOTE_INPUT, value)


def event_problem(value: object) -> str | None:
    """Why an object Assist sent on the stream is not one of the contract's, or None."""
    if not isinstance(value, dict) or value.get("type") not in EVENTS:
        return f"unknown object {value!r}"
    problem = _keys_problem(EVENTS[value["type"]], value)
    return f"{value['type']} {problem}" if problem else None


class BadFrame(ValueError):
    """The bytes break the frame rules; the turn is cancelled and the stream closed."""


def frame(kind: int, payload: bytes) -> bytes:
    return bytes([kind]) + len(payload).to_bytes(2, "big") + payload


def json_frame(value: Mapping[str, object]) -> bytes:
    return frame(JSON, json.dumps(value, ensure_ascii=False).encode())


class Frames:
    """Splits a stream into (type, bytes or object)."""

    def __init__(self) -> None:
        self._buffer = bytearray()

    def feed(self, data: bytes) -> list[tuple[int, bytes | dict]]:
        self._buffer += data
        out: list[tuple[int, bytes | dict]] = []
        while len(self._buffer) >= HEADER:
            kind, length = self._buffer[0], int.from_bytes(self._buffer[1:HEADER], "big")
            limit = {AUDIO: MAX_AUDIO, JSON: MAX_JSON}.get(kind)
            if limit is None or length > limit or (kind == AUDIO and length % 2):
                raise BadFrame(f"a frame of type {kind} with {length} bytes")
            if len(self._buffer) < HEADER + length:
                break
            payload = bytes(self._buffer[HEADER : HEADER + length])
            del self._buffer[: HEADER + length]
            out.append((kind, payload if kind == AUDIO else _object(payload)))
        return out


def _object(payload: bytes) -> dict:
    try:
        value = json.loads(payload)
    except ValueError:
        raise BadFrame("a payload that is not JSON") from None
    if not isinstance(value, dict):
        raise BadFrame("a payload that is not a JSON object")
    return value
