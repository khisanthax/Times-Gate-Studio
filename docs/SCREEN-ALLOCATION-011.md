# Times Gate Studio 0.11.1 · screen review

[0.11.1 checks and camera options](REVIEW-0111.md) · [0.11.0 recovery baseline](REVIEW-011.md)

![Five LCDs during a game, camera notification, printer error and restoration](allocation/audit111.png)

The audit strip uses native 128 × 128 tiles. In the fourth row the affected printer replaces the healthy portrait on LCD 3. The game keeps its cards and the synthetic camera alert stays on LCD 5. LCD 3 continues alternating during the alert and after LCD 5 returns to its regular widget. These are simulated planner samples. The hardware sends only eligible scheduled frames.

**Offline candidate for Windows.** The five-screen preview and worker use the same card selection. The device continues to use the existing LAN worker, preset journal, native GIF and still-image controls.

[Original screen atlas](allocation/before.html) · [Revised screen atlas](allocation/after.html) · [At a glance](allocation/rotation.png)

![First rotation for one printer](allocation/rotation.png)

## What to look for

| Scenario | Result |
|---|---|
| One print | The portrait stays put. At 15 seconds in the isolated fixture the four identical layer views become four different details. A detail that carries over stays in its original position. |
| Printer fleet | Distinct portraits get priority. A spare panel can show a fleet summary, warning or job detail. In an oversubscribed fleet, portraits take turns. The selector keeps the candidate count constant throughout a turn. |
| Print phase | Starting jobs favor thermal information, a material change favors the feed, finished jobs favor model and layers, and failures can use diagnostics. Missing telemetry rules out the corresponding view. A preview from an image and the generic machine icon have separate captions. |
| Protected work | Ordinary print faults stay within the print budget. A foreground game and protected printing retain at least two game cards and one print portrait, including loss of a protected printer feed. Higher configured floors apply where capacity permits. A recognized game without usable metrics has a session timer and game status. Only an allowlisted Home emergency gets the coordinated five-panel override. |
| Creation and AI | Focusing a program gives one status. A real task can add elapsed time, progress or frames. Foreground records merge with identified task signals. Distinct tasks can coexist. No extra window-title capture is involved. |
| PC and games | One graphical system card combines the available CPU, GPU and memory percentages. Additional measured rates or temperatures carry units. A sustained threshold alert stays eligible through later samples and clears with its condition. The Diablo counter is a log-derived load-screen count. |
| Idle and productivity | Automatic placement skips missing feeds. A due item shares a single reminder, and local calendar, clock and pixel views fill unused capacity. Simultaneous notices use available positions subject to protected work. |

### Placement controls

Open **Allocation**. Both automatic and manual selectors accept a category such as **Personal** or an exact view such as **Personal:Clock**. Category assignments still rotate. An exact widget keeps its reserved position when eligible. Conflicting duplicate views, missing telemetry, emergencies and protected work can prevent an exact match. Printer pins select a kind of detail. With several printers, the protected gaming portrait can still rotate among sources. Automatic placement favors stable card identity, then category, then empty space.

## Timing, delivery and limits

The simulator fixtures use a 15-second turn with offline expiry. The full galleries show all 36 presets plus the single-print regression at 0, 15, 30, 45, 60 and 75 seconds. Each uses 1,110 native 128 × 128 images. They illustrate the renderer with test data. Physical still mode and actual data availability affect the result.

- A content turn, category change, telemetry sample, animation frame and transport update use separate clocks. The physical period has a 12-second floor. An interval of 24 seconds remains 24 seconds. The session setting lives outside the source tree. Emergency transitions keep their existing exception.
- A connected session holds transient events in memory, even through a busy layout or temporary link failure. A ticket follows the event independently of a later poll. Downloads of all changed panels, or reuse of already fetched bytes for unchanged panels, provide best-effort delivery evidence. The UI starts the configured reading interval from that receipt. A 10-second notice can remain on the unit until a subsequent permitted transfer.
- A download cannot verify decoded pixels. New assignments invalidate superseded work. A command already in flight may finish. The clock updates sequentially, so a swap cycle may briefly show an old and new copy. Studio orders transfers to vacate moved cards first where possible, retains the one-second settling delay and avoids blanking panels. A failure starts the existing still fallback and gradual resumption checks.
- Pending notices rely on the running process. Fully occupied protected layouts and designated emergencies can defer them. The app cannot reconstruct messages that a source overwrote between polls. Ordinary simulator timers cannot verify a download.
- The display has not been tested with this candidate. Verify animation, steady long-job playback, recovery and visible alert duration on hardware only after separate owner approval.

## Reproduce offline

Use the normal Windows dependencies with a separate local application-data directory for QA. From the source root run these commands in sequence.

```powershell
python -B -m unittest discover -s checks
python -B -m checks.regression
python -B -m checks.matrix
python -B -m checks.screen_atlas
```

The native app entry point and archive version are 0.11.1. The original atlas was captured with the preserved 0.10.2 sources before rebuilding the comparison. Simulator rendering, mocked delayed downloads and the packaged client are independent checks. See [the new allocation tests](../checks/test_allocation11.py), [planner](../studio/planner.py), [delivery scheduler](../studio/output.py) and [device worker](../studio/device.py).
