# Testing a component against the contracts

`src/bigscreen_contract` is an executable description of [contracts.md](contracts.md): a
contract-test kit that checks a running component over D-Bus, and reference fake components that
pass it. Every repository can develop against the fakes and run the kit against its own binary.

## Run the kit against a component

```sh
pip install "plasma-bigscreen-suite[kit] @ git+https://github.com/Plasma-Bigscreen-Suite/plasma-bigscreen-suite@main"
bigscreen-contract check glance --launch "build/bin/plasma-glance-service" --junitxml contract.xml
```

Pin a release tag (`@vX.Y.Z`) instead of `@main` once this repository has released one. The kit
needs Python 3.12 to 3.14 (`dbus-next` cannot be imported on 3.15), `dbus-daemon` (Debian and
Ubuntu package `dbus-daemon`) and Linux.

What `check` does, in this order:

1. Starts a private `dbus-daemon` with its own configuration. That configuration lists no
   service directories, so D-Bus activation can never start a service installed on the machine.
   `dbus-run-session` alone does not give this: it uses the standard session configuration,
   which activates installed services (on a television: the real component, on the real display).
2. Puts a fake `org.freedesktop.ScreenSaver` (the lock, section 9) and a fake
   `org.bigscreen.Bridge` (sections 5 and 6) on that bus.
3. Starts the `--launch` command (split like a shell line, run without a shell) with a scrubbed
   environment: `DBUS_SESSION_BUS_ADDRESS` is the private bus, `WAYLAND_DISPLAY` and `DISPLAY`
   are removed, `QT_QPA_PLATFORM=offscreen`, and `HOME`, `XDG_RUNTIME_DIR`, `XDG_CONFIG_HOME`,
   `XDG_DATA_HOME`, `XDG_CACHE_HOME` and `XDG_STATE_HOME` are fresh folders. `--env KEY=VALUE`
   adds or overrides variables (for example a settings file the component reads).
4. Waits up to `--launch-timeout` seconds (default 15) for the component's bus name, then runs
   every check as one pytest case named `test_contract[<check id>]`, and stops the component
   with SIGTERM (SIGKILL after 5 s), so an instrumented binary writes its coverage data.

The exit status is pytest's: 0 all passed (skips allowed), 1 a check failed, 3 the component did
not start (its last 40 output lines are printed), 2 a usage error.

