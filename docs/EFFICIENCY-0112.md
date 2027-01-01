# Times Gate Studio 0.11.2 · Efficiency review

The physical encoder painted **28 panels instead of 120** in the cold one-printer case. A portrait still has 24 independent 128 × 128 frames in its two-second loop. Each of the four static detail cards gets one image. This saves 92 paints per cold batch, or 76.7%. The fleet still needs all 120 frames when all five portraits are moving.

[Measurements](efficiency/values.json) · [Native visual comparison](efficiency/native.png) · [Automation and fixtures](../checks/test_efficiency.py) · [Original animation and hardware limits](REVIEW-011.md)

## Matched Windows results

Compared the parent 0.11.1 revision (`556bbe6171f98bfa76518b5048d0f82643abfaf9`) with the 0.11.2 candidate. Windows x64, CPython 3.13.3, Pillow 13.0.0 and PySide6 offscreen. A fresh Python process and isolated test profile per scenario used the same local art, synthetic activities, fixed panel time, telemetry and virtual refresh schedule. One warm-up, then an empty physical cache. Each case advances six 24-second outputs with 80 GUI callbacks at 20 Hz virtual time per output. Long uses 32 batches, four reconnect windows and 320 reminders. CPU in this accelerated workload measures total process work. Use the separate paced run for percentages.

- **Idle** runs the personal dashboard. **One** shows a Familiar, job, thermal, model and material panels. **Five** uses five active Familiars. **Gaming** keeps the printer portrait. **Photo** adds one synthetic Frigate crop during gaming. **Recovery** goes from stills through limits one to five. **Minimized** uses the one-printer inputs with the window minimized.
- **Paints** count native panel canvas construction for device output and the combined preview plus output workload. Overlay crops can be copied without an Art canvas. **Encodes** count actual GIF encoder calls. **GIF ms** is summed encoder wall time, separate from painting and compositing.
- **Pulls** are byte changes against the previous per-LCD payload using the worker’s unchanged-image rule, including simulated resets. No network requests are emitted by the dashboard cases. Actual hardware downloads, ACK timing and LCD pixel readback were unmeasured. No transport interval was shortened.
- **Peak** is process high-water working set including initialization. **Late** is the median RSS of the second half. **Threads / busy** reports maximum sampled process threads and surviving threads accumulating over 10 ms of CPU. These fixtures call the normal encoders synchronously so GUI work and output work can be counted separately. Worker contention remains a live check.
- **GIF hits** count reused complete encoded panels per request. **Qt hits** count preview image lookups served from the per-panel frame store. A skipped paint requires no lookup. Baseline has no equivalent panel cache.

