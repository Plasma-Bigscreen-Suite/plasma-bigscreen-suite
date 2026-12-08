# Hardware validation plan and evidence

Status on 8 December 2026: no non-production hardware target has been specified for this pass. No physical test below is marked passed. The existing automated tests and the new installer failure injections use isolated sessions, fake devices or software rendering. They remain useful evidence without establishing behavior on a television, receiver, microphone or GPU.

## Evidence boundary

| Area | Automated evidence inspected | What it does not establish |
|---|---|---|
| Remote input and CEC | Remote's fake evdev/uinput adapters, scripted CEC client, disconnect and suspend tests; hosted PR checks passed | Actual receiver mappings, access after login, release of a grabbed device, physical CEC bus ownership or adapter recovery |
| Glance surfaces | The integration_layershell target uses with-kwin.sh with KWin's virtual backend, a private bus and software Qt Quick rendering. Missing KWin is a CI failure through GLANCE_NO_KWIN_EXIT=1. | DRM/KMS output, a particular GPU driver, real TV scaling, overscan, physical focus routing or hardware video decode |
| Ambient idle | Private-session idle-compositor tests, inhibit and lock tests | Real suspend/wake, lock-screen ordering, HDMI power events or a receiver's idle/input behavior |
| Assist audio | Stub audio tools, synthetic WAV inputs, private-bus voice/HA tests and isolated installer failures | Microphone permissions, acoustic wake-word errors, real PipeWire routing, audible volume restoration or speaker echo |
| Stremio/Flimmer playback | Native integration jobs, a headless compositor/software backend, real HTTP and protocol fixtures | A real hardware decoder, protected media, HDMI passthrough, AVR formats, refresh switching or display latency |
| Installation | Actual installer scripts in temporary homes with recording systemctl stand-ins; retry regressions passed | A real user systemd manager stopping active device-owning processes, login activation or a reboot recovery |

## Lab pass

Use a non-production login and test hardware, with synthetic media and a test HA instance. Record the exact component tags/commits, distribution, kernel, Qt/KWin versions, architecture, GPU driver, receiver and CEC adapter models. Record microphone/speaker models without serial numbers. Keep credentials, tokens, real camera feeds and household audio out of shared evidence.

| Case | Procedure on the lab target | Pass criteria | Result |
|---|---|---|---|
| Input hotplug | Hold a forwarded key, unplug the receiver, reconnect it, then repeat after stopping/restarting Remote | Exactly one release for each forwarded press; no stuck key; normal navigation resumes | Awaiting hardware validation |
| CEC ownership | Start the lab session, exercise volume and standby/wake, disconnect/reconnect the adapter | One CEC owner; an explicit unavailable state on disconnect; recovery without reboot or duplicated volume actions | Awaiting hardware validation |
| Suspend/wake | Repeat three sleep/wake cycles during idle and after playback; repeat with the CEC adapter disconnected | Remote reconnects; no stuck input, abandoned inhibition, overlay or permanently muted output | Awaiting hardware validation |
| Overlay ownership | Request a passive notification, expand a camera test pattern, invoke Assist, then dismiss in different orders | Correct stacking, one input owner and focus restored to the original application | Awaiting hardware validation |
| Session lock | Lock while media/overlay/voice work is active and unlock through the normal lab session | Sensitive surfaces do not appear over the lock; audio/input recover once; no unintended restart | Awaiting hardware validation |
| Microphone lifecycle | Use a known test signal; start/cancel a voice turn, remove/reconnect the lab microphone, then restart Assist | Correct visible microphone state, bounded failure, recovered capture and one restoration of interrupted media | Awaiting hardware validation |
| Audio restoration | Pause/duck a lab player, restart it during a turn, terminate Assist mid-turn and start it again | User playback changes are respected; no output remains muted or ducked indefinitely | Awaiting hardware validation |
| Decoder and HDMI | Play known H.264/HEVC fixtures and supported audio formats on each shipped architecture; inspect the actual selected decoder and output path | A selected hardware decoder where claimed, correct visible frames and audible output; unsupported formats fail clearly | Awaiting hardware validation |
| TV navigation | Exercise every settings path with arrows/OK/Back at 1080p and 4K, large text and overscan | Visible focus throughout, readable labels, correct Back behavior and no mouse dependency | Awaiting hardware validation |
| Service stop and retry | In the disposable lab login, run the installed uninstaller during a controlled service-manager failure, then correct it and retry | Failure retains the installed retry path; retry stops the actual process before removal; user config survives | Awaiting hardware validation |
| Update/recovery | Use staged lab releases, interrupt a download and reject a failed health check; then reboot the test session | A known-good release remains runnable, state/data survive, and the next normal update recovers | Awaiting hardware validation |

## Recording a result

For each case record: date, source revisions, hardware/software matrix, exact commands or remote actions, expected outcome, observed outcome, log excerpts with secrets removed, and pass/fail/blocker. Repeat recovery tests through a second failure/reconnect rather than stopping at the first success. A green CI job or a screenshot alone must not be substituted for the observed physical outcome.

Do not run the installer, microphone capture, input grabs, power actions, suspend or reboot against a production installation as part of this audit. The physical pass remains pending until a lab target is supplied. This does not block merging independent, verified code fixes under the owner's CI-based merge authorization.
