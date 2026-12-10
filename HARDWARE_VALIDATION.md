# Hardware validation plan and evidence

Initial status on 8 December 2026: no hardware target had been specified. The owner subsequently supplied a live TV host; the non-disruptive results below supersede that initial access blocker. The interactive lab cases remain pending. The existing automated tests and the new installer failure injections use isolated sessions, fake devices or software rendering. They remain useful evidence without establishing behavior on a television, receiver, microphone or GPU.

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

Do not run the installer, microphone capture, input grabs, power actions, suspend or reboot against a production installation as part of this audit. The live host is reachable; destructive recovery and interruption tests still need a suitable test window. This does not block merging independent, verified code fixes under the owner's CI-based merge authorization.

## Live host inspection, 8 December 2026

The owner supplied SSH access and turned on the TV after initial connection timeouts. The system is KDE neon 24.04 on x86-64, kernel 7.0.0-42-generic, Plasma/KWin 6.8.2 and Python 3.12.3. The GPU is an AMD Radeon 680M using Mesa radeonsi 25.3.6; PipeWire is 1.6.0. No network addresses, account credentials, tokens or household media content are included here.

| Check | Observed result | Scope |
|---|---|---|
| Service readiness | Bridge, Remote, Glance, Ambient and Assist active; each owns its expected D-Bus name | Running snapshot, not recovery certification |
| Component reads | Glance 0.5.4, Ambient 0.6.2 and Assist 0.8.3 answer get_state successfully with idle state and advertised capabilities | Read-only application contract calls; no activation/dismissal |
| Remote/CEC | CecConnected=true, TvPower=on and ActiveSource=self; sole CEC-device holder reported by fuser is cec-client, parented by Remote | Confirms ownership/connection at inspection, not hotplug or power-cycle recovery |
| Sleep inhibitor | systemd-inhibit lists Remote's sleep delay inhibitor | Confirms current lock, not reacquisition on repeated suspend |
| Input access | Remote has input and uinput descriptors; XING WEI receiver and Pulse-Eight CEC adapter device links present | No input grab, synthetic key injection or physical unplug was performed by this audit |
| H.264 GPU decode | Generated two seconds of 640x360, 24 fps synthetic video. Forced VA-API hardware output, downloaded NV12 frames and decoded to null: 48 frames, zero errors, exit 0 | Actual hardware decode on this host; no display, sound or application playback claim |
| HEVC Main10 GPU decode | Generated one second of 320x180 10-bit video. Forced VA-API output, downloaded P010 frames and decoded to null: 24 frames, zero errors, exit 0 | Actual 10-bit hardware decode; does not establish HDR display, high-resolution performance or passthrough |
| Audio enumeration | HDMI 5.1 output and USB capture/input devices visible in PipeWire, with an existing media stream | No capture, volume/routing change, audible test or restoration test |
| Storage | About 363 GiB available on the installation filesystem | Snapshot only; no disk-exhaustion injection |

The generated clips lived in temporary directories removed after each test. The decode commands explicitly required VA-API frames and hwdownload, so a successful software-only decode could not satisfy these checks. They used the host FFmpeg, not the separate Flatpak runtimes. Physical focus, HDMI output correctness, actual app decoder selection and both shipped architectures remain unverified.

### Operational observations

Assist and Glance updater services were in configured five-minute retry states after DNS failures, and the Stremio updater retained a failed result after the same DNS failure. Earlier logs show successful updates. github.com and api.github.com subsequently resolved. No updater was restarted or installed version changed manually; this is not yet a reproduced application defect. Couchside has two historical failed launch units (exit 134 and exit 1), while current Couchside Flatpak processes exist; the short logs do not establish a root cause.

The live session had an active media stream. No suspend, reboot, power command, overlay activation, input grab or microphone recording was performed. This describes the initial non-disruptive pass. The owner subsequently authorized controlled interruption tests; the results below extend this evidence.

### New source finding exposed by the hardware review

