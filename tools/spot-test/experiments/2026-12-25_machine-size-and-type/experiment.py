#!/usr/bin/env python3
"""One arm of the experiment: a suite on one machine type, with processor and memory samples. See AGENTS.md.

    experiment.py run <suite> <type> <label> [--workers N]   suite: unit | e2e
    experiment.py bake-x86 <type>                            the image "pms-x86" (x86 Ubuntu instead of ARM)
    experiment.py table                                      results.jsonl -> the table (Markdown)

Needs: SRC = the product's app folder at the fixed commit (env EXPERIMENT_SRC), aws rights as spot-test itself.
What is committed per run: logs/<suite>/<type>-<label>/ (samples, marks, the machine's facts) and one line in
results.jsonl. The suite's own output stays outside the repository (EXPERIMENT_OUT), because it names the product.
"""
import datetime
import hashlib
import json
import os
import re
import shutil
import statistics
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOOL = HERE.parent.parent / "spot_test.py"
SRC = Path(os.environ.get("EXPERIMENT_SRC", Path.home() / ".spot-test/tech-23/src/apps/pms"))
OUT = Path(os.environ.get("EXPERIMENT_OUT", Path.home() / ".spot-test/tech-23/out"))
RUNS = Path(os.environ.get("SPOT_TEST_HOME", Path.home() / ".spot-test")) / "runs.jsonl"
EXTRA_USD_PER_HOUR = 0.01  # the machine's disk and public address while it lives (README.md, „What it costs")
SUITES = {"unit": "npm test", "e2e": "export TZ=Europe/Vienna; npm run e2e"}

# Runs on the machine, in the work folder. Samples every 2 s: time, the processors' counters, free memory, load.
REMOTE = r"""
M=__M__; rm -rf $M; mkdir $M
( while :; do echo "T $(date +%s)"; head -1 /proc/stat; grep MemAvailable /proc/meminfo; cat /proc/loadavg; sleep 2; done ) > $M/samples &
sampler=$!
nproc > $M/nproc; grep MemTotal /proc/meminfo > $M/memtotal; lscpu | grep -E 'Model name|Architecture' > $M/cpu
mark() { echo "$(date +%s) $1" >> $M/marks; }
mark install; npm ci --prefer-offline --no-audit --no-fund > $M/install.log 2>&1 || { tail -5 $M/install.log; kill $sampler; exit 90; }
mark generate; npx prisma generate > /dev/null || { kill $sampler; exit 91; }
mark test; ( __SUITE__ ) > $M/out.log 2>&1; code=$?
mark end; kill $sampler
tail -n 12 $M/out.log
exit $code
"""


def run(suite, kind, label, workers=None):
    image = "pms-x86" if re.match(r"[a-z]\d+(i|a)\w*\.", kind) else "pms"
    command = SUITES[suite]
    if workers:
        command = f"export PMS_E2E_WORKERS={workers}; {command}"
    name = f"{kind}-{label}"
    kept, log = OUT / suite / name, HERE / "logs" / suite / name
    if kept.exists() or log.exists():
        sys.exit(f"{suite} {name} was already run: every attempt gets its own label")
    metrics = f".m-{name}"  # in .git/info/exclude of SRC, so one run's metrics are never copied to another machine
    remote = REMOTE.replace("__SUITE__", command).replace("__M__", metrics)
    p = subprocess.Popen([sys.executable, str(TOOL), "run", "--image", image, "--type", kind, "--fetch", metrics,
                          "--dir", str(SRC), "--", remote], stderr=subprocess.PIPE, text=True)
    machine = None
    for line in p.stderr:
        sys.stderr.write(line)
        found = re.search(r"spot-test: (i-\w+) ", line)
        machine = machine or (found and found.group(1))
    code = p.wait()
    result = {"suite": suite, "type": kind, "label": label, "workers": workers, "exit": code}
    events = [json.loads(l) for l in RUNS.read_text().splitlines()] if machine else []
    start = next((e for e in events if e["event"] == "start" and e["id"] == machine), None)
    end = next((e for e in events if e["event"] == "end" and e["id"] == machine), None)
    if start:
        result.update(usd_per_hour=start["price"], started=int(start["t"]))
    if end:
        result.update(machine_seconds=end["seconds"], phases=end["phases"])
    fetched = SRC / metrics
    if fetched.exists():  # only what this very run brought back
        kept.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(fetched), kept)
        log.mkdir(parents=True)
        for part in ("samples", "marks", "nproc", "memtotal", "cpu"):
            if (kept / part).exists():
                shutil.copy(kept / part, log / part)
        result.update(measure(kept))
    with open(HERE / "results.jsonl", "a") as f:
        f.write(json.dumps(result) + "\n")
    print(json.dumps(result))
    return code