| Batch | CPU ms | Peak MiB | Late MiB | Threads / busy | Paints panel / total | Encodes | GIF ms | Pulls | GIF hits | Qt hits |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 0.11.1 idle | 1781.2 | 113.3 | 111.9 | 4 / 1 | 120 / 715 | 30 | 704.2 | 10 | 0.0% | 0% |
| 0.11.2 idle | 1312.5 | 79.6 | 78.5 | 4 / 1 | 40 / 617 | 10 | 246.5 | 10 | 66.7% | 19.3% |
| 0.11.1 one | 2031.2 | 120.1 | 112.7 | 4 / 1 | 720 / 1915 | 30 | 386.7 | 10 | 0.0% | 0% |
| 0.11.2 one | 843.8 | 91.3 | 89.8 | 4 / 1 | 33 / 268 | 10 | 115.2 | 10 | 66.7% | 83.6% |
| 0.11.1 five | 2296.9 | 127.2 | 113.3 | 4 / 1 | 720 / 1915 | 30 | 656.8 | 5 | 0.0% | 0% |
| 0.11.2 five | 843.8 | 120.0 | 118.9 | 4 / 1 | 120 / 235 | 5 | 108.1 | 5 | 83.3% | 92.0% |
| 0.11.1 gaming | 2203.1 | 119.8 | 112.5 | 4 / 1 | 240 / 1435 | 30 | 421.8 | 10 | 0.0% | 0% |
| 0.11.2 gaming | 1015.6 | 91.7 | 89.5 | 4 / 1 | 33 / 340 | 10 | 131.8 | 10 | 66.7% | 78.6% |
| 0.11.1 photo | 2140.6 | 120.2 | 112.8 | 4 / 1 | 240 / 1435 | 30 | 431.3 | 9 | 0.0% | 0% |
| 0.11.2 photo | 968.8 | 92.5 | 90.4 | 4 / 1 | 31 / 267 | 9 | 119.3 | 9 | 70.0% | 83.6% |
| 0.11.1 recovery | 2343.8 | 127.0 | 114.7 | 4 / 1 | 605 / 1800 | 40 | 787.3 | 10 | 0.0% | 0% |
| 0.11.2 recovery | 968.8 | 123.6 | 117.5 | 4 / 1 | 125 / 240 | 14 | 241.9 | 10 | 53.3% | 92.0% |
| 0.11.1 minimized | 1031.2 | 119.8 | 112.7 | 4 / 1 | 720 / 835 | 30 | 393.0 | 10 | 0.0% | — |
| 0.11.2 minimized | 281.2 | 87.4 | 82.8 | 4 / 1 | 33 / 33 | 10 | 112.0 | 10 | 66.7% | — |
| 0.11.1 long | 12218.8 | 140.2 | 125.3 | 4 / 1 | 3200 / 9595 | 160 | 3219.6 | 55 | 0.0% | 0% |
| 0.11.2 long | 6281.2 | 129.7 | 123.2 | 4 / 1 | 764 / 3040 | 51 | 923.4 | 55 | 68.1% | 70.4% |

Cold paint counts for idle / one / five / gaming / photo / recovery / minimized / long were **20 / 120 / 120 / 40 / 40 / 5 / 120 / 100** on the baseline and **20 / 28 / 120 / 28 / 27 / 5 / 28 / 97** on the candidate. The crop row also copies the supplied static RGB image once. The fleet recovery ramp takes 5, 28, 51, 74, 97 and 120 cold paints when zero through five LCDs can animate. The six-step measured ramp uses 125 total paints with reuse. The recovery worker still observes downloaded GIFs independently.

**All eight matched GIF stream hashes agreed** across 74 output batches. Both versions required 119 changed LCD files by the byte comparison. A preliminary comparison exposed a fixture clock problem. The dataclass held a reference to the actual wall clock, bypassing the test patch. We excluded that run and reran both versions with the display timestamp explicitly fixed. In the burst case 29 of 32 plans selected a newer reminder source ID in the same position. The synthetic reminders shared a title and state. Those GIFs were identical despite the intended retention change. Other card identities matched across both batch runs.

### Separately paced dashboard

Two warm-up seconds followed by 200 Qt callbacks scheduled 50 ms apart over approximately ten real seconds. One core at full load corresponds to 100%. Each fresh process ran a single desktop fixture without an encoder batch or provider network. Late RSS is the median of the final five one-second samples.

| Dashboard | CPU ms | CPU % of one core | Peak MiB | Late MiB | Threads |
|---|---:|---:|---:|---:|---:|
| 0.11.1 idle | 484.4 | 4.86 | 110.8 | 109.6 | 4 |
| 0.11.2 idle | 484.4 | 4.86 | 77.5 | 76.3 | 4 |
| 0.11.1 one | 921.9 | 9.25 | 110.9 | 109.7 | 4 |
| 0.11.2 one | 625.0 | 6.27 | 90.3 | 89.1 | 4 |
| 0.11.1 five | 718.8 | 7.21 | 111.3 | 110.1 | 4 |
| 0.11.2 five | 156.2 | 1.57 | 117.5 | 116.4 | 4 |
| 0.11.1 minimized | 171.9 | 1.72 | 110.7 | 109.5 | 4 |
| 0.11.2 minimized | 156.2 | 1.57 | 72.2 | 71.1 | 4 |

