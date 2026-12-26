"""Status of a cloud agent box: load, memory, and each ticket agent at work with its tokens. Runs on the box:
    ssh <box> python3 -I - < box_status.py
CPU and memory come from sysstat, which has to record every minute (SKILL.md, "Set up once")."""
import collections, datetime, glob, json, os, re, shutil, subprocess, time

USAGE = ("output_tokens", "input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")

# USD per million tokens: input, cache write for 5 minutes, cache write for 1 hour, cache read, output.
# From https://platform.claude.com/docs/en/about-claude/pricing.md, read 2026-12-25.
PRICES = {
    "claude-fable-5-2": (8, 10, 16, 0.20, 40),
    "claude-fable-5-1": (10, 12.5, 20, 0.25, 50),
    "claude-opus-5-6": (4, 5, 8, 0.20, 20),
    "claude-opus-5-5": (4, 5, 8, 0.20, 20),
    "claude-sonnet-5-6": (2, 2.5, 4, 0.10, 10),
    "claude-sonnet-5-5": (2, 2.5, 4, 0.10, 10),
    "claude-haiku-5-5": (0.10, 0.125, 0.20, 0.01, 0.50),
}
HAIKU_LONG = (0.50, 0.625, 1, 0.05, 2.50)  # claude-haiku-5-5 with a prompt over 100,000 tokens
WEB_SEARCH = 0.01  # USD each


def cost(model, usage):
    """USD one answer would cost on the API; None when the model or its speed has no price here."""
    price = PRICES.get(model)
    if price is None or usage.get("speed") not in (None, "standard"):
        return None
    get = lambda key: usage.get(key) or 0
    written, read = get("cache_creation_input_tokens"), get("cache_read_input_tokens")
    if model == "claude-haiku-5-5" and get("input_tokens") + written + read > 100_000:
        price = HAIKU_LONG
    hour = (usage.get("cache_creation") or {}).get("ephemeral_1h_input_tokens") or 0
    counts = (get("input_tokens"), written - hour, hour, read, get("output_tokens"))
    searches = (usage.get("server_tool_use") or {}).get("web_search_requests") or 0
    return sum(count * each for count, each in zip(counts, price)) / 1e6 + searches * WEB_SEARCH


def tokens(files):
    """Tokens, USD and the models without a price, over all model answers. One answer is written as several lines with the same id: the last one counts."""
    last = {}
    for path in files:
        with open(path, errors="replace") as lines:
            for line in lines:
                if '"usage"' not in line:
                    continue
                try:
                    entry = json.loads(line)
                except ValueError:  # the line being written right now
                    continue
                message = entry.get("message")
                if entry.get("type") == "assistant" and isinstance(message, dict) and message.get("usage"):
                    last[message.get("id")] = (message.get("model"), message["usage"])
    total, usd, unpriced = collections.Counter(), 0, set()
    for model, usage in last.values():
        if model == "<synthetic>":  # written by Claude Code itself, not by a model
            continue
        price = cost(model, usage)
        if price is None:
            unpriced.add(model)
        else:
            usd += price
        for key in USAGE:
            total[key] += usage.get(key) or 0
    return total, usd, unpriced


def last_words(path):
    """Time and text of the agent's last sentence, and when it last did anything."""
    said, acted = ("-", "-"), "-"
    with open(path, errors="replace") as lines:
        for line in lines:
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            content = (entry.get("message") or {}).get("content") if entry.get("type") == "assistant" else None
            for block in content if isinstance(content, list) else []:
                acted = entry["timestamp"]
                if block.get("type") == "text":
                    said = (entry["timestamp"], " ".join(block["text"].split())[:300])
    return said, acted


def average(rows, minutes, now):
    """Mean of the samples of the last `minutes`; None when there are too few to say it."""
    values = [value for when, value in rows if 0 <= (now - when).total_seconds() <= minutes * 60]
    return sum(values) / len(values) if len(values) >= minutes - 1 else None


def sa_files(local_now):
    """The recorder's files of yesterday and today; it names them by the machine's local date, not by UTC."""
    return [f"/var/log/sa/sa{day:%d}" for day in (local_now - datetime.timedelta(days=1), local_now)]