def seconds(text):
    """Playwright's '(1.1m)', '(34.5s)', '(850ms)'."""
    value, unit = re.fullmatch(r"([\d.]+)(ms|s|m|h)", text).groups()
    return float(value) * {"ms": 0.001, "s": 1, "m": 60, "h": 3600}[unit]


def measure(folder):
    """Processor use and memory during the suite, from the samples; the suite's own counts from its output.
    Busy = user + system + interrupts; idle, waiting for the disk and time stolen by the host are not busy."""
    marks = {name: int(t) for t, name in (l.split() for l in (folder / "marks").read_text().splitlines())}
    samples = []
    for line in (folder / "samples").read_text().splitlines():
        if line.startswith("T "):
            samples.append({"t": int(line[2:])})
        elif line.startswith("cpu "):
            v = [int(x) for x in line.split()[1:]]
            samples[-1].update(total=sum(v[:8]), busy=v[0] + v[1] + v[2] + v[5] + v[6], steal=v[7])
        elif line.startswith("MemAvailable"):
            samples[-1]["avail_mb"] = int(line.split()[1]) // 1024
        elif line[:1].isdigit():
            samples[-1]["load1"] = float(line.split()[0])
    samples = [s for s in samples if len(s) == 6]
    out = {"processors": int((folder / "nproc").read_text()),
           "memory_mb": int((folder / "memtotal").read_text().split()[1]) // 1024}
    if "test" in marks:
        out["install_s"] = marks["test"] - marks["install"]
    if "end" not in marks:
        return out
    out["test_s"] = marks["end"] - marks["test"]
    phase = [s for s in samples if marks["test"] <= s["t"] <= marks["end"]]
    if len(phase) > 2:
        share = lambda a, b, key: 100 * (b[key] - a[key]) / (b["total"] - a["total"])
        busy = sorted(share(a, b, "busy") for a, b in zip(phase, phase[1:]) if b["total"] > a["total"])
        avg = share(phase[0], phase[-1], "busy")
        out.update(busy_avg=round(avg, 1), busy_processors=round(avg / 100 * out["processors"], 1),
                   busy_p95=round(busy[int(0.95 * (len(busy) - 1))], 1),
                   saturated_share=round(100 * sum(b > 90 for b in busy) / len(busy), 1),
                   steal=round(share(phase[0], phase[-1], "steal"), 2),
                   load_max=max(s["load1"] for s in phase),
                   memory_used_max_mb=out["memory_mb"] - min(s["avail_mb"] for s in phase))
    text = re.sub(r"\x1b\[[0-9;]*m", "", (folder / "out.log").read_text(errors="replace"))
    vitest = re.search(r"^\s*Tests\s+(.*)\((\d+)\)\s*$", text, re.M)
    if vitest:  # "Tests  1 failed | 8494 passed | 21 skipped (8516)"
        out.update({word: int(n) for n, word in re.findall(r"(\d+) (failed|passed|skipped)", vitest.group(1))})
        out["total"] = int(vitest.group(2))
    else:       # Playwright: "  40 failed", "  2 skipped", "  101 passed (14.1m)", one per line at the end
        counts = {word.replace(" ", "_"): int(n) for n, word in
                  re.findall(r"^\s+(\d+) (failed|flaky|skipped|did not run|passed)\b", text, re.M)}
        if "passed" in counts:
            out.update(counts)
            out["total"] = sum(counts.values())
        failed = sorted(set(re.findall(r"^\s+✘\s+\d+ (\[.*?\] › \S+)", text, re.M)))
        if failed:      # which tests failed (as a hash: the names stay private) and how long the suite waited on them
            out["failed_set"] = hashlib.sha1("\n".join(failed).encode()).hexdigest()[:8]
            out["failed_s"] = round(sum(seconds(d) for d in re.findall(r"^\s+✘.*\(([\d.]+m?s|[\d.]+[mh])\)\s*$", text, re.M)))
    out["complete"] = "total" in out
    return out


def bake_x86(kind):
    sys.path.insert(0, str(TOOL.parent))
    import spot_test
    spot_test.PLAIN_IMAGE = ("099720109477", "ubuntu/images/hvm-ssd-gp3/ubuntu-noble-24.04-amd64-server-*")
    return spot_test.main(["bake", "pms-x86", "--type", kind, "--dir", str(SRC), "--",
                           (HERE / "setup-image.sh").read_text()])


def prices(types):
    """{type: the spot price of the last 7 days in the box's zone, the median over time}: one basis for every machine."""
    sys.path.insert(0, str(TOOL.parent))
    import spot_test
    env = spot_test.Env()
    zone = spot_test.aws(env, "describe-subnets", "--subnet-ids",
                         os.environ.get("SPOT_TEST_SUBNET") or spot_test.box_subnet())["Subnets"][0]["AvailabilityZone"]
    now = time.time()
    since = now - 7 * 86400
    stamp = lambda text: datetime.datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp()
    out = {}
    for kind in types:  # the answer starts with the price in effect at `since` and is newest first
        history = spot_test.aws(env, "describe-spot-price-history", "--instance-types", kind, "--availability-zone",
                                zone, "--product-descriptions", "Linux/UNIX", "--start-time",
                                time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(since)))["SpotPriceHistory"]
        spells, until = [], now
        for h in sorted(history, key=lambda h: h["Timestamp"], reverse=True):
            begin = max(since, stamp(h["Timestamp"]))
            spells.append((float(h["SpotPrice"]), until - begin))
            until = begin
        half, seen = sum(d for _, d in spells) / 2, 0
        for price, duration in sorted(spells):
            seen += duration
            if seen >= half:
                out[kind] = price
                break
    return out


