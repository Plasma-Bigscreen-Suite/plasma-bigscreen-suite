"""docs/contracts.md sections 1 to 4 as data.

The kit generates its probes from these tables and the fake components validate their requests
with them, so the checks and the reference implementation cannot disagree about the tables. Where
the contract leaves a detail open, the tables say nothing about it (no maximum title length, no
integer-only ranges, no pattern for an icon name), so neither the kit nor the fakes test it. The
exceptions, where the contract asks for whole numbers, are the timer's `duration`, which only the fake
Glance checks, and `page_size` and `expires` of a card, which the kit checks too.
"""

from __future__ import annotations

import math
import re
import unicodedata
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from ipaddress import IPv4Address, IPv6Address
from types import MappingProxyType
from typing import Any
from urllib.parse import urlsplit

PROTOCOL = 1
MAX_REQUEST_BYTES = 16 * 1024  # counted in UTF-8 bytes
MAX_ID_LENGTH = 128
REMEMBERED_REPLIES = 128

ERROR_CODES = frozenset(
    {
        "invalid_request",
        "unsupported",
        "not_ready",
        "not_found",
        "busy",
        "unavailable",
        "locked",
        "untrusted",
        "timeout",
        "internal",
    }
)

# Every URL in an example starts with this origin. The kit swaps it for the origin the component
# under test was told to trust (`--trusted-origin`); a probe that needs a trusted URL is skipped
# when there is none.
EXAMPLE_ORIGIN = "https://trusted.invalid"

# Section 1, "String bounds": the same in the bridge and in every component.
MAX_URL_LENGTH = 2048
TEXT = {"min_length": 1, "max_length": 200}  # titles
MESSAGE = {"min_length": 1, "max_length": 500}  # a notification message, when present
ID_RULE = {"pattern": r"[A-Za-z0-9_.:-]+", "min_length": 1, "max_length": 128}
ICON_RULE = {"pattern": r"[A-Za-z0-9_.-]+", "min_length": 1, "max_length": 128}

KINDS = frozenset({"str", "number", "bool", "object", "list", "url", "value", "content", "params"})


@dataclass(frozen=True)
class Arg:
    name: str
    kind: str
    required: bool = False
    example: object = None
    choices: tuple[str, ...] = ()
    minimum: float | None = None
    maximum: float | None = None
    integer: bool = False  # only whole numbers
    plain: bool = False  # the text rules of a card, and for a URL those of its image
    pattern: str | None = None  # full match
    min_length: int | None = None
    max_length: int | None = None
    min_items: int | None = None
    max_items: int | None = None
    items: Arg | None = None  # the element rule of a list
    fields: tuple[Arg, ...] | None = None  # the closed key set of an object
    nullable: bool = False  # null is a valid value (it clears the setting)

    def __post_init__(self) -> None:
        if self.kind not in KINDS:
            raise ValueError(f"unknown kind {self.kind!r} for {self.name}")


@dataclass(frozen=True)
class Command:
    name: str
    args: tuple[Arg, ...] = ()
    result_keys: tuple[str, ...] = ()  # keys an ok result must have
    example: Mapping[str, object] = field(default_factory=lambda: MappingProxyType({}))
    # Codes the table allows for the example in a quiet state (no overlay, nothing running).
    example_errors: frozenset[str] = frozenset()

    def arg(self, name: str) -> Arg:
        return next(arg for arg in self.args if arg.name == name)


@dataclass(frozen=True)
class ComponentSpec:
    key: str
    bus_name: str
    path: str
    states: tuple[str, ...]
    quiet_state: str
    commands: Mapping[str, Command]
    state_keys: Mapping[str, Callable[[object], bool]]

    @property
    def interface(self) -> str:
        return self.bus_name


# --- value rules -------------------------------------------------------------------------------


def _is_number(value: object) -> bool:
    if not isinstance(value, int | float) or isinstance(value, bool):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:  # an integer no double can hold
        return False


def _is_integral(value: object) -> bool:
    """`1` and `1.0` are the same number; `True` is none."""
    return (isinstance(value, int) and not isinstance(value, bool)) or (
        isinstance(value, float) and value.is_integer()
    )


def _is_plain(text: str) -> bool:
    """No character of the Unicode category Cc and no lone surrogate."""
    return not any(unicodedata.category(c) in ("Cc", "Cs") for c in text)


def _has_control(text: str) -> bool:
    return any((ord(c) < 0x20 and c != "\n") or ord(c) == 0x7F for c in text)


def url_problem(value: object) -> str | None:
    """Section 1 string bounds and section 2 URL rules except trust: 1..2048 characters, http or
    https, a host, no user-info."""
    if not isinstance(value, str) or not 1 <= len(value) <= MAX_URL_LENGTH or _has_control(value):
        return "must be an http or https URL"
    try:
        parts = urlsplit(value)
        parts.port  # noqa: B018 - raises ValueError for a port that is not a number
    except ValueError:
        return "must be an http or https URL"
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return "must be an http or https URL"
    if parts.username is not None or parts.password is not None:
        return "must not carry a user name or password"
    return None


_LABEL = r"(?!-)[A-Za-z0-9_-]{1,63}(?<!-)"
_HOST_NAME = re.compile(rf"(?=.{{1,253}}\Z){_LABEL}(?:\.{_LABEL})*\.?")


