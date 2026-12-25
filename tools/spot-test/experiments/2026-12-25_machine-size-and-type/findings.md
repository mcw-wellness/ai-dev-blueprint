# Findings

Measured 2026-12-25, 11:12 to 12:57, us-east-1a: 63 runs, 627 machine minutes, 1.78 USD. Evidence for every number:
`results.jsonl` (one line per run) and `logs/<suite>/<type>-<run>/` (the samples); the table is
`python3 experiment.py table`. USD per run = minutes the machine lived x (spot price of the last 7 days, the median
over time, + 0.01 USD an hour for disk and address). Each run carries about 1 minute that is not the suite: 34 s until
the machine answers, 20 s install.

| Suite | Machine | Processors | Runs | Suite min | Machine min | Busy % avg / p95 | Busy processors | Memory used GiB | USD / hour (7 days) | USD / run | Passed / failed |
|---|---|---|---|---|---|---|---|---|---|---|---|
| e2e | m8g.xlarge | 4 | 2 | 12.6 (12.6–12.7) | 13.5 (13.4–13.7) | 65 / 90 | 2.6 | 8.4 of 15 | 0.102 | 0.0252 (0.0249–0.0254) | 100 / 43, 103 / 40 |
| e2e | c8g.2xlarge | 8 | 3 | 10.7 (10.6–11.6) | 11.6 (11.4–12.5) | 38 / 56 | 3.1 | 8.5 of 15 | 0.160 | 0.0330 (0.0324–0.0354) | 100 / 43, 99 / 42 |
| e2e | c7i.2xlarge | 8 | 2 | 10.8 (10.6–11.0) | 11.7 (11.5–12.0) | 40 / 57 | 3.2 | 8.6 of 15 | 0.178 | 0.0368 (0.0359–0.0376) | 100 / 43 |
| e2e | c7g.2xlarge | 8 | 3 | 14.0 (13.4–15.4) | 15.0 (14.4–16.3) | 39 / 57 | 3.1 | 8.4 of 15 | 0.138 | 0.0368 (0.0353–0.0402) | 100 / 43, 103 / 40 |
| e2e | c7a.2xlarge | 8 | 2 | 10.5 (10.4–10.5) | 11.5 (11.4–11.6) | 37 / 55 | 3.0 | 8.6 of 15 | 0.205 | 0.0412 (0.0410–0.0414) | 100 / 43, 101 / 42 |
| e2e | c6a.2xlarge | 8 | 2 | 13.9 (13.4–14.3) | 14.9 (14.6–15.3) | 40 / 58 | 3.2 | 8.5 of 15 | 0.156 | 0.0412 (0.0402–0.0423) | 100 / 43, 96 / 45 |
| e2e | c6g.2xlarge | 8 | 2 | 18.3 (17.7–18.9) | 19.4 (18.8–20.0) | 39 / 59 | 3.1 | 8.3 of 15 | 0.143 | 0.0496 (0.0481–0.0511) | 100 / 43, 99 / 44 |
| e2e | c8g.4xlarge | 16 | 2 | 10.4 (10.3–10.6) | 11.3 (11.2–11.4) | 19 / 28 | 3.1 | 8.7 of 31 | 0.273 | 0.0535 (0.0531–0.0540) | 100 / 43 |
| e2e | c7g.4xlarge | 16 | 2 | 13.7 (13.6–13.8) | 14.6 (14.5–14.7) | 20 / 29 | 3.2 | 8.6 of 31 | 0.262 | 0.0664 (0.0659–0.0669) | 100 / 43 |
| e2e, 8 browsers | c8g.2xlarge | 8 | 2 | 12.5 (10.5–14.5) | 13.5 (11.4–15.5) | 36 / 60 | 2.8 | 9.8 of 15 | 0.160 | 0.0382 (0.0324–0.0441) | 100 / 43 |
| e2e, 8 browsers | c8g.4xlarge | 16 | 2 | 11.4 (11.2–11.6) | 12.3 (11.9–12.6) | 19 / 31 | 3.0 | 10.1 of 31 | 0.273 | 0.0578 (0.0563–0.0594) | 100 / 43, 103 / 40 |
| e2e, 12 browsers | c8g.4xlarge | 16 | 2 | 10.6 (10.6–10.7) | 11.5 (11.4–11.6) | 21 / 33 | 3.3 | 11.2 of 31 | 0.273 | 0.0544 (0.0539–0.0548) | 97 / 39, 97 / 41 |
| unit | c8g.4xlarge | 16 | 3 | 2.5 (2.5–2.5) | 3.4 (3.4–3.4) | 98 / 100 | 15.7 | 13.2 of 31 | 0.273 | 0.0159 (0.0159–0.0162) | 8494 / 1 |
| unit | c8g.2xlarge | 8 | 3 | 4.9 (4.8–4.9) | 5.8 (5.7–5.9) | 98 / 100 | 7.9 | 7.4 of 15 | 0.160 | 0.0166 (0.0163–0.0167) | 8494 / 1 |
| unit | c8g.xlarge | 4 | 3 | 10.1 (9.9–10.3) | 11.0 (10.8–11.2) | 95 / 98 | 3.8 | 3.9 of 8 | 0.088 | 0.0180 (0.0177–0.0183) | 8494 / 1 |
| unit | c7g.xlarge | 4 | 3 | 12.8 (12.8–12.9) | 13.8 (13.7–13.8) | 95 / 98 | 3.8 | 3.8 of 8 | 0.069 | 0.0181 (0.0180–0.0182) | 8494 / 1 |
| unit | c7g.2xlarge | 8 | 3 | 6.5 (6.4–6.7) | 7.5 (7.3–7.7) | 98 / 100 | 7.9 | 7.2 of 15 | 0.138 | 0.0184 (0.0179–0.0189) | 8494 / 1 |
| unit | c8g.8xlarge | 32 | 3 | 1.4 (1.4–1.5) | 2.4 (2.3–2.4) | 95 / 100 | 30.3 | 25.8 of 62 | 0.490 | 0.0198 (0.0191–0.0201) | 8494 / 1 |
| unit | c7g.4xlarge | 16 | 3 | 3.4 (3.4–3.6) | 4.5 (4.4–4.6) | 99 / 100 | 15.8 | 13.6 of 31 | 0.262 | 0.0202 (0.0201–0.0208) | 8494 / 1 |
| unit | c7a.2xlarge | 8 | 3 | 5.1 (5.1–5.2) | 6.0 (5.9–6.3) | 98 / 99 | 7.8 | 6.8 of 15 | 0.205 | 0.0216 (0.0212–0.0227) | 8494 / 1 |
| unit | c7i.2xlarge | 8 | 3 | 6.3 (6.3–6.3) | 7.4 (7.4–7.5) | 98 / 99 | 7.9 | 7.0 of 15 | 0.178 | 0.0233 (0.0231–0.0234) | 8494 / 1 |
| unit | c6a.2xlarge | 8 | 3 | 8.3 (8.1–8.3) | 9.2 (9.1–9.4) | 98 / 100 | 7.9 | 6.9 of 15 | 0.156 | 0.0255 (0.0252–0.0260) | 8494 / 1 |
| unit | c6g.2xlarge | 8 | 3 | 9.1 (8.8–9.2) | 10.1 (9.9–10.2) | 99 / 100 | 7.9 | 7.3 of 15 | 0.143 | 0.0259 (0.0253–0.0260) | 8494 / 1 |