The five-portrait preview traded about **6.3 MiB** of additional steady memory for lower CPU. Five-printer and recovery batches can also retain more RAM. A one-frame preview experiment reduced memory but reconstructed the fleet cycle on each pass. The chosen preview stores packed RGB phases, up to 24 per position. On a 12 FPS loop that caps raw preview pixels at 5.625 MiB across the five panels. Each physical position retains one poster plus at most 1 MiB of encoded bytes. Oversize streams still send. Memory figures include the rest of the app and Pillow scratch space. Idle dashboard CPU was effectively unchanged. Small timing differences, particularly minimized and short HTTP samples, are sensitive to timer resolution and host load.

## Audit findings and implementation

- **High, reproduced.** On 0.11.1, `studio/output.py:43–90` drew five cards at every phase and discarded printer details. It encoded animations before reducing the moving set for recovery. [The physical planner](../studio/output.py) now budgets each timeline first. It includes live-art gating, a still-only photo, quiet mode, emergency coordination and at most one new moving LCD during a trial. [The HUD](../studio/hud.py) paints a selected LCD directly. Full frames, delays, shared palette and the physical change detector remain in place.
- **High, reproduced.** [The original Qt callback](../studio/ui.py) coupled preview FPS to polling, allocation, freeze, read receipts and conversion. In the 120-callback single-printer profile, the baseline did 60 layouts, 120 finalizations and 840 recursive freezes. The candidate did 6, 6 and 84. The dashboard reuses an immutable plan between input changes, lease boundaries, expirations, rotation, hold and fault deadlines. It refreshes wall time separately. Preview rendering now has its own phase clock. During minimization the one-printer workload fell from 115 preview paints to zero. Delivery, recovery and receipts stay on the active service path. Qt tests cover hiding, restoration and all 24 poses. Static reuse avoids regenerating the same pixmaps. Phase changes still update genuinely animated cards.
- **Medium, reproduced.** [Per-position keys](../studio/panel_cache.py) include the semantic assignment, content, effective colors, rendering controls, motion type, asset version and the relevant clock. Examples include job ETA, AMS status alternation, task turn, session elapsed time, clock seconds, thumbnail pixels, snapshot bytes and fleet members. LED presentation remains independent of GIF hits. Source pack metadata changes flush the bounded pack and sprite caches. Preview rechecks local assets once a second and the physical encoder checks every batch. Qt and the encoder own separate caches. Each position evicts its prior content on replacement. Newly frozen snapshots are generated after a store update. Byte reuse never acknowledges a ticket. The existing versioned link receipt does that.
- **High, reproduced.** [The engine](../studio/core.py) could hold every pending ordinary event indefinitely. Identical unsent occurrences now share a single token, distinct IDs keep their own receipts, and ordinary pending work is limited to 20 entries, 180 seconds and five on reconnection. A newer occurrence can replace an evicted one without an old receipt completing the newer token. Receipt starts the full reading window. A dropped recovery banner does not drop its running outage. Protected incidents, critical priorities and explicitly configured emergencies remain outside the ordinary eviction budget. A burst of distinct protected incidents can exceed that budget by design.
- **Medium, measured.** The runtime repeated source enumeration and staleness checks on animation callbacks when no service was due. [The scheduler](../studio/runtime.py) checks the next deadline and pending worker readiness. It keeps camera input responsive, checks due clocks, and handles workers that run beyond their next deadline. All configured periods and failure backoffs remain. No additional worker pool was installed. The audit also checked bounded sprite and font stores, sensor history, desktop samples, reminders, Frigate metadata, retry limits, displayed receipts and the terminal signal ledger. The signal and cooldown ledgers now each cap at 1,024 recent keys.

### Delayed receipts and reconnection

