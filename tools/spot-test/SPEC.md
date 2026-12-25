# Feature: spot-test, a test suite on a machine that lives only for that run

## Status
implemented (tried live in the sandbox cloud account on 2026-12-25; the box has no standing rights yet)

## Why this exists

Agents on the cloud agent box must not run a product's test suite there: five agents and 24 test processes on four
processors made the box unusable (2026-12-25). Since then every suite goes to the work Mac. That loads a machine
somebody works on, and it is one machine for all agents.

Almir 2026-12-25: „we need to find a way to run tests using spot", „spot test machine, short lived like docker
images", „spot instances prepared as docker or similar", and on the place and the money: „lets try it there [the
sandbox cloud account] and measure consumption … if it passes 3 usd / day we search solution elsewhere".

## What it does

One command, run by an agent in its worktree:

```bash
spot-test run --image pms -- 'npm ci --prefer-offline && npm test'
```

1. Starts one machine at spot price from a prepared image, in the box's own private subnet.
2. Copies the work folder to it: the files git knows and the new ones git does not ignore, so uncommitted work is
   tested as it is.
3. Runs the command there, shows its output as it comes, and ends with the command's exit code.
4. Copies back what was asked for (`--fetch e2e/report`), also after a failed command.
5. Deletes the machine, in every case: command passed, failed, copy failed, runner interrupted.
6. Writes the run to the cost log and prints the minutes, the cost of the run and the total of the day.

```
 agent's worktree ──rsync──►  spot machine (16 processors, lives minutes)
        ▲                          │  command runs, output streamed over ssh
        └── exit code, fetched files ◄┘  then terminated
```

### The prepared image

`spot-test bake <name> -- '<setup command>'` starts a machine from the plain Ubuntu 24.04 image, copies the work
folder, runs the setup command (install the runtime, the browsers, the dependencies), turns the machine's disk into
an image called `<name>` and deletes the machine. `--from <name>` starts from an existing image instead. The previous
image of the same name is deleted with its disk copy, so image storage does not pile up.

`run --image <name>` starts from the newest image of that name. What the setup command left in the work folder
(`node_modules`) is still there in a run: the copy adds and overwrites files. It removes only what an earlier copy
brought and the work folder no longer has, so a test file deleted since the bake does not run from the image.

`run` without `--image` starts from the plain Ubuntu image. On the machine the work folder is `~/work` and the user
is `runner`, created at start on whatever image it is, with `sudo`.

### The machine is deleted even when the runner dies

- The runner terminates the machine at the end of every run (`finally`).
- The machine shuts itself down `--max-min` minutes after start (default 60), and a shutdown terminates it. A killed
  runner or a lost box therefore costs at most that many minutes.
- `spot-test list` shows the machines that are alive, with their age.

### Measuring the consumption

Every start and every end is one line in `~/.spot-test/runs.jsonl` on the box (start: machine, type, spot price of
that moment; end: seconds). `spot-test cost` adds them up per day and marks a day above 3 USD. A start without an end
(a runner that died) counts up to its `--max-min`.

The figure is machine time at the spot price, billed per second with one minute as the minimum. Disk for the minutes
of a run and the storage of the images are cents a month and are not in the figure.

Nothing is refused when the day passes 3 USD: the number is there to decide whether this place is right, as Almir said.

### Parts

| Part | What |
|---|---|
| `spot_test.py` | the commands `run`, `bake`, `list`, `cost`; standard library only, calls `aws`, `ssh`, `rsync` |
| `test_spot_test.py` | the behaviours below, against a fake cloud |
| `README.md` | how to use it, what it cost in the first try, and what an administrator of the cloud account sets up once |

Defaults: `c7g.4xlarge` (16 processors, 32 GB, ARM like the box and the Macs), then `c6g.4xlarge`, `m7g.4xlarge` when
the first has no spot capacity; 40 GB disk; region and subnet read from the box's own instance metadata
(`SPOT_TEST_SUBNET`, `AWS_DEFAULT_REGION` override them).

Access to the machine: a new ssh key per run, its public half handed over in the machine's start script; the private
half is deleted with the run.

### The rights

