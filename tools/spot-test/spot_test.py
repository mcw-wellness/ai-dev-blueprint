#!/usr/bin/env python3
"""Run a command (a test suite) on a machine that lives only for that run, at spot price. See SPEC.md and README.md.

    spot_test.py run  [--image NAME] [--fetch PATH]... [--type T,T] [--max-min 60] [--dir .] [--name N] [--group G] -- '<command>'
    spot_test.py bake NAME [--from NAME] [--dir .] -- '<setup command>'
    spot_test.py list
    spot_test.py cost

Exit code of `run`: the command's own, or 70 no spot capacity, 71 the run could not be carried out (the message
says why), 74 fetch failed, 75 the cloud took the machine back (run it again), 76 the machine hit its time limit
(--max-min).
"""
import argparse
import datetime
import json
import os
import re
import shlex
import signal
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

TYPES = ["c8g.4xlarge", "c7g.4xlarge", "c6g.4xlarge", "m7g.4xlarge"]  # 16 processors, ARM; the first is the cheapest per run
NEXT_TYPE = {"InsufficientInstanceCapacity", "SpotMaxPriceTooLow", "Unsupported"}
PLAIN_IMAGE = ("099720109477", "ubuntu/images/hvm-ssd-gp3/ubuntu-noble-24.04-{arch}-server-*")  # Canonical, Ubuntu 24.04
USER = "runner"
DISK_GB = 40
GROUP = "spot-test"  # the security group of a machine that is given no other
SSH_WAIT_S = 300
IMAGE_WAIT_S = 1800
EXIT_NO_CAPACITY, EXIT_FAILURE, EXIT_FETCH_FAILED, EXIT_TAKEN_BACK, EXIT_TIME_LIMIT = 70, 71, 74, 75, 76
GONE_WAIT_S = 90


class Failure(Exception):
    """The run could not be carried out. The message is for the agent."""


class Gone(Failure):
    """The machine went away under the run. `code` is 75 (taken back) or 76 (time limit)."""

    def __init__(self, code):
        super().__init__("the machine went away")
        self.code = code


class AwsError(Failure):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def real_sh(argv, input=None, capture=True):
    p = subprocess.run(argv, input=input, text=True, stdout=subprocess.PIPE if capture else None,
                       stderr=subprocess.PIPE if capture else None)
    return p.returncode, p.stdout or "", p.stderr or ""


class Env:
    """Everything outside this file: commands, the clock, where the cost log is, which subnet."""

    def __init__(self, sh=real_sh, now=time.time, sleep=time.sleep, home=None, subnet=None, say=None):
        self.sh, self.now, self.sleep = sh, now, sleep
        self.home = Path(home or os.environ.get("SPOT_TEST_HOME") or Path.home() / ".spot-test")
        self.subnet = subnet
        self.say = say or (lambda text: print(f"spot-test: {text}", file=sys.stderr, flush=True))


def aws(env, *args):
    code, out, err = env.sh(["aws", "ec2", *args, "--output", "json"])
    if code != 0:
        found = re.search(r"\((\w[\w.]*)\)", err)
        raise AwsError(found.group(1) if found else "", f"aws ec2 {args[0]}: {err.strip()}")
    return json.loads(out) if out.strip() else {}


def box_subnet():
    """The subnet of the machine this runs on, from its instance metadata."""
    base = "http://169.254.169.254/latest"
    request = urllib.request.Request(f"{base}/api/token", method="PUT",
                                     headers={"X-aws-ec2-metadata-token-ttl-seconds": "60"})
    token = {"X-aws-ec2-metadata-token": urllib.request.urlopen(request, timeout=3).read().decode()}
    get = lambda path: urllib.request.urlopen(
        urllib.request.Request(f"{base}/meta-data/{path}", headers=token), timeout=3).read().decode()
    return get(f"network/interfaces/macs/{get('mac')}/subnet-id")


# ---------------------------------------------------------------- cost log

def log_event(env, event):
    env.home.mkdir(parents=True, exist_ok=True)
    with open(env.home / "runs.jsonl", "a") as f:
        f.write(json.dumps(event) + "\n")


def day_of(start):
    return datetime.date.fromtimestamp(start["t"]).isoformat()


