import json
import re
from pathlib import Path

import pytest

from bigscreen_contract import spec
from bigscreen_contract.spec import Arg

ROOT = Path(__file__).resolve().parents[2]
CONTRACTS = (ROOT / "docs" / "contracts.md").read_text(encoding="utf-8")


def all_args():
    seen = []

    def walk(arg):
        seen.append(arg)
        for sub in arg.fields or ():
            walk(sub)
        if arg.items is not None:
            walk(arg.items)

    for component in spec.SPECS.values():
        for command in component.commands.values():
            for arg in command.args:
                walk(arg)
    cards = [spec.card_fields(layout) for layout in spec.CARD_LAYOUTS]
    for fields in (*spec.CONTENT_TYPES.values(), *spec.EXPERIENCE_PARAMS.values(), *cards):
        for arg in fields:
            walk(arg)
    return seen


def test_error_codes_are_the_ten_of_section_1():
    section = CONTRACTS.split("Error codes (closed list):")[1].split("Rules for every component")[0]
    assert set(re.findall(r"^\| `([a-z_]+)` \|", section, re.M)) == spec.ERROR_CODES
    assert len(spec.ERROR_CODES) == 10


def test_limits_of_section_1():
    assert spec.PROTOCOL == 1
    assert spec.MAX_REQUEST_BYTES == 16384
    assert spec.MAX_ID_LENGTH == 128
    assert spec.REMEMBERED_REPLIES == 128


def test_bus_names_and_paths():
    for key, name in (("glance", "Glance"), ("ambient", "Ambient"), ("assist", "Assist")):
        component = spec.SPECS[key]
        assert component.bus_name == component.interface == f"org.bigscreen.{name}"
        assert component.path == f"/org/bigscreen/{name}"
        assert f"| `org.bigscreen.{name}` | `/org/bigscreen/{name}` |" in CONTRACTS


def test_states_per_component():
    assert spec.GLANCE.states == ("idle", "passive", "interactive", "fullscreen")
    assert spec.AMBIENT.states == ("idle", "active")
    assert spec.ASSIST.states == (
        "idle",
        "wake",
        "listening",
        "processing",
        "responding",
        "executing",
        "error",
    )
    assert all(s.quiet_state == "idle" for s in spec.SPECS.values())


def test_every_command_of_sections_2_to_4_is_listed():
    assert set(spec.GLANCE.commands) == {
        "show",
        "open",
        "expand",
        "minimize",
        "dismiss",
        "toggle",
        "get_state",
    }
    assert set(spec.AMBIENT.commands) == {"start", "stop", "next", "configure", "get_state"}
    assert set(spec.ASSIST.commands) == {"activate", "cancel", "set_wake_word", "set_muted", "get_state"}


def commands_in_section(title):
    section = CONTRACTS.split(f"## {title}")[1].split("\n## ")[0]
    tables = re.findall(r"^\| Command \|.*\n((?:\|.*\n)+)", section, re.M)
    return {name for table in tables for name in re.findall(r"^\| `([a-z_]+)` \|", table, re.M)}


def test_contracts_file_still_lists_these_commands():
    assert commands_in_section("2. Glance") == set(spec.GLANCE.commands)
    assert commands_in_section("3. Ambient") == set(spec.AMBIENT.commands)
    assert commands_in_section("4. Assist") == set(spec.ASSIST.commands)


def test_configure_keys_match_the_contract():
    section = CONTRACTS.split("## 3. Ambient")[1].split("## 4.")[0]
    named = set(re.findall(r"`([a-z_]+)`", section.split("| `configure` |")[1]))
    for arg in spec.AMBIENT.commands["configure"].args:
        assert arg.name in named


@pytest.mark.parametrize("arg", all_args(), ids=lambda a: a.name)
def test_every_arg_has_a_valid_example(arg):
    assert spec.value_problem(arg, arg.example) is None


@pytest.mark.parametrize("arg", all_args(), ids=lambda a: a.name)
def test_invalid_values_never_contains_a_valid_value(arg):
    values = spec.invalid_values(arg)
    assert values
    for value in values:
        assert spec.value_problem(arg, value) is not None, value


def test_command_examples_are_valid():
    for component in spec.SPECS.values():
        for command in component.commands.values():
            assert spec.arguments_problem(command, command.example) is None
            assert command.example_errors <= spec.ERROR_CODES


def test_invalid_values_for_a_ranged_number():
    priority = spec.GLANCE.commands["show"].arg("priority")
    values = spec.invalid_values(priority)
    for expected in (-1, 101, "50", True, None):
        assert any(v == expected and type(v) is type(expected) for v in values)
    width = spec.GLANCE.commands["show"].arg("width")
    assert 0.09 in spec.invalid_values(width) and 1.01 in spec.invalid_values(width)