LRS-30: SleepWatcher awaited the entire CEC resume callback before retaking its delay inhibitor or processing another PrepareForSleep event. A blocked recovery therefore left no delay lock and prevented preparation for a second suspend. Two isolated regression tests failed on current main. [Remote PR #16](https://github.com/Plasma-Bigscreen-Suite/bigscreen-remote/pull/16) immediately retakes the inhibitor, supervises recovery separately, and cancels/joins stale recovery on a subsequent sleep event or shutdown. The full isolated Linux ARM64 Python 3.12.16 suite passed 901 tests without skips and retained 100% line coverage. Required hosted checks also passed and PR #16 merged. This follows [systemd's documented delay-inhibitor lifecycle](https://github.com/systemd/systemd/blob/main/docs/INHIBITOR_LOCKS.md). Repeated physical suspend remains a separate validation case.

## Controlled interruption pass, 8 December 2026

The owner explicitly authorized interrupting playback. Each operation used a bounded synthetic overlay or the already-loaded player and restored the original paused playback state. D-Bus Execute requests used unique IDs: initial trials reused an ID and received cached replies; those trials were discarded rather than counted as physical evidence. The normal installed Glance updater also advanced 0.5.4 to 0.5.5 during inspection; the successful overlay/media cases below used 0.5.5. The audit did not initiate that update.

| Case | Action and observed result | Remaining limit |
|---|---|---|
| Passive overlay | Synthetic notification entered passive state, held no media interruption, then explicit dismissal returned to idle | State/ownership evidence; no screenshot or physical remote focus assessment |
| Fullscreen overlay | Synthetic notification entered fullscreen, held a Glance interruption and returned to idle with no hold after dismissal | Physical stacking and keyboard focus still need visual/remote validation |
| Real media restoration | Started the already-loaded Stremio player from its initial Paused state. Fullscreen Glance with pause_media=true produced Paused; dismissal returned it to Playing. Cleanup restored Paused after checking the same track identity | Confirms real player/bridge interaction; no audible quality, crash or device-reconnect claim |
| Overlapping owners | While Glance held the player paused, created a second controlled Assist-owner interruption through Bridge. Dismissing Glance left the player Paused. Ending the final hold returned it to Playing; cleanup restored Paused and left zero audit holds | Exercises Bridge ownership, not an actual voice turn or speech/HA pipeline |
| TV standby/wake | Remote's Standby changed reported TvPower from on to standby while CEC stayed connected. PowerOn restored on and ActiveSource=self after the TV's reporting delay | One TV cycle, not PC suspend. A temporary user timer provided a fallback PowerOn; it finished successfully and both transient units are inactive |
| Microphone open/close (authorized by the owner) | Assist.Local.TestMicrophone(true) returned testing=true and produced 11 Level signals during a 1.5-second window. TestMicrophone(false) returned testing=false and produced zero further signals during the next second. Streaming=false before, during and after | No audio was saved or sent to HA; microphone unplug, wake words, speech and acoustics remain untested |

All synthetic Glance overlays were dismissed. Original Stremio playback state was restored, the TV reported on, the main services remained active, and no audit interruption was left behind. No permanent settings, credentials or volume changes were made.

### PC suspend remains blocked on a wake path

The account cannot write the RTC wake alarm. The network device reports wakeup disabled, and no usable Wake-on-LAN capability was available through the unprivileged ethtool query. No PC suspend was attempted because automatic recovery could not be established. Repeated PC suspend and receiver/adapter unplug tests remain pending; the owner's authorization is retained, but a working wake mechanism or someone available to wake the PC is still required. The Remote #16 fix has automated before/after evidence and passing CI, not a claimed repeated physical-suspend pass.

## Installed Flatpak decode and notice inspection

The installed Stremio TV 0.10.2 bundle (commit ac95176e2f14b791652898b5e798ab225c54ca843aa2bbfab173a71187f7ceeb) uses org.kde.Platform/x86_64/6.10. Its own FFmpeg also decoded the synthetic H.264 (48 frames) and HEVC Main10 (24 frames) clips through forced VA-API hardware output and hwdownload with zero errors. The sandbox's radeonsi driver identified Mesa 26.2.7 and VA-API 1.22, distinct from the host driver. The temporary source directory was granted read-only for each invocation; no persistent Flatpak permission override was written. This verifies the packaged FFmpeg decode path, not the application's selection of a libmpv decoder or visible HDMI/HDR output.

The installed 0.10.2 bundle has no /app/share/licenses/stremio-tv directory. It predates the merged #56 notice changes; passing source/package CI does not retroactively add notices to an old installed artifact. The new license packaging still needs verification after an ordinary release reaches this host. The source grant and full corresponding-source inventory remain separate questions.

A minimal live Bridge check returned HTTP 200 for /health and HTTP 401 for an unauthenticated /ws request. The listener is on all IPv4 interfaces; this confirms authentication rejection, not encrypted transport or a production network exposure assessment. Pinned TLS for LRS-15 has since merged (bigscreen-bridge #34, ha-bigscreen-bridge #26) but has not been validated on this television; LRS-15 remains open until it is.

The owner subsequently requested skipping PC suspend for now. That choice supersedes the earlier request for someone available to wake the PC; continue other checks without attempting PC suspend.