def card_image_problem(value: object) -> str | None:
    """Section 2 "Cards", the rules of `image`, on their own: no URL library is asked."""
    if not isinstance(value, str) or not re.fullmatch(
        r"(?:[!#$&'()*+,\-./0-9:;=?@A-Z\[\]_a-z~]|%[0-9A-Fa-f]{2})+", value
    ):
        return "has a character a URL cannot have"
    parts = re.match(
        r"(?i:https?)://(?:\[([0-9A-Fa-f:.]+)\]|([A-Za-z0-9._-]+))(?::([0-9]*))?(?=[/?#]|$)", value
    )
    port = parts[3].lstrip("0") if parts and parts[3] else "80"  # none and an empty one are the default
    if parts is None or not 1 <= len(port) <= 5 or int(port) > 65535:  # no int() of a text of any length
        return "must be an http or https URL with a host, a valid port if any, and no user name"
    address, name = parts[1], parts[2]
    try:
        if address:
            IPv6Address(address)
        elif name.removesuffix(".").rpartition(".")[2].isdecimal():
            IPv4Address(name)
        elif not _HOST_NAME.fullmatch(name):
            return "has a host that is not a valid name"
    except ValueError:
        return "has a host that is not a valid IP address"
    return None


def origin(url: str) -> str:
    """Scheme, host and port of a URL, the unit `trusted_origins` lists."""
    parts = urlsplit(url)
    default = {"http": 80, "https": 443}[parts.scheme]
    port = parts.port or default
    suffix = "" if port == default else f":{port}"
    return f"{parts.scheme}://{parts.hostname}{suffix}"


def object_problem(fields: tuple[Arg, ...], value: object, where: str = "") -> str | None:
    """A closed object: every key known, every required key present, every value valid."""
    if not isinstance(value, dict):
        return f"{where or 'value'} must be an object"
    known = {arg.name for arg in fields}
    for key in value:
        if key not in known:
            shown = str(key)[:64].encode("utf-8", "replace").decode()  # a lone surrogate cannot be sent
            return f"{where}{shown} is not a known field"
    for arg in fields:
        if arg.name not in value:
            if arg.required:
                return f"{where}{arg.name} is required"
            continue
        problem = value_problem(arg, value[arg.name], where)
        if problem:
            return problem
    return None


def content_problem(value: object, where: str = "content.") -> str | None:
    if not isinstance(value, dict):
        return f"{where[:-1]} must be an object"
    kind = value.get("type")
    if kind == "card":
        return card_problem(value, where)
    if kind not in CONTENT_TYPES:
        return f"{where}type is not a known content type"
    return object_problem(CONTENT_TYPES[kind], value, where)


def value_problem(arg: Arg, value: object, where: str = "") -> str | None:
    """Why `value` breaks `arg`'s rule, or None when it is valid."""
    name = f"{where}{arg.name}"
    if value is None:
        return None if arg.nullable else f"{name} must not be null"
    kind = arg.kind
    if kind == "str":
        if not isinstance(value, str):
            return f"{name} must be a string"
        if arg.choices and value not in arg.choices:
            return f"{name} must be one of: {', '.join(arg.choices)}"
        if _has_control(value) or (arg.plain and not _is_plain(value)):
            return f"{name} must not contain control characters"
        if arg.max_length is not None and len(value) > arg.max_length:
            return f"{name} is longer than {arg.max_length} characters"
        if arg.min_length is not None and len(value) < arg.min_length:
            return f"{name} is shorter than {arg.min_length} characters"
        if arg.pattern is not None and not re.fullmatch(arg.pattern, value):
            return f"{name} does not have the required form"
        return None
    if kind == "number":
        if not _is_number(value):
            return f"{name} must be a number"
        if (arg.minimum is not None and value < arg.minimum) or (
            arg.maximum is not None and value > arg.maximum
        ):
            return f"{name} must be from {arg.minimum} to {arg.maximum}"
        return f"{name} must be a whole number" if arg.integer and value % 1 else None
    if kind == "bool":
        return None if isinstance(value, bool) else f"{name} must be true or false"
    if kind == "value":
        # A sensor value: a string of 1..64 characters or a finite number.
        if _is_number(value):
            return None
        if not isinstance(value, str) or not 1 <= len(value) <= 64 or _has_control(value):
            return f"{name} must be a string of 1 to 64 characters or a number"
        return None
    if kind == "url":
        problem = card_image_problem(value) if arg.plain else url_problem(value)
        if problem is None and arg.max_length is not None and len(value) > arg.max_length:
            problem = f"is longer than {arg.max_length} characters"
        return f"{name} {problem}" if problem else None
    if kind == "content":
        return content_problem(value, f"{name}.")
    if kind == "params":
        return None if isinstance(value, dict) else f"{name} must be an object"
    if kind == "object":
        return object_problem(arg.fields or (), value, f"{name}.")
    # list
    if not isinstance(value, list):
        return f"{name} must be a list"
    if arg.min_items is not None and len(value) < arg.min_items:
        return f"{name} needs at least {arg.min_items} entries"
    if arg.max_items is not None and len(value) > arg.max_items:
        return f"{name} takes at most {arg.max_items} entries"
    if arg.items is not None:
        for item in value:
            problem = value_problem(arg.items, item, f"{name}.")
            if problem:
                return problem
    return None