An additional monotonic-clock run represents 24 hours, 3,600 reminders, 24 disconnect/rejoin cycles and 720 acknowledgements. It combines an active game, a printer error and an intermittently accepting mailbox. Physical sends are simulated. Four process threads were observed. This advances the clock in seconds and does not constitute a day-long physical soak.

| Metric | 0.11.1 | 0.11.2 |
|---|---:|---:|
| Peak pending notices | 1,848 | 8 |
| Largest queue at reconnection | 1,773 | 2 |
| Oldest receipt age | 62,280 s | 168 s |
| Receipts | 720 | 720 |
| Process CPU ms | 5,015.6 | 1,015.6 |
| Starting / late median / peak MiB | 35.5 / 37.3 / 38.7 | 35.9 / 35.5 / 36.9 |

In the separate unacknowledged backlog fixture the hard limits of 20 and five were both reached. Tests also cover reconnect while the worker is retrying, protected notifications, duplicate events, DND, partial recovery, expiring sources and stale generation receipts.

## Bambu Lab through Home Assistant

The HA fixture uses only a temporary loopback HTTP server and an inert test token. Twenty full mappings at the template's 15-second interval were dispatched exactly 20 times over five virtual minutes on both versions. This is **24 unique reads per poll, 480 HTTP requests, 96 per minute per fully mapped printer**. The offline path stopped after one request. The mapping validator already rejects duplicate IDs and the scheduler disallows a second in-flight request for the same service. There were no camera or other external requests in this test.

| Probe | 0.11.1 | 0.11.2 |
|---|---:|---:|
| Synthetic full sweep median / p95, ms | 11.27 / 22.17 | 10.81 / 21.20 |
| Process CPU for 20 sweeps including fixture, ms | 328.1 | 296.9 |
| Server included, threads | 5 | 5 |
| Scheduler alone, 60,000 deterministic callbacks, CPU ms | 140.6 | 31.3 |

The HTTP variation is too small for a network improvement claim. That cost includes the loopback responder. Scheduler timing used an immediate executor with no I/O. A worker still reads explicitly selected entity states in sequence. Multiple mappings can intentionally overlap, and a slow service can consume a worker for the sum of its individual timeouts. Live response latency, TLS overhead, private HA traffic and the number of actual configured entities were outside the isolated run.