def test_invalid_values_of_text():
    key = spec.GLANCE.commands["show"].arg("key")
    values = spec.invalid_values(key)
    assert "a" * 65 in values and "" in values and "a\x07b" in values
    message = spec.CONTENT_TYPES["notification"][2]
    assert "a" * 501 in spec.invalid_values(message) and "" in spec.invalid_values(message)
    assert spec.boundary_values(message) == ["a", "a" * 500]
    assert spec.value_problem(message, "two\nlines") is None


def test_sensor_values_are_short_strings_or_finite_numbers():
    value = spec.CONTENT_TYPES["sensor"][2].items.fields[1]
    for good in ("on", 21.5, 0, "a" * 64):
        assert spec.value_problem(value, good) is None
    for bad in (True, "", "a" * 65, float("nan"), [], {}):
        assert spec.value_problem(value, bad) is not None


def test_string_bounds_of_section_1():
    show = spec.GLANCE.commands["show"]
    assert spec.value_problem(show.arg("content"), {"type": "notification", "title": "a" * 200}) is None
    assert spec.value_problem(show.arg("content"), {"type": "notification", "title": "a" * 201})
    entity = spec.CAMERA_FIELDS[0]
    assert spec.value_problem(entity, "camera." + "a" * 255) is None
    assert spec.value_problem(entity, "camera." + "a" * 256)
    collection = spec.AMBIENT.commands["configure"].arg("collection")
    assert spec.value_problem(collection, "Album:2024_x.y-z") is None
    assert spec.value_problem(collection, "a b")
    assert spec.url_problem("https://h/" + "a" * 2038) is None
    assert spec.url_problem("https://h/" + "a" * 2039)


def test_boundary_values_are_valid():
    show = spec.GLANCE.commands["show"]
    assert spec.boundary_values(show.arg("priority")) == [0, 100]
    assert spec.boundary_values(show.arg("key")) == ["a" * 64]
    assert spec.boundary_values(show.arg("presentation")) == []
    assert spec.boundary_values(show.arg("muted")) == []
    url = spec.boundary_values(spec.CONTENT_TYPES["image"][1])
    assert len(url[0]) == 2048 and spec.contains_url(url[0])
    assert spec.boundary_values(spec.TITLE) == ["a", "a" * 200]


def test_nullable_dates_accept_null():
    after = spec.AMBIENT.commands["configure"].arg("taken_after")
    assert spec.value_problem(after, None) is None
    assert None not in spec.invalid_values(after)


def test_content_types_are_the_six_of_section_2():
    assert set(spec.CONTENT_TYPES) == {"camera", "image", "video", "notification", "sensor", "experience"}
    section = CONTRACTS.split("`content` objects")[1].split("URL rules")[0]
    assert set(re.findall(r"^\| `([a-z]+)` \|", section, re.M)) - {"type"} == set(spec.CONTENT_TYPES)
    for name, example in spec.CONTENT_EXAMPLES.items():
        assert spec.content_problem(example) is None, name


def test_content_rules():
    assert spec.content_problem([]) == "content must be an object"
    assert "type" in spec.content_problem({"type": "zz"})
    assert "zz is not a known field" in spec.content_problem(
        {"type": "image", "url": spec.IMAGE_URL, "zz": 1}
    )
    camera = {"type": "camera", "entity": "camera.door"}
    assert spec.content_problem(camera) is None  # forwarded to Home Assistant
    assert "sources" in spec.content_problem({**camera, "sources": []})
    sensor = spec.CONTENT_EXAMPLES["sensor"]
    assert "items" in spec.content_problem({**sensor, "items": [{"label": "x", "value": "1"}] * 9})


CARD_SECTION = CONTRACTS.split("### Cards")[1].split("\n## ")[0]


def card(layout="text", **changes):
    return {**spec.CARD_EXAMPLES[layout], **changes}


def test_the_card_tables_of_section_2():
    keys = CARD_SECTION.split("| Key |")[1].split("\n\n")[0]
    named = set(re.findall(r"^\| `([a-z_]+)` \|", keys, re.M))
    assert named == {arg.name for layout in spec.CARD_LAYOUTS for arg in spec.card_fields(layout)}
    items = CARD_SECTION.split("| Layout |")[1].split("`image` follows")[0]
    assert set(re.findall(r"^\| `([a-z_]+)` \|", items, re.M)) == set(spec.CARD_LAYOUTS)
    assert f"at most {spec.MAX_CARD_BYTES} bytes" in CARD_SECTION