def ticket_of(start):
    """The ticket whose work folder the run came from (…/SHOP-12/apps/web): the last folder named like a ticket."""
    keys = [part for part in Path(start.get("dir", "")).parts if re.fullmatch(r"[A-Z][A-Z0-9]*-\d+", part)]
    return keys[-1] if keys else "no ticket"


def cost(env, by=day_of):
    """{day or ticket: {"runs", "minutes", "usd"}}. A start without an end counts up to its time limit."""
    path = env.home / "runs.jsonl"
    events = []
    for number, line in enumerate(path.read_text().splitlines() if path.exists() else [], 1):
        try:
            events.append(json.loads(line))
        except ValueError:
            raise Failure(f"{path} line {number} is not a complete record: {line[:60]!r}")
    ends = {e["id"]: e for e in events if e["event"] == "end"}
    sums = {}
    for s in (e for e in events if e["event"] == "start"):
        if s["id"] in ends:
            seconds = ends[s["id"]]["seconds"]
        else:
            seconds = min(env.now() - s["t"], s["max_min"] * 60)
        seconds = max(60, seconds)  # billed per second, one minute at least
        total = sums.setdefault(by(s), {"runs": 0, "minutes": 0.0, "usd": 0.0})
        total["runs"] += 1
        total["minutes"] += seconds / 60
        total["usd"] += s["price"] * seconds / 3600
    return sums


def cost_report(env):
    tables = []
    for title, by in (("day", day_of), ("ticket", ticket_of)):
        lines = [f"{title:<10}  runs  minutes    USD"]
        for name, d in sorted(cost(env, by).items()):
            lines.append(f"{name:<10}  {d['runs']:4d}  {d['minutes']:7.1f}  {d['usd']:5.2f}")
        tables.append("\n".join(lines))
    return "\n\n".join(tables)


def today_usd(env):
    return cost(env).get(datetime.date.fromtimestamp(env.now()).isoformat(), {"usd": 0.0})["usd"]


# ---------------------------------------------------------------- the machine

def arch_of(types):
    """arm64 or amd64 (Ubuntu's names). Amazon's ARM types have a g after the generation: c8g, m7gd, not m8i or g5."""
    found = {"arm64" if re.match(r"[a-z]+\d+g", kind) else "amd64" for kind in types}
    if len(found) > 1:
        raise Failure(f"{', '.join(types)}: ARM and Intel/AMD types in one list, one image fits only one of them")
    return found.pop()


def find_image(env, name, types):
    arch = arch_of(types)
    if name:
        images = aws(env, "describe-images", "--owners", "self", "--filters",
                     f"Name=tag:spot-test-image,Values={name}", "Name=state,Values=available")["Images"]
        if not images:
            raise Failure(f"no image called '{name}': make it with `spot-test bake {name} -- '<setup command>'`")
    else:
        owner, pattern = PLAIN_IMAGE
        images = aws(env, "describe-images", "--owners", owner, "--filters",
                     f"Name=name,Values={pattern.format(arch=arch)}", "Name=state,Values=available")["Images"]
    return max(images, key=lambda i: i["CreationDate"])


def start_script(public_key, max_min):
    return f"""#!/bin/bash
systemd-run --on-active={max_min}m --unit spot-test-deadline systemctl poweroff || poweroff
id {USER} >/dev/null 2>&1 || useradd -m -s /bin/bash {USER}
echo '{USER} ALL=(ALL) NOPASSWD:ALL' > /etc/sudoers.d/{USER}
install -d -o {USER} -g {USER} -m 700 /home/{USER}/.ssh
echo '{public_key}' > /home/{USER}/.ssh/authorized_keys
chown {USER}:{USER} /home/{USER}/.ssh/authorized_keys
chmod 600 /home/{USER}/.ssh/authorized_keys
"""


