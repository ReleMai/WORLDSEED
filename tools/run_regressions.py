"""Run every test module in a fresh, bounded process. Report all failures."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]


# These integration suites build many real regions or worlds. A hosted Windows
# worker can spend ten minutes progressing normally in just one of these files.
LONG_SUITES = ("test_v090", "test_ui_rc2", "test_rc5_gameplay", "test_systems")


def modules_for(root, shard, shards):
    if not 0 <= shard < shards:
        raise ValueError("shard index must be in range")
    def order(path):
        priority = LONG_SUITES.index(path.stem) if path.stem in LONG_SUITES else len(LONG_SUITES)
        return priority, -path.stat().st_size, str(path)
    files = sorted((root/"tests").rglob("test*.py"), key=order)
    return [".".join(p.relative_to(root).with_suffix("").parts) for p in files[shard::shards]]


def run(module, output):
    deadline = 1500 if module.split(".")[-1] in LONG_SUITES else 600
    log = output / (module + ".log")
    with TemporaryDirectory() as profile, log.open("wb") as stream:
        env = dict(os.environ, LOCALAPPDATA=profile, PYTHONUTF8="1")
        env.setdefault("SDL_VIDEODRIVER", "dummy")
        env.setdefault("SDL_AUDIODRIVER", "dummy")
        result = subprocess.run(
            [sys.executable, "-u", "tools/run_ci_check.py", "--name", module,
             "--timeout", str(deadline), "--", sys.executable, "-u", "-m", "unittest", "-v", module],
            cwd=ROOT, stdout=stream, stderr=subprocess.STDOUT, env=env)
    text = log.read_text(encoding="utf-8", errors="replace")
    match = re.search(r"^Ran (\d+) tests? in ", text, re.M)
    count = int(match[1]) if match else 0
    skipped = re.search(r"^OK \(skipped=(\d+)\)", text, re.M)
    # setUpClass may skip the whole class on machines without an OpenGL driver.
    # A file in which discovery found no tests or skips is an error.
    skipped_count = int(skipped[1]) if skipped else 0
    return result.returncode == 0 and count+skipped_count>0, count, skipped_count, text


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=min(os.cpu_count() or 1,4))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--shard", type=int, default=0)
    parser.add_argument("--shards", type=int, default=1)
    args = parser.parse_args()
    args.output.mkdir(parents=True,exist_ok=True)
    modules = modules_for(ROOT,args.shard,args.shards)
    if not modules:
        parser.error("No test modules found")
    print(f"Running {len(modules)} modules with {args.workers} workers", flush=True)
    failures = []
    total = skipped = 0
    with ThreadPoolExecutor(args.workers) as pool:
        jobs = {pool.submit(run,m,args.output):m for m in modules}
        for i,job in enumerate(as_completed(jobs),1):
            passed,n,missed,log = job.result()
            total += n
            skipped += missed
            if missed:
                for line in log.splitlines():
                    if "... skipped" in line:
                        print(line[:300])
            if not passed:
                failures.append(jobs[job])
                print(log[-8000:],flush=True)
            if i%25==0 or not passed:
                print(f"{i}/{len(modules)} modules, {total} tests, {len(failures)} failures",flush=True)
    print(f"{len(modules)} modules, {total} tests, {skipped} skipped, failed modules {failures}")
    return int(bool(failures))


if __name__=="__main__":
    raise SystemExit(main())