**Decision.** Keep the existing REST adapter. A scoped HA WebSocket trigger can subscribe to an explicit set of entity IDs. For a future trial, first authenticate to the same approved origin, register the restricted trigger, buffer updates during the initial allowlisted REST read, reconcile entity timestamps, and resubscribe and reconcile after reconnect. An error must fall back to the same periodic reads. A quiet printer could benefit most. Busy sensors may send more updates than polling. Full-state fetches and global event subscriptions would process unrelated household data. Live compatibility, HA permissions, event loss and staleness require a separate comparison. [HA REST states](https://developers.home-assistant.io/docs/api/rest/) · [HA WebSocket triggers](https://developers.home-assistant.io/docs/api/websocket/)

## Native visual QA

![Matched five-panel transitions at one source pixel per LCD pixel](efficiency/native.png)

In order, the seven rows show one job, a progress-only update, gaming, a synthetic camera notice, a second printer fault, restoration and five concurrent Familiar portraits. On the fault row the printer changes within LCD 1. Both game panels and the photo keep their slots. The restored card is the clock. The original and revised seven-row PNG files were byte-identical. The machine clock labels use fixed synthetic time.

The [native comparison](../checks/native_compare.py) traces category, entity, source and role per physical position over all 36 simulator presets at 0, 14.99, 15, 30, 45, 60, 75 and 90 seconds plus 13 overlapping transitions. Both revisions matched across **301 plans, 1,505 native RGB previews, 245 encoded files and 1,452 decoded GIF frames** including frame durations. All 29 tested 24-frame sequences lasted exactly two seconds. The native strip was inspected at 128 × 128. [Exported comparison hashes](efficiency/values.json) include the cumulative bytes for each batch fixture. The [existing dashboard atlas](SCREEN-ALLOCATION-011.md) remains the presentation reference.

## Review limits

These are offscreen Windows fixtures with synthetic jobs, fake transfers and synthetic HA rows. Independent review remains open. On the actual Windows desktop verify compositing and GPU utilization, multi-hour working set, tray wake, worker load during large thumbnails, cold asset loading and high-rate sensors. On the clock verify downloads, visible loop motion, equal delivery timing during reconnect, printer rotation and a snapshot during gaming. Check the actual Frigate endpoint with permission. Review only. No pairing, physical display write, Home Assistant configuration change, release or deployment.

## Regression record

- Windows unit discovery passed all 181 cases, including the 154 existing tests and 27 new [efficiency tests](../checks/test_efficiency.py). All nine standalone regressions passed. All 63 animation fixtures decoded. The 36-preset matrix, five settings dialogs, offscreen studio, packaged startup, five frame smoke test and native messaging bridge passed.
- The retry and allocation checks exercise game protection, fault preemption, camera suppression, restoration, source freshness, emergency pins, notice expiry, output generation, acknowledgements and reconnect. The original external 69-case audit was summarized by the owner. Its separate runner was not supplied.
- The build exposed two legacy gallery entry points through the output and UI modules. Both render imports were restored and the full gates rerun. A test also found that a preview starting exactly at virtual time zero skipped its first asset stamp. First use now always obtains a version.
- Solo review with the requested architecture and visual workflows. Independent review of this exact branch remains open. Hardware gates and display mode require separate approval.

## Reproduction

Use two clean Windows checkouts and the same Python dependencies from this project, with psutil available for process counters. Keep the baseline at the parent above. Use the **candidate** drivers via stdin in each checkout in separate processes with the same hash seed and timezone. Never use your ordinary application profile for fixture runs. Replace the two example source folders with the corresponding local checkouts. Run each tag in a fresh process and reserve quiet time for the paced runs.

```powershell
$env:LOCALAPPDATA = Join-Path ([IO.Path]::GetTempPath()) 'TimesGateStudio-0112-bench'
$env:QT_QPA_PLATFORM = 'offscreen'
$env:PYTHONHASHSEED = '17'
New-Item -ItemType Directory -Path $env:LOCALAPPDATA -Force | Out-Null
$driver = Resolve-Path .\checks
$base = Resolve-Path ..\baseline-0111
$trial = Resolve-Path .
foreach ($tree in @($base, $trial)) {
    Push-Location -LiteralPath $tree
    try {
        $measure = if ($tree.Path -eq $base.Path) { '../perf-before' } else { '../perf-after' }
        foreach ($tag in @('idle','one','five','gaming','photo','recovery','minimized','long',
                           'paced-idle','paced-one','paced-five','paced-minimized','rejoin','profile')) {
            Get-Content -Raw -Encoding UTF8 "$driver/efficiency.py" | python -B -X utf8 - $measure $tag
            if ($LASTEXITCODE) { throw "Benchmark failed: $tag" }
        }
        foreach ($probe in @('ha_overhead','native_compare')) {
            Get-Content -Raw -Encoding UTF8 "$driver/$probe.py" | python -B -X utf8 - $measure
            if ($LASTEXITCODE) { throw "Probe failed: $probe" }
        }
    } finally { Pop-Location }
}
$reference = (Get-FileHash ../perf-before/identity.json).Hash
if ($reference -ne (Get-FileHash ../perf-after/identity.json).Hash) { throw 'Inspect LCD differences' }
python -B -m checks.preview_efficiency
.\build.ps1
python -B -m checks.acceptance
python -B -m checks.bundle
```

The dashboard test drives an offscreen Qt app. The HA fixture uses a loopback-only ephemeral HTTP server and mock credential lookup. The native trace includes all five identities and lossless pixel hashes, GIF digests, decoded RGB hashes and frame delays. Keep the trace local. Only synthetic aggregates and the native demonstration strip belong in this review.