def arguments_problem(command: Command, arguments: Mapping[str, object]) -> str | None:
    """Unknown, missing or invalid arguments of one request (without `id` and `command`)."""
    return object_problem(command.args, dict(arguments))


# --- probes ------------------------------------------------------------------------------------


def _step(arg: Arg) -> float:
    bounds = [b for b in (arg.minimum, arg.maximum) if b is not None]
    return 1 if all(float(b).is_integer() for b in bounds) else 0.01


def _candidates(arg: Arg) -> list[object]:
    kind = arg.kind
    if kind == "url":
        # Scheme and user-info are probed by the Glance checks: they may also answer `untrusted`.
        out: list[object] = [1, True, [], {}, "", "not a url", EXAMPLE_ORIGIN + "/" + "a" * MAX_URL_LENGTH]
        if arg.max_length is not None:
            out.append(EXAMPLE_ORIGIN + "/" + "a" * (arg.max_length - len(EXAMPLE_ORIGIN)))
        if arg.plain:
            broken = ("\n", "\x85", "\u00e9", " ", *'"<>\\^`{|}', "%", "%4", "%zz")
            out += [f"{EXAMPLE_ORIGIN}/a{text}" for text in broken]
    elif kind == "str":
        out = [1, True, [], {}, "a\x07b", "zz not valid!", ""]
        if arg.plain:
            out += ["a\nb", "a\x85b"]
        if arg.max_length is not None:
            out.append("a" * (arg.max_length + 1))
        if arg.min_length:
            out.append("a" * (arg.min_length - 1))
    elif kind == "number":
        out = ["50", True, [], {}]
        if arg.minimum is not None:
            out.append(round(arg.minimum - _step(arg), 6))
        if arg.maximum is not None:
            out.append(round(arg.maximum + _step(arg), 6))
        if arg.integer:
            out.append(arg.minimum + 0.5)  # type: ignore[operator]
    elif kind == "bool":
        out = [1, 0, "true", []]
    elif kind == "value":
        out = [[], {}, True, "", "a" * 65]
    elif kind == "list":
        out = ["x", {}, 1]
        if arg.items is not None:
            out += [[bad] for bad in invalid_values(arg.items)]
        filler = arg.items.example if arg.items is not None else "x"
        if arg.max_items is not None:
            out.append([filler] * (arg.max_items + 1))
        if arg.min_items:
            out.append([filler] * (arg.min_items - 1))
    elif kind in ("object", "params"):
        out = [[], "x", 1, True]
        if kind == "object":
            base = dict(arg.example)  # type: ignore[call-overload]
            out.append({**base, "zz_unknown": 1})
            for sub in arg.fields or ():
                if sub.required:
                    out.append({k: v for k, v in base.items() if k != sub.name})
                out += [{**base, sub.name: bad} for bad in invalid_values(sub)]
    else:  # content
        out = [[], "x", 1, {"type": "zz_unknown", "title": "x"}, {"title": "x"}]
        for type_name, fields in CONTENT_TYPES.items():
            base = dict(CONTENT_EXAMPLES[type_name])
            out.append({**base, "zz_unknown": 1})
            for sub in fields:
                if sub.name == "type":
                    continue
                if sub.required:
                    out.append({k: v for k, v in base.items() if k != sub.name})
                out += [{**base, sub.name: bad} for bad in invalid_values(sub)]
    if not arg.nullable:
        out.append(None)
    return out


def invalid_values(arg: Arg) -> list[object]:
    """Values that break `arg`'s rule, derived from the rule (only those that really do)."""
    seen: list[object] = []
    for value in _candidates(arg):
        if value_problem(arg, value) is not None and not any(
            value == other and type(value) is type(other) for other in seen
        ):
            seen.append(value)
    return seen


def boundary_values(arg: Arg) -> list[object]:
    """Valid values at the edges of `arg`'s rule: section 1 says a component is never stricter."""
    out: list[object] = []
    if arg.kind == "str" and not arg.choices:
        for length in (arg.min_length, arg.max_length):
            if length:
                out.append("a" * length)
    elif arg.kind == "number":
        out = [b for b in (arg.minimum, arg.maximum) if b is not None]
    elif arg.kind == "url":
        out.append(EXAMPLE_ORIGIN + "/" + "a" * (MAX_URL_LENGTH - len(EXAMPLE_ORIGIN) - 1))
    return [value for value in out if value_problem(arg, value) is None]


def contains_url(value: object) -> bool:
    if isinstance(value, str):
        return value.startswith(EXAMPLE_ORIGIN)
    if isinstance(value, dict):
        return any(contains_url(v) for v in value.values())
    if isinstance(value, list):
        return any(contains_url(v) for v in value)
    return False


def with_origin(value: object, trusted: str) -> object:
    """`value` with every example URL moved to the `trusted` origin."""
    if isinstance(value, str):
        return trusted.rstrip("/") + value[len(EXAMPLE_ORIGIN) :] if contains_url(value) else value
    if isinstance(value, dict):
        return {k: with_origin(v, trusted) for k, v in value.items()}
    if isinstance(value, list):
        return [with_origin(v, trusted) for v in value]
    return value