def samples(option, column):
    env = dict(os.environ, LC_ALL="C", TZ="UTC")
    rows, header, now = [], None, datetime.datetime.now(datetime.timezone.utc)
    for path in sa_files(datetime.datetime.now()):
        if True:
            out = subprocess.run(["sadf", "-d", path, "--", *option], capture_output=True, text=True, env=env).stdout
            for line in out.splitlines():
                cells = line.split(";")
                if line.startswith("#"):
                    header = [cell.strip("# ") for cell in cells]
                elif header and len(cells) == len(header) and "RESTART" not in line:
                    row = dict(zip(header, cells))
                    when = datetime.datetime.strptime(row["timestamp"].replace(" UTC", ""), "%Y-%m-%d %H:%M:%S")
                    rows.append((when.replace(tzinfo=datetime.timezone.utc), float(row[column])))
    return rows, now


def scope_of(pid):
    """(name, folder of the system's counters) of the group an agent was started in, when its name says it is one
    of ours (`pm-<ticket>-…`): the system counts the CPU of the agent and of everything it started there."""
    try:
        with open(f"/proc/{pid}/cgroup") as f:
            path = f.read().strip().split("::", 1)[1]
    except (FileNotFoundError, IndexError):
        return None, None
    name = os.path.basename(path)
    return (name[:-len(".scope")], "/sys/fs/cgroup" + path) if name.startswith("pm-") and name.endswith(".scope") else (None, None)


def cpu_seconds(folder):
    try:
        with open(folder + "/cpu.stat") as f:
            return next(int(line.split()[1]) for line in f if line.startswith("usage_usec")) / 1e6
    except (FileNotFoundError, StopIteration):
        return None


def earlier(name, minutes=15):
    """(seconds ago, CPU seconds then) from the runner's samples (~/.pm/cpu.jsonl, one every 5 minutes), the one
    closest to `minutes` ago; None without one. An agent younger than that counts from zero."""
    try:
        with open(os.path.expanduser("~/.pm/cpu.jsonl")) as f:
            rows = [json.loads(line) for line in f if line.strip()]
    except FileNotFoundError:
        return None
    now, best = datetime.datetime.now(), None
    for row in rows:
        ago = (now - datetime.datetime.fromisoformat(row["t"])).total_seconds()
        if minutes * 60 - 150 <= ago <= minutes * 60 + 450 and (best is None or abs(ago - minutes * 60) < abs(best[0] - minutes * 60)):
            best = (ago, row["units"].get(name, 0) / 1e6)
    return best


def cpu_line(pid, first, cores):
    """What the agent and everything it started use of the whole machine: now (since `first` was read), and over
    the last 15 minutes."""
    name, folder = scope_of(pid)
    if name is None:
        return "CPU: not counted (started before agents were tagged)"
    then, now = first.get(pid), cpu_seconds(folder)
    if then is None or now is None:
        return "CPU: no number (it started or ended this moment)"
    line = f"CPU now {100 * (now - then[1]) / (time.time() - then[0]) / cores:.0f}% of the box"
    before = earlier(name)
    return line + (f", last 15 min {100 * (now - before[1]) / before[0] / cores:.0f}%" if before else "")


# A ticket's builder (TASK.md, or TASK-<how it finishes>.md) and its checker (CHECK.md), not the project manager.
# Headless (`claude -p`) or as a pane in herdr (no -p).
AGENTS = r"claude .*--append-system-prompt-file \S*/(TASK[^ /]*|CHECK)\.md"


def pane_name(scope, folder, role):
    """The chat's name in herdr (vault-105, vault-105-check), from its group `pm-<ticket>[-check]-<time>` or its folder."""
    if scope:
        return scope[len("pm-"):].rsplit("-", 1)[0].lower()
    return os.path.basename(folder).lower() + ("-check" if role else "")


def pane_states():
    """Name -> state of every chat herdr knows (working, idle, done, blocked, unknown); {} where there is no herdr."""
    herdr = shutil.which("herdr") or os.path.expanduser("~/.local/bin/herdr")
    if not os.path.exists(herdr):
        return {}
    r = subprocess.run([herdr, "agent", "list"], capture_output=True, text=True, timeout=60)
    if r.returncode != 0:  # herdr is installed and does not answer: said in the report, the headless agents still listed
        print(f"herdr did not answer ({(r.stderr or r.stdout).strip()[:200]}): every chat in a pane is listed as at work")
        return {}
    return {a.get("name"): a["agent_status"] for a in json.loads(r.stdout)["result"]["agents"]}