class Machine:
    """One spot machine. Use as a context manager: leaving it terminates the machine and writes the end line."""

    def __init__(self, env, what, image_name, types, max_min, folder, nested=False, name=None, group=None):
        self.env, self.what, self.max_min, self.folder = env, what, max_min, Path(folder)
        self.name = name or f"spot-test-{self.folder.resolve().name}"
        self.group = group or GROUP
        self.types = types or TYPES
        self.nested = nested
        self.image = find_image(env, image_name, self.types)
        self.id = None
        self.exit = None
        self.gone = False
        self.phases = {}
        self._tmp = tempfile.TemporaryDirectory(prefix="spot-test-")
        self.tmp = Path(self._tmp.name)

    def __enter__(self):
        try:
            self._start()
        except BaseException:
            if self.id:
                self.__exit__(None, None, None)
            else:
                self._tmp.cleanup()
            raise
        return self

    def _start(self):
        env = self.env
        subnet = aws(env, "describe-subnets", "--subnet-ids", env.subnet)["Subnets"][0]
        groups = aws(env, "describe-security-groups", "--filters", f"Name=group-name,Values={self.group}",
                     f"Name=vpc-id,Values={subnet['VpcId']}")["SecurityGroups"]
        if not groups:
            raise Failure(f"no security group '{self.group}' in the box's network: see README.md, „Set up once“")
        key = self.tmp / "key"
        code, _, err = env.sh(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "spot-test", "-f", str(key)])
        if code != 0:
            raise Failure(f"ssh-keygen: {err.strip()}")
        script = self.tmp / "start.sh"
        script.write_text(start_script(Path(f"{key}.pub").read_text().strip(), self.max_min))
        tags = f"Tags=[{{Key=spot-test,Value=1}},{{Key=Name,Value={self.name}}}]"
        signals = {signal.SIGTERM, signal.SIGHUP, signal.SIGINT}
        signal.pthread_sigmask(signal.SIG_BLOCK, signals)  # a kill between the start call and the start line would
        try:                                               # leave a machine nobody knows about
            self._launch(subnet, groups, script, tags)
        finally:
            signal.pthread_sigmask(signal.SIG_UNBLOCK, signals)
        self.env.say(f"{self.id} {self.type} at {self.price:.3f} USD an hour, waiting for it to answer")
        self._wait_for_ssh()

    def _launch(self, subnet, groups, script, tags):
        env, launched = self.env, None
        for kind in self.types:
            try:
                price = float(aws(
                    env, "describe-spot-price-history", "--instance-types", kind, "--availability-zone",
                    subnet["AvailabilityZone"], "--product-descriptions", "Linux/UNIX", "--max-items", "1",
                    "--start-time", datetime.datetime.utcfromtimestamp(env.now()).strftime("%Y-%m-%dT%H:%M:%SZ"),
                )["SpotPriceHistory"][0]["SpotPrice"])
                launched = aws(
                    env, "run-instances", "--image-id", self.image["ImageId"], "--instance-type", kind,
                    "--subnet-id", env.subnet, "--security-group-ids", groups[0]["GroupId"],
                    "--instance-market-options", "MarketType=spot,SpotOptions={SpotInstanceType=one-time}",
                    "--instance-initiated-shutdown-behavior", "terminate",
                    "--block-device-mappings",
                    f"DeviceName={self.image['RootDeviceName']},Ebs={{VolumeSize={DISK_GB},VolumeType=gp3,DeleteOnTermination=true}}",
                    "--user-data", f"file://{script}",
                    "--tag-specifications", f"ResourceType=instance,{tags}", f"ResourceType=volume,{tags}",
                    *(["--cpu-options", "NestedVirtualization=enabled"] if self.nested else []),
                )["Instances"][0]
                break
            except AwsError as e:
                if e.code not in NEXT_TYPE:
                    raise
                env.say(f"{kind}: {e}, trying the next type")
        if launched is None:
            raise NoCapacity(f"no spot capacity for {', '.join(self.types)}")
        self.id, self.type, self.started, self.price = launched["InstanceId"], kind, env.now(), price
        self.host = f"{USER}@{launched['PrivateIpAddress']}"
        log_event(env, {"event": "start", "id": self.id, "what": self.what, "type": kind, "price": price,
                        "t": self.started, "max_min": self.max_min, "dir": str(self.folder.resolve())})

    def __exit__(self, *exc):
        env = self.env
        for attempt in (1, 2, 3):
            try:
                aws(env, "terminate-instances", "--instance-ids", self.id)
                break
            except AwsError as e:
                if attempt == 3:
                    self._tmp.cleanup()
                    raise Failure(f"{self.id} is STILL RUNNING: terminating it failed three times ({e}). It shuts "
                                  f"itself down at most {self.max_min} minutes after its start; terminate it by hand.")
                env.sleep(5)
        seconds = round(env.now() - self.started, 1)
        log_event(env, {"event": "end", "id": self.id, "t": env.now(), "seconds": seconds, "exit": self.exit,
                        "phases": self.phases})
        self._tmp.cleanup()
        usd = self.price * max(60, seconds) / 3600
        env.say(f"{self.type} lived {seconds / 60:.1f} min, {usd:.3f} USD; today {today_usd(env):.2f} USD")

    def ssh_options(self):
        return ["-i", str(self.tmp / "key"), "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=accept-new",
                "-o", f"UserKnownHostsFile={self.tmp / 'known_hosts'}", "-o", "ConnectTimeout=5",
                "-o", "ServerAliveInterval=15", "-o", "ServerAliveCountMax=4", "-o", "LogLevel=ERROR"]

    def ssh(self, remote, capture=True):
        return self.env.sh(["ssh", *self.ssh_options(), self.host, remote], capture=capture)

    def _phase(self, name, since):
        self.phases[name] = round(self.env.now() - since, 1)

    def _wait_for_ssh(self):
        env, t0 = self.env, self.env.now()
        while True:
            code, _, err = self.ssh("true")
            if code == 0:
                break
            if env.now() - t0 > SSH_WAIT_S:
                console = aws(env, "get-console-output", "--instance-id", self.id, "--latest").get("Output") or ""
                env.say("the machine's console, last lines:\n" + "\n".join(console.splitlines()[-25:]))
                raise Failure(f"{self.id} did not answer on ssh within {SSH_WAIT_S // 60} minutes; "
                              f"the last try said: {err.strip()}")
            env.sleep(5)
        self._phase("boot", self.started)

    def copy(self):
        """The files git knows plus the new ones it does not ignore; what the last copy had and this one lacks goes."""
        env, t0 = self.env, self.env.now()
        code, out, err = env.sh(["git", "-C", str(self.folder), "ls-files", "-co", "--exclude-standard", "-z"])
        if code != 0:
            raise Failure(f"git ls-files in {self.folder}: {err.strip()}")
        files = [f for f in out.split("\0") if f and os.path.lexists(self.folder / f)]
        listing = self.tmp / "files"
        listing.write_text("".join(f + "\n" for f in files))
        rsh = "ssh " + " ".join(shlex.quote(o) for o in self.ssh_options())
        steps = [
            (["rsync", "-a", "-e", rsh, str(listing), f"{self.host}:.spot-test-files.new"], None),
            (["ssh", *self.ssh_options(), self.host,
              "mkdir -p ~/work && cd ~/work && { [ ! -f ~/.spot-test-files ] || comm -23 <(sort ~/.spot-test-files) "
              "<(sort ~/.spot-test-files.new) | xargs -r -d '\\n' rm -f -- ; } && "
              "mv ~/.spot-test-files.new ~/.spot-test-files"], None),
            (["rsync", "-a", "--from0", "--files-from=-", "-e", rsh, f"{self.folder}/", f"{self.host}:work/"],
             "".join(f + "\0" for f in files)),
        ]
        for argv, stdin in steps:
            code, _, err = env.sh(argv, input=stdin)
            if code != 0:
                if self._why_gone():
                    raise Gone(self.exit)
                raise Failure(f"copying the work folder to the machine failed ({argv[0]} exit {code}): {err.strip()}")
        self._phase("copy", t0)
        env.say(f"copied {len(files)} files")

    def command(self, text):
        """The command's exit code, or 75 / 76 when the machine went away under it."""
        t0 = self.env.now()
        code = self.ssh("bash -lc " + shlex.quote(f"cd ~/work && {text}"), capture=False)[0]
        self._phase("command", t0)
        self.exit = code
        if code == 255:
            self._why_gone()
        return self.exit

    def _why_gone(self):
        """After a dropped connection: 75 or 76 when the machine went away (kept in self.exit), else None.
        The cloud reports a machine as running for some seconds after it stopped answering, so this waits."""
        env, t0 = self.env, self.env.now()
        while True:
            machine = aws(env, "describe-instances", "--instance-ids", self.id)["Reservations"][0]["Instances"][0]
            if machine["State"]["Name"] != "running":
                break
            if env.now() - t0 > GONE_WAIT_S:
                env.say("the ssh connection dropped, but the machine is still running")
                return None
            env.sleep(5)
        reason = (machine.get("StateReason") or {}).get("Code", "")
        if reason == "Server.SpotInstanceTermination":
            env.say("the cloud took the machine back (spot). Nothing is wrong with the tests: run it again.")
            self.exit = EXIT_TAKEN_BACK
        elif reason == "Client.InstanceInitiatedShutdown":
            env.say(f"the machine hit its time limit of {self.max_min} minutes (--max-min) and shut down.")
            self.exit = EXIT_TIME_LIMIT
        else:
            env.say(f"the machine is {machine['State']['Name']} ({reason})")
            return None
        self.gone = True
        return self.exit

    def fetch(self, paths):
        """True when every path came back."""
        t0, ok = self.env.now(), True
        rsh = "ssh " + " ".join(shlex.quote(o) for o in self.ssh_options())
        for path in paths:
            code, _, err = self.env.sh(["rsync", "-a", "--relative", "-e", rsh, f"{self.host}:work/./{path}",
                                        f"{self.folder}/"])
            if code != 0:
                self.env.say(f"could not fetch {path} (rsync exit {code}): {err.strip()}")
                ok = False
                if code in (12, 255) and self._why_gone():  # the connection broke, not a missing path
                    break
        self._phase("fetch", t0)
        return ok