# --- section 2: Glance -------------------------------------------------------------------------

IMAGE_URL = f"{EXAMPLE_ORIGIN}/image.jpg"
TITLE = Arg("title", "str", example="Front door", **TEXT)
SOURCE = Arg(
    "source",
    "object",
    example={"kind": "snapshot", "url": IMAGE_URL},
    fields=(
        Arg("kind", "str", required=True, choices=("hls", "mjpeg", "snapshot"), example="snapshot"),
        Arg("url", "url", required=True, example=IMAGE_URL),
    ),
)
CAMERA_FIELDS = (
    Arg("entity", "str", required=True, pattern=r"camera\.[a-z0-9_]{1,255}", example="camera.front_door"),
    TITLE,
    # Absent: the request is forwarded to Home Assistant (section 2); present: at least one.
    Arg("sources", "list", min_items=1, items=SOURCE, example=[SOURCE.example]),
    Arg("snapshot_interval", "number", minimum=1, maximum=60, example=5),
)
CAMERA_EXAMPLE = {"entity": "camera.front_door", "sources": [SOURCE.example]}
TYPE = Arg("type", "str", required=True, example="notification")
CONTENT_TYPES: Mapping[str, tuple[Arg, ...]] = MappingProxyType(
    {
        "camera": (TYPE, *CAMERA_FIELDS),
        "image": (TYPE, Arg("url", "url", required=True, example=IMAGE_URL), TITLE),
        "video": (TYPE, Arg("url", "url", required=True, example=f"{EXAMPLE_ORIGIN}/clip.mp4"), TITLE),
        "notification": (
            TYPE,
            Arg("title", "str", required=True, example="Washing machine", **TEXT),
            Arg("message", "str", example="The cycle has finished.", **MESSAGE),
            Arg("icon", "str", example="dialog-information", **ICON_RULE),
        ),
        "sensor": (
            TYPE,
            Arg("title", "str", required=True, example="Living room", **TEXT),
            Arg(
                "items",
                "list",
                required=True,
                min_items=1,
                max_items=8,
                example=[{"label": "Temperature", "value": "21.5", "unit": "°C"}],
                items=Arg(
                    "item",
                    "object",
                    example={"label": "Temperature", "value": "21.5", "unit": "°C"},
                    fields=(
                        Arg(
                            "label", "str", required=True, min_length=1, max_length=64, example="Temperature"
                        ),
                        Arg("value", "value", required=True, example="21.5"),
                        Arg("unit", "str", min_length=1, max_length=16, example="°C"),
                    ),
                ),
            ),
        ),
        "experience": (
            TYPE,
            Arg("experience", "str", required=True, example="tv-controls", **ID_RULE),
            Arg("params", "params", example={}),
        ),
    }
)
CONTENT_EXAMPLES: Mapping[str, Mapping[str, object]] = MappingProxyType(
    {
        "camera": {"type": "camera", **CAMERA_EXAMPLE},
        "image": {"type": "image", "url": IMAGE_URL},
        "video": {"type": "video", "url": f"{EXAMPLE_ORIGIN}/clip.mp4"},
        "notification": {"type": "notification", "title": "Washing machine"},
        "sensor": {"type": "sensor", "title": "Living room", "items": [{"label": "Power", "value": "2"}]},
        "experience": {"type": "experience", "experience": "tv-controls"},
    }
)

CONDITION = Arg("condition", "str", required=True, pattern=r"[a-z-]{1,32}", example="rainy")
TEMPERATURE = Arg("temperature", "number", required=True, example=14.5)
HOUR_FIELDS = (
    Arg("time", "str", required=True, pattern=r"([01][0-9]|2[0-3]):[0-5][0-9]", example="18:00"),
    CONDITION,
    TEMPERATURE,
)
HOUR_EXAMPLE = {"time": "18:00", "condition": "rainy", "temperature": 14.5}

# Built-in experiences and their params (section 2, "Experience registry").
EXPERIENCE_PARAMS: Mapping[str, tuple[Arg, ...]] = MappingProxyType(
    {
        "camera": CAMERA_FIELDS,
        "cameras": (
            Arg(
                "cameras",
                "list",
                required=True,
                min_items=2,
                max_items=6,
                example=[CAMERA_EXAMPLE, CAMERA_EXAMPLE],
                items=Arg("camera", "object", example=CAMERA_EXAMPLE, fields=CAMERA_FIELDS),
            ),
        ),
        "tv-controls": (),
        "image": (Arg("url", "url", required=True, example=IMAGE_URL), TITLE),
        "video": (Arg("url", "url", required=True, example=f"{EXAMPLE_ORIGIN}/clip.mp4"), TITLE),
        "dashboard": (Arg("url", "url", required=True, example=f"{EXAMPLE_ORIGIN}/dashboard"),),
        "timer": (
            Arg("ends_at", "number", required=True, minimum=0, maximum=253402300799, example=4102444800),
            Arg("duration", "number", required=True, minimum=1, maximum=86400, integer=True, example=600),
            Arg("label", "str", min_length=1, max_length=200, example="Pasta"),
        ),
        "weather": (
            TITLE,
            Arg(
                "current",
                "object",
                required=True,
                example={"condition": "rainy", "temperature": 14.5, "unit": "°C"},
                fields=(
                    CONDITION,
                    TEMPERATURE,
                    Arg("unit", "str", required=True, min_length=1, max_length=16, example="°C"),
                ),
            ),
            Arg(
                "hours",
                "list",
                max_items=8,
                example=[HOUR_EXAMPLE],
                items=Arg("hour", "object", example=HOUR_EXAMPLE, fields=HOUR_FIELDS),
            ),
        ),
    }
)