@pytest.mark.parametrize("layout", spec.CARD_LAYOUTS)
def test_every_layout_has_a_valid_example(layout):
    assert spec.content_problem(card(layout)) is None
    assert "zz is not a known field" in spec.content_problem(card(layout, zz=1))


@pytest.mark.parametrize(
    "value, text",
    [
        (card(title="a" * 201), "title"),
        (card(summary="a" * 501), "summary"),
        ({**card(), "layout": "Not a name"}, "layout"),
        ({**card(), "layout": ["text"]}, "layout"),
        (card(schema="1"), "schema"),
        (card(schema=True), "schema"),
        (card(schema=1.5), "schema"),
        ({**card(schema="1"), "layout": "table"}, "layout"),
        ({k: v for k, v in card().items() if k != "layout"}, "layout"),
        ({k: v for k, v in card().items() if k != "schema"}, "schema is required"),
        (card("list", items=[{"label": "x"}] * 25), "at most 24"),
        (card("poster_grid", items=[{"label": "x"}] * 13), "at most 12"),
        (card(page_size=0), "page_size"),
        (card(page_size=9), "page_size"),
        (card(page_size=1.5), "whole number"),
        (card(expires=4), "expires"),
        (card(expires=3601), "expires"),
        (card(actions=[{"label": "x", "ref": "a" * 22}] * 5, expires=60), "at most 4"),
        (card(actions=[{"label": "x", "ref": "a" * 21}], expires=60), "ref"),
        (card(actions=[{"label": "x", "ref": "a" * 22}]), "expires is required"),
        (card("list", items=[{"label": "x", "ref": "a" * 22}]), "expires is required"),
        (card("comparison", items=[{"label": "x", "values": ["1", "2", "3"]}]), "as many values"),
        (card(columns=["a", "b"]), "columns is not a known field"),
        (card(unit="W"), "unit is not a known field"),
        (card("chart", items=[{"label": "x", "value": True}]), "value"),
        (card("chart", items=[{"label": "x", "value": float("nan")}]), "value"),
        (card("poster_grid", items=[{"label": "x", "image": "https://h/" + "a" * 1015}]), "1024"),
        (card("poster_grid", items=[{"label": "x", "image": "ftp://h/x"}]), "http"),
        ({**card(schema=True), "layout": "table"}, "layout"),
        (card(title="two\nlines"), "title"),
        (card(title="a\x85b"), "title"),
        (card(title="a\x7fb"), "title"),
        (card(title="\ud800"), "title"),
        (card(items=[{"text": "two\nlines"}]), "text"),
        (card("comparison", columns=["a", "b\n"]), "column"),
        (card("poster_grid", items=[{"label": "x", "image": "https://h/a\nb"}]), "image"),
        (card("poster_grid", items=[{"label": "x", "image": "https://h/\ud800"}]), "image"),
        (card("poster_grid", items=[{"label": "x", "image": "https://h:99999/x"}]), "image"),
        (card("chart", items=[{"label": "x", "value": 1.1e308}]), "value"),
        (card("chart", items=[{"label": "x", "value": 10**400}]), "value"),
        (card(page_size=10**400), "page_size"),
        (card(items=[]), "at least one item"),
        ({k: v for k, v in card().items() if k != "items"}, "at least one item"),
        (card(state="empty", summary="None"), "no items"),
        (card(state="offline", items=[]), "summary is required"),
    ],
)
def test_card_rules(value, text):
    assert text in spec.content_problem(value)


def test_cards_the_rules_allow():
    ref = "aZ09_-" + "a" * 16
    for good in (
        card(state="empty", items=[], summary="No active alerts"),
        card("list", items=[{"label": "x", "ref": ref}], expires=5, page_size=8),
        card("poster_grid", items=[{"label": "x", "image": "https://elsewhere.invalid/a.jpg"}]),
        card("comparison", columns=["a", "b", "c"], items=[{"label": "x", "values": ["", "2", "3"]}]),
        card("chart", unit="W"),
        card("chart", items=[{"label": "x", "value": -1e308}]),
        card("poster_grid", items=[{"label": "x", "image": "https://h?u=a@b"}]),
        card(schema=1.0, page_size=6.0, expires=60.0),
    ):
        assert spec.content_problem(good) is None