class NoCapacity(Failure):
    pass


# ---------------------------------------------------------------- commands

def or_no_capacity(command):
    def wrapped(env, *args, **kw):
        try:
            return command(env, *args, **kw)
        except NoCapacity as e:
            env.say(str(e))
            return EXIT_NO_CAPACITY
        except Gone as e:
            return e.code
    return wrapped


@or_no_capacity
def run(env, folder, command, image=None, types=None, max_min=60, fetch=(), nested=False, name=None, group=None):
    with Machine(env, "run", image, types, max_min, folder, nested, name, group) as machine:
        machine.copy()
        code = machine.command(command)
        if fetch and not machine.gone:
            if not machine.fetch(fetch) and code == 0:
                machine.exit = EXIT_FETCH_FAILED
        return machine.exit


@or_no_capacity
def bake(env, folder, name, command, base=None, types=None, max_min=90, nested=False):
    with Machine(env, "bake", base, types, max_min, folder, nested) as machine:
        machine.copy()
        code = machine.command(command)
        if code != 0:
            env.say(f"the setup command ended with {code}: no image made")
            return code
        t0 = env.now()
        if machine.ssh("sync")[0] != 0:
            raise Failure("could not flush the machine's disk before the image")
        stamp = datetime.datetime.utcfromtimestamp(env.now()).strftime("%Y%m%d-%H%M%S")
        tags = f"Tags=[{{Key=spot-test,Value=1}},{{Key=spot-test-image,Value={name}}}]"
        new = aws(env, "create-image", "--instance-id", machine.id, "--name", f"spot-test-{name}-{stamp}",
                  "--no-reboot", "--tag-specifications", f"ResourceType=image,{tags}",
                  f"ResourceType=snapshot,{tags}")["ImageId"]
        env.say(f"image {new} is being made")
        while True:
            made = aws(env, "describe-images", "--image-ids", new)["Images"][0]
            state = made["State"]
            if state == "available":
                break
            if state != "pending" or env.now() - t0 > IMAGE_WAIT_S:
                raise Failure(f"image {new} is '{state}' after {(env.now() - t0) / 60:.0f} minutes")
            env.sleep(15)
        machine._phase("image", t0)
        older = aws(env, "describe-images", "--owners", "self", "--filters",
                    f"Name=tag:spot-test-image,Values={name}", "Name=state,Values=available")["Images"]
        for image in older:
            if image["ImageId"] == new or image["CreationDate"] >= made["CreationDate"]:
                continue  # never the new one, and never one a bake running beside this one made later
            aws(env, "deregister-image", "--image-id", image["ImageId"])
            for disk in image.get("BlockDeviceMappings", []):
                if disk.get("Ebs", {}).get("SnapshotId"):
                    aws(env, "delete-snapshot", "--snapshot-id", disk["Ebs"]["SnapshotId"])
            env.say(f"deleted the previous image {image['ImageId']}")
        env.say(f"image '{name}' is ready ({new})")
        return 0