| Option | Meaning |
| --- | --- |
| `--launch CMD` | Start the component; without it the kit tests a component that already runs. |
| `--bus-address ADDR` | Use this bus instead of a private one (the component already on it, or launched onto it). |
| `--session` | Use the bus in `DBUS_SESSION_BUS_ADDRESS`. Only inside a session you made for the test. |
| `--bus-name NAME` | The component's bus name when it is not the contract's (the interface stays the contract's). |
| `--trusted-origin ORIGIN` | An origin (`http://127.0.0.1:8123`) the component trusts. Glance checks with URLs need it. |
| `--env KEY=VALUE` | Environment of the launched component; repeatable. |
| `--no-bridge`, `--no-lock` | Put no fake bridge or screensaver on the bus; the checks that need them are skipped. |
| `--junitxml PATH` | JUnit report, one case per check, the detail of each as a property. |
| `-k EXPR` | Only the checks whose id matches (pytest `-k`). `-v` lists every check. |

A check that cannot run is skipped with the reason: `c1.single-instance` needs `--launch`;
`g2.trusted-url` needs `--trusted-origin`; the lock and bridge checks need the kit's fakes to own
those names (they cannot on a bus where the real ones run). Probes that need a trusted URL are
counted in the check's detail when `--trusted-origin` is missing.

For a Glance build, tell Glance to trust the origin you pass, the way its settings document, for
example `--env XDG_CONFIG_HOME=...` pointing at a prepared settings folder.

### In a component's CI

As a hand-written job of the shared CI (see `shreyasajj/ci`, "The test-level contract"), with
the level `component` and its own id so the artifacts stay apart:

```yaml
  contract:
    runs-on: ubuntu-24.04
    permissions:
      contents: read
    outputs:
      test-levels: component
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
        with:
          persist-credentials: false
      # ... build the service as the other jobs do ...
      - uses: shreyasajj/ci/actions/python-setup@latest
        with:
          python-version: "3.12"
          apt-packages: dbus-daemon
          install: pip install "plasma-bigscreen-suite[kit] @ git+https://github.com/Plasma-Bigscreen-Suite/plasma-bigscreen-suite@main"
      - uses: shreyasajj/ci/actions/test-level@latest
        with:
          level: component
          id: contract
          command: >-
            bigscreen-contract check glance --launch "build/bin/plasma-glance-service"
            --junitxml "$CI_RESULTS_DIR/contract.xml"
```

and add the job to `report`'s `needs`. The kit writes no coverage. A C++ service built with
coverage writes its `.gcda` files when the kit stops it; collect them with gcovr into
`$CI_COVERAGE_DIR` in the same command. A Python service is launched under coverage:
for example `--launch "python -m coverage run -m <the service module>"`, then `coverage xml -o
"$CI_COVERAGE_DIR/contract.xml"`.

### From pytest directly

The kit is also a pytest plugin. This is what `check` runs:

```sh
pytest -p bigscreen_contract.plugin -p no:cacheprovider --pyargs bigscreen_contract.suite \
  --contract-component glance --contract-launch "build/bin/plasma-glance-service"
```

Every option of `check` has a `--contract-` form (`--contract-trusted-origin`, `--contract-env`, ...).

## Develop against the fakes

The fakes are pure Python on `dbus-next`: a model of the contract (validation generated from the
same tables as the kit) and a thin D-Bus adapter. They pass every check of the kit.

```sh
bigscreen-contract fake glance --bus-address "$ADDRESS" --trusted-origin http://127.0.0.1:8123
bigscreen-contract fake ambient --session        # the bus in DBUS_SESSION_BUS_ADDRESS
bigscreen-contract fake assist --session
bigscreen-contract fake bridge --session         # org.bigscreen.Bridge: Interruptions and Requests
bigscreen-contract fake screensaver --session    # org.freedesktop.ScreenSaver
bigscreen-contract fake player --session --name video   # org.mpris.MediaPlayer2.video
```

A fake refuses to run without `--bus-address` or `--session`, never replaces or queues behind an
existing owner of its name (it exits 1), and runs until SIGTERM or SIGINT. Start it only on a bus
you made for the test (`dbus-daemon --config-file` as above, or `dbus-run-session` on a machine
with nothing installed): on a desktop session it would answer for the real component.

Each fake component also serves `org.bigscreen.Testing` at `/org/bigscreen/Testing`. It is not
part of the contract and no real component has it:

| Method | Does |
| --- | --- |
| `SetState(s state)` | Forces the `State` property and `get_state.state` (for example Glance `fullscreen`), until `Reset`. |
| `SetLocked(b locked)` | Acts as if the screensaver lock changed. |
| `FailNext(s command, s code)` | The next call of `command` answers with that error code. |
| `Select(s ref) -> b` | Glance only: a person presses Select on `ref` of the focused card. Sends the request `select` (contracts.md section 6) and answers whether it was delivered. |
| `Journal() -> s` | A JSON list of `["surface" \| "sound", time]`: when a surface that takes the keyboard was mapped, or a sound started, in seconds of `CLOCK_MONOTONIC` (Python's `time.monotonic()`). |
| `Reset()` | Back to the quiet state, with an empty journal. |

The checks of "Who takes the sound" (section 5) read `Journal`, because neither a mapped surface nor
a sound shows on the bus, and `State` may change before the bridge answers. A component's own launch
script for the kit can serve that one method at the same object path to have its order checked.
Without it those checks still cover the calls, their options and the `End`, and their result says
"order not checked". No released component serves `Journal`, and it is never required. So against the
real Ambient, which has no journal of its surface, `ambient.manual_takes_the_sound` passes with "order not
checked": that it maps nothing before the bridge answers is proven only by its own tests.

The fakes follow "Who takes the sound" (section 5) and list `sound_takeover` in `features`. The fake
Glance takes the sound (fullscreen, unless `pause_media` is false or it is `tv-controls`) or calls
`Guard` (other focused overlays) before it changes `State`, and calls `End` after it gives focus back;
`GlanceModel`'s `default_pause_media` is the stored setting. The fake Assist holds the sound for a turn
at the television (never for a phone's), the fake Ambient from `start` to `stop`. The fake Glance forwards a camera without `sources` through
`Requests.Glance`. It shows cards (section 2 "Cards") without paging: `Select` stands in for the
remote, and a delivered selection dismisses the card.

The kit's fake bridge (`bigscreen_contract.fakes.bridge.FakeBridge`) takes the options of `Begin` and
`End`: set `sound` to what it answers as `players`, read `ended` for the `resume` that applied to each
interruption and `calls` for every `Begin`, `Guard` and `End` with its arguments, options, id, `time`
and `replied`, set `begin_options` to act as an older bridge, and set `limit` (64) to the number of
interruptions from which `Begin` and `Guard` answer `Busy`, and `card_select` to `False` for a Glance
that does not list it. It has no WebSocket: `forward_card` answers what the bridge decides about a card,
given the `get_state` of Glance, and `forwarded` lists the cards it let through. The fake Assist activates when it
has a microphone and Home Assistant and stays `listening` until `cancel`. The fake Ambient starts on
an explicit `start` whatever else runs; only the lock refuses it.

The fake Assist also takes a turn from a phone (section 4, "Input from Couchloom Cast"): own
`org.bigscreen.Cast` on the bus and call `Open` with one end of a socket pair, on a connection that
passes file descriptors. It recognises nothing: after `end`, or for a typed request, it answers
"Fake answer" a moment later.

From Python, `bigscreen_contract.fakes.service.serve(bus, model)` serves a model on a `dbus-next`
connection, and `bigscreen_contract.bus.PrivateBus` gives a private bus in a test.

## What the kit checks

Generated with `bigscreen-contract list --markdown`. Sections are those of contracts.md.

| Check | Section | Components | Needs | What it asserts |
| --- | --- | --- | --- | --- |
| `c1.introspection` | 1 | ambient, assist, glance | - | The contract interface: Execute(s)->s, StateChanged(), Protocol u, Version s, State s. |
| `c1.properties` | 1 | ambient, assist, glance | - | Protocol is 1, Version and State match get_state, and none of them can be set. |
| `c1.malformed` | 1 | ambient, assist, glance | - | Text that is not a JSON object is invalid_request with the id ""; the service survives. |
| `c1.id-rules` | 1 | ambient, assist, glance | - | Ids are strings of 1..128 characters, echoed unchanged; anything else gets the id "". |
| `c1.command-rules` | 1 | ambient, assist, glance | - | A missing or non-string command is invalid_request; an unknown one is unsupported. |
| `c1.unknown-argument` | 1 | ambient, assist, glance | - | Every command with one unknown argument is invalid_request and changes nothing. |
| `c1.oversize` | 1 | ambient, assist, glance | - | 16384 UTF-8 bytes are accepted; one more, or 1 MiB, is invalid_request with the id "". |
| `c1.idempotent` | 1 | ambient, assist, glance | - | A repeated id returns the first reply and does nothing again. |
| `c1.get-state` | 1 | ambient, assist, glance | - | get_state has the base keys and the component's keys, matches State and never blocks. |
| `c1.state-property` | 1 | ambient, assist, glance | - | A change of State is announced with PropertiesChanged and the property equals get_state. |
| `c1.state-changed` | 1 | ambient, assist, glance | - | StateChanged follows a real change, and only a real change. |
| `c1.capabilities` | 1 | ambient, assist, glance | - | Every command named in capabilities is accepted with valid arguments. |
| `c1.single-instance` | 1 | ambient, assist, glance | launch | A second instance leaves the name with the first, which keeps answering. |
| `c1.arguments.show` | 2 | glance | - | Every invalid argument of show is refused, valid ones are accepted. |
| `c1.arguments.open` | 2 | glance | - | Every invalid argument of open is refused, valid ones are accepted. |
| `c1.arguments.expand` | 2 | glance | - | Every invalid argument of expand is refused, valid ones are accepted. |
| `c1.arguments.minimize` | 2 | glance | - | Every invalid argument of minimize is refused, valid ones are accepted. |
| `c1.arguments.dismiss` | 2 | glance | - | Every invalid argument of dismiss is refused, valid ones are accepted. |
| `c1.arguments.toggle` | 2 | glance | - | Every invalid argument of toggle is refused, valid ones are accepted. |
| `c1.arguments.get_state` | 1 | ambient, assist, glance | - | Every invalid argument of get_state is refused, valid ones are accepted. |
| `c1.arguments.start` | 3 | ambient | - | Every invalid argument of start is refused, valid ones are accepted. |
| `c1.arguments.stop` | 3 | ambient | - | Every invalid argument of stop is refused, valid ones are accepted. |
| `c1.arguments.next` | 3 | ambient | - | Every invalid argument of next is refused, valid ones are accepted. |
| `c1.arguments.configure` | 3 | ambient | - | Every invalid argument of configure is refused, valid ones are accepted. |
| `c1.arguments.activate` | 4 | assist | - | Every invalid argument of activate is refused, valid ones are accepted. |
| `c1.arguments.cancel` | 4 | assist | - | Every invalid argument of cancel is refused, valid ones are accepted. |
| `c1.arguments.set_wake_word` | 4 | assist | - | Every invalid argument of set_wake_word is refused, valid ones are accepted. |
| `c1.arguments.set_muted` | 4 | assist | - | Every invalid argument of set_muted is refused, valid ones are accepted. |
| `a3.start-stop` | 3 | ambient | - | start is active, stop is idle, next needs a session, reason has a fixed form. |
| `a3.configure` | 3 | ambient | - | Each setting round-trips into the result and into get_state; immich shows ids only. |
| `ambient.manual_takes_the_sound` | 5 | ambient | bridge | A start by a person asks for the sound, maps nothing before the reply, and sends one End. |
| `ambient.begin_timed_out` | 5 | ambient | bridge | Begin without a clear answer: a late id is held while the asker is active, else List; one End. |
| `ambient.sound_in_state` | 3 | ambient | bridge | get_state.sound says free, busy or unknown while the sound is held, and null otherwise. |
| `a9.lock` | 9 | ambient | lock | Locked: a running session stops and start is refused. |
| `a9.start-overrides` | 9 | ambient | peers | An explicit start runs even while Glance is fullscreen, Assist listens and a video plays. |
| `s4.mute` | 4 | assist | - | set_muted answers {muted} and microphone.muted follows. |
| `s4.wake-word` | 4 | assist | - | set_wake_word answers the wake_word object; enabled with mode off and unknown modes are refused. |
| `s4.activate-cancel` | 4 | assist | - | activate is ok or unavailable; cancel is always ok and returns to idle. |
| `assist.speech_takes_the_sound` | 5 | assist | bridge | A turn asks for the sound at its start, is silent until the reply, and sends one End. |
| `assist.begin_timed_out` | 5 | assist | bridge | Begin without a clear answer: a late id is held while the asker is active, else List; one End. |
| `assist.sound_in_state` | 4 | assist | bridge | get_state.sound says free, busy or unknown while the sound is held, and null otherwise. |
| `s9.lock` | 9 | assist | lock | Locked: activate is refused. |
| `s4.input.state` | 4 | assist | - | remote_input has its keys, and Origin is empty while nothing is on screen. |
| `s4.input.interface` | 4 | assist | - | org.bigscreen.Assist.Input has Open(s, h) -> s, and Origin is a read-only string. |
| `s4.input.caller` | 4 | assist | peers | Open from a connection that does not own org.bigscreen.Cast is untrusted and starts nothing. |
| `s4.input.rules` | 4 | assist | peers | Every request outside the table is invalid_request; values at the bounds are accepted. |
| `s4.input.turn` | 4 | assist | peers | A phone's turn on the television: State and Origin show it, a second one is busy, cancel ends it. |
| `s4.input.television` | 4 | assist | peers | cancel at the television ends a phone's turn, and the phone is told so. |
| `s4.input.stream` | 4 | assist | peers | A stream that closes before end, or breaks the frame rules, cancels the turn. |
| `s4.input.silent` | 4 | assist | peers | A silent turn changes only remote_input.busy, and a typed request is answered on the stream. |
| `assist.phone_takes_no_sound` | 5 | assist | bridge, peers | A phone's turn, spoken or typed, asks the bridge for nothing, also while its answer is spoken. |
| `s9.input-lock` | 9 | assist | lock, peers | Locking cancels a phone's turn, and Open while locked is refused. |
| `g2.show-notification` | 2 | glance | - | show of a notification: an overlay_id, State passive, active describes it. |
| `g2.content-rules` | 2 | glance | - | Content rules of section 2: types, message length, item and camera counts. |
| `g2.url-rules` | 2 | glance | - | URLs: http or https, no user-info, a trusted origin, else refused. |
| `g2.trusted-url` | 2 | glance | trusted_origin | A URL on a trusted origin is accepted, and get_state never shows it. |
| `g2.key-replace` | 2 | glance | - | A show with the key of a shown overlay replaces it in place. |
| `g2.queue` | 2 | glance | - | Equal priority queues first in, first out, at most 8; a ninth is busy. |
| `g2.preempt` | 2 | glance | - | A higher priority preempts; the preempted overlay returns afterwards. |
| `g2.duration` | 2 | glance | - | duration: 1 ends the overlay; expires_at is in UTC seconds. |
| `g2.expand-minimize` | 2 | glance | - | expand takes focus, minimize gives it back; unknown ids and expandable: false are refused. |
| `g2.open` | 2 | glance | - | open tv-controls is fullscreen; minimize closes it; unknown and absent experiences are refused. |
| `g2.toggle` | 2 | glance | - | toggle: not_found when idle, passive to fullscreen and back. |
| `g2.dismiss` | 2 | glance | - | dismiss of the active overlay, of a queued one by id, and of all. |
| `g5.interruption` | 5 | glance | bridge | Fullscreen with pause_media calls Begin, End after focus is back; passive calls neither. |
| `glance.fullscreen_takes_the_sound` | 5 | glance | bridge | Fullscreen, also a timer or weather card: Begin asks for the sound, its reply is awaited, one End. |
| `glance.explicit_opt_out_guards` | 5 | glance | bridge | Fullscreen with pause_media: false, and tv-controls always: Guard, its reply awaited, one End. |
| `glance.takeover_under_passive` | 5 | glance | bridge | A passive overlay comes and goes over a fullscreen one: no End, no second Begin, one End at last. |
| `glance.begin_timed_out` | 5 | glance | bridge | Begin without a clear answer: a late id is held while the asker is active, else List; one End. |
| `glance.sound_in_state` | 2 | glance | bridge | get_state.sound says free, busy or unknown while the sound is held, and null otherwise. |
| `glance.card_strict` | 2 | glance | - | A malformed card is invalid_request; another schema or an unknown layout is unsupported. |
| `glance.card_size` | 2 | glance | - | A card of 12000 bytes is shown, one byte more is invalid_request; a number counts by its value. |
| `glance.card_layouts` | 2 | glance | - | get_state names schema 1, the seven layouts and card_select; a small and a full card of each show. |
| `glance.card_locked` | 2 | glance | lock | Locking dismisses a card that is shown, and a card is refused, whatever its layout. |
| `glance.card_expiry` | 2 | glance | - | A ref needs expires; a card goes after min(duration, expires), also replaced by key; no ref is told. |
| `g5.no-bridge` | 5 | glance | bridge | Without the bridge on the bus, pause_media does nothing and Glance carries on. |
| `g6.forward` | 6 | glance | bridge | A camera with an entity and no sources goes to Home Assistant through the bridge. |
| `g9.lock` | 9 | glance | lock | Locked: what shows is dismissed; private content and tv-controls are refused. |

`g5.interruption` requires that `Begin` was sent by the time `State` reads `fullscreen`. The bridge
is on another connection than the kit, so the check first calls `org.freedesktop.DBus.Peer.Ping` on
the component's bus name from the bridge's connection, and then counts at once: D-Bus keeps the order
between one sender and one receiver. This assumes that the component calls `Begin` on the connection
that owns its bus name. A `Begin` sent later is not waited for, and a `Ping` without an answer fails
the check. It does not show that the component waited for the reply (below).

`c1.arguments.<command>` probes come from `spec.py`: for every argument, a value of each wrong
JSON type, values just outside each range or length, a string breaking each pattern, a control
character, `null` (where null is not a valid value), unknown keys inside closed objects, and each
missing required argument; all must be `invalid_request`. Values at the edges of the section 1
string bounds and of each range must not be `invalid_request` (a component is never stricter).

Every reply the kit receives is checked against the reply shape of section 1: a JSON object, a
string `id`, a boolean `ok`, a `result` object or an `error` with a code from the closed list and a
text message.

## What the kit does not check, and why

- The command-line clients and URL schemes of section 1: the contract names them but defines no
  grammar.
- Log content (section 1's logging rules): not observable over D-Bus.
- That the 129th id is forgotten: the contract promises remembering 128, a larger cache is
  allowed.
- `busy`, `timeout`, `internal`, `not_ready` (except Ambient `next` while idle): they cannot be
  forced from outside; every reply is still checked against the closed list.
- Floats for whole-number arguments (`50.0` for a priority): JSON parsers differ. In a card they are
  checked (section 2 "Cards": `6.0` is the integer 6).
- Whether a component waits for the bridge before it maps a surface or makes a sound: the four checks
  of "Who takes the sound" verify that order only for a component that serves `Journal` (above). Each
  component proves it in its own tests.
- What a fullscreen `show` without `pause_media` does: the stored setting `default_pause_media` decides,
  and `Execute` does not show it. `glance.fullscreen_takes_the_sound` uses `open` for the default.
- What a person sees and does on a card: paging, focus, artwork and the footer. The kit cannot press keys,
  so it checks neither the `select` that a press sends (its new `request_id` and the bridge's `unsupported`
  without `card_select` included) nor what Back does to a card. Nor does it see whether a log of Glance has
  a `ref`. Of the way a card is measured, it cannot show that a fraction or a number from 2^53 counts 24 bytes
  and `-0.0` one: no valid card of about 12000 bytes has such a number. The `glance.card_*`
  checks are skipped for a Glance whose `features` do not list `cards`.
- The fallbacks for older bridges, the reconciling at start-up and the held follow-ups of section 5, against
  a real component: the kit's bridge is a current one. The reconciling after a `Begin` that timed out is
  checked (`*.begin_timed_out`, about 15 seconds each, and 20 for Glance), except that an `End` that failed
  is not repeated, that the ids that were ended are forgotten when the bridge's bus name changes its owner,
  when a `List` that failed is tried again, and that a `List` that is due waits for an overlay with the keyboard.
- What becomes of a takeover when the suspended overlay that needs it is dismissed first, and the change from a
  takeover to a `Guard`: the kit checks only a passive overlay above (`glance.takeover_under_passive`). Its
  bridge has no players, so it does not show either that a `Guard` keeps paused what the takeover paused.
- That `hidden` comes before the older overlay leaves the screen, and that `dismiss` without an id means the
  overlay that is not mapped yet, beyond what a dismiss while `Begin` is unanswered shows.
- Mapping and focus (section 9: State before the focus surface is mapped, Begin before mapping,
  stacking): there is no compositor in the kit. These belong to the cross-repository tests under
  a headless KWin.
- What may come over an overlay that a person opened (section 2, "Queueing"). The kit's requests come
  from its own connection, which counts as a person; only `glance.takeover_under_passive` sends its overlays
  from the connection that owns the bridge's name, as an automation. `tests/cross/test_handover.py` has a
  doorbell over a card that a person opened.
- Idle activation of Ambient (needs idle time and real players) and the 6-hour interruption expiry.

## The sound handover across components

`tests/cross/test_handover.py` runs the bridge, Assist, Glance and Ambient as real programs on one private
bus, with stand-ins for Stremio TV, Couchloom Cast and an older bridge. It checks who asks whom for the
sound, in what order, and that a film goes on once or stays paused. `BIGSCREEN_CROSS_REFS` chooses the
builds; with a release from before the policy (section 5, "Who takes the sound") its tests are skipped, and
the reason is printed. A branch or a newer release that does not know the policy fails.

It does not show the pause tool of the voice agent, which belongs to the Home Assistant integration: the test
sends the `pause` itself. A bridge up to 0.15.1 plays a film again that the viewer paused while the bridge hung,
so the tests of that need a newer one.

**These results are simulated and prove nothing about hardware.** The stand-in film has a variable where a
real player has an audio device, and the voice is a stub that writes down when it was started. No test in
this repository can show that a television is silent, that a receiver changes its format, or that a film
comes back with its own track. Only the list below can, and only for the television it was done on.

## Cards across components

`tests/cross/test_cards.py` shows a results card through the real bridge on the real Glance, chooses on it, and
follows the choice through the bridge to a stand-in for Home Assistant. Glance runs without a display; its keys
come from a pipe that Qt's `evdevkeyboard` plugin reads as if it were a keyboard, so no input device is opened.
The tests are skipped with a release from before cards.

Whether a reference still works is decided by the integration. With `BIGSCREEN_INTEGRATION` set to a checkout of
ha-bigscreen-bridge the stand-in uses that checkout's own `references.py`, else a copy of the rules of section 7
in `tests/cross/support/references.py`. Either way the rest of the integration does not run here, and nothing is
played: that part is tested in the bridge's repository (`tests/integration/test_ha_cards.py`).

## On the television and the receiver

For a person in front of the television, with the receiver on and its display in view. The list observes and
uses the applications as usual. It changes no setting and restarts nothing; do not change the passthrough,
HDMI or sound settings for it. Leave out a format that the television does not play as it is set up, and
write "not tested". Never write "passed" for something that was only simulated or that you did not see or hear.

**No row of this list has been run yet**, on any television: every result below is still to be filled in.

Turn the receiver down before each format and up again only when the film sounds right: Dolby or DTS data that
is played without being decoded is loud noise. If you hear noise, mute the receiver, pause the film with the
remote and leave out the rest of that format.

Write down first: the date, the version of each component, the models of the television and the receiver, and
how Stremio TV sends its sound (as it is set, without changing it).

### Reading the state

`audio_open` says whether Stremio TV holds the sound output. In a terminal on the television, or over SSH as
the same user, define this once. It only reads:

```sh
look() {
  busctl --user --auto-start=no --json=short call org.bigscreen.Bridge /org/bigscreen/Bridge \
    org.bigscreen.Bridge.Control Execute s "{\"id\":\"$(date +%s%N)\",\"command\":\"get_state\"}" |
  python3 -c '
import json, sys
state = json.loads(json.load(sys.stdin)["data"][0])["result"]
for app in state["apps"]:
    if app.get("audio_open") is not None:
        print(app["id"], app["state"], "audio_open:", app["audio_open"])
for row in state.get("interruptions") or []:
    print("held by", row["owner"], "for", row["reason"], "released:", row.get("released"))
'
}
```

Then type `look` before, during and after each step. `released` true means that the film's player said it let
go. That is what the software says; what you hear and what the receiver shows is the result.

### For each format

Do rows 1 to 8 with one film per format: PCM (stereo or multichannel), Dolby Digital Plus, TrueHD or Atmos, and
DTS. Choose the audio track in Stremio TV, play for a minute, and note the track's name, the position and
what the receiver shows. `look` prints neither track nor position: read both in Stremio TV's own player.

Row 5 needs the build of the Home Assistant integration whose pause tool also pauses a film that the bridge
has paused for the question, and that build's scripts in Home Assistant. With an older one the tool sends
nothing, so the film goes on after the answer: write "not tested, older integration".

| # | Do | Expected |
| --- | --- | --- |
| 1 | Before anything: `look`, listen, read the receiver | `audio_open: True`, nothing held; the film is heard; the receiver shows the film's format |
| 2 | Ask Assist a question with a spoken answer. `look` while it answers | The film is paused, `audio_open: False`, held by `assist`; the whole answer is heard, also its first word; note what the receiver shows |
| 3 | After the answer: `look`, listen, read the receiver | `audio_open: True`, nothing held; the film goes on by itself, once, at the place where it was, with the same audio track; the receiver shows the film's format again |
| 4 | Pause the film with the remote, ask a question, wait 10 seconds after the answer | The answer is heard; the film stays paused and silent. Press play: same place, same track, same format |
| 5 | Only with the integration build named above. While the film plays, say "pause this and tell me who stars in it"; wait 10 seconds after the answer | The answer is heard; the film stays paused |
| 6 | Cast something with sound from a phone with Couchloom Cast; `look` while it plays; end the cast | The cast is heard and the film is not; held by `cast`. Afterwards the film does what the setting for after a cast says (by default it stays paused) |
| 7 | After a cast the film is paused: press play first and check that it is heard. Then open a camera full screen, and while it is open have a doorbell or another full-screen card of higher priority come over it. Close the upper one, then the lower one | Closing the upper one returns to the camera, and the film stays paused and silent; closing the lower one returns to the film, which goes on once |
| 8 | Right after the last one closed in rows 3, 6 and 7: `look`, and listen for 10 seconds | Nothing held; at most one player is heard, and none if the film stays paused (as after a cast by default); no noise and no dropout that lasts |

Record for each format and row:

| Format | Row | `audio_open` before / during / after | New owner heard | Track before / after | Position before / after | Receiver before / during / after | Result |
| --- | --- | --- | --- | --- | --- | --- | --- |
| PCM | 1 | | | | | | |

If a row fails, note what `look` printed, what you heard and the time. Do not repair it from the terminal. Bring
the film back to where the next row starts with the remote (playing, heard, nothing held in `look`) and go on:
a failed row 5, for example, says nothing about rows 6 to 8. Only rows 2 and 3 are one try, and row 8 is
the end of rows 3, 6 and 7. Two exceptions:

- Row 1 fails: leave out the rest of that format, since there is no working start to compare with.
- The film cannot be brought back to that start, or there is noise: stop that format, write "not tested" for its
  other rows, and go on with the next format only if row 1 passes there.

### Surfaces that take the keyboard

The surfaces of rows 9 to 12 do not ask for the sound; the bridge only watches the film (`Guard`). Ambient, when you
start it yourself (row 13), also takes the sound. Stremio TV pauses itself when it loses the keyboard, and has to go
on when the surface closes. Whether the bridge sees that pause as the film's own depends on timing that only the
real television can show. Use a film with Atmos, or the best format that plays here, and do each row ten times: one
failure in ten counts as a failure.

| # | Do, while the film plays | Expected | Result |
| --- | --- | --- | --- |
| 9 | Open the quick menu with the remote, wait 3 seconds, close it with Back | The film goes on by itself, once, with its sound and format; `look` shows `held by glance for glance_interactive` or `glance_fullscreen` while it is open and nothing afterwards; at no time are two players heard | not yet run |
| 10 | The same with an interactive card, for example the results of "find me a film with ..."; close it with Back | As row 9 | not yet run |
| 11 | Only if Couchloom Cast is already set to ask first (else "not tested"): cast from a phone and refuse on the television | As row 9, held by `cast` | not yet run |
| 12 | Pause the film with the remote, then rows 9 to 11 once each | The film stays paused every time | not yet run |
| 13 | Start Ambient yourself (its button, or by voice), wait 10 seconds, end it with the remote | Held by `ambient`, `audio_open: False` meanwhile; afterwards the film goes on by itself, once, with the same track and format | not yet run |

**When a film does not go on** though nobody paused it, the bridge may have written why. Look for its line; this changes
nothing:

```sh
journalctl --user --since -15min | grep 'stays paused after'
```

Note the line with the row, or "no line". A line means that the bridge decided, when the surface closed, that the
pause was not its own: the film was paused through the bridge, was not seen playing after the bridge's answer, or was
played, commanded or changed meanwhile. No line does not mean any of these. It means one of the following:

- the app refused to play;
- the surface ended with the order to leave the film paused (`resume` is `false`);
- the interruption expired, after 6 hours;
- another interruption still holds the film: `look` shows it;
- the bridge never held the film, for example because it was not playing when the surface opened.

### Cards and the assistant's prompt

These need the integration, its example scripts and the prompt in Home Assistant, all of the same release, and a
person who talks to the television. What the assistant's model makes of a request was never tested.

| # | Do | Expected | Result |
| --- | --- | --- | --- |
| 14 | "Find me films with ..." for something with several results in the library | A card with numbered results, in the order in which they are read out | not yet run |
| 15 | Leave that card alone | It stays while its choices work (about 5 minutes after the search), also after the answer was read out, and then closes by itself | not yet run |
| 16 | Search again, then say "play the second one" | The second result of the list opens, once, and the card closes. Nothing else is started | not yet run |
| 17 | Search again, move to another result with the remote and press OK | The card closes and that result opens, once | not yet run |
| 18 | Search twice for different things, then ask for a result of the first search | The card of the first search closes when the second one has results. The old result is not played; the assistant asks again or says that the list is out of date | not yet run |
| 19 | Search on YouTube with channels or playlists among the tiles, then "play the second one" | A results card that was still on the screen closes when the search opens. The second **video** opens, which need not be the second tile | not yet run |
| 20 | Ask for something with a long answer, for example a recipe with ten steps | The card shows "1 / 2" or more, the arrow keys turn the pages, the assistant mentions them, and Back closes the card. Note whether the time was enough to read it (2 minutes; other answers 30 seconds) | not yet run |
| 21 | From Home Assistant's actions page, `show_card` with a `poster_grid` card whose pictures come from an address that Glance trusts; none of the shipped scripts makes one | The pictures appear, sharp and in the right shape; a picture that cannot be loaded leaves its text | not yet run |
| 22 | While a film plays, rows 14 and 17 with a film as the choice | The film that was paused does not start under the chosen one; one player is heard | not yet run |
| 23 | Ask for the household's facts that no source is connected for | The assistant says so; no card with invented or empty values | not yet run |

### Cards on the real screen

- **A held OK.** Open a card with choices, move to one, and hold OK for two seconds. The choice is made once
  and the card closes once; nothing is chosen behind it, in a following card or in the application below.
  Repeat with every remote that is used, above all the television's own: over HDMI-CEC some remotes send a
  held button as several separate presses, which no test here can imitate for your remote. Then press OK twice
  quickly: still one choice.
- **The margins.** Show a full-screen card, sit where you usually sit, and look at all four edges: no text,
  focus frame or page number is cut off, the margins look even, and the smallest text can be read. This
  is a first look at the real panel; until now the card was only seen in pictures drawn without a screen.

Neither of these two has been run yet.

## Other systems

`tests/fixtures/platforms.py` builds small file trees that stand for whole systems (KDE neon, Fedora,
Alpine, a system without systemd, NixOS, a KDE built into `/opt/kde`, and one nobody has heard of);
the probe reads them under `BIGSCREEN_PROBE_ROOT`. The probe itself never runs a program found there;
the tests' `Asked` lets the trees' own tools answer. `tests/fixtures/facts/neon.json` is its report on
the neon tree, the television every other installer test runs on; after a change to the probe, record
it again and read the difference:

```sh
RECORD_FACTS=1 python -m pytest tests/unit/test_probe_platforms.py
```

`tests/platforms` runs in Fedora, Alpine and Ubuntu containers, in a Fedora one without `os-release`,
and in turn on more systems (next section): the probe on the real packages, every package name of
`capabilities.toml` the image can look up, and the piped `get.sh` with that system's own `sh` and
`sha256sum`. Each report is kept as an artifact. There is no desktop session, sound or device.

Every container of the CI gets its packages through `tests/platforms/install.sh`: a slow mirror is left
for another, a download is tried four times, and all of them together have a time limit. A job that
cannot install its packages fails and names the mirrors that were given up. What each package manager
is told, and where that is documented:

| | A slow mirror | A silent mirror | Documented in |
|---|---|---|---|
| dnf | `minrate`: 200 KiB a second, for ten seconds | `timeout` | dnf5.conf(5) |
| zypper | `download.min_download_speed`, `..._time`: the same | the same, `download.connect_timeout` | zypp.conf(5) |
| apt | no setting (`Dl-Limit` is a maximum): the attempt ends after two minutes | `Acquire::http::Timeout`: ten seconds for each file, then the next of `apt-transport-mirror`; with many files the two minutes end it | apt-transport-http(1), apt-transport-mirror(1) |
| apk | no setting: the attempt ends after two minutes | `timeout`: ten seconds | apk(8) |
| pacman | no setting: the attempt ends after two minutes | fixed: ten seconds, then the next `Server` | pacman.conf(5), `DisableDownloadTimeout` |
| xbps | no setting: the attempt ends after two minutes | the same; `CONNECTION_TIMEOUT` is for connecting only | xbps-install(1) |

When two attempts have failed, no mirror is fast enough; the last two take a slow one. Chimera Linux and
KDE neon have one server each, which is asked again.

## Which systems a change is tested on

`tests/platforms/matrix.json` lists the systems, with what each needs and what is expected of it, and
those that cannot be tested in CI, with the reason. `tests/platforms/run.py` prepares and tests one.

- **A pull request** is tested on the systems its changed files can matter to. The job `plan` of
  `ci.yml` works them out from `.github/ci-plan.toml`, and its summary says which file asked for which
  system. Documentation needs none. A file the rules do not know, and a change of the rules, the
  matrix or a workflow, need all ten of `tiers.pr`. The plan also decides whether the cross-repository
  tests run: nothing in them uses the installer. All other jobs always run, and the required report
  fails when a planned system failed, was skipped or left no results.
- **A push to `main`** always runs the cross-repository tests before it releases.
- **Every night** `platforms.yml` takes up to four systems, the longest untested first, so that each
  passes at least every two weeks; its summary lists the last test of each. One of them now, on any
  branch: `gh workflow run platforms.yml --ref <branch> -f target=fedora-rawhide`.
- **Once a month** `neon-outage.yml` runs the cross-repository tests with KDE neon's servers cut off.

## Services

- `tests/component/test_suite_neon_golden.py` runs whole lives of an installation on the television's
  facts and compares every file, every line and every `systemctl` call with
  `tests/fixtures/golden/neon-*.json`. Those were recorded with the release before there was anything
  but systemd: **never record them with the change under test**. A change that is meant to be seen on
  systemd records them in a commit of its own.
- `tests/unit/test_suite_services.py`: the supervisor with the test's own clock and programs.
- `tests/component/test_suite_services.py`: each backend through the commands, with real processes.
  `tests/fixtures/managers` stands in for `sv` and `dinitctl`; it starts services for real.
- `tests/component/test_suite_programs.py`: which released program is used, with small ELF files.
- `tests/integration/test_services.py`: install, install again, log out and in, a nightly update, an
  upgrade, a failed one that is undone, `status`, `doctor` and `uninstall`. By itself it uses the
  supervisor; the platform tests run it under the real managers too, through
  `tests/platforms/services.sh`: systemd in Fedora, the supervisor in Alpine, Ubuntu and a Fedora
  without `os-release`, runit in Void and dinit in Chimera. In them the session is a socket and the
  autostart entry's command line: there is no Plasma, no real login and no screen.