# Section 2, "Cards": not in CONTENT_TYPES, because the probes of `show` are sent to every Glance and
# only one that lists `cards` has them.
CARDS = "cards"  # in get_state's `features`
CARD_SELECT = "card_select"  # likewise
CARD_SCHEMA = 1
MAX_CARD_NUMBER = 1e308  # in a chart, either side of zero
MAX_CARD_BYTES = 12000  # the whole content object, as compact JSON in UTF-8
CARD_LAYOUTS = ("text", "key_value", "list", "poster_grid", "chart", "comparison", "steps")
CARD_REF = Arg(
    "ref", "str", pattern=r"[A-Za-z0-9_-]{22}", min_length=22, max_length=22, example="Zm9vYmFyYmF6cXV4MTIzNA"
)


def _text(name: str, longest: int, example: str, *, required: bool = False, shortest: int = 1) -> Arg:
    bounds = {"min_length": shortest, "max_length": longest}
    return Arg(name, "str", required=required, plain=True, example=example, **bounds)


CARD_IMAGE = Arg("image", "url", plain=True, max_length=1024, example=IMAGE_URL)
# What an item of each layout may have, and the required part of an example.
_ITEM_FIELDS: Mapping[str, tuple[Arg, ...]] = MappingProxyType(
    {
        "text": (_text("text", 600, "The harbour was built in 1880.", required=True),),
        "key_value": (
            _text("label", 64, "Upstairs", required=True),
            _text("value", 120, "21.5", required=True),
            _text("unit", 16, "°C"),
        ),
        "list": (
            _text("label", 120, "Bread", required=True),
            _text("detail", 160, "Two loaves"),
            CARD_REF,
        ),
        "poster_grid": (
            _text("label", 120, "Dune", required=True),
            _text("detail", 80, "2021"),
            CARD_IMAGE,
            CARD_REF,
        ),
        "chart": (
            _text("label", 32, "Monday", required=True),
            Arg(
                "value",
                "number",
                required=True,
                minimum=-MAX_CARD_NUMBER,
                maximum=MAX_CARD_NUMBER,
                example=3.5,
            ),
        ),
        "comparison": (
            _text("label", 64, "Target", required=True),
            Arg(
                "values",
                "list",
                required=True,
                min_items=2,
                max_items=4,
                example=["21", "19"],
                items=_text("value", 64, "21", shortest=0),
            ),
        ),
        "steps": (
            _text("text", 400, "Boil the water.", required=True),
            _text("detail", 160, "About five minutes"),
        ),
    }
)
CARD_ITEMS: Mapping[str, Arg] = MappingProxyType(
    {
        layout: Arg(
            "item", "object", fields=fields, example={arg.name: arg.example for arg in fields if arg.required}
        )
        for layout, fields in _ITEM_FIELDS.items()
    }
)
CARD_ACTION = Arg(
    "action",
    "object",
    example={"label": "Play", "ref": CARD_REF.example},
    fields=(_text("label", 40, "Play", required=True), replace(CARD_REF, required=True)),
)
CARD_COMMON = (
    TYPE,
    Arg("schema", "number", required=True, minimum=CARD_SCHEMA, maximum=CARD_SCHEMA, example=CARD_SCHEMA),
    Arg("layout", "str", required=True, choices=CARD_LAYOUTS, example="text"),
    _text("title", 200, "Answer", required=True),
    _text("summary", 500, "In short"),
    Arg("state", "str", choices=("ready", "empty", "offline", "error"), example="ready"),
    Arg("page_size", "number", minimum=1, maximum=8, integer=True, example=6),
    Arg("expires", "number", minimum=5, maximum=3600, integer=True, example=300),
    Arg("actions", "list", max_items=4, items=CARD_ACTION, example=[CARD_ACTION.example]),
)
CARD_OWN: Mapping[str, tuple[Arg, ...]] = MappingProxyType(
    {
        "chart": (_text("unit", 16, "kWh"),),
        "comparison": (
            Arg(
                "columns",
                "list",
                required=True,
                min_items=2,
                max_items=4,
                items=_text("column", 64, "Upstairs"),
                example=["Upstairs", "Downstairs"],
            ),
        ),
    }
)


def card_fields(layout: str) -> tuple[Arg, ...]:
    """The closed key set of a card with this layout."""
    item = CARD_ITEMS[layout]
    limit = 12 if layout in ("poster_grid", "comparison") else 24
    items = Arg("items", "list", max_items=limit, items=item, example=[item.example])
    return (*CARD_COMMON, items, *CARD_OWN.get(layout, ()))


CARD_EXAMPLES: Mapping[str, Mapping[str, object]] = MappingProxyType(
    {
        layout: {
            "type": "card",
            "schema": CARD_SCHEMA,
            "layout": layout,
            "title": "Contract card",
            "items": [CARD_ITEMS[layout].example],
            **{arg.name: arg.example for arg in CARD_OWN.get(layout, ()) if arg.required},
        }
        for layout in CARD_LAYOUTS
    }
)


