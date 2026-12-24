# Lightsail and Neon compared with M12

**The deployed API passed the 100-rider, 300-order capacity test.** All 300 orders were paid and ready in 118.672 seconds, 0.097 seconds slower than M12. Both 30-second allocation checkpoints passed. The largest slowdown occurred as riders released capacity. The first synchronized GPS wave also exceeded its 500 ms p95 target.

[Live measurements](validation/lightsail-burst.json) · [M12 baseline](validation/acceptance-spatial.json) · [Test C](requirements/acceptance.md#acceptance-runs) · [Deployment](deployment.md)

## Capacity and correctness

| Measurement | M12 local | Lightsail + Neon |
| --- | ---: | ---: |
| First to last placement | 118.532 s | 118.590 s |
| First placement to last READY | 118.575 s | 118.672 s |
| Active / delivered / waiting at saturation | 200 / 0 / 100 | 200 / 0 / 100 |
| Active / delivered / waiting after releasing 100 slots | 200 / 100 / 0 | 200 / 100 / 0 |
| Time from last release response to second checkpoint | 2.236 s | 3.419 s |
| Time from start of releases to second checkpoint | 4.010 s | 9.104 s |
| Duplicate grants / overloads / stranded orders | 0 / 0 / 0 | 0 / 0 / 0 |
| Maximum rider load / minimum riders online | 2 / 100 | 2 / 100 |
| HTTP 409 responses on competing accepts | 5 of 305 | 75 of 375 |
| Peak due jobs / oldest overdue job | 447 / 2.689 s | 517 / 6.161 s |
| Queue drain after rider tasks stopped | 0.260 s | 2.098 s |
| Peak database lock waiters | 2 | 4 |
| Peak combined API and worker RSS | 542.9 MiB | 230.7 MiB |

The workload scheduled 300 checkouts across 119 seconds. That fixed pace explains the similar injection times. It does not establish maximum throughput. All 100 riders stayed online across 128 deployed samples. At saturation, the oldest waiting order was 39.302 seconds old. Of the 100 waiting orders, 99 had recorded a shortage and one had a scheduled search. All 100 subsequently recorded a shortage. Their p95 time from readiness to confirmed assignment, including the intentional hold, rose from 38.914 to 39.487 seconds.

**Releasing slots took longer.** The first 100 pickup and delivery pairs ran in batches of ten. This phase took approximately 5.685 seconds on Lightsail versus 1.774 seconds locally. Reassigning the remaining work after the last release response added 3.419 seconds versus 2.236 seconds. A separate read-only Neon check measured 3.485 seconds between the last of the first 100 delivery writes and the last assignment write. These timings use different start and end events.

Neon recorded 300 accepted offers and 83 withdrawals for full capacity across 55 orders and 30 riders. Of the withdrawals, 81 came after the first delivery. The client attempted 375 acceptances, received 300 successes and 75 conflicts. A withdrawal can occur before the rider attempts to accept. The stored counts do not pair each HTTP response with an offer. There were no expired or still-open offers at the final audit.

An independent replay of assignment intervals found exactly one grant for each of the 300 distinct orders and no capacity violations. After recording both checkpoints, the driver delivered the remaining 200 through the API in 3.435 seconds. The final readback showed **300 delivered, zero active assignments, zero rider load, zero failed jobs and zero due jobs**. The synthetic history remains in Neon. No prior order was modified.

## Client latency

Values are nearest-rank p95 in milliseconds. The final column counts individual observations over the target. A p95 can meet its target while some individual requests exceed it. M12 recorded zero misses for these rows.

| Operation | M12 | Lightsail | Target | Live over target |
| --- | ---: | ---: | ---: | ---: |
| P1 offer poll | 39.15 | 145.29 | 250 | 372 / 12,785 |
| P1 order read | 25.14 | 52.72 | 250 | 1 / 300 |
| P2 checkout | 25.87 | 144.93 | 500 | 6 / 300 |
| P2 payment | 27.41 | 93.37 | 500 | 3 / 300 |
| P2 restaurant acceptance | 26.31 | 75.12 | 500 | 0 / 300 |
| P2 ready | 24.24 | 65.04 | 500 | 1 / 300 |
| P2 offer acceptance including conflicts | 164.89 | 356.04 | 500 | 5 / 375 |
| P2 pickup | 93.17 | 404.45 | 500 | 2 / 100 |
| P2 delivery | 153.92 | 359.14 | 500 | 0 / 100 |
| P3 all pings through spatial visibility | 76.15 | 309.86 | 500 | 57 / 2,637 |
| P3 first 100 simultaneous pings | 493.65 | **521.25** | 500 | 14 / 100 |
| P3 subsequent moving pings | 38.72 | 224.56 | 500 | 43 / 2,537 |
| P4 ready to first visible offer, supply available | 997.93 | 1,080.53 | 2,000 | 0 / 200 |
| P6 ready to confirmed assignment, supply available | 1,018.14 | 1,164.36 | 5,000 | 0 / 200 |

The two P3 subsets are included in the aggregate. The startup wave exceeded the target by 21.25 ms. Available-supply dispatch slowed by 8.3% to first offer and 14.4% to confirmed acceptance. Both stayed within budget for all 200 observations. The deployed evaluator lacks M12's ASGI timing headers, so P1–P3 include client, network and proxy time. P3 also includes the independent database search. These results cannot isolate application service time.

## Test conditions and reproducibility

- On 24 December 2026 UTC, the [live driver](../scripts/live_burst.py) reused the [M12 simulator](../scripts/simulator.py) on the Ohio Lightsail host. Requests used the public static IP over verified HTTPS through Nginx. The deployed release, pools and process counts stayed unchanged. The driver and API shared a host in both tests.
- M12 used four API processes, two workers and PostgreSQL 17.12 with PostGIS 3.7 on the same Windows system. Lightsail used one API process and one worker on Ubuntu, 2 vCPUs and 2 GB RAM. Neon PostgreSQL 18 and PostGIS 3.6 were in the same region. Multiple differences prevent attributing the slowdown to a single component.
- Before testing, the API was idle with two completed orders. The workstation could reach HTTPS but both Neon connection attempts timed out. The Ohio observer used the restricted runtime login over verified TLS on Neon's direct endpoint. Session-local views scoped observations to the new actors. The app used its normal pooled endpoint. The simulator explicitly groups selected columns because PostgreSQL views do not inherit primary key constraints. Queue and lock measurements are database-wide.
- The driver sent 17,597 measured requests including actor setup, 2,637 pings and 12,785 offer polls. The additional 400 cleanup calls are excluded. The API and worker reported zero restarts. A separate workstation check sampled only [health](https://3.132.22.75/health) every three seconds. All 43 probes fully inside the timed interval returned 200, with p50 288.16 ms and p95 496.38 ms. These are external health timings, separate from the Ohio workload.
- To repeat, use an idle evaluator with no online riders or unfinished orders. On the Lightsail host, use an isolated checkout with `uv sync --locked --no-install-project`. Run under the restricted worker identity with the protected runtime environment, a writable result directory and read access to the two service process counters. The driver uses `PUBLIC_IP`, `DATABASE_URL` and the published evaluation webhook key. It creates persistent synthetic records. Never point the local benchmark launcher or pytest at the deployment.

```sh
api=$(systemctl show tomato-api --property MainPID --value)
worker=$(systemctl show tomato-worker --property MainPID --value)
.venv/bin/python -m scripts.live_burst --pids "$api,$worker" --output results/burst.json
```

The driver writes the complete sample series. The linked JSON summarizes samples using the M12 format and includes the independent Neon audit and workstation probes. This single burst establishes the observed capacity and timings for test C. Sustained load, SSE fan-out and Bedrock performance require separate tests.