def at_work(cmdline, state):
    """A headless chat works while it lives. A chat in a pane stays there after its turn has ended: herdr says
    whether it works. A pane chat herdr does not know is shown, not hidden."""
    if re.search(r"claude -p ", cmdline):
        return True
    return state in (None, "working", "unknown")


def main():
    show = lambda value: "no data (does sysstat record every minute?)" if value is None else f"{value:.0f}%"
    with open("/proc/meminfo") as f:
        memory = {line.split(":")[0]: int(line.split()[1]) for line in f}
    total = memory["MemTotal"]
    idle, now = samples(["-u"], "%idle")
    free, _ = samples(["-r"], "kbavail")
    cpu = [(when, 100 - value) for when, value in idle]
    used = [(when, 100 * (1 - value / total)) for when, value in free]
    print(f"{datetime.datetime.now():%Y-%m-%d %H:%M} | {os.cpu_count()} processors, {total / 1048576:.0f} GB memory")
    print("CPU     5 min:", show(average(cpu, 5, now)), "| 15 min:", show(average(cpu, 15, now)))
    print("Memory  5 min:", show(average(used, 5, now)), "| 15 min:", show(average(used, 15, now)),
          f"| now: {100 * (1 - memory['MemAvailable'] / total):.0f}%")
    print("Load    1/5/15 min:", *os.getloadavg())
    found = subprocess.run(["pgrep", "-u", str(os.getuid()), "-f", AGENTS], capture_output=True, text=True).stdout.split()
    states, pids, seen = pane_states(), [], 0
    for pid in found:
        try:
            with open(f"/proc/{pid}/cmdline") as f:
                cmdline = f.read().replace("\0", " ")
            folder = os.readlink(f"/proc/{pid}/cwd")
        except FileNotFoundError:  # it ended while we looked
            continue
        seen += 1
        if at_work(cmdline, states.get(pane_name(scope_of(pid)[0], folder, " checker" if "/CHECK.md" in cmdline else ""))):
            pids.append(pid)
    print("Agents at work:", len(pids))
    if seen > len(pids):
        print("Open chats not at work (their turn has ended, or they wait at a question; still in their pane):", seen - len(pids))
    first = {pid: (time.time(), cpu_seconds(scope_of(pid)[1])) for pid in pids if scope_of(pid)[1]}
    first = {pid: v for pid, v in first.items() if v[1] is not None}
    if first:
        time.sleep(2)  # "now" is measured from here to each agent's line: at least two seconds
    for pid in pids:
        try:
            folder = os.readlink(f"/proc/{pid}/cwd")
        except FileNotFoundError:  # it ended between the two looks
            continue
        ran = subprocess.run(["ps", "-o", "etime=", "-p", pid], capture_output=True, text=True).stdout.strip()
        chats = os.path.expanduser("~/.claude/projects/") + re.sub(r"[/.]", "-", folder)
        main_chats = glob.glob(chats + "/*.jsonl")
        t, usd, unpriced = tokens(glob.glob(chats + "/**/*.jsonl", recursive=True))
        said, acted = last_words(max(main_chats, key=os.path.getmtime)) if main_chats else (("-", "-"), "-")
        with open(f"/proc/{pid}/cmdline") as f:
            role = " checker" if "/CHECK.md" in f.read() else ""
        print(f"\n{os.path.basename(folder)}{role} | running {ran} | tokens: written {t['output_tokens']:,}, "
              f"read new {t['input_tokens'] + t['cache_creation_input_tokens']:,}, read from cache {t['cache_read_input_tokens']:,} | API price {usd:.2f} USD"
              + (f" WITHOUT {', '.join(map(str, unpriced))} (no price in PRICES)" if unpriced else ""))
        print(f"  {cpu_line(pid, first, os.cpu_count())}")
        print(f"  last action {acted} | {said[0]}: {said[1]}")


if __name__ == "__main__":
    main()
