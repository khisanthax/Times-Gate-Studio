# Reading the five displays

Count from left to right as you face the clock. Each panel renders one 128 × 128 card. Studio tries to keep active categories in their previous positions, so two sessions with the same activities can have different arrangements.

[See the five-panel layouts and rotation examples](SCREEN-ALLOCATION-011.md) and the [alert and animation sequence](allocation/delivery.png).

## When cards appear

- **Printing** expands into available slots. Jobs share a rotating portrait when space is scarce. A pause, material change, fault or completion changes the portrait state. A spare panel can show diagnostics. A disconnected in-progress job can retain a warning card.
- **Gaming** protects two cards and can expand to four. During the default 30-second Alt-Tab grace period, the game keeps its reservation. A system reading appears only once.
- **AI and creative tools** use one card for focus alone. Identified jobs can add progress or timing and continue in the background.
- **PC monitoring** combines available CPU, GPU and memory data on a shared chart. Sustained alerts remain eligible while the condition persists.
- **Home Assistant and productivity** can display temporary notices. The default appointment lead time is 15 minutes. An emergency requires an explicit designation.
- **Infrastructure** groups affected Uptime Kuma monitors. Maintenance can suppress notices. Recovery releases space after the notification.
- **Personal cards** fill remaining space. The clock can move when an activity needs a panel.

- **Camera snapshots** use a single temporary slot. Other widgets continue to rotate. During a game, a new printer error takes the protected printer portrait on the next plan. The printer panel alternates healthy and unresolved jobs afterward. [See the sequence](allocation/audit111.png).

## Timing

The default profile waits five seconds for foreground activation, holds ordinary layouts for 15 seconds and rotates printer detail every 15 seconds. A print start can take 20 seconds of detail, a completion can celebrate for 30 seconds and an ordinary notification lasts 10 seconds. Studio recalculates from current activity when a timer expires.

For connected output, queued alerts start their reading interval after best-effort delivery. The clock can hold the last image until its next transfer. An image download cannot establish visible playback. See [display recovery](REVIEW-011.md).
