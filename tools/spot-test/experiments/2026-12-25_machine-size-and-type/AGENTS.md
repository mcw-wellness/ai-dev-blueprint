# Experiment: which spot machine runs a test suite cheapest

## Status
COMPLETE. Result: [findings.md](findings.md).

## Direction
Almir, 2026-12-25, on the spot test machines ([../../README.md](../../README.md)): "can we try this setup and
understand the cpu utilisation there and cost, maybe we can use 8 core, or maybe use arm or anything like that just to
understand the cheapest thing".

## Why
Every run so far was on `c7g.4xlarge` (16 processors, ARM). Nobody knows whether the suites use 16 processors. The
answer sets the default machine of `spot-test` and what a day of testing costs.

## Success criteria
A table per suite: machine, minutes, how busy the processors were, memory used, USD per run. From it: the machine with
the lowest USD per run, and what it costs in minutes against the 16-processor machine.

## Gold set
A property management app at one fixed commit, two suites, run the same way on every machine:

| Suite | Command | What it is |
|---|---|---|
| unit | `npm test` | about 8,500 tests, the runner starts as many workers as there are processors |
| e2e | `npm run e2e` | a real browser against the app and a local database; the suite's own setting is 4 browsers at once |

Before each suite: `npm ci --prefer-offline` and `npx prisma generate` (counted in the machine's minutes, measured
apart). The e2e suite has about 40 failing tests on a spot machine at this commit (looked into elsewhere); they are the
same tests on every machine, and the pass / fail counts are recorded per run to see it.

## Procedure
One variable: the machine type (`--type`). Everything else is fixed: image, commit, command, zone (the box's).

1. Baseline: `c7g.4xlarge`, both suites. Checks the sampler and gives the processor use nobody has measured.
2. Size, same generation (ARM, generation 7): `c7g.xlarge` (4), `c7g.2xlarge` (8), `c7g.4xlarge` (16).
3. Generation, same size (8 processors, ARM): `c6g.2xlarge`, `c7g.2xlarge`, `c8g.2xlarge`.
4. x86, same size (8 processors): `c6a.2xlarge`, `c7i.2xlarge`, `c7a.2xlarge`, on an image `pms-x86` made by the same
   setup script on x86 Ubuntu.
5. Whatever steps 2 to 4 point at (for example 4 processors of another generation, or a type with more memory if 8 GB
   is tight).
6. Second variable, after the first is settled, on the cheapest machines only: the number of browsers of the e2e suite
   (`--workers`), because 4 browsers cannot fill 16 processors.

Unit suite: 3 runs per machine. e2e suite: 2 runs per machine, a third for the cheapest two. Different machines run at
the same time (each run has its own machine, so they do not disturb each other).

Per run are recorded: seconds the machine lived and its spot price (from the tool's log), seconds of install and of
the suite, and every 2 seconds on the machine: the processors' counters (`/proc/stat`), free memory, load. From these:
average and 95th percentile of processor use during the suite, most memory used, USD per run.

Expected spend: below 2 USD for all of it.

## Constraints
- One variable at a time; several runs before concluding; failures are recorded like successes.
- The suite's own output names the product and stays outside this public repository; committed are the samples, the
  marks and `results.jsonl`.

## Setup
- `spot-test` of this repository, images `pms` (ARM, exists) and `pms-x86` (made in step 4 with
  [setup-image.sh](setup-image.sh)), Ubuntu 24.04, Node 22, PostgreSQL 16, Chromium of Playwright.
- Region us-east-1, the zone of the agent box. Spot prices are those of that zone at the start of each run.
- `python3 experiment.py run <suite> <type> <label>`, `python3 experiment.py table`.
