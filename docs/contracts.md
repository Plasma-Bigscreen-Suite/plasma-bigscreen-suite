# Shared interface contracts (version 1)

These contracts are owned by this repository. A component may not change one on its own: change
it here first, then in the components. Everything is additive within version 1; a breaking change
needs a new version and a compatibility note in [architecture.md](architecture.md).

Words used: the **bridge** is `bigscreen-bridge`, the **integration** is `ha-bigscreen-bridge`,
the **remote** is `bigscreen-remote`. A **component** is one of Glance, Ambient or Assist.
**Couchloom Cast** (`couchloom-cast`) speaks section 1 as a fourth component, `cast`; section 14
says where it differs.

## 1. Component control (local D-Bus)

This is the bridge's existing adapter contract (`docs/protocol.md` in bigscreen-bridge, "Adapter
contract"), unchanged, plus three read-only properties. Stremio TV, Couchside and Flimmer already
speak it.

| Component | Bus name = interface | Object path |
| --- | --- | --- |
| Glance | `org.bigscreen.Glance` | `/org/bigscreen/Glance` |
| Ambient | `org.bigscreen.Ambient` | `/org/bigscreen/Ambient` |
| Assist | `org.bigscreen.Assist` | `/org/bigscreen/Assist` |

Session bus only. The name is owned for as long as the component's service runs, also while it
shows nothing. Owning the name is the single-instance lock.

Interface members:

- Method `Execute(s request) -> s reply`. Both are JSON objects encoded as UTF-8 text.
- Signal `StateChanged()`, with no arguments, emitted when the result of `get_state` really
  changes. Not for clocks, audio levels or playback progress.
- Properties (read-only, with `org.freedesktop.DBus.Properties.PropertiesChanged`):
  `Protocol` (`u`, always 1), `Version` (`s`, the release version), `State` (`s`, see each
  component). `State` exists so the remote can evaluate button conditions without parsing JSON.

Request: `{"id": "<1..128 chars>", "command": "<name>", ...arguments}`. At most 16 KiB, counted
in UTF-8 bytes; the reply to a larger request has the id `""`. Text arguments may not contain
control characters. A request
that is not a JSON object, has an unknown command, an unknown argument, a missing argument or an
argument of the wrong type or range is rejected; nothing is guessed or coerced.

Reply: `{"id": "<same>", "ok": true, "result": {...}}` or
`{"id": "<same>", "ok": false, "error": {"code": "<code>", "message": "<text>"}}`.
When the request has no usable id, the reply's id is `""`.

Error codes (closed list):

| Code | Meaning |
| --- | --- |
| `invalid_request` | Malformed request, unknown or invalid argument. |
| `unsupported` | Unknown command, or a feature this build or this machine does not have. |
| `not_ready` | The component is starting or its backend is not connected yet. |
| `not_found` | A named overlay, experience, collection, album, person or pipeline does not exist. |
| `busy` | Another mutating command is still running. |
| `unavailable` | A dependency outside the component failed (network, Home Assistant, Immich). |
| `locked` | The session is locked; private content and controls are refused. |
| `untrusted` | A URL or source is not on the trusted list. |
| `timeout` | The command did not finish in time. |
| `internal` | A bug. The message says what, never a secret. |

Rules for every component:

- The last 128 request ids and their replies are remembered: a repeated id returns the first
  reply and does nothing again. Clients use a fresh id for every new request, `get_state`
  included; whether a `get_state` reply is remembered is not specified.
- `get_state` never fails and never blocks. Its result always has `protocol: 1`,
  `component` (`"glance"`, `"ambient"`, `"assist"`), `version`, `ready` (bool), `state` (same value
  as the `State` property) and `capabilities` (list of the command names this build accepts right
  now). A client must use `capabilities`, not the version, to decide what it may call.
- No command takes a shell command, a file path outside the component's own data, or code.
- URLs, tokens and entity names are never written to logs at info level; tokens never at any
  level.
- The session bus is trusted as the logged-in user, as in the bridge and the remote. Nothing
  private (tokens, signed URLs, photo paths) is returned by `get_state`.

String bounds, the same in the bridge and in every component (a component is never stricter):
titles 1..200 characters; a notification `message` 1..500 characters when present; URLs 1..2048 characters, `http` or `https`, with a host
and without user-info; ids (overlay, experience, collection, album, person, tag)
`[A-Za-z0-9_.:-]{1,128}`; icon names `[A-Za-z0-9_.-]{1,128}`; sensor `label` 1..64, `value` a
string of 1..64 or a finite number, `unit` 1..16; camera entity `camera\.[a-z0-9_]{1,255}`; dates
`YYYY-MM-DD`. A boolean is never accepted where a number is expected.

Each component also installs a command-line client with the same name as its repository
(`plasma-glance`, `plasma-ambient`, `plasma-assist`) and a URL scheme of that name. Both are thin:
they validate, build one `Execute` request and print the reply. A URL can only carry what the
`Execute` command accepts, so a link is never more powerful than the D-Bus call.

## 2. Glance

`State`: `idle` (nothing mapped), `passive`, `interactive`, `fullscreen`.

`get_state` adds: `active` (`null` or `{"overlay_id", "key", "content_type", "presentation",
"title", "priority", "expandable", "camera", "expires_at"}`, `camera` the entity id of a single
camera shown, else `null`, `expires_at` in UTC seconds or `null`),
`queued` (count), `experience` (`null` or the experience id shown fullscreen),
`experiences` (list of `{"id", "presentations": [...], "params": [...]}` from the registry),
`interruption` (bool: Glance currently holds a media interruption).

Commands:

