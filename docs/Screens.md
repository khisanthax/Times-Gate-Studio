# Reading the five displays

Count from left to right as you face the clock. Each panel renders one 128 × 128 card. Studio tries to keep active categories in their previous positions, so two sessions with the same activities can have different arrangements.

| Example at one moment | 1 | 2 | 3 | 4 | 5 |
|---|---|---|---|---|---|
| Personal widgets | Clock | Weather | Calendar | Tasks | Pixel art |
| One active print | Printer portrait | Progress | Temperature | Model | Material |
| Gaming, printing and PC monitoring | Game session | CPU | Printer portrait | GPU | System load |
| Game and print fault | Game session | CPU | Printer warning | GPU | System load |
| Creative app in focus | App status | Duration | CPU | GPU | RAM |

## When cards appear

- **Printing** expands into available slots. Jobs share a rotating portrait when space is scarce. A pause, material change, fault or completion changes the portrait state. A spare panel can show diagnostics. A disconnected in-progress job can retain a warning card.
- **Gaming** takes two to four slots for a configured game. A short Alt-Tab keeps the game visible for 30 seconds by default. The fifth slot is available to other work. Gaming and PC monitoring may each show system CPU.
- **AI and creative tools** expand when focused. A background task needs a continuing signal to persist independently of window focus. Focused means foreground window, Duration is elapsed time and Load is a resource reading. None of these alone measures job completion.
- **PC monitoring** can cycle through CPU, GPU and memory. Sustained high usage can request extra space. Unsupported temperatures stay unavailable.
- **Home Assistant and productivity** can display temporary notices. The default appointment lead time is 15 minutes. An emergency requires an explicit designation.
- **Infrastructure** groups affected Uptime Kuma monitors. Maintenance can suppress notices. Recovery releases space after the notification.
- **Personal cards** fill remaining space. The clock can move when an activity needs a panel.

## Timing

The default profile waits five seconds for foreground activation, holds ordinary layouts for 15 seconds and rotates printer detail every 15 seconds. A print start can take 20 seconds of detail, a completion can celebrate for 30 seconds and an ordinary notification lasts 10 seconds. Studio recalculates from current activity when a timer expires.

The Simulator and the physical screen use separate refresh cycles. A short notice may expire before the next device transfer. Use the Simulator to inspect the sequence, then confirm the result on the actual panels.
