# spot-test: a test suite on a machine that lives only for that run

Starts a 16-processor machine at spot price, copies the work folder to it, runs the command, deletes the machine.
For agents on the cloud agent box, so a product's test suite loads neither the box nor anyone's Mac.
What it does and why: [SPEC.md](SPEC.md).

```
 agent's worktree ──rsync──►  spot machine (16 processors, lives minutes)
        ▲                          │  the command runs, output streamed over ssh
        └── exit code, fetched files ◄┘  then terminated
```

## Use

In the folder whose tests are to run (a worktree, or a folder inside it):

```bash
S=~/Documents/GitHub/mcw-wellness/ai-dev-blueprint/tools/spot-test/spot_test.py

python3 $S run --image pms -- 'npm ci --prefer-offline && npm run db:generate && npm test'      # the suite; exit code = the command's
python3 $S run --image pms --type m8g.xlarge --fetch e2e/report -- 'npm run e2e'   # browser suite: the small machine; bring a folder back, also after a failure
python3 $S cost                                                          # runs, minutes and USD per day and per ticket
python3 $S list                                                          # machines alive right now
```

What is copied: the files git knows plus the new ones it does not ignore, as they are in the folder (uncommitted
work included). On the machine they are in `~/work`, the user is `runner` (may `sudo`), the system is Ubuntu 24.04.

| Exit code | Meaning |
|---|---|
| the command's own | the command ran to its end |
| 70 | no spot capacity in any of the types |
| 71 | the run could not be carried out (copy failed, the machine never answered, a missing right): the message says why |
| 74 | the command passed, but a `--fetch` path did not come back |
| 75 | the cloud took the machine back mid-run: nothing is wrong with the tests, run it again |
| 76 | the machine hit its time limit (`--max-min`, default 60) and shut itself down |

## The prepared image

A product prepares its image once, and again when its runtime or its dependencies change a lot:

```bash
python3 $S bake pms -- 'set -e; <install the runtime, the database, the dependencies, the browsers>'
```

The setup command runs in the copied work folder. What it leaves there (`node_modules`) is in every later run from
that image. A new bake of the same name replaces the old image.

### Intel/AMD, and tests that need a virtual machine

The machine type decides the processor: a type with a `g` after its generation is ARM (`c8g`), the others are Intel or
AMD (`c8i`, `m8a`), and without `--image` the plain Ubuntu of that kind is used. A prepared image runs only on the kind
it was baked on, so name the same kind of `--type` for both.

`--nested-virtualization` (for `run` and `bake`, Intel types `c8i` and `m8i`) lets the machine run virtual machines
itself, such as Google's Android emulator:

```bash
python3 $S bake android-emulator --from android --type m8i.2xlarge --nested-virtualization -- 'bash image-emulator.sh'
python3 $S run --image android-emulator --type m8i.xlarge --nested-virtualization -- 'sudo chmod 666 /dev/kvm && ./emulator-tests.sh'
```

It needs an `aws` command that knows the switch: 2.44.8 does, 2.33.15 does not.

## What it costs

`cost` adds up machine time at the spot price of the moment the machine started (billed per second, one minute at
least), per day and per ticket: the ticket key is read from the work folder's path, a run from any other folder counts
as „no ticket". Every run prints its own cost and the day's total. There is no daily limit; a ticket's end comment
names what its runs cost. The log is `~/.spot-test/runs.jsonl`.

Measured on 2026-12-25 with a property management app (8,500 unit tests; an end-to-end suite with a real browser
and a local database), `c7g.4xlarge` at 0.267 USD an hour:

| Run | Machine lived | Cost |
|---|---|---|
| Prepare the image (Node, PostgreSQL, dependencies, Chromium) | 7.8 min | 0.035 USD |
| Unit suite | 4.7 min (45 s until the machine answers, 204 s the tests) | 0.021 USD |
| End-to-end suite | 15.7 min | 0.070 USD |

Not in the figure: the machine's disk and public address while it lives (about 0.01 USD an hour together) and the
storage of a prepared image (at most 2 USD a month for one image).

## Which machine

Measured 2026-12-25 on 12 machine types, 63 runs ([the experiment](experiments/2026-12-25_machine-size-and-type/findings.md)).
USD per run at the spot price of the last 7 days, disk and address included:

| Suite | Machine (`--type`) | Machine lived | USD per run | Processors busy |
|---|---|---|---|---|
| Unit (fills every processor) | `c8g.4xlarge`, 16 processors (the default) | 3.4 min | 0.016 | 98 % |
| | `c7g.4xlarge`, 16 processors | 4.5 min | 0.020 | 99 % |
| | `c8g.2xlarge`, 8 processors | 5.8 min | 0.017 | 98 % |
| End-to-end (uses 3 processors, needs 16 GiB) | `m8g.xlarge`, 4 processors | 13.5 min | 0.025 | 65 % |
| | `c8g.2xlarge`, 8 processors | 11.6 min | 0.033 | 38 % |
| | `c7g.4xlarge`, 16 processors | 14.6 min | 0.066 | 20 % |

The app of the end-to-end suite has changed since that table (more memory for the app, a new major version of its
database library, tests that used to stop early now run). Measured again the same afternoon, all 144 tests, USD at the
spot price of the start:

| End-to-end, now | Runs | Machine lived | USD per run | Most memory used | Passed / failed |
|---|---|---|---|---|---|
| `m8g.xlarge`, 4 processors | 2 | 23.2 and 23.6 min | 0.040 | 14.8 of 15.7 GB | 142 / 2, 142 / 2 |
| `m8g.2xlarge`, 8 processors | 1 | 20.7 min | 0.060 | 15.9 of 31.5 GB | 143 / 1 |
| `c8g.2xlarge`, 8 processors | 1 | 23.8 min | 0.071 | 15.4 of 15.7 GB | 142 / 2 |

`m8g.xlarge` stays the cheapest, and tests that run into their time limit do so on 8 processors as well.

The newest ARM generation is the cheapest per run although its hour costs the most; x86 costs 30 to 55 % more per run;
a suite that fills the processors costs about the same on any size, so there the size only decides the waiting.

## Set up once per cloud account

- The command-line `aws` on the box needs the right to start, describe and terminate machines, to read spot prices
  and to make and delete images (EC2 only).
- A security group called `spot-test` in the box's network that lets the box's own security group in on port 22:

```bash
aws ec2 create-security-group --group-name spot-test --description "ssh from the agent box to its test machines" --vpc-id <the box's network>
aws ec2 authorize-security-group-ingress --group-id <the new group> --protocol tcp --port 22 --source-group <the box's group>
```

**Several machines that work together** (a server, its database and a load generator, each on its own): give each a name and put
them into a security group of their own, whose members reach each other. `--name` sets the machine's name in the cloud (the tag
`spot-test=1`, by which `list` finds it, stays); `--group` names another security group than `spot-test`. Make that group like the
one above, with one more rule that lets its own members in, and delete it when its machines are gone. Without the two options
nothing changes.

```bash
python3 $S run --name load-db --group load --max-min 90 -- './serve-the-database.sh'
```

The machines start in the box's own subnet (read from the box's instance metadata; `SPOT_TEST_SUBNET` overrides it)
and are reached on their private address. The subnet has to give them a way out to the internet.

## Tests

```bash
cd tools/spot-test && python3 -m unittest test_spot_test
```
