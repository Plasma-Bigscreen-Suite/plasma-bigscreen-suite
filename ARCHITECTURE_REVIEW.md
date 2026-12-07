# Architecture review

Trace a remote request through bigscreen-remote input actions, the bridge's registered application list, a hook, then the player. Home Assistant reaches the same bridge over its WebSocket. The bridge's local open_link.py already parses the typed URI, authenticates to the service, matches replies by request ID and bounds connection and response waits. A second launcher or MPRIS helper would duplicate the ownership decisions there.

| Responsibility | Current owner and evidence | Failure boundary |
|---|---|---|
| Pairing and discovery | Bridge pairing.py and HA config_flow.py. HA stores an entry per television and client.py consumes snapshots. | A paired service can reconnect while application availability changes. Check rediscovery across address changes separately from auth rejection. |
| Media and restoration | Bridge sessions.py uses a lock, observed player identities, interruption owners and receipts. Native hooks take precedence over MPRIS for a known app. | Refuse stale resume when content or user intent changes. In-memory ownership across a bridge process restart needs session validation. Six-hour expiry drops holds without resuming. |
| Rendering and focus | Glance draws passive and active experiences. Ambient owns idle content. Assist owns voice feedback. | A real compositor decides stacking, input region, and focus. The suite's tests/cross/test_scenarios.py exercises ordering, passive versus active doorbell, lock refusal and two concurrent services. |
| Input and inhibition | Remote owns evdev/uinput. Ambient has dbusinhibitions.cpp, inhibitionwatcher.cpp and waylandidlenotifier.cpp. | Suspend, wake, hotplug, service replacement and key-up loss can look identical at the application layer. Capture input and bus-owner transitions together on hardware. |
| Media paths | Signed camera sources travel to Glance. Assist speaks to the HA pipeline. Couchside talks to Music Assistant and Sendspin. | Each path needs independent timeout, cancellation and UI status. A reachable bridge is insufficient evidence that any stream is healthy. |
| Lifecycle | Per-component user services, release stores and timers. Umbrella initiates updates and owns its install record. | Independently updated services can drift past the tested set. Start acceptance tests with old consumers and a new provider, then reverse the combination. |

## Casting proposal

Keep routing at the new app's input boundary. Map a recognized YouTube video ID to the existing VacuumTube command and a supported IMDb identifier to Stremio's typed route after capability discovery. Make selected targets and fallback order user-configurable. Return an explicit unsupported result when the target lacks the capability, and preserve the original intent for a generic player that accepts it. Avoid inferring support from an installed desktop file alone.

Reuse bridge/deep_links.py and the existing acknowledged open_uri flow for supported destinations. Use MPRIS for playback controls after launch. Generic URL playback needs an explicit supported transport and permitted schemes; screen mirroring needs a negotiated sender, user consent and a rendering session. Neither follows from an accepted deep link. Review those contracts separately once there is an actual receiver. Flimmer control remains conditional on its upstream work. No casting implementation is part of this review.