Runs that did not do the suite's whole work (not ranked):

- e2e c7g.xlarge r1: 55 passed, 88 failed, suite 499 s, machine 555.4 s, busy 70.5 % avg / 92.2 % p95, memory 5738 of 7755 MiB
- e2e c7g.xlarge r2: 53 passed, 88 failed, suite 499 s, machine 556.2 s, busy 70.3 % avg / 93.7 % p95, memory 5884 of 7755 MiB
- e2e c8g.xlarge r1: 56 passed, 87 failed, suite 403 s, machine 448.9 s, busy 65.6 % avg / 88.1 % p95, memory 6119 of 7755 MiB
- e2e c8g.xlarge r2: 56 passed, 87 failed, suite 398 s, machine 452.4 s, busy 64.4 % avg / 87.1 % p95, memory 6017 of 7755 MiB

## Finding 1: the unit suite uses every processor it gets, so the size barely changes the cost
**Observed:** 95 to 99 % of the processors busy on 4, 8, 16 and 32 processors; twice the processors, half the time.
Within generation 8 a run costs 0.016 to 0.020 USD on any size: 11 minutes on 4 processors, 3.4 on 16, 2.4 on 32.
Memory: about 0.9 GiB per processor, half of what the `c` machines have.
**Impact:** for a suite like this the size is a choice of waiting time, not of money. 16 processors of generation 8
(`c8g.4xlarge`) is the cheapest row and the second fastest.
**Evidence:** attempts 1 to 3; `logs/unit/`.