| Command | Arguments | Result |
| --- | --- | --- |
| `show` | `content` (object, below); `presentation` `passive` (default), `interactive`, `fullscreen`; `position` `top_right` (default), `top_left`, `bottom_right`, `bottom_left`, `center`; `width` 0.10..1.0 fraction of the screen width (default 0.28); `aspect` `"16:9"` (default), `"4:3"`, `"1:1"`, `"auto"`; `margin` 0..400 px at 1080p scale (default: the overscan-safe margin); `radius` 0..64; `opacity` 0.2..1.0; `duration` 0..3600 s, 0 = until dismissed (default 30); `priority` 0..100 (default 50); `muted` bool (default true); `pause_media` bool (default false, used only while fullscreen); `expandable` bool (default true); `animation` `fade` (default), `slide`, `none`; `key` 1..64 chars `[a-z0-9_.-]` | `{"overlay_id"}` |
| `open` | `experience` (id); `params` (object, per experience); `presentation` (default `fullscreen`); `pause_media` bool (default: the experience's policy) | `{"overlay_id"}` |
| `expand` | `overlay_id` optional (default: the active overlay) | `{}`; `invalid_request` for an overlay shown with `expandable: false` |
| `minimize` | `overlay_id` optional | `{}`; a fullscreen experience opened directly is dismissed instead |
| `dismiss` | `overlay_id` optional; `all` bool | `{}` |
| `toggle` | none | passive → fullscreen, fullscreen → passive or dismissed; `not_found` when idle |
| `get_state` | none | above |

`content` objects (closed list of `type`):

| `type` | Fields |
| --- | --- |
| `camera` | `entity` (`camera.<object_id>`), `title` optional, `sources`: ordered list of `{"kind": "hls" \| "mjpeg" \| "snapshot", "url"}` (at least one), `snapshot_interval` 1..60 s (default 5) |
| `image` | `url`, `title` optional |
| `video` | `url`, `title` optional |
| `notification` | `title`, `message` optional (1..500 chars), `icon` optional (a freedesktop icon name) |
| `sensor` | `title`, `items`: 1..8 of `{"label", "value", "unit" optional}` |
| `experience` | `experience`, `params` (same as `open`) |

URL rules: `http` or `https` only; no user-info part; the origin (scheme, host, port) must be in
Glance's `trusted_origins` setting, else `untrusted`; for a camera source the error also has
`origin`, the refused origin (`http(s)://host:port`, lower case, the port always written), which
the bridge passes on (section 6) so a client can say which address to allow. Camera URLs are
short-lived signed URLs made by Home Assistant (section 6), so Glance holds no Home Assistant
token. Glance tries the sources in order and falls back to the next on failure, ending with the
snapshot.

A `show` or `open` whose camera content has an `entity` but no `sources` is forwarded to Home
Assistant (section 6) and answers `{"overlay_id": null, "forwarded": true}`, or `unavailable`
when no Home Assistant client is connected to the bridge.

Queueing: one overlay is visible at a time. A `show` with the `key` of the active or a queued
overlay replaces it in place. A higher `priority` preempts the active overlay, which goes back to
the head of the queue with its remaining time. Equal or lower priority queues first-in first-out,
at most 8; a ninth is refused with `busy`. A fullscreen experience opened by a person (remote,
voice, command line) is never preempted; overlays that arrive meanwhile queue.

Experience registry (built-in ids): `camera` (`params`: a `camera` content object without `type`),
`cameras` (`params.cameras`: 2..6 camera objects, grid), `tv-controls` (no params), `image`,
`video`, `dashboard` (`params.url`, trusted origin; listed in `experiences` only in a build with
a web engine, otherwise `unsupported`: see architecture.md "Dashboards"). Each registry entry declares: id, content type,
required params, supported presentations, whether it needs keyboard input, its media interruption
policy (`never`, `optional` default-off, `optional` default-on), its audio policy, its dismissal
behaviour, and whether it is refused while the session is locked.

Since the next release of Glance, the registry also has `timer` and `weather`. A client tells an
older Glance by their absence from `experiences`; an older Glance answers `open` for them with
`not_found`. The contract-test kit does not check them yet.

- `timer`: `params` `{"ends_at", "duration", "label"}`. `ends_at` (required) is the end in UTC
  seconds, a number 0..253402300799; `duration` (required) whole seconds 1..86400; `label` an
  optional title (1..200). It shows a large countdown that follows the clock. It needs no network.
  Dismissing it changes nothing outside Glance: the timer itself is not stopped.
- `weather`: `params` `{"title", "current", "hours"}`. `title` is optional (1..200). `current`
  (required) is `{"condition", "temperature", "unit"}`: `condition` one of Home Assistant's
  weather condition ids, `[a-z-]{1,32}`; `temperature` a finite number; `unit` 1..16 characters.
  `hours` is a list of 0..8 `{"time", "condition", "temperature"}`, `time` as `HH:MM`, the other
  two as in `current`; it may be omitted, which is the same as an empty list. The hours use the
  unit of `current`. A condition id Glance does not know is shown with a generic icon and its own
  name.
- Both support the presentations `interactive` (a card centred over the application, half the
  width of the screen) and `fullscreen`; `open` still defaults to `fullscreen`. An unknown key, a
  value out of range or a boolean where a number belongs is `invalid_request`. Both have the media
  interruption policy `never` and are refused while the session is locked (`locked`), as text
  content is (section 9).

Since the next release of Glance, the `tv-controls` experience is the quick menu: a translucent
panel on the left edge (Assist uses the right edge), wide tiles in two columns. Its first level
is one page without scrolling: every top-level action is reachable with the D-pad at 1280x720 and
at 1920x1080, inside the overscan-safe margin. A group tile opens a second level in the same
panel; a second level longer than the panel moves with the focus. Opening it focuses the first
tile that does something. Back goes up from a second level and closes the menu from the first;
focus then returns to the application that had it before. Its id stays `tv-controls` and it
still takes no params.

Since the next release of Glance, an `open` (or a `show` of `experience` content) without a `key`
whose experience and params equal those of the active or a queued overlay answers with that
overlay's `overlay_id` and opens nothing new, so a button pressed twice opens one quick menu. A
`show` with a `key` still replaces in place.

A presentation that an experience does not list in `presentations` is refused with
`invalid_request`. The top-level `experience` in `get_state` names only an experience shown
`fullscreen`; a client recognises an `interactive` experience it opened by `active.overlay_id`.

Since the next release of Glance (not yet checked by the contract-test kit), `get_state` adds
`features`, `["key_targets", "overlay_events"]`, by which a client tells this Glance from an
older one (the key is missing there), and:

- Camera content defaults to `aspect` `"auto"`: the card takes the shape of the camera's picture
  and shows all of it, covering the area of a 16:9 card of `width`, inside the overscan-safe
  margin, never above twice the picture's size, with the name in a strip below. Until the first
  picture it is the 16:9 card. An explicit `"16:9"`, `"4:3"` or `"1:1"` keeps a fixed card with
  the picture fitted inside.
- `duration` 0 keeps an overlay until it is dismissed (`active.expires_at` is `null`): by
  `dismiss`, by Back while it has the keyboard, by a session lock, or by its camera giving up. A
  single-camera overlay whose sources all keep failing with no picture for 120 s gives up and is
  dismissed with the reason `error`, also with `duration` 0; a picture resets that clock.
- `expand`, `minimize` and `dismiss` take `key` (`[a-z0-9_.-]{1,64}`, the `key` of a `show`)
  instead of `overlay_id`; both together are `invalid_request`. A key that no overlay has, shown
  or queued, is `not_found`. `dismiss` by key also removes a queued overlay; `expand` and
  `minimize` of a queued one are `not_found`. `dismiss` with `all` ignores `key`.
- Signal `OverlayEvent(s event)`: a compact JSON object, emitted after the change and before the
  `StateChanged()` (and `PropertiesChanged`) of the same change. Several events of one change come
  in this order: what left the screen, what changed on it, what came on it, then removals from the
  queue. Every field is always present: `event`, `overlay_id`, `key` (or `null`),
  `content_type`, `presentation` (after the event; for `dismissed` the last one), `camera` (the
  entity of a single camera, else `null`), `cameras` (every camera entity, `[]` if none),
  `experience` (or `null`), `reason`. `event` is `shown` (on screen, new or from the queue),
  `updated` (a `show` with its `key` replaced the content in place, same `overlay_id`),
  `expanded`, `minimized`, `hidden` (a higher priority overlay took the screen; it waits at the
  head of the queue and comes back with `shown`) or `dismissed` (gone, from the screen or the
  queue). `reason` is `null` except for `dismissed` and `hidden`: `timeout` (its duration ran
  out), `user` (Back, or a command from any D-Bus client other than the bridge, and the answer to
  a request a person made on the television), `command` (a command from the bridge), `locked`,
  `error` (its camera gave up), `preempted` (only with `hidden`). Nothing is dismissed by
  replacement: a keyed `show` gives `updated`, a higher priority gives `hidden`.
- `last_dismissed`: `null`, or the last `dismissed` event with `at` (UTC seconds, a whole
  number), so a client that connects later can tell why the last overlay went. It is kept in
  memory only.

Input: passive overlays take no keyboard focus and have an empty input region. Interactive and
fullscreen take exclusive keyboard focus; Back (Escape, `Back`, `BrowserBack`) minimizes an
expanded overlay or dismisses a directly opened experience.

## 3. Ambient

`State`: `idle`, `active`.

`get_state` adds: `enabled` (bool: idle activation allowed), `source` (`scenic` or `immich`),
`collection` (id), `collections` (list of `{"id", "name"}`), `style` (`kenburns`, `pan`,
`crossfade`, `still`), `interval` (seconds), `show_clock`, `show_date`, `show_music` (bools),
`idle_timeout` (seconds), `immich` (`{"configured", "connected", "albums": [ids], "people": [ids],
"people_match": "any" | "all", "favorites"}`; never names, URLs or keys), `current`
(`null` or `{"title", "region", "attribution", "kind": "image" | "video"}`; for Immich photos
`title` and `region` are `null` unless `expose_photo_details` is on).

| Command | Arguments | Result |
| --- | --- | --- |
| `start` | `reason` optional `[a-z_]{1,32}` | `{}`; `locked` when the session is locked |
| `stop` | none | `{}` |
| `next` | none | `{}`; `not_ready` when idle |
| `configure` | any of: `enabled`, `source`, `collection`, `style`, `interval` 5..3600, `show_clock`, `show_date`, `show_music`, `idle_timeout` 30..86400, `albums` (list of ≤ 50 ids), `people` (≤ 20 ids), `people_match`, `favorites`, `tags` (≤ 20 ids), `taken_after`, `taken_before` (ISO dates), `media` `photos` \| `videos` \| `both` | the new settings, same keys |
| `get_state` | none | above |

`configure` also accepts `motion` (`full`, `reduced`, `none`), `cache_limit_mb` 64..65536,
`paused_video_timeout` 0..86400, `expose_photo_details` (bool) and `overscan` 0..10 (percent).
The numbers are whole numbers; `taken_after` and `taken_before` also take `null` (no limit).

Since Ambient 0.5, `configure` also accepts, and `get_state` reports:

- `min_resolution`: `any`, `hd`, `4k`, `screen` (the pictures sharp enough to show);
- `burn_in_protection`: `off`, `standard`, `strong` (also sets the next three unless they are
  given);
- `clock_position`: `moving`, `top_left`, `top`, `top_right`, `right`, `bottom_right`, `bottom`,
  `bottom_left`, `left`;
- `text_color`: `white`, `shifting`, `dim`;
- `relocate_minutes`: 1..60;

and `get_state` adds `pictures` (`{"total", "eligible", "too_small", "unknown_size",
"showing_all"}`: the cached pictures and how many are sharp enough for `min_resolution`).

The Ambient release after 0.5.0 adds `picture_shape` (`any`, `panorama`: all pictures, or
panoramas only) to `configure` and `get_state`, the `style` value `panorama` (pan panoramas
only; `style` is then `kenburns`, `pan`, `crossfade`, `still` or `panorama`), and
`pictures.not_panorama`. The counts are exclusive, in this order: `unknown_size`,
`not_panorama`, `too_small`. A client offers `panorama` only to an Ambient that reports
`picture_shape`; an older Ambient refuses either with `invalid_request`. The contract-test kit
does not check these keys yet. A client tells an older Ambient by the
missing keys. `music_players`, `ignored_inhibitors` and `idle_source` are set on the television
only.

Since the next release of Ambient, `configure` also accepts, and `get_state` reports, `scenery`:
`photos` (default) or `motion`. `motion` streams licensed moving footage: `current.kind` is then
`video` and `current.attribution` credits the footage. Browsing, previewing or enabling it stores
nothing persistently. `get_state` adds `footage` (`{"available": bool, "scene": id or null,
"offline": [ids]}`: whether moving footage is available, the scene shown, the scenes that have an
offline copy). Offline copies are made only by an explicit action in the settings window
(`org.bigscreen.Ambient.Local`, section 10), never by `configure`. With `motion`, Ambient falls
back to photos when the network is unavailable or the stream cannot be decoded smoothly. A
client offers `motion` only to an Ambient that reports `scenery`; an older Ambient refuses the key
with `invalid_request`. The contract-test kit does not check these keys yet.

`albums` and `tags` match ANY of the listed ids; `people_match` applies to people only.

`configure` cannot set the Immich URL or API key: those are entered on the television. A local
interface `org.bigscreen.Ambient.Local` on the same object has `OpenSettings()`; the bridge does
not forward it.

## 4. Assist

`State`: `idle`, `wake`, `listening`, `processing`, `responding`, `executing`, `error`.
(`cancelled` is shown as a transition and returns to `idle`.)

`get_state` adds: `wake_word` (`{"enabled", "mode": "local" | "home_assistant" | "off",
"phrases": [...]}`), `microphone` (`{"available", "muted"}`), `home_assistant`
(`{"configured", "connected"}`), `pipeline` (name or `null`), `conversation` (bool: a follow-up
is possible), `partial_transcription` (bool: a local streaming engine is installed),
`last_outcome` (`"done"`, `"cancelled"`, `"error"` or `null` before the first activation: how the
most recent activation ended; set before `State` returns to `idle`).

| Command | Arguments | Result |
| --- | --- | --- |
| `activate` | `source` optional `remote` \| `wake_word` \| `home_assistant` \| `cli` | `{}`; `unavailable` without microphone or Home Assistant |
| `cancel` | none | `{}`; `{"action": "dismissed"}` while a question asked back waits for a press (`follow_up` `press`): the question and its conversation are dismissed |
| `set_wake_word` | `enabled` bool, `mode` optional | new `wake_word` object |
| `set_muted` | `muted` bool | `{"muted"}` |
| `get_state` | none | above |

Since Assist 0.5 (not yet checked by the contract-test kit):

- `activate` also takes `mode`: `listen` (default) or `hold`;
- `toggle` (`source` optional) → `{"action": "activate" | "cancel"}`: `activate` when idle,
  else `cancel`;
- `finish` (none) → `{}`: ends a turn held open by `mode: "hold"`, nothing otherwise;
- `prepare` (none) → `{"prepared"}`: for a remote's button only (below).

Assist 0.5 lists `finish` in `capabilities` always (`activate`, `prepare` and `toggle` only
while a turn could start), and reports `mode` in `get_state`: `listen` or `hold` during a turn, `null` otherwise. A held turn
ends at `finish`, after the setting `max_hold` (5..60 s), or when the caller that started it
leaves the bus. `prepare` opens the microphone and keeps up to 3 s in memory for the turn a
remote's press or hold starts; the bridge does not forward it. The settings `max_hold` and
`microphone` are in the local interface only (section 10).

Since the next release of Assist (not yet checked by the contract-test kit):

- `toggle` → `{"action": "activate" | "send" | "restart" | "cancel"}`. `activate` when idle.
  `send` while the person's own turn listens: what was heard is sent at once. `restart` anywhere
  else in a turn (`processing`, `responding`, `executing`, `error`, or a follow-up turn
  listening): the old turn stops, its speech is silenced, its conversation is forgotten, and a
  fresh turn listens on the same press, from a microphone stream opened afresh. The new turn
  counts as started with `source` `remote`. `cancel` only when no turn could start (for example
  muted): the old turn stops and nothing listens. After a restart nothing of the old turn
  (transcript, answer, speech, follow-up) has any effect; its `last_outcome` is `error` when it
  was in `error`, else `cancelled`. Push-to-talk (`prepare`, `activate` with `mode: "hold"`,
  `finish`) is unchanged.
- Follow-up questions. Whether Home Assistant asks a question back is its own structured
  decision, `continue_conversation: true` in `intent-end`. It is never inferred from the text,
  and it counts only in a turn in which words were understood. The setting `follow_up` (local
  interface, section 10) is `auto` (the default; a settings file that says `press` keeps it) or
  `press`. With `auto`, exactly one follow-up turn listens, in the same conversation, once the
  question has been spoken to its end (with speech off, after the time it takes to read). It
  listens for at most 15 s (less when `listen_timeout` is lower), ends early at the end of
  speech, and ends silently when nobody speaks: nothing is sent and `last_outcome` is `done`. It
  never opens after the answer could not be played, while muted, locked, without a microphone or
  with Home Assistant disconnected, after `cancel`, after the conversation window has expired, or
  in an exchange not started at the television. The `activate` sources `remote`, `wake_word` and
  `cli` qualify, and so does Home Assistant's own wake word detection; `home_assistant` does not.
  A further follow-up needs a new utterance and a new decision. The microphone is closed while
  Home Assistant processes and speaks. With `press`, the turn ends and the next press of the
  button answers, in the same conversation.
- `back` (none) → `{"action": "collapsed" | "dismissed" | "none"}`. `collapsed`: a card that
  Assist opened was open; Assist dismisses it on Glance, and the compact overlay shows the same
  question and answer again for the time it takes to read them. Nothing is asked or spoken again.
  `dismissed`: something else of Assist was on screen; the turn is cancelled, the microphone
  closed, the speech stopped, the conversation ended and the overlay removed. Keyboard focus
  never left the application underneath, because the Assist overlay takes none. `none`: nothing
  of Assist was on screen. One `back` does exactly one of these. A card that Glance closes itself
  (its own Back, while it has the keyboard) ends in the same state as `collapsed`: Assist sees it
  gone through Glance's `StateChanged` and `get_state`.
- `expand` (none) → `{"experience": s}`: opens the card of the answer on screen as a Glance
  experience, with Glance's `open` (section 2). A card opens only on `expand`, never by itself.
  Errors: `not_found` when nothing on screen has a card, or when the exchange ended or moved on
  while Glance opened it; `busy` when Glance queued the card behind something it shows; Glance's
  own error code when it refused `open` (`timeout` when it did not answer within 5 s,
  `internal` when its reply was not a section 1 reply); and
  `unavailable` when Glance is not on the bus or answered with a code outside section 1's list.
  In the `not_found` and `busy` cases the card Glance opened is dismissed again.
- `back` and `expand` are listed in `capabilities` always. A client tells an Assist without them
  by their absence from `capabilities`, and by the missing `presented` key.
- Read-only properties, each with `PropertiesChanged`: `Presented` (`b`): true while anything of
  Assist is on screen (a turn, an answer still shown, a question waiting for a press, the compact
  overlay brought back by `back`, or a card it opened); it exists so the remote can route Back
  with a state condition (section 8). `Expandable` (`b`): the answer on screen has a card, Glance
  offers that experience, and no card is open. `Expanded` (`s`): the Glance experience id of the
  open card, `""` when none. `get_state` adds `presented` (bool), `expanded` (the experience id
  or `null`) and `expandable` (the experience id `expand` would open, or `null`).
- Cards are Glance experiences that Assist opens with Glance's `open` (section 2) and
  `"presentation": "interactive"`, every card, never fullscreen. A card is offered only when
  Glance is on the bus, accepts `open`, and lists the experience in `experiences` with
  `interactive` in its `presentations`; an entry without a `presentations` list is offered
  anyway, and an empty list is not. A refusal (for example `invalid_request` for the
  presentation) is passed through by `expand`, and the compact answer stays. Assist tells that its
  card is shown by Glance's `active.overlay_id`, not by `experience`. Assist never draws a card.
  A card belongs to its answer: once that turn is over, cancelled, dismissed or followed by
  another, it is no longer offered, and a card that is already open stays on Glance as Glance's
  own. Closing a timer card never stops the timer.
- What is built today: the weather card (Glance's `weather`). Home Assistant's `intent-end`
  carries no forecast, so Assist asks Home Assistant separately for the weather entity's state and
  its hourly forecast (`weather.get_forecasts`) and sends the current conditions and the next six
  hours. Video cards are not supplied with data.
- Voice timers (since the Assist release with voice timers; not yet checked by the contract-test
  kit). Once per Home Assistant connection Assist sends the integration's
  `bigscreen_bridge/timers/subscribe` (section 7), with `bridge_id` when the bridge's `Status()`
  gives `snapshot.device_id`, and puts the returned `device_id` into every `assist_pipeline/run`.
  Any refusal (`unknown_command`, `not_found`, anything else) means no timers until the next
  connection: runs go without `device_id` and nothing changes. A running timer `started` or
  `updated` while a turn is being answered (`processing` or `responding`, before its
  `intent-end`) makes that answer offer Glance's `timer` card (`interactive`; `ends_at`,
  `duration` at most 86400, `label` the timer's name) through `expand`, as any card; the offer is
  withdrawn while the timer is not running. A countdown Assist opened follows its timer, also
  after later turns: paused, cancelled or finished, it is dismissed (if it is the card of the
  answer on screen, that answer comes back); with a new end it is opened again. Closing it never
  touches the timer. Assist never announces a finished timer (the integration does, section 7).
  The device id is not in `get_state`.

`set_wake_word` with `enabled: true` and `mode: "off"` is `invalid_request`; `enabled: false`
keeps the stored mode; a mode this installation cannot provide is `unsupported`.

For the overlay only (not part of the bridge contract): property `Streaming` (`b`), true whenever
captured audio is being sent to Home Assistant; and the signals `Level(d)` 0..1 at most 25 times a
second while listening; `Transcript(s text, b final)`; `Response(s text)`. Since the next
release of Assist also the signal `Playback(s status)`: `"failed"` when the spoken answer could
not be played (the answer text stays on screen).

## 5. Media interruptions

Owned by the bridge, which already pauses and resumes players with receipts
(`sessions.py`). Added local interface on the bridge's existing object:

`org.bigscreen.Bridge.Interruptions` at `/org/bigscreen/Bridge`

- `Begin(s owner, s reason) -> s id`: `owner` is `glance`, `ambient`, `assist` or `cast`
  (Couchloom Cast, section 14). The bridge reads
  every player, pauses those that are playing, and records a receipt per paused player under this
  interruption. Returns at once with an id even when nothing was playing.
- `End(s id)`: removes the interruption. A player is resumed only if a receipt of this bridge
  still exists for it, its content identity is unchanged, it is still paused, and **no other**
  interruption holds a receipt for it. A player the user paused, stopped, changed or resumed
  meanwhile is left alone and its receipts are dropped. Unknown id: no error, nothing happens. An
  owner can also ask that its players stay paused ("Whether the players may resume" below).
- `Guard(s owner, s reason) -> s id`: for a surface that takes keyboard focus without wanting
  media paused (TV controls, an expanded camera with `pause_media` off). The bridge records the
  players that are playing and pauses nothing. `End` resumes those that paused **themselves**
  meanwhile (an application that pauses when it loses focus), under the same conditions as above.
- `List() -> s`: JSON list of `{"id", "owner", "reason", "players": [...]}`.
- `Begin` and `Guard` reply within 1 second, also while the bridge is busy with a slow command;
  the pausing continues in the background and `End` waits for it. Callers time out no sooner
  than 1.5 seconds.
- The owner is identified by its well-known name (`org.bigscreen.Glance`, `.Ambient`, `.Assist`,
  `.Cast`),
  not by the calling connection. `Begin` or `Guard` for an owner whose name is not on the bus
  fails with the D-Bus error `org.bigscreen.Bridge.Error.UnknownOwner`. When that name loses its
  owner, its interruptions are ended as if `End(s id)` was called, so a crashed component never
  leaves the television paused, unless it asked for that at `Begin`. An interruption older than
  6 hours is dropped without resuming.
- Interruptions are held in memory: a bridge restart forgets them and resumes nothing.

Order matters for apps that pause themselves when they lose focus (Stremio TV does): a component
calls `Begin` and waits for the reply **before** it maps a surface that takes keyboard focus, and
calls `End` **after** it has given focus back. The bridge counts a pause the app made itself
between `Begin` and `End` as the bridge's own, because the player was playing at `Begin`.

Passive overlays never call `Begin`. Without the bridge on the bus, `pause_media` does nothing
and the component carries on.

### Who owns the sound output

Added by the next releases of the bridge and Stremio TV. The contract-test kit does not check it
yet; its fake bridge offers it.

**The problem.** With Dolby or DTS passthrough, one application has the television's sound output
to itself. Stremio TV often opens the ALSA device directly, past PipeWire, and a plain pause leaves
it open. Anything else that wants to make sound (a phone mirrored with audio, AirPlay, music) then
finds the device taken. Stremio TV lets go when its window loses the focus, but an audio-only cast
opens no window. So whoever needs the sound asks for it, and is told whether it is free.

**The application.** An application that can close its audio output on request lists the
capability `release_audio` in `get_state` and reports the boolean `audio_open` in `media`: true
while its player holds an audio output, whichever driver or format. Its `pause` then takes
`release_audio: true`: pause and close the output, also when already paused. The next `play` opens
it again. A change of `audio_open` emits `StateChanged`. Stremio TV is the only one so far. The
bridge repeats the value as `audio_open` on its `apps` and `sessions` entries (section 6); `null`
means the application does not say, as with every player known only through MPRIS.

**The bridge.** D-Bus has no optional arguments, so `Begin` and `End` also exist with one more
argument, `options`, a JSON object:

- `Begin(s owner, s reason, s options) -> s result` with `{"release_audio": true}`: as `Begin`,
  but the playing players also close their audio output where the application can, and so does a
  player that is already paused and reports `audio_open: true` (without a receipt: it was not
  playing, so nothing resumes it). The result is a JSON object: `{"interruption_id", "players":
  [{"player", "app", "released"}]}`. `released` is `true` (closed), `false` (not confirmed in time)
  or `null` (the application cannot tell). An empty list means nothing was playing and nothing
  reported an open output.
- It replies when every application that can tell has closed its output, and within 3 seconds in
  any case. Callers time out no sooner than 4 seconds. `Begin` without options still replies
  within 1 second.
- `End(s id, s options)` with `{"resume": bool}`, which `Begin` takes too: see "Whether the players
  may resume".
- `List` adds `"release_audio": true` and `"released": {"<player>": true | false | null}` to such an
  interruption, read at that moment, and `"resume": bool` to one whose `Begin` gave it.
- Unknown or mistyped options fail with `org.freedesktop.DBus.Error.InvalidArgs`.
- Over the WebSocket, `interrupt_begin` takes `release_audio` and `resume`, and `interrupt_end`
  takes `resume`, all boolean, with the same result.

An explicit player command during the interruption takes the player back, as for any
interruption. Music Assistant's player is never paused this way.

**Whether the players may resume.** `resume` can be given to `Begin`, with or without
`release_audio`, and to `End`:

- What `End` says wins. Without it, what `Begin` said applies, however the interruption ends: a plain
  `End`, or an owner that crashed, restarted or left the bus. Said by neither: the rules at the top
  of this section, as before.
- `true` means those same rules. It starts nothing they would not start, so an interruption dropped
  after 6 hours still resumes nothing.
- `false` leaves the interruption's players paused, also for every other interruption that holds
  them. One interruption that ends with `false` is enough, in whatever order they end and whatever
  the others say, and one dropped after 6 hours counts.

**Who needs the sound** (Couchloom Cast, before any session that makes sound):

1. Own its bus name, call `Begin` with `release_audio` and with `resume` from its setting, and wait
   for the reply before opening the sound output. The default is to keep the film paused
   (`"resume": false`), and it then holds if the owner crashes.
2. Start anyway when a player reports `false` or `null`, and if the output cannot be opened, say
   that the sound is unavailable and why.
3. When the session ends, close its own output first, then call `End` with `resume` from its
   setting, which may have changed meanwhile.

**Older peers.**

| Older | What happens |
| --- | --- |
| Stremio TV without `release_audio` | It is only paused, and `released` is `null`. The output becomes free only when its window loses the focus. |
| Bridge without the options | `Begin` with options fails with `org.freedesktop.DBus.Error.UnknownMethod` (over the WebSocket `invalid_request`). Call the plain `Begin`; nothing confirms the output is free. To keep the film paused, see below: the plain `End` resumes it. |
| Bridge with the options, but without `resume` on `Begin` | `Begin` fails with `org.freedesktop.DBus.Error.InvalidArgs` (over the WebSocket `invalid_request`) and starts nothing. Call it again with `release_audio` alone. `End` takes `resume`, but if the owner crashes the film may resume: see below. |
| A caller that uses no options | Nothing changes. |

Introspection does not show whether `Begin` knows `resume`, so a caller tries the newest form first
and falls back on the error. With either older bridge, a caller that wants the film to stay paused
sends an explicit `pause` right after `Begin`, through `Control.Execute`
(`{"id", "command": "pause", "app"}`), for every `app` the result names, or for every app that was
playing before a plain `Begin`. That command takes the player back, so nothing resumes it, whether
the owner ends the interruption or crashes. Two gaps remain, and there the film may resume: a crash
between the two calls, and a player whose `app` is `null`.

## 6. Bridge WebSocket additions (protocol stays 1)

The integration's client ignores unknown message types and unknown snapshot keys, and rejects any
`protocol` other than 1, so everything here is additive.

Snapshot key `components`: `{"glance": {...}, "ambient": {...}, "assist": {...}}`. A key is
present only when that component's bus name has an owner. Each value is that component's
`get_state` result. Absent key = not installed or not running; clients create entities only for
present keys.

Snapshot key `features`: sorted list of strings a client may test, starting with `components`,
`events`, `interruptions`.

Commands (all validated by the bridge with the same rules as section 1, then forwarded as one
`Execute`; component errors pass through with their code):

| Bridge command | Forwards to |
| --- | --- |
| `glance_show`, `glance_open`, `glance_expand`, `glance_minimize`, `glance_dismiss`, `glance_toggle` | Glance `show`, `open`, … |
| `ambient_start`, `ambient_stop`, `ambient_next`, `ambient_configure` | Ambient |
| `assist_activate`, `assist_toggle`, `assist_finish`, `assist_cancel`, `assist_set_wake_word`, `assist_set_muted` | Assist (`assist_toggle`, `assist_finish` and `mode` need Assist 0.5: else `unsupported`) |
| `cast_send`, `cast_enqueue`, `cast_stop`, `cast_control` (since the next release of the bridge) | Couchloom Cast (section 14) |
| `interrupt_begin` (`owner` is always `home_assistant`, `reason`; result `{"interruption_id"}`; optional `release_audio` and `resume`, section 5), `interrupt_end` (`interruption_id`; `id` is the request id; optional `resume`, section 5) | the interruption manager |

A command for a component that is not on the bus fails with `unsupported`. The bridge checks
`ambient_configure` against the keys and values of section 3 (the Ambient 0.5 keys included) and
refuses any other key or value with `invalid_request`; Assist's `prepare` is not a bridge command.
Since the next release of the bridge, `ambient_configure` also accepts `scenery` (`photos`,
`motion`), and `components.ambient` passes `scenery` and `footage` on unchanged.

A `home_assistant` interruption ends only by `interrupt_end` or the 6 hour expiry. A dropped
WebSocket does not end it: a network fault must not resume a film.

Events: `{"type": "event", "event": "<name>", "at": <UTC seconds>, "data": {...}}`, sent to every
connected client. The bridge derives them from changes between component snapshots, so components
need no event channel of their own:

`assist_activated`, `assist_completed` (`data.outcome`: `done`, `cancelled`, `error`),
`ambient_started`, `ambient_stopped`, `overlay_shown`, `overlay_expanded`, `overlay_minimized`,
`overlay_dismissed`, `overlay_updated`, `overlay_hidden` (below), `experience_opened`,
`experience_closed`, `component_available`, `component_unavailable`. `assist_completed.outcome` is Assist's `last_outcome` when the state has
it; otherwise it is inferred from the state that was left (`error` → `error`; `responding` or
`executing` → `done`; anything else → `cancelled`). `data` carries ids and types only, never URLs or text the user spoke.

Since the next release of the bridge, `features` also lists `overlay_lifecycle`, and with it:

- Every overlay event carries `overlay_id`, `key`, `content_type`, `presentation`, `camera` (the
  entity of a single camera) and `experience`, `null` when Glance does not report one.
  `overlay_shown` (new, or back from the queue) adds `priority` and `expires_at` (`null`: until
  dismissed). `overlay_expanded` and `overlay_minimized` carry the new presentation.
- `overlay_updated`: a `glance_show` with the same `key` changed `key`, `content_type`, `camera`
  or `experience` in place; `overlay_id` stays.
- `overlay_hidden`, `reason` `preempted`: a higher priority overlay took the screen; this one waits
  and comes back with `overlay_shown`. Only with a Glance that has `overlay_events`.
- `overlay_dismissed` adds `reason`: Glance's own (`timeout`, `user`, `command`, `locked`,
  `error`, section 2), `unavailable` when Glance left the bus while showing it (sent before
  `component_unavailable`), or `unknown` from a Glance without reasons. An overlay that came and
  went between two reads, and a queued one that was dismissed, are reported from
  `last_dismissed` alone, with the fields it has.
- The bridge derives these from successive Glance states (`active`, `last_dismissed`), not from
  `OverlayEvent`, so a state frame still comes before its events. Events go only to clients
  connected at the time and are never replayed; a client that connects reads
  `components.glance.active` and `components.glance.last_dismissed`.
- `glance_expand`, `glance_minimize` and `glance_dismiss` take `key` (`[a-z0-9_.-]{1,64}`)
  instead of `overlay_id`; with `overlay_id` or `all` as well it is `invalid_request`. A Glance
  with `key_targets` gets the key as it is. For an older Glance the bridge looks the key up in
  `active` and forwards that `overlay_id`; `not_found` when no overlay with that key is on screen.

Voice timers need no bridge command or event. The bridge's `device_id` (`snapshot.device_id`,
also in the local `Status()`) is what Assist passes as `bridge_id` (section 7).