def card_unsupported(card: Mapping[str, Any], offered: Sequence[str] = CARD_LAYOUTS) -> str | None:
    """Why a card is `unsupported`: a well-formed schema or layout that is not `offered`."""
    schema, layout = card.get("schema"), card.get("layout")
    if not _is_integral(schema):
        return None
    if schema != CARD_SCHEMA:
        return f"schema must be {CARD_SCHEMA}"
    if isinstance(layout, str) and layout not in offered and re.fullmatch(r"[a-z0-9_]{1,64}", layout):
        return f"layout must be one of: {', '.join(offered)}"
    return None


def card_refs(card: Mapping[str, Any]) -> tuple[str, ...]:
    """The refs of a valid card in focus order."""
    return tuple(e["ref"] for e in (*card.get("items", ()), *card.get("actions", ())) if "ref" in e)


def card_problem(card: dict[str, Any], where: str = "content.") -> str | None:
    """Why a card is `invalid_request`. One that is `unsupported` is not judged further."""
    if card_unsupported(card):
        return None
    layout = card.get("layout")
    if layout not in CARD_LAYOUTS:
        return f"{where}layout must be one of: {', '.join(CARD_LAYOUTS)}"
    if card_bytes(card) > MAX_CARD_BYTES:
        return f"{where[:-1]} is larger than {MAX_CARD_BYTES} bytes"
    problem = object_problem(card_fields(layout), card, where)
    if problem:
        return problem
    items = card.get("items", [])
    if card.get("state", "ready") == "ready":
        if not items:
            return f"{where}items needs at least one item"
    elif items:
        return f"{where}items: a card that is not ready has no items"
    elif "summary" not in card:
        return f"{where}summary is required in a card that is not ready"
    if layout == "comparison" and any(len(item["values"]) != len(card["columns"]) for item in items):
        return f"{where}items needs as many values as columns in every item"
    if card_refs(card) and "expires" not in card:
        return f"{where}expires is required with a ref"
    return None


def card_bytes(card: Mapping[str, object]) -> int:
    """The size of a card as section 2 counts it: compact JSON, and a number by its value, not its
    spelling. It takes whatever JSON can hold, of any depth, and never raises."""
    size, left = 0, [card]
    while left:
        value: Any = left.pop()
        if isinstance(value, str):
            size += 2 + len(value.encode("utf-8", "surrogatepass")) + value.count('"') + value.count("\\")
        elif value is None or isinstance(value, bool):
            size += 5 if value is False else 4
        elif isinstance(value, int | float):
            exact = _is_integral(value) and abs(value) < 2**53
            size += len(str(int(value))) if exact else 24
        else:  # the brackets, the commas and, in an object, the colons
            size += 2 + max(0, len(value) - 1)
            if isinstance(value, dict):
                size += len(value)
                left += value.values()
            left += value
    return size


def _longest(arg: Arg) -> object:
    """The value of a card field at its upper bound."""
    if arg.kind == "url":
        return EXAMPLE_ORIGIN + "/" + "a" * (arg.max_length - len(EXAMPLE_ORIGIN) - 1)  # type: ignore[operator]
    if arg.kind == "number":
        return arg.maximum
    if arg.kind == "list":
        return [_longest(arg.items)] * arg.max_items  # type: ignore[arg-type, operator]
    if arg.kind == "object":
        return {sub.name: _longest(sub) for sub in arg.fields or ()}
    if arg.pattern or arg.choices:
        return arg.example
    return "a" * arg.max_length  # type: ignore[operator]


def full_card(layout: str) -> dict[str, Any]:
    """A card with every field at its upper bound. Only the first item is (the size rule); the others
    are as short as they can be. No Glance trusts the origin of its image."""
    card = {arg.name: _longest(arg) for arg in card_fields(layout) if arg.name not in ("type", "items")}
    fields = CARD_ITEMS[layout].fields or ()
    shortest: dict[str, object] = {arg.name: "a" for arg in fields if arg.required}
    if layout == "chart":
        shortest["value"] = -MAX_CARD_NUMBER
    if layout == "comparison":
        shortest["values"] = [""] * 4
    count = next(arg.max_items for arg in card_fields(layout) if arg.name == "items")
    items = [_longest(CARD_ITEMS[layout]), *[shortest] * (count - 1)]  # type: ignore[operator]
    return {**card, "type": "card", "layout": layout, "items": items}


def card_of_size(size: int, **extra: object) -> dict[str, object]:
    """A card of exactly `size` bytes (about 12000), with every text inside its character bound."""
    # Three bytes a character, and two for each that is escaped.
    row = {"label": "\u6f22" * 120, "detail": "\u6f22" * 38 + '"\\'}
    card = {**CARD_EXAMPLES["list"], "items": [row] * 23, "summary": "", **extra}
    return {**card, "summary": "s" * (size - card_bytes(card))}