## Finding 2: the newest ARM generation is the cheapest per run, although it costs the most per hour
**Observed:** unit suite on 8 processors: generation 8 (`c8g`) 4.9 minutes, generation 7 (`c7g`) 6.5, generation 6
(`c6g`) 9.1. Per run 0.017, 0.018, 0.026 USD. On 16 processors `c8g.4xlarge` against today's default `c7g.4xlarge`:
3.4 against 4.5 machine minutes, 0.0159 against 0.0202 USD (21 % cheaper, 24 % faster).
**Impact:** `c8g` first in the tool's list of types; `c6g` costs more per run than `c7g` and `c8g`, although its hour
is cheap.
**Evidence:** attempt 1 and 2.

## Finding 3: x86 is 30 to 55 % more expensive per run than ARM generation 8
**Observed:** unit suite, 8 processors: AMD `c7a` is as fast as `c8g` (5.1 against 4.9 minutes) and costs 0.0216
against 0.0166 USD; Intel `c7i` 0.0233; AMD `c6a` 0.0255. The browser suite gives the same order.
**Impact:** no reason for x86 as long as the product runs on ARM. The x86 image made for this was deleted.
**Evidence:** attempt 1.

## Finding 4: the browser suite uses 3 processors, whatever the machine has; 16 processors are 80 % idle
**Observed:** on 8 and on 16 processors about 3.1 processors busy on average, 4.5 at the 95th percentile, 8.5 GiB of
memory. More browsers at once (8 or 12 instead of the suite's own 4) change neither the time nor the processors in
use: three of its four lanes run one file after another by design.
On 16 processors today (`c7g.4xlarge`) a run costs 0.066 USD; on 8 processors of generation 8 (`c8g.2xlarge`)
0.033 USD and is 3 minutes shorter (11.6 against 14.6 minutes); on 4 processors with 16 GiB (`m8g.xlarge`) 0.025 USD
at 13.5 minutes, the processors 65 % busy on average and 90 % at the 95th percentile.
**Impact:** the browser suite belongs on `m8g.xlarge` (cheapest, 62 % below today) or on `c8g.2xlarge` (2 minutes
faster, 50 % below today, more room). `m8g.xlarge` has 2 runs and little room; a third of its price is the risk that
a heavier suite does not fit.
**Evidence:** attempts 1, 2, 4; `logs/e2e/`.

## Finding 5: on 4 processors with 8 GiB the browser suite breaks: the app stops answering half-way
**Observed:** `c7g.xlarge` and `c8g.xlarge` (4 processors, 8 GiB), 4 runs: after about 55 passed tests every further
test fails within milliseconds with "connection refused"; 87 to 88 failed instead of 40 to 45. The same suite on 4
processors with 16 GiB (`m8g.xlarge`) passes 100 to 103, like the larger machines. Memory in use was 5.7 to 6.1 of
7.6 GiB when it broke, and the suite needs 8.5 GiB elsewhere.
**Impact:** the suite needs 16 GiB. These 4 runs look cheapest (0.012 USD) and are not ranked.
**Evidence:** attempts 1 and 2 (listed below the table), attempt 4.

## Finding 6: every browser-suite time here includes the 40 to 45 tests that fail on a spot machine
**Observed:** on every machine 40 to 45 of 143 tests fail (mostly "connection refused", some after the full 60 s
time limit). Which ones differs slightly from run to run.
**Impact:** the order of the machines holds (same suite, same failures everywhere); the minutes and USD of the
browser suite will change when these failures are solved.
**Evidence:** `passed` / `failed` / `failed_set` in `results.jsonl`.

## Finding 7 (not tried): other zones of the region were 15 to 20 % cheaper over the last 7 days
**Observed:** `c8g.2xlarge`: 0.159 USD an hour in the box's zone (us-east-1a), 0.132 to 0.142 in the other four;
`c8g.xlarge` 0.088 against 0.068 to 0.087.
**Conditions:** `spot-test` starts machines only in the box's own subnet, so only in its zone.
**Impact:** a second lever of about the same size as the generation, at the price of a subnet per zone.
**Evidence:** `aws ec2 describe-spot-price-history`, 2026-12-25 11:40.