@pytest.mark.parametrize(
    "url",
    [
        "https://h",
        "http://h.example_1-a:1/x",
        "HTTPS://h:65535?u=a@b",
        "https://[2001:db8::1]:8123/a%20b",
        "https://h/!#$&'()*+,-./09:;=?@AZ[]_az~%2f",
        "https://h:/x",
        "https://h:",
        "https://h:00080/x",
        "https://h:" + "0" * 900 + "80/x",
        "https://_h-1.example./x",
        "https://1.example.2a/x",
        "https://192.168.1.2:8123/x",
        "https://" + "a" * 63 + ".b/x",
        "https://" + "a." * 126 + "b/x",
    ],
)
def test_images_the_rules_allow(url):
    assert spec.card_image_problem(url) is None


@pytest.mark.parametrize(
    "url",
    [
        1,
        "",
        "x",
        "ftp://h/x",
        "https:/h/x",
        "https:///x",
        "https://@h/x",
        "https://u:p@h/x",
        "https://:80/x",
        "https://h:0/x",
        "https://h:1:2/x",
        "https://h:000/x",
        "https://h:100000/x",
        "https://h:" + "9" * 5000 + "/x",
        "https://h:65536/x",
        "https://h:x/",
        "https://a%20b/x",
        "https://[1:2]/x",
        "https://[h]/x",
        "https://[]/x",
        "https://[1.2.3.4]/x",
        "https://[fe80::1%25eth0]/x",
        "https://[::1]x/x",
        "https://192.168.1.999/x",
        "https://192.168.1/x",
        "https://1.2.3.4./x",
        "https://name.7/x",
        "https://-h/x",
        "https://h-/x",
        "https://a.-h/x",
        "https://a..b/x",
        "https://.h/x",
        "https://h../x",
        "https://./x",
        "https://" + "a" * 64 + "/x",
        "https://" + "a." * 126 + "bc/x",
        "https://h/%",
        "https://h/%4",
        "https://h/%zz",
        "https://h/\u00e9",
        "https://h/x\n",
        *[f"https://h/a{c}b" for c in ' "<>\\^`{|}\t\x7f'],
    ],
)
def test_images_the_rules_refuse(url):
    assert spec.card_image_problem(url) is not None


def test_an_unknown_key_is_named_in_text_that_can_be_sent():
    problem = spec.content_problem(card(**{"a\ud800b": 1}))
    assert "is not a known field" in problem and problem.encode("utf-8")


def test_card_text_counts_code_points():
    assert spec.content_problem(card("list", items=[{"label": "\U0001f600" * 120}])) is None
    assert "label" in spec.content_problem(card("list", items=[{"label": "\U0001f600" * 121}]))


def test_a_card_is_measured_in_bytes():
    for size in (spec.MAX_CARD_BYTES, spec.MAX_CARD_BYTES + 1):
        sized = spec.card_of_size(size)
        assert len(json.dumps(sized, separators=(",", ":"), ensure_ascii=False).encode()) == size
        assert (spec.content_problem(sized) is None) == (size == spec.MAX_CARD_BYTES)
    assert "12000 bytes" in spec.content_problem(sized)


@pytest.mark.parametrize(
    "value, size",
    [
        (1, 1),
        (1.0, 1),
        (-60.0, 3),
        (0, 1),
        (-0.0, 1),
        (1e3, 4),
        (2**53 - 1, 16),
        (1 - 2**53, 17),
        (2**53, 24),
        (-(2.0**53), 24),
        (0.5, 24),
        (1e308, 24),
        (10**5000, 24),
        (float("inf"), 24),
        (True, 4),
        (False, 5),
        (None, 4),
        ("", 2),
        ('a"\\', 7),
        ("\u00e9\u6f22\U0001f600", 11),
        ("\ud800", 5),
        ([], 2),
        ([1, 2.0], 5),
        ({}, 2),
        ({"\u00e9": 1.0, "b": [None]}, 19),
    ],
    ids=lambda value: "",  # a number this long has no text
)
def test_the_measure_of_a_card(value, size):
    assert spec.card_bytes({"k": value}) == len('{"k":}') + size


def test_measuring_a_card_never_raises():
    nested = []
    for _ in range(100_000):
        nested = [nested]
    assert "larger than" in spec.content_problem(card(title=nested))
    assert "value" in spec.content_problem(card("chart", items=[{"label": "x", "value": 10**5000}]))


@pytest.mark.parametrize("layout", spec.CARD_LAYOUTS)
def test_a_full_card_is_valid_and_has_every_field(layout):
    full = spec.full_card(layout)
    assert spec.content_problem(full) is None
    assert set(full) == {arg.name for arg in spec.card_fields(layout)}
    first, *rest = full["items"]
    assert set(first) == {arg.name for arg in spec.CARD_ITEMS[layout].fields}
    assert len(full["items"]) == (12 if layout in ("poster_grid", "comparison") else 24)
    assert len(full["actions"]) == 4 and all(set(item) <= set(first) for item in rest)