PRESENTATIONS = ("passive", "interactive", "fullscreen")
OVERLAY_ID = Arg("overlay_id", "str", example="o-1", **ID_RULE)
# The arguments of the request `select` (section 6).
SELECT_ARGS = (replace(OVERLAY_ID, required=True), replace(CARD_REF, required=True))
GLANCE_COMMANDS = (
    Command(
        "show",
        args=(
            Arg("content", "content", required=True, example=CONTENT_EXAMPLES["notification"]),
            Arg("presentation", "str", choices=PRESENTATIONS, example="passive"),
            Arg(
                "position",
                "str",
                choices=("top_right", "top_left", "bottom_right", "bottom_left", "center"),
                example="top_right",
            ),
            Arg("width", "number", minimum=0.10, maximum=1.0, example=0.28),
            Arg("aspect", "str", choices=("16:9", "4:3", "1:1", "auto"), example="16:9"),
            Arg("margin", "number", minimum=0, maximum=400, example=48),
            Arg("radius", "number", minimum=0, maximum=64, example=16),
            Arg("opacity", "number", minimum=0.2, maximum=1.0, example=1.0),
            Arg("duration", "number", minimum=0, maximum=3600, example=30),
            Arg("priority", "number", minimum=0, maximum=100, example=50),
            Arg("muted", "bool", example=True),
            Arg("pause_media", "bool", example=False),
            Arg("expandable", "bool", example=True),
            Arg("animation", "str", choices=("fade", "slide", "none"), example="fade"),
            Arg("key", "str", pattern=r"[a-z0-9_.-]+", max_length=64, example="doorbell"),
        ),
        result_keys=("overlay_id",),
        example=MappingProxyType({"content": {"type": "notification", "title": "Contract check"}}),
    ),
    Command(
        "open",
        args=(
            Arg("experience", "str", required=True, example="tv-controls", **ID_RULE),
            Arg("params", "params", example={}),
            Arg("presentation", "str", choices=PRESENTATIONS, example="fullscreen"),
            Arg("pause_media", "bool", example=False),
        ),
        result_keys=("overlay_id",),
        example=MappingProxyType({"experience": "tv-controls"}),
    ),
    Command("expand", args=(OVERLAY_ID,), example_errors=frozenset({"not_found"})),
    Command("minimize", args=(OVERLAY_ID,), example_errors=frozenset({"not_found"})),
    Command(
        "dismiss",
        args=(OVERLAY_ID, Arg("all", "bool", example=True)),
        example_errors=frozenset({"not_found"}),
    ),
    Command("toggle", example_errors=frozenset({"not_found"})),
    Command("get_state"),
)

ACTIVE_KEYS = (
    "overlay_id",
    "key",
    "content_type",
    "presentation",
    "title",
    "priority",
    "expandable",
    "expires_at",
)


def _str_or_none(value: object) -> bool:
    return value is None or isinstance(value, str)


def _bool(value: object) -> bool:
    return isinstance(value, bool)


