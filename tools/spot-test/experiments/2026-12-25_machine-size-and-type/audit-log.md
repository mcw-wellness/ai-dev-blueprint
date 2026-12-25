# Audit Log

## Attempt 0 — plumbing check and plan review
**Date:** 2026-12-25 11:02
**Variable changed:** none (baseline machine `c7g.4xlarge`, unit suite, label `smoke`, not ranked)
**What was done:** `python3 experiment.py run unit c7g.4xlarge smoke`
**Result:** machine lived 282.7 s (boot 42.9, install 32, suite 204), 0.021 USD. Processors 98.4 % busy on average
(15.8 of 16), 95th percentile 99.9 %, load up to 34, memory used at most 13.3 of 30.7 GB. 8,494 passed, 1 failed,
21 skipped of 8,516.
**Finding:** the unit suite fills all 16 processors. For it the question is price per processor-second.
**Plan review (GPT Astra and Fable, before the first ranked run), all taken:** the failed count of the browser suite
was read from the last 40 lines only (now the whole output); a run that brought nothing back could take over an
earlier run's numbers (now every attempt has its own label and only its own files count); time stolen by the host
counted as busy (now not); attempts that end early are written to `results.jsonl` too and listed below the table;
USD per run now includes 0.01 USD an hour for disk and address and uses one price basis for all machines (7-day
median spot price in the box's zone); the table shows the spread of the runs, the processors in use, and how long the
browser suite waited on its failing tests (which no machine can shorten).
**Next:** the ranked runs: sizes and generations on ARM, then x86.

---

## Attempt 1 — sizes and generations on ARM, and x86 at 8 processors
**Date:** 2026-12-25 11:12 to 12:00
**Variable changed:** the machine type: `c7g.xlarge`, `c7g.2xlarge`, `c7g.4xlarge`, `c6g.2xlarge`, `c8g.2xlarge`,
`c6a.2xlarge`, `c7i.2xlarge`, `c7a.2xlarge`
**What was done:** per type `experiment.py run unit <type> r1..r3` and `experiment.py run e2e <type> r1..r2`, the
types beside each other. Before the x86 runs: `experiment.py bake-x86 c7a.2xlarge` (image `pms-x86`, 5 minutes).
**Result:** 40 runs, all with the suite's summary. Unit: 8,494 passed and the same 1 failed on every machine;
processors 95 to 99 % busy everywhere. Browser suite: about 3 processors busy on 8 and on 16 processors; on
`c7g.xlarge` 88 failed instead of 43.
**Finding:** findings 1 to 5.
**Next:** generation 8 on 4 and 16 processors; more browsers.

---

## Attempt 2 — generation 8 on 4, 16 and 32 processors
**Date:** 2026-12-25 11:40 to 12:10
**Variable changed:** the machine type: `c8g.xlarge`, `c8g.4xlarge` (both suites), `c8g.8xlarge` (unit only)
**What was done:** as attempt 1.
**Result:** unit: 11.0, 3.4 and 2.4 machine minutes. Browser suite on `c8g.xlarge`: 87 failed, as on `c7g.xlarge`.
**Finding:** `c8g.4xlarge` is the cheapest row for the unit suite. 4 processors with 8 GiB break the browser suite in
both generations.
**Next:** the browsers; then 4 processors with more memory.

---

## Attempt 3 — browser suite with 8 and 12 browsers (second variable)
**Date:** 2026-12-25 11:40 to 12:12
**Variable changed:** `PMS_E2E_WORKERS` (the suite's own setting is 4): 8 on `c8g.2xlarge` and `c8g.4xlarge`, 12 on
`c8g.4xlarge`; 2 runs each (`--workers`, labels `w8r1` …)
**Result:** no gain: 11.4 to 13.5 machine minutes against 11.3 to 11.6 with 4 browsers; processors in use stay at
about 3. One run of `c8g.2xlarge` with 8 browsers took 15.5 minutes, the other 11.4.
**Finding:** the browsers are not what limits this suite (three of four lanes run one file after another).
**Next:** nothing here.

---

## Attempt 4 — third browser-suite run on the two cheapest, and 4 processors with 16 GiB
**Date:** 2026-12-25 12:14 to 12:57
**Variable changed:** none for `c8g.2xlarge` r3 and `c7g.2xlarge` r3; the machine type for `m8g.xlarge` r1, r2
**Result:** `c7g.2xlarge` r3 took 16.3 minutes (r1, r2: 14.4 and 15.0). `m8g.xlarge`: 100 and 103 passed, 13.4 and
13.7 machine minutes, memory 8.4 of 15 GiB, processors 65 % busy on average, 90 % at the 95th percentile.
**Finding:** it was the memory, not the 4 processors, that broke the browser suite on the 8 GiB machines.

---

## Code review of the experiment code (GPT Astra and Fable), before the result was reported
**Date:** 2026-12-25 12:35
Both recomputed runs from `logs/`; processor use, memory and seconds matched `results.jsonl`. Taken: runs that did
not do the suite's whole work are no longer ranked (the 4-processor browser runs looked cheapest because the app had
stopped answering); the column of time spent in failing tests is gone (summed over browsers at once, it was longer
than the suite); the 7-day price is now the median over time, not over price changes; memory is labelled GiB. Not
taken: counters exactly at the start and end of the suite (the samples are 2 s apart, the suites run 84 to 1,100 s).
CodeRabbit is not installed on the agent box and was not run.

## Clean-up
The image `pms-x86` and its snapshot were deleted after the last run (x86 lost; an image costs storage every month).