One event goes the other way round, for requests made on the television that only Home Assistant
can resolve (for example the command line `plasma-glance show --camera camera.front_door`, which
has an entity id but no stream URL): `{"type": "event", "event": "glance_request",
"data": {"request_id", "command": "show" | "open", "arguments": {...with content.entity, no
sources}}}`. The integration resolves the entity to signed sources and answers with an ordinary
`glance_show` or `glance_open`. Glance sends such a request through
`org.bigscreen.Bridge.Requests.Glance(s json) -> s` on the bridge's object: the argument is
`{"request_id", "command", "arguments"}` and the reply is a section 1 envelope with
`result: {"delivered": true}`, or the error `unavailable` when no client is connected. Only
camera content can be requested this way (`url` or `sources` present: `invalid_request`).
`delivered` means sent, not granted: the integration answers only for cameras it is allowed to
give that television (section 7) and stays silent otherwise, so Glance gives up after 10 seconds
and shows that the camera is unavailable.

Local commands for programs on the television (Glance's TV controls): interface
`org.bigscreen.Bridge.Control` on the bridge's object, method `Execute(s) -> s` with the section 1
envelope. It accepts only `get_state`, `focus`, `play`, `pause`, `stop`, `seek`, `set_volume`,
`mute`, `unmute`, `update_check` and `update_install` (section 11), with the arguments and
validation of the same WebSocket commands. The
session bus is trusted as the logged-in user, as for the bridge's existing Status interface.
`focus` cannot bring back "the previous application": it takes the bridge's fixed application
list and launches an application that has no window. That is why the remote does this itself,
through KWin (section 8).

## 7. Home Assistant integration additions

Actions (domain `bigscreen_bridge`, each targets one or more Bigscreen devices):
`show_overlay`, `open_experience`, `expand_overlay`, `minimize_overlay`, `dismiss_overlay`,
`start_ambient`, `stop_ambient`, `configure_ambient` (the keys of section 3), `activate_assistant`
(`mode` optional), `toggle_assistant`, `finish_assistant`, `cancel_assistant`, `launch_application`
(the bridge's fixed application list only; this is the existing `focus`).

For camera content the integration turns `camera_entity` into `sources`, in this order: the HLS
URL from the camera's stream when the camera supports it, then a signed
`/api/camera_proxy_stream/<entity>` path, then a signed `/api/camera_proxy/<entity>` path, each
prefixed with the Home Assistant URL the television can reach (the integration option
`television_url`, default: the internal URL). Signed paths expire; their lifetime is the overlay
duration plus a margin, at most 1 hour, and Glance asks again through `glance_request` when a
persistent overlay outlives them. The HLS URL carries its own token in the path and is not
signed. Signed paths use Home Assistant's read-only content user.

A `glance_request` from the television is answered only for a camera the integration has already
sent to that television since it was loaded, or one listed in the integration option
`television_cameras`. Without this rule any program on the television's session bus could obtain
a signed URL for any camera in the house.

Entities, created only for components present in the snapshot: `switch` Ambient enabled, Assist
wake word; `select` Ambient source, collection, style; Glance camera on screen (when Glance
offers the `camera` experience); Assist wake word mode; `select` Ambient picture quality,
pictures to show (when Ambient reports `picture_shape`), burn-in protection, clock position, text colour and `number` Ambient move clock every
(configuration, from Ambient 0.5); `sensor` Ambient pictures (diagnostic); `button` Ambient
start, stop, next; Glance expand, minimize, dismiss; Assist activate, stop, and start or stop
(from Assist 0.5); `binary_sensor` Glance
active, Ambient active; `sensor` Assist state, active experience; `event` entity per component
carrying the events of section 6. The same events are fired on the Home Assistant bus as
`bigscreen_bridge_event`.

An entity for a setting or command an installed component does not have yet (an older Ambient
that does not report the key, an older Assist without `finish`) is unavailable, never an error.

An `update` entity for the bridge itself, created only when the snapshot has the key `update`
(section 11): Install sends `update_install` with `even_if_playing: true`, Check for updates sends
`update_check`.

Since the next release of the integration:

- `expand_overlay`, `minimize_overlay` and `dismiss_overlay` take `key` instead of `overlay_id`
  (`dismiss_overlay` not with `all` either). With a bridge that lists `overlay_lifecycle` the key
  is sent as is; otherwise the integration looks it up in `components.glance.active`. A dismiss by
  key of an overlay that is gone does nothing. The option "Camera on screen duration" (seconds, 0
  until dismissed; unset: Glance's default) applies to the camera select.
- Entities: `sensor` Overlay on screen (`none`, `passive`, `interactive`, `fullscreen`; attributes
  of the active overlay and, from a Glance that reports it, of `last_dismissed`); `button` Dismiss
  camera and Expand camera, available only while a camera is on screen; `select` Ambient scenery
  and diagnostic `sensor` Ambient footage, unavailable with an Ambient without `scenery`. The
  Glance event entity also carries `overlay_updated` and `overlay_hidden`.
- Voice timers. While its entry is loaded, the television's device registers Home Assistant's
  timer handler, so voice timers can be set for it. Websocket command
  `{"type": "bigscreen_bridge/timers/subscribe", "bridge_id": optional, 1..128}`: `bridge_id` is
  the bridge's `device_id`; without it, the only television. `not_found` when no single television
  matches; a Home Assistant without this release answers `unknown_command`. The result is `null`,
  then at once the event `{"type": "timers", "device_id", "timers": [timer, ...]}` (again after the
  integration reloads), then `{"type": "started" | "updated" | "cancelled" | "finished",
  "device_id", "timer"}` per change, until unsubscribed. `device_id` is the television's Home
  Assistant device id. A timer is `{"id", "name" (or null), "seconds_left", "total_seconds",
  "active", "ends_at" (UTC seconds, null while paused), "language"}`. The bus event
  `bigscreen_bridge_event` gets the types `timer_started`, `timer_updated`, `timer_cancelled` and
  `timer_finished` (`timer_id`, `seconds_left`, `total_seconds`, `active`; never the name).
- A finished timer is shown by the integration with `glance_show` of a `notification`: `title`
  "Timer finished" in the timer's language, `message` the timer's name (printable characters,
  stripped, at most 500) or else its length (`5:00`, `1:05:00`), `key` `timer.<id in lower case>`,
  default priority. When it cannot be shown (television off, disconnected, locked) it is dropped,
  not queued. The bridge checks it like any `glance_show`: `key` at most 64 of `[a-z0-9_.-]`,
  `title` 1..200, `message` 1..500 without control characters.

## 8. Remote additions

Action type `dbus`: `{ dbus = { service, path, interface, method, args = [...] } }`. Strings,
integers, floats and booleans only, sent as `s`, `i` (`x` beyond 32 bits), `d` and `b`; fire and
forget; fails open when the service is absent. A `dbus` action may start a service that has a
D-Bus activation file; evaluating a condition never starts one.
Component actions use it to call `Execute` with a fixed request. The text `{id}` in a string
argument is replaced by a new UUID on every press (the same one in every argument of that call),
which gives each request its id; nothing else is substituted.

State conditions: `[state.NAME]` with `service`, `path`, `interface`, `property`; and on a button
an ordered `when = [ { state = "NAME", equals = "value" | in = [...], tap = ..., hold = ..., repeat = ..., double = ..., inherit = true | normal = true } ]`
list tried before the existing `apps` / `global` / `default` bindings. Values are compared as exact text (booleans as
`true`/`false`, integers in decimal; other types match nothing), and reading a state never starts
its service. A condition whose service
is absent or whose value does not match is false, so a button keeps its existing behaviour when a
component is not installed or shows nothing.

A state is unknown, and so matches nothing, until its first read has answered; the cache then
follows `PropertiesChanged`, which section 1 requires every component to emit for `State`.

Shipped presets (off until the user assigns them to a button): assistant activate / cancel; Glance
expand, minimize, dismiss, toggle, open TV controls; Ambient start, stop.

For phone remotes (Couchloom Cast, section 14), since the next release of the remote:

- Interface `org.bigscreen.Remote.Navigation` on `/org/bigscreen/Remote`: `Press(s key)` presses
  and releases one key on the remote's action keyboard, exactly as the TV's own remote's buttons
  arriving over CEC do: `up`, `down`, `left`, `right`, `ok` (Enter), `back` (Back), `home` (Home
  page). Any other value fails with `org.bigscreen.Remote.Error.InvalidKey`. Property `Keys` (`as`)
  lists the keys `Press` accepts. It types no text, sends no CEC and takes no key code; the key goes
  to the window in front without button bindings or Back routing. A caller that does not find the
  interface (an older remote) offers no keys.
- Property `VolumeTarget` (`s`: `tv`, `audio`, `auto`) on `org.bigscreen.Remote`: the configured
  `cec.volume_target`, so a caller can say where volume steps go. CEC volume is steps only
  (`VolumeUp`, `VolumeDown`, `Mute`, a toggle): no caller may show a percentage for it.

Since the next release of the remote:

- Gesture `double` on a binding, also inside a `when` entry (`double = ...` beside `tap`,
  `hold`). It runs when a second short press of the same key goes down within `timing.double_ms`
  (default 300) of the first being let go. It runs alone: the second press runs no `tap`,
  `press` or `hold`. A binding with `double` delays its single press by `double_ms`: then its
  `tap` runs, or the key as normal when it has no `tap`. Another key pressed meanwhile ends the
  wait, and the single press runs first. `repeat` cannot be combined with `double`. A binding
  without `double` waits for nothing and is unchanged. The settings app does not offer `double`
  on the keys that move around the screen (arrows, OK, Back).
- The preset `glance-tv-controls` is named "Open Glance quick menu". Its request is unchanged:
  Glance `open` with `experience` `tv-controls`. D-Bus activation starts Glance when it is not
  running.

Also since the next release of the remote:

- A `when` entry may say `normal = true` instead of an action: while it holds, the key does what
  it does with no button on it (passed on, pressed and released as on the remote), and the
  entries after it are not tried. It takes no `tap`, `hold`, `repeat`, `press` or `release`.
  What a press does is decided as the key goes down; a key passed on is released exactly once.
- One built-in state needs no `[state.NAME]` table: `previous_app`. It is `true` while the home
  screen (Plasma's desktop window) is in front and the application that was in front before it
  (a normal window the task bar shows) is still open, else `false`. The remote keeps that window
  in memory only, from its own KWin script, and forgets it when the window closes, when the
  session locks, when KWin restarts and when the daemon restarts. Until KWin has reported, the
  state is unknown and matches nothing. A `[state.previous_app]` table in the file comes first.
- Action `{ focus = "previous" }`: KWin activates the remembered window. Without KWin it does
  nothing and logs a warning.
- Presets "Assistant: back" (Assist `Execute` `back`) and "Go back to the previous app"
  (`{ focus = "previous" }`).
- `inherit = true` on a `when` entry: while it holds, the `tap`, `hold` and `double` it sets
  replace the button's own, and the rest of the button's binding stays (a `hold` it sets comes
  with its own `press` and `release`; a repeating `tap` keeps repeating only with nothing added
  beside it). Without `inherit` an entry is the button's whole binding, as before. An older
  remote refuses a file with `inherit`.
- Overlay actions: the settings app can give a button's press, press twice or hold "Dismiss the
  overlay" or "Expand the overlay": one `when` entry `{ state = "glance", equals = "passive",
  inherit = true, <gesture> = <Glance Execute dismiss or expand, no arguments> }` after any
  written by hand, and `[state.glance]` (Glance `State`) when missing. It refuses, and says why,
  when `[state.glance]` reads another property or the button already has its own entry for a
  passive overlay. On arrows, OK and Back only hold can be given one.
- No preset opens an Assist card. A button can call Assist's `expand` with a `dbus` action, for
  example in a `when` entry on a `[state.NAME]` table for Assist's `Expandable` property.

Back routing (since the next release of the remote): an ordered `when` list at the front of the
Back button's list. The first match wins and a press runs one action:

1. Glance `State` in `interactive`, `fullscreen`: `normal = true`, so Glance gets an ordinary
   Back (section 2, Input) and nothing else happens.
2. Assist `Presented` = `true`: Assist `back` (section 4); the key is not passed on.
3. `previous_app` = `true`: `{ focus = "previous" }`; the key is not passed on.
4. Otherwise: the key as normal, to the window in front.

It is off until the user turns it on. The settings app turns the whole routing on or off in one
step ("Back closes the assistant"): it writes or removes exactly these three entries and the
`[state.glance]` (Glance `State`) and `[state.assist_presented]` (Assist `Presented`) tables;
entries written by hand keep their order after them. It refuses, and says why, rather than guess:
when one of those tables in the file names another property, when Back already has its own entry
for `glance`, `assist_presented` or `previous_app`, or when the three entries were changed by
hand. A Glance or Assist that is absent, or an Assist without `Presented`, is a state that is not
known, so its row does not apply.

This is why the Back press that closes a card (a Glance surface) cannot also dismiss Assist or
reach the application underneath: each further step needs a further press.

## 9. Stacking and coexistence

| Surface | Wayland role | Keyboard |
| --- | --- | --- |
| Ambient | ordinary fullscreen window | takes focus; any key dismisses |
| Glance passive | layer-shell `overlay`, empty input region | none |
| Glance interactive / fullscreen | layer-shell `overlay` | exclusive |
| Assist | layer-shell `overlay`, empty input region | none |
| Assist compact panel (next release) | layer-shell `overlay`, empty input region, anchored to the right edge | none |
| Assist card (next release) | a Glance `interactive` surface, opened with `open` | exclusive, by Glance's rules |

Measured on KWin 6.8.2: an `overlay` layer surface without keyboard interactivity leaves the
active window unchanged; with exclusive interactivity it becomes the active window. Only the
`overlay` layer is drawn above fullscreen windows.

- Assist and Glance appear above Ambient and above every application.
- Glance sets `State` to `interactive` or `fullscreen` (and emits `StateChanged`) **before** it
  maps the surface that takes the keyboard, so the bridge can keep reporting the application
  underneath as the active one.
- Assist stays available during a fullscreen Glance experience and never takes its focus.
- An Assist card is a Glance experience: its focus, Back and dismissal follow Glance's rules
  (section 2), and Glance's `State` reports it. Assist's compact panel still takes no keyboard.
- Ambient does not start **by idle** while Glance is `interactive` or `fullscreen`, while Assist
  is not `idle`, or while a video player reports `playing`. An explicit `start` (remote, voice,
  Home Assistant, command line) overrides these; only the lock refuses it. Glance and Assist read nothing from Ambient;
  Ambient reads their `State` property and treats an absent service as `idle`.
- When Ambient is active and a passive overlay arrives, Ambient keeps running underneath.
  Expanding the overlay keeps Ambient mapped; closing returns to it.
- While the session is locked: Glance refuses camera, image, video and dashboard content and
  `tv-controls` (`locked`), and dismisses what it shows; Ambient stops; Assist refuses to listen.
  A notification overlay that carries text is also refused, and so are the `timer` and `weather`
  experiences. Lock state is read from
  `org.freedesktop.ScreenSaver` `GetActive` and its `ActiveChanged` signal.
- Every component runs alone. A missing peer disables only the actions that need it.

## 10. Local interfaces and settings windows

Each component has a second interface on its object, `org.bigscreen.<Name>.Local`, for programs
on the television only. The bridge never forwards it, and links (`plasma-<name>://`) cannot reach
it.

| Interface | Members |
| --- | --- |
| `org.bigscreen.Glance.Local` | `OpenSettings()`, `CloseSettings()` (does nothing when the window is not open) |
| `org.bigscreen.Ambient.Local` | `OpenSettings()`; property `StartedBy` (`s`: `idle`, `request`, `none`) |
| `org.bigscreen.Assist.Local` | `OpenSettings()`, `GetSettings`, `Configure`, `Reset`, `TestConnection`, `SaveCredentials`, `ForgetHomeAssistant`, `Pipelines`, `Microphones`, `TestMicrophone`, `UpdateNow()`, `SetAutomaticUpdates(b)`; signal `Raise` |

- `OpenSettings()` shows the component's settings window, or raises it when it is already open
  (one window per component). While the session is locked it fails with
  `org.bigscreen.<Name>.Error.Locked`, and an open window closes when the session locks.
- The settings window changes settings only through the validation that `configure` uses. Keys
  that `configure` refuses from the bus or from Home Assistant (credentials, Ambient's
  `idle_source`, `music_players` and `ignored_inhibitors`) can be set there.
- Secrets are write-only: no method, property, signal or `get_state` returns a stored token or
  API key.
- Assist's other methods answer JSON `{"ok": ...}`; its errors are
  `org.bigscreen.Assist.Error.Locked`, `NotReady` and `Unavailable`.
- Every settings window is operated with Up, Down, Left, Right, OK and Back alone; Back
  (Escape, `Back`, `BrowserBack`) leaves an editor, then goes up a level, then closes.

## 11. Updates

A component's updater stages a newer release beside the running one and switches only while the
component's `State` is `idle`. A release that could not be switched is remembered and tried again
without the network:

- two minutes after the session starts (plus the timer's random delay);
- when the television wakes from suspend (logind `PrepareForSleep(false)`);
- when the component becomes idle again after being busy, at most once in ten minutes;
- at the nightly run.

Pictures that Ambient shows because the television is idle (`StartedBy` = `idle`) do not hold an
Ambient update back; a session that was asked for does. With the update timer disabled none of
these run; "Update now" in the settings window still works.

### The bridge's own updates

The bridge's updater (`bigscreen-bridge-update.service`, nightly by its timer) can also be started
by hand. It is described in full in the bridge's `docs/protocol.md`, section Updates; the names
other repositories rely on are:

- Snapshot key `update` (additive, section 6): `installed`, `latest`, `available`, `release_url`,
  `channel`, `auto`, `checked_at`, `check_error`, `running`, `phase` (`idle`, `starting`,
  `checking`, `waiting`, `installing`), `target`, `last_result` (`outcome`: `updated`,
  `rolled_back`, `failed`, `postponed`, `skipped`; `version`, `from`, `message`, `at`). `latest`,
  `available` and `checked_at` are `null` until a check has answered. A bridge without the key does
  not report updates; clients then offer nothing.
- `update_check` → the `update` object after asking for the release list (answered from a cache
  within a minute of the last check); `unavailable` when it cannot be reached.
- `update_install` (`even_if_playing`: boolean, default false) → `{"started", "installed",
  "version", "interrupts_playback"}`. It starts the unit through systemd and returns before the
  bridge restarts. It never chooses a version: always the newest release on the configured
  channel. Errors: `playing` (something plays and `even_if_playing` is not true), `up_to_date`,
  `busy` (an update is already installing), `unavailable`, `invalid_request`.
- Both are WebSocket commands and on `org.bigscreen.Bridge.Control` (section 6), not MQTT
  (`unsupported`). Control answers only the closed codes of section 1: `playing` becomes `busy`
  (its message names `even_if_playing`) and `up_to_date` becomes `not_found`.
- On the television, `bigscreen-bridge update` starts the unit and follows it to the end;
  `bigscreen-bridge update --check` only checks.

## 12. Pinned TLS between the integration and the bridge

Additive within version 1. Purpose: the integration must be able to tell that the peer is the
television it paired with before it sends a bearer token (a device that announces another
television's `device_id` over mDNS must not receive that television's token), and tokens and
pairing codes must not cross the LAN in clear.

### The bridge

- Serves the same routes (`/health`, `/pair`, `/ws`) on two listeners bound to its `host`: the
  existing plaintext port (`port`, default 8765), kept for older integrations, and a TLS port
  (`tls_port`, default `port + 1`, so 8766). `"tls": false` in its config.json turns TLS off.
- Its certificate is self-signed (EC P-256), made with `openssl` at start-up and kept beside its
  config (`tls.crt`; `tls.key` mode 0600), so updates and restarts keep it. A missing or unusable
  pair is replaced at start-up, with a journal warning.
- The **fingerprint** is SHA-256 over the certificate's DER encoding, 64 lowercase hex characters
  (`^[0-9a-f]{64}$`).
- While, and only while, the TLS listener is up it says so in four places: mDNS TXT key
  `tls_port=<n>` (the SRV port stays the plaintext port; the fingerprint is not announced);
  `/health` key `"tls_port": n`; snapshot key `"tls": {"port": n, "fingerprint": "..."}`; and the
  same `tls` object in the `/pair` reply. Without `openssl`, when the certificate cannot be made,
  or when the port is taken, it serves plaintext only and none of these appear: clients treat it
  like an older bridge.
- No new error codes. Older integrations ignore all four additions.

### The integration

Nothing learned from mDNS, `/health` or a newly discovered address is proof of identity. The
certificate is never checked against authorities, names or dates: only the fingerprint counts.

- **Pinned entry** (stores `tls_fingerprint`): every request (`/ws`, `/pair`, `/health`) goes to
  its `https://` URL with the certificate checked against the fingerprint right after the
  handshake and before any request is written. It never falls back to plaintext. A different
  certificate (the television's was regenerated, or another device answers) makes the device
  unavailable and raises a repair issue whose fix is pairing again; a new certificate is never
  accepted silently. An address change announced for the same `device_id` is followed
  automatically (host from the announcement, port from its `tls_port`), because the pinned
  handshake proves the peer before the token is sent. If the television stops offering TLS (for
  example the bridge was rolled back), the entry stays unavailable with a repair issue; it is not
  downgraded automatically.
- **New pairing**: when the announcement has `tls_port` (or, for an address typed as `http://`,
  `/health` reports one), the integration reads the certificate offered on that port without
  sending anything, pairs over TLS pinned to it, requires the reply's `tls.fingerprint` to be the
  same, connects pinned, checks `device_id`, and stores the `https://` URL with the fingerprint.
  Trust on first use, tied to the pairing code shown on the television. Without `tls_port`:
  plaintext as before, no pin.
- **Existing entry without a pin**: after connecting over plaintext to the address already stored
  (never to a newly discovered one), it reads `tls` from the snapshot, connects to the stored host
  on `tls.port` pinned to `tls.fingerprint`, and when that works with the same `device_id` and
  fingerprint, stores the `https://` URL and the fingerprint. On any failure it stays on plaintext
  and tries again on the next connection.
- **Unpinned entry and a discovered address change**: not followed automatically; the user
  confirms first, and no token is sent to the new address before that.
- An address typed as `https://` (a reverse proxy with a real certificate) keeps ordinary
  certificate verification and is not pinned.
- Pairing again (reauth) for a pinned entry reads the certificate offered at the stored host and
  TLS port, pairs pinned to it, and stores the new token and fingerprint: the accepted pairing
  code authorises the new pin.

### Versions

| Integration \ Bridge | Bridge without TLS | Bridge with TLS |
| --- | --- | --- |
| Without TLS support | as before | plaintext as before; the additions are ignored |
| With TLS support | plaintext, no pin; discovered address changes need confirmation | new pairings and upgraded entries pinned |

Either side can be released first. The bridge repository's integration tests run the real bridge
against the integration's `main` (or a same-named branch), which covers an older integration
against a bridge with TLS.

## 13. Screens that use KDE Bigscreen UI

Additive within version 1. A settings screen may use KDE's Bigscreen UI library
(`org.kde.bigscreen.ui`, imported always as `import org.kde.bigscreen.ui as BigscreenUI`) at the
one commit pinned in `versions.toml` (`[libraries.bigscreen-ui]`). `versions.toml` is the pin:
nothing that runs on a television names a commit. A CI script or a Flatpak manifest may hold a
copy of the commit (to build the library for its tests or its bundle), and that copy must equal
the pin. A component repository never copies the library's files, and never imports the Plasma
Bigscreen shell's private `org.kde.bigscreen` module in a screen that has adopted the library.

- **A separate process.** The screen runs in its own process, started from its launcher; the
  component's service, its unit, its start-up path, its self-test and its Python imports never
  refer to the module, to Kirigami or to Qt Quick.
- **A message when it is missing.** The screen's entry file imports only `QtQuick` and
  `QtQuick.Window` and loads the rest with a `Loader`. When that fails (the module is missing or
  does not fit), the window shows a plain message naming the module, saying that the service is
  unaffected and naming `bigscreen-suite doctor`, logs one line, and closes on OK or Back. There
  is no second implementation of the screen.
- **No service depends on it.** No installer fails, or skips a service, because the module is
  missing; it warns in the words of the `doctor` finding.
- **Declared by the import.** A release declares that its screen needs the module by importing it
  in the screen's installed QML: `~/.local/share/bigscreen-remote/ui/` for Remote Settings,
  `~/.local/share/bigscreen-bridge/releases/<release>/bigscreen-status/` for Bridge Status. The
  suite's `doctor` and `install` read those files and warn only for such a release; a release
  without the import (an older one, or one rolled back) gets no finding.
- **Where it is found.** Qt's own QML directory (a distribution package, or a build the owner
  installed in `/usr`), or the private prefix `${XDG_DATA_HOME:-~/.local/share}/bigscreen-suite/bigscreen-ui`,
  whose `lib/<triplet>/qml` (Debian's layout), `lib64/qml` or `lib/qml` the launcher puts on
  `QML_IMPORT_PATH` only when it exists. A build in the prefix writes `BUILD-INFO` (`commit=`, `qt=`) beside its `qmldir`. Without it (as with
  a plain `/usr` install or a distribution package) only the Qt major and minor version the
  plugin was built for are known, so a patch-level Qt update is not detected.

## 12. The television speaker's hold

Couchside's supervisor (`couchside-sendspin`) keeps the Sendspin daemon, the television's Music
Assistant speaker, running whether or not Couchside's window is open. The speaker is on by default.
The bridge turns it off while a video application is in front, so that nothing can start music on
the television over a film.

- **The file.** `sendspin.hold` in Couchside's state directory
  (`~/.var/app/io.github.shreyasajj.Couchside/.local/state/couchside/`). A JSON object with exactly
  `until` (a number: Unix time in seconds) and `reason` (1 to 64 printable characters: the id of the
  application in front). The bridge is its only writer: it replaces the file atomically (mode 0600)
  and deletes it to release. The bridge writes only when that directory exists.
- **Held.** The speaker is held while the file parses, has exactly those keys and types, and
  `until` is in the future and at most 120 seconds ahead. Anything else is not held. So a bridge
  that stops or crashes gives the speaker back within its last `until`.
- **The bridge.** While `active_app` is `stremio`, `flimmer` or `vacuumtube`, it writes
  `until = now + 60` at least every 20 seconds; when none of them is in front (another application,
  the home screen, Ambient) it deletes the file at once. When it first places a hold and the
  television's music is playing, it pauses the music first; nothing is resumed on release. It
  deletes its file when it shuts down and a leftover one when it starts.
- **The supervisor.** It reads the file every 2 seconds. Held: it stops the daemon and does not
  start it. Not held: it starts the daemon at once. It never writes the file. Its
  `sendspin.status` reports `state` `held` and the `reason`; a held speaker is not a fault.
- **Reported.** The bridge's Sendspin status gains the value `held`, and its snapshot the additive
  key `speaker_hold`: `{"held": bool, "reason": string or null}`.

The supervisor also restarts a daemon that has lost its server: once a server has been connected
at least once, 60 seconds without one (while not held) restart the daemon, which announces it
again. The wait doubles after each such restart, up to 300 seconds, and returns to 60 when a server
connects.

## 14. Couchloom Cast

Additive within version 1. Couchloom Cast's receiver (`couchloom-castd`) owns `org.bigscreen.Cast`
at `/org/bigscreen/Cast` and speaks section 1 with `component` `cast`, with these differences:

- `State`: `idle`, `starting`, `degraded`, `opening`, `ready`, `playing`, `paused`.
- `get_state` is a redacted view made for Home Assistant. Until the television's owner shares
  Couchloom Cast with Home Assistant it reports `enabled: false` and nothing beyond the section 1
  keys. Then: `enabled`, `now_playing` (`null`; `{"private": true, "status"}` for a private
  session; or `{"private": false, "status", "media_type", "player", "live", "duration",
  "sender_role"}` with `title` and `source` when the owner shares titles), `queue_length`,
  `queue_paused`, `controls`, `volume_mode` (`step` or `none`), `cec` (`connected`, `tv_power`,
  `active_source`) and `pending_requests`. Never a sender's name or device, a media reference or
  URL, artwork, an id, a playback position, or anything of a private session. `StateChanged` is
  emitted only when this view changes, never for playback progress.
- Commands: `send` (`url`; `action` optional `play_now` or `ask`; `start_time` optional seconds
  0..172800), `enqueue` (`url`), `stop`, `control` (`action`: `play`, `pause`, `next`,
  `previous`). URLs follow section 1. `capabilities` lists only what the owner allows Home
  Assistant, and the receiver applies the owner's interruption rule for Home Assistant (a
  `play_now` may become a request on the television or a queue entry). It has no command-line
  client or URL scheme of its own and no `.Local` interface.
- `player` is the id of the application that plays (`vacuumtube`, `stremio`, `couchside`,
  `direct`, ...): that application's own player already reports the playback, so the bridge and
  the integration create no second media player for Couchloom Cast.

The bridge (section 6) lists `cast` in `features` when it knows the component, puts its state in
`components.cast` while the name has an owner, forwards `cast_send`, `cast_enqueue`, `cast_stop`
and `cast_control` with the same validation, and derives only `component_available` and
`component_unavailable` for it. The integration (section 7) creates on the television's device a
`sensor` for the state (the view above as attributes, every field of a private session dropped),
a `sensor` for the queue length, a `binary_sensor` while it is not idle, a `button` to stop
(available only while stopping is allowed), an `event` entity, and the actions `cast_send`,
`cast_enqueue`, `cast_stop` and `cast_control`. No entity sends a command when the state changes.

Decisions on the television (an incoming cast that asks, a pairing request) are shown by Couchloom
Cast's own application, which takes the keyboard. It calls `Guard` with owner `cast` (section 5)
and waits for the reply before it shows the decision; afterwards it gives the focus back with the
bridge's `Control` `focus` to the application that was in front (only from the bridge's fixed
list), then calls `End`. When the decision starts playback elsewhere, focus is not given back.
Passive notices (an item added to the queue) are Glance `notification` overlays with
`presentation` `passive` (section 2), shown only when Glance lists `show`, and dropped when Glance
refuses them (for example `locked`).

Before a session that makes sound it takes the sound output as section 5 describes ("Who owns the
sound output"), with owner `cast`, and ends that interruption when the session ends. It gives
`resume` from the television's setting for what happens after a cast to `Begin` as well as to `End`:
by default `false`, so a film stays paused also when the receiver crashes or restarts. This is
separate from the `Guard` of a decision on the television. Not built yet: it follows the bridge's
and Stremio TV's releases.

## 15. The capability probe

Additive within version 1. What a television has is found out once, in one place, and everything
that depends on it reads the answer. No part of the suite decides by a distribution's name.

`src/bigscreen_suite/probe.py` is one file: the Python standard library only, in the syntax of
Python 3.9, so it runs under the `python3` a system has before that one is known to be new enough.
It is `bigscreen-suite probe [--json] [--only SECTION,...] [--cache [FILE]]`, and the release file
`bigscreen_probe.py` (section 21).

- **It only reads.** No privileges, no network, nothing written but the file of `--cache`, no window. Only the session bus is
  spoken to, to see whether it answers. It asks the system's own tools, five seconds each at most, and never runs a file that was downloaded: another
  program's needs are read from its ELF header, dynamic section and version tables.
- **It never fails for what it finds.** A file that is missing, cut off or garbled, a tool that
  hangs or lies, or an error in one section makes facts `unknown`; the others stay. Exit status 0;
  2 only for a wrong option or stand-in, a recorded report that is not one included.

The report (`--json`), schema 1:

```json
{"schema": 1, "probe_version": "1.2.0", "generated": "2026-12-30T12:00:00Z",
 "context": {"root_override": null, "user": "tv", "errors": [], "cached": []},
 "facts": {"qt": {"runtime_version": {"value": "6.12.0", "source": "/usr/lib64/libQt6Core.so.6.12.0",
                                      "confidence": "exact", "alternatives": [], "note": ""}}}}
```

A fact is named by its dotted path (`qt.runtime_version`). `value` is a string, a number, a
boolean, a list, or `null`. `confidence` is one of:

| Confidence | Meaning |
| --- | --- |
| `exact` | the authoritative source answered |
| `derived` | inferred from a file's name, or from a second-hand source |
| `ambiguous` | sources disagree; `value` is the most trusted one and `alternatives` names the others with their source |
| `unknown` | nobody answered; `value` is `null`, and only then |

`unknown` is not `false`: `false` means it was looked for and is not there. Sections: `cpu`, `libc`,
`libraries`, `qt`, `kde`, `session`, `compositor`, `dbus`, `media`, `portals`, `flatpak`, `input`,
`cec`, `python`, `init`, `packaging`, `security`, `build`. A path never changes its meaning within
schema 1; paths may be added, and a reader treats one it does not find as `unknown`.

- **Installed is not running.** `kde.bigscreen.installed` is about files. `session.state` is
  `bigscreen-running`, `bigscreen-installed` (no live session of this user), `other-session-running`
  or `not-installed`. A user manager keeps the variables of a session that ended, so they count only
  while the Wayland socket they name exists.
- **The userland decides, not the kernel.** `cpu.machine` and `libc.*` come from the header of the
  system's own `python3`: a 32-bit or musl userland is what a program must fit.
- **The loader's choice, library by library.** A library's version is that of the copy programs
  load: the environment's folders, then the ones the session's programs name, then the first copy in
  the loader's cache. `libraries.search_path` lists the folders; it is `derived`, because no one
  order of folders holds for every library.
- **What Python can do, not only its number.** `python.typing.no_type_check_decorator` says whether
  `typing` still has that function, which `dbus-next` 0.2.3 cannot be loaded without and Python 3.15
  removed. It is asked of the `python3` that runs the probe, the one installers find first in `PATH`.
- **`packaging.*` words instructions and decides nothing.** `packaging.primary` is the package
  manager Bigscreen came from (`source`: none did), `packaging.base` the one the system itself is
  made with. `/etc/os-release` is reported only for
  that; an absent or unknown one changes no verdict.

- **`--cache` is for whoever asks often.** It keeps the sections that cannot change while nothing is
  installed (all but `session`, `compositor`, `dbus`, `media`, `flatpak`, `input`, `cec`, `init`) in
  `FILE`, by default `~/.cache/bigscreen-suite/probe.json`, readable by the user only;
  `context.cached` names the ones taken from it. It is used only for the same start of the computer,
  probe, environment and system files: Qt, the C library, `python3`, the Bigscreen session, the
  package manager's database, and the folders of programs and libraries. Anything else, a damaged
  file too, is a fresh look. `install`, `update` and `doctor` never use it.

Stand-ins: `BIGSCREEN_PROBE_ROOT` (a folder read as `/`; it is data, and no program is run at all, so
what only a tool can say is `unknown`),
`BIGSCREEN_PROBE_FACTS` (a file with a report, used instead of looking), `BIGSCREEN_SUITE_LIBDIRS`,
`BIGSCREEN_REMOTE_GROUPS` and `BIGSCREEN_REMOTE_UINPUT` as before.

## 16. Requirements, verdicts and findings

Additive within version 1. What a component needs is data over the probe's facts. The suite holds
the declarations of the releases it installs (`src/bigscreen_suite/data/requirements.json`). A
component release may bring its own, in the same form and complete: its installer leaves it as
`requirements.json` in its data folder (`~/.local/share/<component>/`), beside `services.json`, and
an updater that goes back to the release before puts back what that one had.

**An installed release that brings a declaration is judged by it alone**, when it is the tested
release or a newer one. So a release that no longer needs something ends the finding by leaving the
requirement out, without a release of the suite. An older one, and one that brings none, is judged by
the suite's, which also decides about a component that is not installed: the release that would be
installed is the tested one. A file that cannot be read, or is about another component, counts as
none, and is reported once as `suite.advice-failed`.

```json
{"schema": 1, "component": "plasma-glance",
 "requires": [{"id": "qt", "code": "qt.too-old", "fact": "qt.runtime_version", "min": "6.8.0",
               "unknown": "require", "why": "it needs Qt 6.8 or newer",
               "remedy": {"kind": "system-update"}}],
 "features": [{"id": "video", "title": "cameras and video", "without": "Pictures and text still show.",
               "requires": [{"id": "multimedia", "code": "qt.no-multimedia",
                             "fact": "qt.modules.QtMultimedia.present", "is": true,
                             "why": "that needs Qt Multimedia",
                             "remedy": {"kind": "package", "capabilities": ["qt6-multimedia"]}}]}]}
```

- A condition has a `fact` and one of `is`, `in`, `min`, `max_exclusive` (both compare versions:
  6.8 is 6.8.0) or `matches` (a regular expression), or is one of `all`, `any`, `not` over
  conditions. Nothing else: the file stays data.
- No condition may read `packaging.*`. A declaration that does is refused.
- `unknown`: `assume` (the default: a fact nobody could read counts as met, and the verdict names
  it) or `require`. `when`: `always` (the default) or `install` (not asked once it is installed).
- `remedy.kind`: `package` and `build` (with `capabilities`, section 17), `system-update`,
  `root-step` (with `step`; still to be done by root, so it never changes the verdict), `text`.
  `package` may have two lists of lines: `first`, printed before the packages (a better way than
  installing them, or a warning), and `then`, what to do after they are there.

The verdict on one component, made from its declaration and the facts alone, never from another
component's verdict:

| State | Meaning | Installed by default or `--all` | Named with `--only` or `--apps` |
| --- | --- | --- | --- |
| `ok` | usable | yes | yes |
| `limited` | usable with limitations: a feature is lost; it is said what still works | yes | yes |
| `blocked` | not usable: a requirement is not met | left out (`not supported here`), exit status unchanged | fails with the remedy, exit status 1, nothing downloaded |
| `unknown` | a requirement that must be known is not | as `blocked` | as `blocked` |

**Advice first.** The last two columns hold with `BIGSCREEN_SUITE_ENFORCE=1`; `true`, `yes` and `on`
say the same, in any case. With anything else (unset, empty, `0`, `false`, `no`, `off`, or a word
not named here), the default for now, verdicts are printed and change nothing: everything is
installed and updated as before, and `doctor` keeps its exit status.

**What was decided is kept.** `install` writes to `~/.local/share/bigscreen-suite/state/install.json`,
beside what was always there: `verdicts` (for each component and application the `state`, the ids of
the `unmet` requirements, and the `plan`), `probe` (its `version` and the values of the `facts` the
verdicts were made from), `programs` (for each component with compiled programs the `version`, `from`:
`prebuilt` or `build`, and the codes of the builds `refused`) and `service_backend` (section 19). A
reader treats a key it does not find as unknown: older releases wrote none of them, and ignore them.

A verdict's `plan` is how it would be installed here: `binary` (`prebuilt`, `build` or `none`),
`service` (the backend) and `updates` (`systemd-timer`, `supervisor` or `none`).

**The advice cannot break what it is about.** An error while a verdict is made or worded, enforced or
not, refuses nothing: the install, update or uninstall goes on, and the error is reported once as
`suite.advice-failed`. `bigscreen-suite health`, which decides whether a new release of the suite is
kept, reads both data files and looks up every package name they ask for.

`bigscreen-suite doctor` prints one finding per paragraph, `<level>: <subject>: <text>`. Levels:
`problem` (something asked for is broken; exit status 1), `warning`, and `limitation` (a feature
this system cannot offer; exit status 0). `doctor --verbose` begins with what the system is.
`doctor --json`, schema 1:

```json
{"schema": 1, "enforced": false,
 "findings": [{"level": "limitation", "component": "plasma-assist", "feature": "wake-word",
               "code": "python.no-wheel", "message": "...", "found": "libc.kind=\"musl\"",
               "wanted": "libc.kind is \"glibc\"",
               "remedy": {"kind": "text", "lines": ["..."], "needs_root": false, "restart": false}}],
 "components": {"plasma-assist": {"installed": "0.9.0", "state": "limited", "unmet": [],
                                 "limited": ["wake-word"], "root_steps": [], "assumed": [],
                                 "plan": {"binary": "build", "service": "systemd-user",
                                          "updates": "systemd-timer"}}},
 "platform": {"libc.kind": {"value": "musl", "source": "...", "confidence": "exact",
                            "alternatives": [], "note": ""}}}
```

`remedy.kind` may also be `command`: lines to run as they are. Programs match on `code`, never on
the text. A code keeps its meaning for ever; new ones may be added:

| Code | Meaning |
| --- | --- |
| `python.too-old` | `python3` is older than the component needs |
| `python.no-venv` | `python3 -m venv` cannot make an environment |
| `python.no-dbus-next` | `python3` lacks something of the standard library that `dbus-next` needs |
| `python.no-evdev` | the `evdev` module is absent and cannot be compiled |
| `python.no-wheel` | a library a feature needs is not published for this C library or processor |
| `dbus.no-session-bus` | the session's D-Bus does not answer |
| `service.no-user-manager` | no user service manager the releases support answers |
| `service.no-timers` | nothing here starts a nightly update |
| `service.failed` | the component's service has failed |
| `service.not-running` | the component's service is not active, and does not only wait for a login (section 19) |
| `service.no-backend` | nothing here starts services or nightly updates |
| `service.backend-changed` | the services were installed for another service manager than this system has now |
| `update.timer-missing` | an update timer is not installed |
| `update.timer-disabled` | the setting says on and the timer is disabled |
| `update.off` | automatic updates are off |
| `suite.advice-failed` | the suite could not work out what this system can do; its own fault |
| `update.failed-health-check` | a release of the suite was tried and not kept |
| `files.wrong-owner` | a component's folder belongs to another user |
| `files.too-open` | other users can read a secret or a private folder |
| `kde.bigscreen-missing` | Plasma Bigscreen is not installed, or not completely |
| `kde.kwin-missing` | KWin on Wayland is not there to ask |
| `kde.layershellqt-missing` | LayerShellQt for Qt 6 is not installed |
| `kde.no-kscreen-doctor` | `kscreen-doctor` is not installed |
| `compositor.no-idle-notify` | KWin is too old to report that nobody is there |
| `qt.too-old` | Qt is older than the component's floor |
| `qt.older-than-build` | the installed programs were built for a newer Qt |
| `qt.no-multimedia` | Qt Multimedia's QML module is not installed |
| `qt.no-wayland-client` | Qt's Wayland client library is not installed |
| `qt.no-qml-runner` | Qt's `qml` program is not installed |
| `qt.private-api-tag` | a program needs Qt's private symbols under a version name this Qt lacks |
| `binary.no-program` | no released program fits, and the tools to build one are missing |
| `binary.no-overlay` | Assist's overlay is not installed |
| `binary.unreadable` | a program file is damaged or cut off |
| `binary.system-unknown` | this system's own programs cannot be read, so nothing can be compared (never a finding) |
| `binary.machine-mismatch` | a program is for another processor |
| `binary.libc-mismatch` | a program is for another C library, also when a compatibility layer is installed |
| `binary.loader-missing` | the loader a program names does not exist |
| `binary.library-missing` | a library a program names is not installed |
| `binary.version-missing` | a library lacks a version a program needs |
| `binary.manifest-mismatch` | a released program is not what `artifacts.json` says of it |
| `input.uinput-denied` | `/dev/uinput` or the `input` group is still to be opened by root |
| `cec.no-client` | `cec-client` is not installed |
| `media.no-mixer` | neither `wpctl` nor `pactl` is installed |
| `media.no-pipewire-tools` | `pw-record`, `pw-play` or `wpctl` is missing |
| `media.no-vaapi` | no graphics device this user may use |
| `flatpak.missing` | Flatpak is not installed |
| `bridge.no-answer` | the bridge does not answer on the session bus |
| `bridge.too-old` | the bridge predates the component list |
| `bridge.component-unseen` | a component runs and the bridge does not see it |
| `app.no-bundle` | the application has no release for this processor |
| `app.not-tested-version` | another release than the tested one is installed |
| `app.no-bridge-control` | the bridge cannot control the application |
| `app.wrong-repository` | the application updates from an address that is no longer its own |
| `app.no-system-flatpak` | VacuumTube is not installed for the whole system |
| `app.other-version` | the Bigscreen Bridge build is for another VacuumTube version |
| `app.not-built` | the Bigscreen Bridge build was not made yet |
| `bigscreen-ui.missing` | KDE Bigscreen UI is not installed |
| `bigscreen-ui.qt-changed` | KDE Bigscreen UI was built for another Qt |
| `bigscreen-ui.not-tested-version` | KDE Bigscreen UI is another version or commit than the pin |
| `bigscreen-ui.qt-too-old` | Qt is older than KDE Bigscreen UI needs |
| `bigscreen-ui.frameworks-missing` | KDE Frameworks parts are missing |
| `bigscreen-ui.frameworks-too-old` | KDE Frameworks is older than KDE Bigscreen UI needs |

## 17. Capabilities and package instructions

Additive within version 1. What a remedy asks for is a **capability**, not a package:

`python`, `python-before-3.15`, `python-venv`, `python-headers`, `c-compiler`, `system-headers`,
`cxx-compiler`, `cmake`, `git`,
`gettext`, `extra-cmake-modules`, `qt6-base-dev`, `qt6-declarative-dev`, `qt6-multimedia`,
`qt6-multimedia-dev`, `qt6-wayland`, `qt6-wayland-dev`, `layer-shell-qt`, `layer-shell-qt-dev`,
`qml-runner`, `cec-client`, `kscreen-doctor`, `wireplumber`, `pipewire-tools`, `flatpak`,
`plasma-bigscreen`, `kf6-kirigami`, `kf6-kirigami-dev`, `kf6-ki18n`, `kf6-ki18n-dev`,
`kf6-kcolorscheme`, `kf6-kcolorscheme-dev`, `kf6-kcoreaddons`, `kf6-kcoreaddons-dev`,
`kf6-kconfig`.

`src/bigscreen_suite/data/capabilities.toml` (schema 1) gives each a title, the project's own
address, and its package in each family of names: `deb` (KDE neon), `deb-debian`, `rpm-fedora`,
`rpm-suse`, `apk`, `pacman`, `xbps`, `portage`, `nix`. `verified` says how and when a family's
names were checked; a name that was not is printed with a remark. A family listed in `absent` has no
such package, and gets the title and address instead; `notes` has what a family's package needs to be
of use, such as a USE flag, and is printed after the command.

- Instructions are **printed, never run**. They are in the words of the package manager that owns
  Plasma Bigscreen here (`packaging.primary`), else of the one the system is made with
  (`packaging.base`: a Bigscreen built from source), with `sudo`, `doas` or "as root" as the system has.
- A system built from an image or a configuration (`packaging.system_kind`: `nixos`, `bootc`,
  `ostree`, `transactional`, `image`) gets its own way, and is never told to install into `/usr`.
- A system nobody described gets the list of what is missing with each project's address. It is
  as supported as the others: only the wording is poorer.
- No instruction weakens a signature check or adds a third party's repository.

## 18. Which released program fits

Additive within version 1. For components with compiled programs (Glance, Ambient, Assist's overlay).

- `<name>-<version>-x86_64.tar.gz` stays what it is, x86_64 with glibc, and is published for ever:
  released updaters fetch exactly that name. Other builds are
  `<name>-<version>-<machine>-<libc>.tar.gz` (`aarch64-glibc`, `x86_64-musl`, `aarch64-musl`), with
  a further suffix only when one Qt's private symbols make a second build unavoidable.
- A release may list its builds in `artifacts.json` (schema 1, in `SHA256SUMS`): for each, `asset`,
  `sha256`, `target` (`machine`, `bits`, `endianness`, `libc.kind`, `libc.min`, `cpu_level`),
  `loader`, `needs` (`soname`, `versions`) and `qt` (`min`, `private_api`, `plugins`). It is made
  from the built files, never by hand. A release without it has the one build its old name says.
- **The file is the fact.** Before a downloaded program is run for the first time it is compared
  with the system from the file alone (`incompatibilities` in the probe): processor, word size, C
  library, loader, every library it names, every version it needs from them, and the version name
  of Qt's private symbols. Each reason is one of the `binary.*` codes or `qt.private-api-tag`.
- **This is not advice.** A program that does not fit is never run, with and without
  `BIGSCREEN_SUITE_ENFORCE`: that variable is about whether a component is installed at all (section
  16). When the check itself cannot be made (an error in the suite, not in the release), the choice is
  left to the installer, as it was before there was a check, and the fault is reported.
- A compatibility layer such as gcompat never makes a program for another C library fit.
- When nothing fits, the component is built from the release's source, here; when the tools for
  that are missing, the verdict is `blocked` with their names. Nothing is installed for it.

The suite does this before it runs a component's installer. It reads `SHA256SUMS`, then
`artifacts.json` when the release has one, takes the first build whose description fits, downloads and
checks it, unpacks it into a private folder and reads every ELF file in it. What does not fit is
passed over with its code; a build that fits by its description and not by its files is
`binary.manifest-mismatch`. A wrong checksum, an archive that cannot be unpacked inside its folder, or
an `artifacts.json` that cannot be read ends the install of that component, and nothing is run. A
version a program needs weakly may be missing. A Qt or QML plugin must be built for this Qt's minor
release or an older one of the same major, and for the same minor when it uses private symbols.

The installer is then told:

| | What it is given |
| --- | --- |
| a build fits, and the release has `artifacts.json` | `BIGSCREEN_ARTIFACT`, the path of the checked archive |
| a build fits, by its old name | nothing: it fetches that name itself, as always |
| none fits | to build from the release's source, checked by the installer against `SHA256SUMS`: Glance `--from-source`, Ambient `PLASMA_AMBIENT_FORCE_SOURCE=1`, Assist `--overlay ''` (it builds the overlay when it can, else goes without the picture) |

A release that lists neither `artifacts.json` nor the old name is left to its installer. `doctor`
compares the installed programs the same way.

## 19. Services and timers

Additive within version 1. On systemd nothing changes: the same unit files under the same names,
written by the same installers.

What runs the services is a backend, the first that is available:

| Backend | When | Services | Jobs (nightly updates) |
| --- | --- | --- | --- |
| `systemd-user` | `init.user_manager` is `systemd`, or the system is systemd's (`init.system`) and its user manager does not answer from here | the components' unit files | their timers |
| `dinit-user` | `dinitctl --user` answers | `~/.config/dinit.d/<name>`, enabled with `dinitctl` | the suite's supervisor, as a service |
| `runit-user` | a `runsvdir` of this user runs and its folder is known (`init.service_dir`) | a folder in the suite's `services/runit/`, linked into that folder | the suite's supervisor, as a service |
| `xdg-supervisor` | there is a Plasma session to start it from (`init.autostart`) | the suite's supervisor | the suite's supervisor |
| `none` | nothing of these | started by the person | `bigscreen-suite update` |

`BIGSCREEN_SUITE_SERVICE_BACKEND` names one instead, and is remembered; `auto` takes it back. The
backend is recorded in `install.json` as `service_backend`; without the record it is systemd's when
the suite's or a component's units are there.

**What an installation has, stays**, whatever the shell sees that a command runs in: a container that
shares HOME, `su`, cron and ssh may not see the service manager that runs the services. When `install`
would choose another backend than the recorded one it ends with exit status 2 and changes nothing.
The owner moves an installation by saying so in that command: `BIGSCREEN_SUITE_SERVICE_BACKEND=auto`,
or the backend's name; to `none` only by its name. Only from `none`, where there is nothing to lose,
it moves by itself. Moving stops and removes what the old one had, installs every installed
component's services for the new one, and carries each update timer's on or off over. Settings and
pairing data are not touched. `doctor` reports `service.backend-changed` with the command.

**For components.** On any backend but systemd a component's installer, uninstaller, services and
updater run with `BIGSCREEN_SERVICE_BACKEND=<backend>`; on systemd it is not set. That variable and
`BIGSCREEN_ARTIFACT` come from the suite only: one in the caller's environment is not passed on. An
installer that
sees it writes no unit file and calls no `systemctl`. It leaves `services.json` in its data folder
(`~/.local/share/<component>/`):

```json
{"schema": 1, "services": [
  {"name": "plasma-glance", "description": "Plasma Glance", "program": ["/absolute/path", "argument"],
   "environment": {"NAME": "value"}, "after": ["session", "pipewire", "network"], "bus_name": "org.x",
   "restart": {"when": "on-failure", "delay": 2, "limit": 5, "within": 60}},
  {"name": "plasma-glance-update", "program": ["/absolute/path/of/the/updater"],
   "restart": {"when": "no"}, "schedule": {"at": "04:40", "spread": 1800, "after_session": 120}}]}
```

- `name` is the component's, or begins with it and a dash. With a `schedule` it is a job. Everything
  but `name` and `program` may be left out; unknown keys are ignored; a wrong value refuses the file.
- `restart.when`: `on-failure`, `always` or `no`; after `delay` seconds, at most `limit` starts within
  `within` seconds, then it is `failed`. runit has a pause of its own, one second. `delay` is at most
  a day, `within` a week and `limit` a whole number up to 10000.
- `after`: `session` waits for the graphical session, whose variables it gets, and ends or restarts
  with it; `pipewire` waits for its socket, 30 seconds at most; `network` is only a remark, because
  nothing without root can wait for it: the program is started again when it fails.
- `schedule`: daily at `at` by the clock on the wall, plus this computer's own share of `spread`
  seconds, always the same one. A time missed while the computer was off or asleep is made up for. It
  also runs `after_session` seconds after each start of the session. `spread` and
  `after_session` are at most a day.

The suite starts the services when the installer has ended, and the install fails when one does not
stay up, or when a folder of runit's or dinit's cannot be written, which it names with what to do.
The same command again then starts them. Each is watched until it has been the same for 3 seconds, 13
at most. One that ends later than that after each start is not noticed by `install`; when it reaches
its `limit` it is `failed`, and `doctor` says so. Whatever a script did with `systemctl --user`, it
does with

`bigscreen-suite service enable|disable|start|stop|restart|status|auto-update NAME [on|off] [--json]`

under the names systemd has (`plasma-glance.service`, `plasma-glance-update.timer`). It works on every
backend, systemd too. Exit status: 0 done (`status`: `active` or `waiting`), 1 not done, 2 a wrong
command line, 3 (`status`) not active, 4 (`status`, `auto-update`) not installed. `enable`, `start` and `restart` read
the component's `services.json` again first, so an updater replaces it, restarts, asks for the status
until it has been 0 for some seconds on end, and goes back to the release before when that does not
come. Once 0 is not enough: a program that keeps ending is active for a moment at each new start.

`waiting` is a service that is enabled and starts at the next login, because nobody is logged in now.
**It is not a failure**, so its status is 0 and an updater keeps the new release; `--json` tells it
from `active`. Whether that release stays up can only be seen after the login. `failed`, `inactive`
(stopped, or not enabled) and `unknown` (a supervisor that runs and does not answer) are 3. systemd
has no `waiting`; there everything is as it always was.

**What the suite keeps**, on every backend but systemd: `~/.local/share/bigscreen-suite/services/`
(a description per service, and `settings.json` with what is enabled), `state/log/<name>.log` (what a
program printed; 1 MiB, and the one before) and `state/jobs.json`. One file outside its folder,
`~/.config/autostart/bigscreen-suite-services.desktop`, brings everything back at the next login.
`uninstall` removes all of it, and no file it did not make.

**The supervisor**, `bigscreen-suite supervise`, is one process without threads. It ends with the
session: when the Wayland socket is gone, or on SIGTERM; every program gets SIGTERM and, ten seconds
later, SIGKILL, with everything it started. Commands reach it over a Unix socket only the user can
open, in `$XDG_RUNTIME_DIR/bigscreen-suite/`. A second one takes over from the first. A new release of
the suite is used by the jobs at once and by the supervisor from the next login.

A command finds the running supervisor from any shell of the user: without `XDG_RUNTIME_DIR` it takes
`/run/user/<uid>`, and `state/running.json` names the folder that is used. What nobody answered is not
reported as done: when a supervisor runs and cannot be reached, or may run outside this container, the
command says so, ends with 1 and starts no other. Only when it is certain that none runs is a stop
done, and a restart of what is enabled left to the next login.

- A full disk or a folder it cannot write ends neither it nor a service: it says what failed, once, in
  its own log, and goes on. When there is no room to keep the lines of a log that is cut, they are lost.
  The same holds for an error nobody expected, in one service's turn or in a request.
- A program that even SIGKILL does not end is left after 13 seconds, and its stop or restart is 1.
- What it runs is noted in `state/running.json`: each program's number, when it began and in which boot.
  When a supervisor was killed, the next one, and `uninstall`, first end the programs that are still
  exactly those, and only then start any. A number that another process has by now is left alone.
- It cuts every log in `state/log/`, with `--timers` those of runit's and dinit's services too.

**runit and dinit** start before the session and outlive it. A service that starts after the session
waits until the autostart has handed the session's variables over (`$XDG_RUNTIME_DIR/bigscreen-suite/
session.json`, for the user only), and is restarted in each new one; it is not stopped at logout.

## 20. The automatic-update setting

Additive within version 1. Everything that shows or changes the setting goes through two calls:
`auto_update_enabled()` and `set_auto_update(enabled)`.

- With systemd they read and set whether the component's update timer is enabled, exactly as
  section 11 and the settings screens have it today. Nothing is stored elsewhere and nothing moves.
- Every other backend keeps the setting in the suite's `services/settings.json`.
- From outside: `bigscreen-suite service auto-update plasma-glance-update.timer` prints `on` or `off`;
  with `on` or `off` after it, it sets it.
- `--no-auto-update` is `set_auto_update(false)`. The bridge keeps its own `update.auto`.

## 21. One probe, copied

Additive within version 1. A component's installer that needs the probe before the suite is there
carries a copy of `bigscreen_probe.py`. The copy is a file of a suite release, unchanged, and the
repository records the release and the file's SHA-256 beside it; its CI compares them. A fix is made
here and copied again, never made in the copy.