@pytest.mark.parametrize(
    "changes, name",
    [
        ({"schema": 2, "later": 1}, "schema"),
        ({"schema": 0}, "schema"),
        ({"schema": 2.0}, "schema"),
        ({"schema": 10**400}, "schema"),
        ({"layout": "table", "title": "a" * 13000}, "layout"),
        ({"layout": "table"}, "layout"),
    ],
)
def test_a_card_glance_does_not_offer_is_unsupported_and_not_malformed(changes, name):
    asked = {**card(), **changes}
    assert name in spec.card_unsupported(asked) and spec.content_problem(asked) is None
    assert spec.card_unsupported(card()) is None


def test_experiences_of_the_registry():
    names = {"camera", "cameras", "tv-controls", "image", "video", "dashboard", "timer", "weather"}
    assert set(spec.EXPERIENCE_PARAMS) == names
    for fields in spec.EXPERIENCE_PARAMS.values():
        params = {arg.name: arg.example for arg in fields if arg.required}
        assert spec.object_problem(fields, params) is None


@pytest.mark.parametrize(
    "url",
    ["ftp://h/x", "file:///etc/passwd", "https://user:pw@h/x", "https:///x", "http://h:nope/", "x", 1, ""],
)
def test_url_rules_refuse(url):
    assert spec.url_problem(url) is not None


def test_url_rules_accept_and_origin():
    assert spec.url_problem("https://cam.local:8123/api/x?authSig=1") is None
    assert spec.origin("https://cam.local:8123/api/x") == "https://cam.local:8123"
    assert spec.origin("https://cam.local:443/x") == "https://cam.local"
    assert spec.origin("http://cam.local/x") == "http://cam.local"


def test_example_urls_move_to_the_trusted_origin():
    content = spec.CONTENT_EXAMPLES["camera"]
    assert spec.contains_url(content)
    assert not spec.contains_url({"a": [1, "x"]})
    moved = spec.with_origin(content, "http://127.0.0.1:9/")
    assert moved["sources"][0]["url"] == "http://127.0.0.1:9/image.jpg"
    assert not spec.contains_url(moved)
    assert spec.with_origin(5, "http://x") == 5


def test_state_keys_per_component():
    assert set(spec.GLANCE.state_keys) == {"active", "queued", "experience", "experiences", "interruption"}
    assert set(spec.AMBIENT.state_keys) == {
        "enabled",
        "source",
        "collection",
        "collections",
        "style",
        "interval",
        "show_clock",
        "show_date",
        "show_music",
        "idle_timeout",
        "immich",
        "current",
    }
    assert set(spec.ASSIST.state_keys) == {
        "wake_word",
        "microphone",
        "home_assistant",
        "pipeline",
        "conversation",
        "partial_transcription",
        "last_outcome",
    }


def test_state_key_predicates():
    g = spec.GLANCE.state_keys
    active = dict.fromkeys(spec.ACTIVE_KEYS, None) | {"overlay_id": "o", "presentation": "passive"}
    assert g["active"](None) and g["active"](active)
    assert not g["active"]({**active, "presentation": "zz"})
    assert g["active"]({**active, "expires_at": 1.5}) and not g["active"]({**active, "expires_at": "x"})
    assert g["experience"](None) and g["experience"]("camera") and not g["experience"](1)
    assert g["queued"](0) and not g["queued"](True) and not g["queued"](-1)
    assert g["experiences"]([{"id": "camera", "presentations": [], "params": []}])
    assert not g["experiences"]([{"id": 1, "presentations": [], "params": []}])
    a = spec.AMBIENT.state_keys
    assert a["immich"]({"configured": False, "connected": False, "albums": []})
    assert not a["immich"]({"configured": False, "connected": False, "url": "x"})
    assert a["current"](None) and not a["current"]({"title": 1, "region": 1, "attribution": 1, "kind": "x"})
    assert a["collections"]([{"id": "all", "name": "All"}])
    s = spec.ASSIST.state_keys
    assert s["wake_word"]({"enabled": True, "mode": "local", "phrases": []})
    assert not s["wake_word"]({"enabled": True, "mode": "zz", "phrases": []})
    assert s["microphone"]({"available": True, "muted": False})
    assert not s["microphone"]({"available": True})
    assert s["last_outcome"](None) and s["last_outcome"]("done") and not s["last_outcome"]("ok")


def test_unknown_kind_is_refused():
    with pytest.raises(ValueError, match="unknown kind"):
        Arg("x", "zz")
