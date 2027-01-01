# Studio 0.11.0 review · display recovery

Review branch based on the public 0.10.2 source. The running display session and installed application are separate from this candidate. No clock writes, release, installation or startup changes were part of this review.

[Screen allocation](SCREEN-ALLOCATION-011.md) · [Before](allocation/before.png) · [After](allocation/after.png) · [First printer rotation](allocation/rotation.png)

![Simulated snapshot and GIF recovery with actual encoded frame counts](allocation/delivery.png)

Each picture shows the first frame of the encoded file. The counts below each panel are decoded from that file. The lower rows use a virtual 24-second schedule with five animated portraits, successful transfers and successful heartbeats. Real transfer time can delay each step. Run `python -B -m checks.screen_atlas` to regenerate the new gallery and delivery sheet. Download the [original](allocation/before.html) and [revised](allocation/after.html) galleries and open them locally for all six turns. They contain only offline fixtures.

## What caused the static screens?

The earlier display worker caught failures across commands, LCD transfers and lighting checks in one handler. It switched to one-frame images and reconnected, then left the fallback enabled for the rest of the session. Live values could continue changing even after all movement stopped. Reconnecting manually restored motion.

The original failure stage is unknown. The earlier still-image trial also had an incomplete transfer. Successful commands and successful downloads have separate meanings. A timeout while sending a command could occur before the old sent counter advanced. A successful command could also be followed by a late or missing request from the unit. Aggregate counters cannot distinguish those cases. There is insufficient evidence to attribute the incident to Wi-Fi, firmware or animation size.

## Automatic recovery

1. A link fault invalidates queued output and enters still mode. Studio retains recent image URLs, uses the existing read-only reconnect probes with backoff and requires a fresh display batch. It keeps the preset restoration path.
2. The original image URL now has up to ten seconds to be fetched. A late request can complete without a duplicate play command. Changes still use sequential LCDs, a one-second settle and the configured update period with a 12-second floor. The designated emergency transition exception remains.
3. After a real post-reconnect transfer and five known panels, Studio requires at least three settled batches at least 12 seconds apart, two successful regular lighting checks and at least 60 seconds of stability. These checks use normal traffic. Identical files can be reused.
4. The next scheduled render tries one eligible animated panel. Subsequent successful batches can add one moving panel per turn. Static snapshots, quiet settings and disabled motion stay static. A smaller dashboard may stay in the trial state until more moving cards are available. A new failure resets the evidence and increases the wait within the connection to 120, 240, 480 and at most 900 seconds.

The worker records up to 24 recent diagnostic entries locally in `%LOCALAPPDATA%\TimesGateStudio\display-link.json`. Look for a play-command error, missing GET, incomplete request, failed body write, delayed fetch, heartbeat, brightness or lighting issue. The entries include timing and relevant panel numbers. They omit URLs, image data, addresses, exception messages and credentials. A completed HTTP write does **not** confirm GIF decoding or visible movement.

## Other changes under review

- One planner selects stable, distinct views for preview and output. It fixes the repeated layer card, limits focus-only expansion, shares PC metrics across categories and keeps sustained alerts eligible. Protected printer and game slots, exact widget pins and notification receipts are covered by the allocation suite.
- The optional **Frigate snapshot** template is disabled by default. It uses the configured local Home Assistant connection and its MQTT event subscription. Select camera aliases, zones, labels, confidence, cooldown, repeat suppression and hold time before enabling. The adapter requests a single object crop for an eligible event, suppresses duplicate event IDs and similar images, and renders one static 128 × 128 card. It respects protected work and restores an eligible displaced view. No broker changes or streaming are required.

## Windows regression results

| Check | Result |
|---|---|
| Unit discovery | 138 passed, including 10 recovery tests, simulated faults, privacy and transfer timing |
| Regression suite | 9 passed |
| Allocation | 36 presets across 17 ticks each and 1,200 seeded transitions |
| Animation fixtures | 63 loops decoded at 128 × 128, 24 frames over two seconds |
| Atlas validation | 1,110 native PNGs per gallery, 2,220 verified in total |
| Windows portable build and offscreen acceptance | Passed all pages, 36 simulations, five configuration dialogs, executable smoke and native messaging bridge |
| Archive validation | Source and Windows archives passed entry, integrity and per-file digest checks |

Run `.\build.ps1` and then `python -B -m checks.acceptance` in an isolated Windows profile with the dependencies from the README. [Fault injection tests](../checks/test_recovery.py) simulate missing downloads, a seven-second pull, command and body failures, intermittent connectivity, static settings and animation ramp-up. The fake worker asserts the normal 24-second cadence and LCD settling time.

## Outstanding verification

- This review has no live recovery trial. With separate approval, observe the first still batch, the next successful checks and gradual motion on a real unit. Compare visible playback with transfer diagnostics. A decoder freeze that continues to acknowledge every request cannot be detected through this API.
- Confirm the live camera crop and alert restoration on a suitable event with permission. The atlas uses a synthetic scene. Unsupported or missing object crops are rejected. A delayed or fully protected layout can outlast an event's validity.
- LCDs update sequentially. A cyclic swap may briefly show two copies and alerts can remain visible beyond their minimum hold until the next scheduled update. Background signals require their source to supply them.