def list_report(env):
    found = aws(env, "describe-instances", "--filters", "Name=tag:spot-test,Values=1",
                "Name=instance-state-name,Values=pending,running")["Reservations"]
    lines = []
    for machine in (m for r in found for m in r["Instances"]):
        born = datetime.datetime.fromisoformat(machine["LaunchTime"].replace("Z", "+00:00")).timestamp()
        lines.append(f"{machine['InstanceId']}  {machine['InstanceType']}  {(env.now() - born) / 60:.0f} min")
    return "\n".join(lines) or "no machine alive"


def stop_on(signum, frame):
    """End the run through the clean-up. From here on signals are ignored: a second Ctrl-C must not interrupt
    the terminate call."""
    for sig in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
        signal.signal(sig, signal.SIG_IGN)
    raise SystemExit(128 + signum)


def split_command(argv):
    """(the tool's own arguments, the command after --). One argument after -- is taken as written."""
    if "--" not in argv:
        return argv, ""
    cut = argv.index("--")
    words = argv[cut + 1:]
    return argv[:cut], words[0] if len(words) == 1 else shlex.join(words)


def tag_word(text):
    """A name for a tag or a security group: nothing that would end the value in the cloud's own notation."""
    if not re.fullmatch(r"[A-Za-z0-9._-]{1,120}", text):
        raise argparse.ArgumentTypeError("letters, digits, dot, dash and underscore only")
    return text