def _count(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _keys(value: object, keys: tuple[str, ...]) -> bool:
    return isinstance(value, dict) and all(key in value for key in keys)


def _active(value: object) -> bool:
    return value is None or (
        _keys(value, ACTIVE_KEYS)
        and isinstance(value["overlay_id"], str)  # type: ignore[index]
        and value["presentation"] in PRESENTATIONS  # type: ignore[index]
        and (value["expires_at"] is None or _is_number(value["expires_at"]))  # type: ignore[index]
    )


def _experiences(value: object) -> bool:
    return isinstance(value, list) and all(
        _keys(item, ("id", "presentations", "params")) and isinstance(item["id"], str) for item in value
    )


GLANCE = ComponentSpec(
    key="glance",
    bus_name="org.bigscreen.Glance",
    path="/org/bigscreen/Glance",
    states=("idle", "passive", "interactive", "fullscreen"),
    quiet_state="idle",
    commands=MappingProxyType({c.name: c for c in GLANCE_COMMANDS}),
    state_keys=MappingProxyType(
        {
            "active": _active,
            "queued": _count,
            "experience": _str_or_none,
            "experiences": _experiences,
            "interruption": _bool,
        }
    ),
)

# --- section 3: Ambient ------------------------------------------------------------------------

ALBUM_ID = "5f0c7a3e-2b1d-4c6e-9a8f-1e2d3c4b5a69"
DATE = r"\d{4}-\d{2}-\d{2}"
STYLES = ("kenburns", "pan", "crossfade", "still")
CONFIGURE_ARGS = (
    Arg("enabled", "bool", example=True),
    Arg("source", "str", choices=("scenic", "immich"), example="scenic"),
    Arg("collection", "str", example="all", **ID_RULE),
    Arg("style", "str", choices=STYLES, example="kenburns"),
    Arg("interval", "number", minimum=5, maximum=3600, example=60),
    Arg("show_clock", "bool", example=True),
    Arg("show_date", "bool", example=True),
    Arg("show_music", "bool", example=True),
    Arg("idle_timeout", "number", minimum=30, maximum=86400, example=600),
    Arg(
        "albums",
        "list",
        max_items=50,
        items=Arg("id", "str", example=ALBUM_ID, **ID_RULE),
        example=[ALBUM_ID],
    ),
    Arg(
        "people",
        "list",
        max_items=20,
        items=Arg("id", "str", example=ALBUM_ID, **ID_RULE),
        example=[ALBUM_ID],
    ),
    Arg("people_match", "str", choices=("any", "all"), example="any"),
    Arg("favorites", "bool", example=False),
    Arg(
        "tags", "list", max_items=20, items=Arg("id", "str", example=ALBUM_ID, **ID_RULE), example=[ALBUM_ID]
    ),
    # The contract says "ISO dates"; null (no limit) is how a date is cleared.
    Arg("taken_after", "str", pattern=DATE, nullable=True, example="2020-01-01"),
    Arg("taken_before", "str", pattern=DATE, nullable=True, example="2030-12-31"),
    Arg("media", "str", choices=("photos", "videos", "both"), example="both"),
    Arg("motion", "str", choices=("full", "reduced", "none"), example="full"),
    Arg("cache_limit_mb", "number", minimum=64, maximum=65536, example=2048),
    Arg("paused_video_timeout", "number", minimum=0, maximum=86400, example=600),
    Arg("expose_photo_details", "bool", example=False),
    Arg("overscan", "number", minimum=0, maximum=10, example=0),
)
AMBIENT_COMMANDS = (
    Command("start", args=(Arg("reason", "str", pattern=r"[a-z_]{1,32}", example="contract_check"),)),
    Command("stop"),
    Command("next", example_errors=frozenset({"not_ready"})),
    Command(
        "configure",
        args=CONFIGURE_ARGS,
        result_keys=("interval",),
        example=MappingProxyType({"interval": 60}),
    ),
    Command("get_state"),
)
IMMICH_KEYS = ("configured", "connected", "albums", "people", "people_match", "favorites")


def _immich(value: object) -> bool:
    return (
        isinstance(value, dict)
        and set(value) <= set(IMMICH_KEYS)
        and _bool(value.get("configured"))
        and _bool(value.get("connected"))
    )


def _current(value: object) -> bool:
    return value is None or (
        _keys(value, ("title", "region", "attribution", "kind")) and value["kind"] in ("image", "video")  # type: ignore[index]
    )


def _collections(value: object) -> bool:
    return isinstance(value, list) and all(
        _keys(item, ("id", "name")) and isinstance(item["id"], str) for item in value
    )


AMBIENT = ComponentSpec(
    key="ambient",
    bus_name="org.bigscreen.Ambient",
    path="/org/bigscreen/Ambient",
    states=("idle", "active"),
    quiet_state="idle",
    commands=MappingProxyType({c.name: c for c in AMBIENT_COMMANDS}),
    state_keys=MappingProxyType(
        {
            "enabled": _bool,
            "source": lambda v: v in ("scenic", "immich"),
            "collection": _str_or_none,
            "collections": _collections,
            "style": lambda v: v in STYLES,
            "interval": _is_number,
            "show_clock": _bool,
            "show_date": _bool,
            "show_music": _bool,
            "idle_timeout": _is_number,
            "immich": _immich,
            "current": _current,
        }
    ),
)

# --- section 4: Assist -------------------------------------------------------------------------

WAKE_MODES = ("local", "home_assistant", "off")
ASSIST_COMMANDS = (
    Command(
        "activate",
        args=(Arg("source", "str", choices=("remote", "wake_word", "home_assistant", "cli"), example="cli"),),
        example_errors=frozenset({"unavailable"}),
    ),
    Command("cancel"),
    Command(
        "set_wake_word",
        args=(
            Arg("enabled", "bool", required=True, example=False),
            Arg("mode", "str", choices=WAKE_MODES, example="local"),
        ),
        result_keys=("enabled", "mode", "phrases"),
        example=MappingProxyType({"enabled": False}),
    ),
    Command(
        "set_muted",
        args=(Arg("muted", "bool", required=True, example=False),),
        result_keys=("muted",),
        example=MappingProxyType({"muted": False}),
    ),
    Command("get_state"),
)


def _wake_word(value: object) -> bool:
    return (
        _keys(value, ("enabled", "mode", "phrases"))
        and _bool(value["enabled"])  # type: ignore[index]
        and value["mode"] in WAKE_MODES  # type: ignore[index]
        and isinstance(value["phrases"], list)  # type: ignore[index]
    )


def _pair(*keys: str) -> Callable[[object], bool]:
    return lambda value: _keys(value, keys) and all(_bool(value[k]) for k in keys)  # type: ignore[index]


ASSIST = ComponentSpec(
    key="assist",
    bus_name="org.bigscreen.Assist",
    path="/org/bigscreen/Assist",
    states=("idle", "wake", "listening", "processing", "responding", "executing", "error"),
    quiet_state="idle",
    commands=MappingProxyType({c.name: c for c in ASSIST_COMMANDS}),
    state_keys=MappingProxyType(
        {
            "wake_word": _wake_word,
            "microphone": _pair("available", "muted"),
            "home_assistant": _pair("configured", "connected"),
            "pipeline": _str_or_none,
            "conversation": _bool,
            "partial_transcription": _bool,
            "last_outcome": lambda v: v in (None, "done", "cancelled", "error"),
        }
    ),
)

SPECS: Mapping[str, ComponentSpec] = MappingProxyType({s.key: s for s in (GLANCE, AMBIENT, ASSIST)})
# In get_state's `features`: the component follows "Who takes the sound" (section 5).
SOUND_TAKEOVER = "sound_takeover"

BASE_STATE_KEYS = ("protocol", "component", "version", "ready", "state", "capabilities")