def table():
    """Ranked are the runs that did the suite's whole work: its summary is there and it passed at least 90 % of what
    the best run of that suite passed (a browser suite whose app stopped answering half-way is fast and worthless).
    USD per run = machine seconds x (the 7-day spot price + EXTRA for disk and address): one basis for all."""
    rows = [json.loads(l) for l in (HERE / "results.jsonl").read_text().splitlines()]
    rows = [r for r in rows if not r["label"].startswith("smoke")]
    best = {}
    for r in rows:
        best[r["suite"]] = max(best.get(r["suite"], 0), r.get("passed", 0))
    whole = lambda r: bool(r.get("complete") and "machine_seconds" in r and "busy_avg" in r
                           and r["passed"] >= 0.9 * best[r["suite"]])
    groups = {}
    for r in rows:
        if whole(r):
            groups.setdefault((r["suite"], r["workers"], r["type"]), []).append(r)
    price = prices(sorted({r["type"] for r in rows}))
    usd = lambda r: (price[r["type"]] + EXTRA_USD_PER_HOUR) * max(60, r["machine_seconds"]) / 3600
    med = lambda rs, key: statistics.median(r[key] for r in rs)
    span = lambda values, f: f"{statistics.median(values):{f}} ({min(values):{f}}–{max(values):{f}})"
    print("| Suite | Machine | Processors | Runs | Suite min | Machine min | Busy % avg / p95 | Busy processors "
          "| Memory used GiB | USD / hour (7 days) | USD / run | Passed / failed |")
    print("|---|---|---|---|---|---|---|---|---|---|---|---|")
    for (suite, workers, kind), rs in sorted(groups.items(),
                                             key=lambda g: (g[0][0], int(g[0][1] or 0), statistics.median(map(usd, g[1])))):
        name = suite + (f", {workers} browsers" if workers else "")
        counts = ", ".join(sorted({f"{r['passed']} / {r.get('failed', 0)}" for r in rs}))
        print(f"| {name} | {kind} | {rs[0]['processors']} | {len(rs)} | {span([r['test_s'] / 60 for r in rs], '.1f')} "
              f"| {span([r['machine_seconds'] / 60 for r in rs], '.1f')} | {med(rs, 'busy_avg'):.0f} / {med(rs, 'busy_p95'):.0f} "
              f"| {med(rs, 'busy_processors'):.1f} | {max(r['memory_used_max_mb'] for r in rs) / 1024:.1f} of {rs[0]['memory_mb'] / 1024:.0f} "
              f"| {price[kind]:.3f} | {span([usd(r) for r in rs], '.4f')} | {counts} |")
    other = [r for r in rows if not whole(r)]
    if other:
        print("\nRuns that did not do the suite's whole work (not ranked):\n")
        for r in other:
            print(f"- {r['suite']} {r['type']} {r['label']}: {r.get('passed', '?')} passed, {r.get('failed', '?')} failed, "
                  f"suite {r.get('test_s', '?')} s, machine {r.get('machine_seconds', '?')} s, busy "
                  f"{r.get('busy_avg', '?')} % avg / {r.get('busy_p95', '?')} % p95, memory "
                  f"{r.get('memory_used_max_mb', '?')} of {r.get('memory_mb', '?')} MiB")


if __name__ == "__main__":
    what, args = sys.argv[1], sys.argv[2:]
    if what == "run":
        workers = args[args.index("--workers") + 1] if "--workers" in args else None
        sys.exit(run(args[0], args[1], args[2], workers))
    if what == "bake-x86":
        sys.exit(bake_x86(args[0]))
    if what == "table":
        table()
