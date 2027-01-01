# Times Gate Studio 0.11.1 · Gaming, printer faults and camera alerts

[Updated screen atlas](SCREEN-ALLOCATION-011.md) · [Native LCD sequence](allocation/audit111.png) · [New regression cases](../checks/test_audit111.py) · [Original 0.11.0 review](REVIEW-011.md)

![Native snapshots of five screens with an active game, synthetic camera notice, fresh printer error, restoration and status icons](allocation/audit111.png)

Each row is a **planner sample**. The times illustrate input ordering. The device sends changed LCDs sequentially on its regular schedule. The 25 s and 27 s rows can be coalesced into one physical update. All camera and printer inputs here are synthetic.

## Fault visibility and card restoration

The 0.11.0 single-slot selector could choose the healthy half of its rotation on the same turn that an error arrived. The camera overlay also postponed the next widget and category turns every time Studio recalculated. The combined failure reproduced with a game, three print jobs and a camera alert on a healthy turn.

The planner now starts the protected printer portrait rotation with the new incident. An identical poll retains its place in the cycle. A different incident can take priority. Subsequent turns alternate healthy jobs and outstanding faults where both are present. Clearing a fault removes its priority. The clock worker gives fault portraits priority within a safe transfer order, respecting moves that must vacate a panel first.

The overlay uses one eligible LCD. It leaves protected gaming, the printer portrait, pins and higher-priority messages available. Expiry resolves the displaced personal widget from current candidates when eligible and unique. The current plan wins when priorities or available data change. The next physical restoration receipt releases the slot for another snapshot. A slow receipt does not freeze the category, detail or printer clocks.

## Frigate options

The integration stays opt-in. In **Connections**, add or edit the Frigate template and reuse the local Home Assistant origin. The following example shows only the relevant fields. Use your configured aliases, labels and zones. Existing profiles can omit all new keys.

```json
{
  "cameras": {"entry_a": "ENTRY", "entry_b": "WALK"},
  "zones": {"entry_a": ["porch"], "entry_b": ["porch", "path"]},
  "labels": ["person", "car"],
  "cooldown": 60,
  "label_cooldowns": {"person": 12, "car": 45},
  "camera_priority": {"entry_a": 30, "entry_b": 10},
  "zone_priority": {"entry_b": {"porch": 35, "path": 5}},
  "encounters": {"entry_a": "front", "entry_b": "front"},
  "encounter_seconds": 3
}
```

- **Queue.** The subscriber retains up to 12 eligible event records while a card is occupied. Entries older than 75 seconds expire. Updates refresh the same pending ID. A camera weight plus its highest matching configured zone weight determines priority. Weights range from 0 to 100 each. Ties use arrival order. At capacity a higher priority event can evict the oldest lowest priority record. The current snapshot stays put.
- **Fetch and retry.** Only one eligible snapshot can be offered at once. A crop failure leaves the ID eligible without a successful-delivery cooldown. The next two attempts wait at least two and four seconds respectively. A later valid update can requeue an exhausted ID while fresh. Another eligible event can use a retry gap. The schedule requires a free display slot and a connected feed.
- **Delivery.** The live subscriber commits the successful ID, cooldown and recent image signature on the display receipt. In preview, rendering the snapshot starts its hold. A canceled offer can return to the pending queue. Cooldowns are per camera and detection label. Each label can override the default by 0–3,600 seconds. Zero allows distinct events without a cooldown. IDs still deduplicate.
- **Repeats.** A new tracking event or an update carrying a track start time can survive a similar-looking crop. Legacy updates without that evidence use matching camera, label, frame timestamp and a compact image signature. An exact repeat of the same tracked ID is suppressed before another download.
- **Overlapping views.** Grouping defaults to off. Use the same encounter group and the same explicit zone key only for overlapping views. Two cameras must agree on the label and zone within 1–10 seconds of each other, default three. A delivered event can match one other view. Multiple plausible matches remain separate. This is a timing and zone heuristic. Two different people in the same area can still be mistaken for one. Leave views unlinked where that would hide an important event.

No new dependencies. The camera path uses the existing HA subscription and single-event crop endpoint. The queue contains metadata only. Process memory holds one offered crop and short-lived, low-resolution comparison data. Credentials, event payloads, site names and actual camera images are excluded from the atlas.

## Visual checks

Status checks, alerts, offline crosses and the idle sparkle use drawing primitives. Both generic model graphics and actual thumbnails retain the printer name, the preview type and a separate job caption when available. The last atlas row contains two synthetic model examples. Review the three status icons at native size using the image above.

## Hardware and integration checks still open

1. With separate device approval, confirm that a real fault appears on the protected LCD during gaming and a photo, then verify healthy rotation, clear and preset restoration. Measure time to visible motion at the configured interval. Check the sequential transfers and the still-mode recovery ramp after an interruption.
2. Check status stroke contrast, long printer aliases and actual thumbnails through the LCD covers. The software can confirm HTTP delivery only. Decoder playback and physical panel timing need an observer.
3. With live snapshot approval, confirm the installed HA crop endpoint, zone names, burst handling, duplicate balance and retry timing with real events. Verify restoration before the next photo. Approve overlap pairs only after reviewing their fields of view.


## Offline verification

The three original reproductions failed on the 0.11.0 branch baseline (healthy portrait instead of the new fault, stopped turns, and a failed crop consuming its ID). Existing checks stayed in the suite. The first full discovery found a package-relative fixture import error in the added tests. The test now imports the fixture by its package path. Full discovery passed after the correction.

| Windows check | Outcome |
|---|---|
| New targeted audit tests plus prior Frigate tests | 26 passed, including 16 new cases |
| Unit discovery via build.ps1 | 154 passed, including all 138 earlier tests |
| Separate regression suite | 9 passed |
| Planner coverage | All 36 scenarios at 17 ticks, 1,200 seeded transitions |
| Familiar animations | 63 loops decoded at native size, 24 frames and two seconds each |
| Windows portable build and acceptance | All pages, five configuration dialogs, 36 simulations, five frames, launch, close and native messaging passed |
| Local packaging | Both source and Windows archives passed integrity and per-file verification |
| Galleries | All 2,220 embedded PNGs across both HTML files decoded at 128 × 128. Inspected the 40-tile incident and status sheet at native size. |

For an offline rerun, follow the Windows setup in the README using a separate test profile. Run `python -B -m unittest checks.test_audit111 checks.test_frigate`, `python -B -m checks.screen_atlas`, `.\build.ps1`, `python -B -m checks.acceptance` and `python -B -m checks.bundle` in sequence. The original gallery remains the archived 0.10.2 comparison. The revised HTML, overview, recovery strip and audit strip are generated locally from simulator data. No release or live deployment is part of this review.