`aws` on the box needs, in EC2 only: start, describe and terminate machines, read spot prices, make and delete
images. Which identity carries them is not part of this tool. On the cloud agent box they are on the machine's own role
since 2026-12-25 (Almir: „go: give the box the rights"), so `aws` needs no profile there; ending a machine is
allowed only for machines with the tag `spot-test`.

## Boundaries & edge cases

- **No spot capacity** for a type: the next type in the list is tried; none left: the run ends with the cloud's
  message and exit code 70. No fall back to the normal price.
- **The cloud takes the machine back mid-run:** the connection drops; the runner checks the machine's state and says
  so (exit code 75), so nobody reads it as a failing test. The agent runs it again.
- **The machine hits its time limit mid-run:** same check, exit code 76, so a suite longer than `--max-min` is not
  run again and again.
- **A quota error** (the account's limit for spot processors) ends the run with the cloud's message; another type
  would hit the same limit.
- **`--fetch` path missing:** after a passed command the run ends with 74; after a failed one the command's exit
  code stays and the missing path is named.
- **Kill signals** (TERM, HUP, Ctrl-C) terminate the machine before the runner ends.
- **The machine never answers on ssh** (5 minutes): the run ends, the machine is terminated.
- **The command's own exit code** is passed through unchanged. A run that could not be carried out at all ends
  with 71, so it is not read as a failing test.
- **Tests that need a secret** (live tests): not handled; the suites meant here run without network secrets.
- **Several agents at once:** each run has its own machine.

## Testing & verification

- [x] run ends with the command's exit code, and the machine is terminated
- [x] the machine is terminated when the command fails, when the copy fails, when ssh never answers
- [x] the start script carries the run's public key and the shutdown after `--max-min`
- [x] no capacity for the first type: the second is used; no capacity at all: exit 70, nothing left running
- [x] a dropped connection with the machine gone is reported as „taken back" with exit 75
- [x] `--fetch` copies back also after a failed command
- [x] start and end are in the cost log; `cost` sums per day, counts an open start up to its cap, marks a day over 3 USD
- [x] `--image` uses the newest image of that name; an unknown name fails before anything is started
- [x] `bake` makes the image, deletes the older one of that name with its disk copy, terminates the machine; a
      failed setup command makes no image
- [x] a kill signal during the command terminates the machine and writes the end line; a terminate call that
      keeps failing names the machine as still running
- [x] live, in the sandbox account: bake the property management image, run its unit suite and its end-to-end
      suite, read the cost (numbers in README.md)

## Decision log

| Date | Decision | Why | Who |
|------|----------|-----|-----|
| 2026-12-25 | Spot machine, not Lambda | 15-minute limit, no browser for end-to-end tests | Almir + Claude (ticket) |
| 2026-12-25 | First try in the sandbox cloud account, measured against 3 USD a day | Almir: „lets try it there and measure consumption" | Almir |
| 2026-12-25 | A machine image as the „prepared" part, not a container image | A container needs a registry, its rights and a pull on every start; an image boots with everything on its disk. Container task at spot price (Fargate Spot): no machine to manage, but the uncommitted work folder would have to go through a storage bucket and the output through a log service | Claude |
| 2026-12-25 | ssh and rsync inside the box's subnet, not the cloud's session manager | output streams live, the work folder is copied in one step, no bucket and no agent rights beyond EC2 | Claude |
| 2026-12-25 | Ubuntu 24.04 as the plain image, own user `runner` | Playwright installs its browser libraries only on Debian and Ubuntu; a user made at start works on any image | Claude (plan review) |
| 2026-12-25 | The image is made without a reboot | a reboot would drop the shutdown timer, and a runner killed while the image is made would leave the machine running | Claude (plan review) |
| 2026-12-25 | No lock on the cost log, plain numbers | one short appended line per event; cents, not accounting | Claude |
| 2026-12-25 | Shutdown timer on the machine | „deleted after it" must hold when the runner is killed; without it a forgotten machine bills until someone notices | Claude |

## Lessons learned

- The box's subnet is a public one: a machine gets a public address at start, and that is its way out to the
  internet (package downloads). In a private subnet without one, `npm ci` would hang.
- A machine answers on ssh about 45 seconds after the start call, from the plain image and from a prepared one.
- The account had no spot role yet; the first start with an administrator sign-in created it by itself.

## Related

- [how-to-cloud-agent.md](../../how-to-cloud-agent.md), „Where the tests run"