def minutes(text):
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError("at least 1 minute")
    return value


def main(argv=None, env=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="what", required=True)
    for name in ("run", "bake"):
        p = sub.add_parser(name)
        if name == "bake":
            p.add_argument("name")
            p.add_argument("--from", dest="base", help="start from this image instead of plain Ubuntu")
        else:
            p.add_argument("--image", help="the prepared image to start from (default: plain Ubuntu)")
            p.add_argument("--fetch", action="append", default=[], help="path in the work folder to copy back")
            p.add_argument("--name", type=tag_word, help="the machine's name in the cloud (default: spot-test-<work folder>)")
            p.add_argument("--group", type=tag_word,
                           help=f"its security group, e.g. one whose machines reach each other (default: {GROUP})")
        p.add_argument("--dir", default=".", help="the work folder (default: here)")
        p.add_argument("--type", help="instance types, tried in this order: " + ",".join(TYPES))
        p.add_argument("--nested-virtualization", "--n", action="store_true",  # --n: what it could be shortened to before --name
                       help="the machine can run virtual machines itself, e.g. the Android emulator (Intel types: c8i, m8i)")
        p.add_argument("--max-min", type=minutes, default=60 if name == "run" else 90,
                       help="the machine shuts itself down after this many minutes")
    sub.add_parser("list")
    sub.add_parser("cost")
    own, command = split_command(sys.argv[1:] if argv is None else argv)
    args = parser.parse_args(own)

    env = env or Env()
    if args.what == "cost":
        print(cost_report(env))
        return 0
    if args.what == "list":
        print(list_report(env))
        return 0
    if not command:
        parser.error("the command is missing: … -- '<command>'")
    for sig in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
        signal.signal(sig, stop_on)
    env.subnet = env.subnet or os.environ.get("SPOT_TEST_SUBNET") or box_subnet()
    types = args.type.split(",") if args.type else None
    try:
        if args.what == "run":
            return run(env, args.dir, command, args.image, types, args.max_min, args.fetch,
                       args.nested_virtualization, args.name, args.group)
        return bake(env, args.dir, args.name, command, args.base, types, args.max_min,
                    args.nested_virtualization)
    except Failure as e:
        env.say(str(e))
        return EXIT_FAILURE


if __name__ == "__main__":
    sys.exit(main())
