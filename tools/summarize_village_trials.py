"""Validate consecutive audit_village_life reports and publish compact measurements.

Input layout is ROOT / seed / ending-day / report.json. No save is opened.
"""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
from statistics import median


def summarize(folder, expected_days):
    files = sorted(folder.glob("*/report.json"), key=lambda p: int(p.parent.name))
    days, events = [], []
    opening = None
    for path in files:
        report = json.loads(path.read_text(encoding="utf8"))
        if opening is None:
            opening = report
        elif (opening["settlement"] != report["settlement"]
              or opening["residents"] != report["residents"]
              or days[-1]["minute"] != report["start"]
              or days[-1]["households"] != report["initial"]):
            raise ValueError(f"{path} is not a continuation of the previous checkpoint")
        for day in report["days"]:
            if day["minute"] != opening["start"] + (len(days)+1)*1440:
                raise ValueError(f"{path} skipped or duplicated a day")
            days.append(day)
        if int(path.parent.name) != len(days):
            raise ValueError(f"Unexpected checkpoint day at {path}")
        events.extend(report["events"])
    if not opening or len(days) != expected_days:
        raise ValueError(f"{folder} needs {expected_days} days, found {len(days)}")

    homes, people = {}, {}
    for uid, first in opening["initial"].items():
        series = [d["households"][uid] for d in days]
        final = series[-1]
        income, spending = (final[k] - first[k] for k in ("income", "spending"))
        for row in series:
            if (row["cash"] - first["cash"] != (row["income"] - first["income"])
                    - (row["spending"] - first["spending"])):
                raise ValueError(f"Cash discrepancy in {uid} at {row['budget']}")
        homes[uid] = dict(opening=first["cash"], closing=final["cash"], income=income,
                          spending=spending, minimum=min(h["cash"] for h in series),
                          budgets=Counter(h["budget"]["status"] for h in series if h["budget"]),
                          days_short=sum(h["food_shortage"] > 0 for h in series))
    for uid, job in opening["residents"].items():
        series = [d["workers"][uid] for d in days]
        people[uid] = dict(job=job, meals=sum(r["meals"] for r in series),
                           days_no_meal=[i for i,r in enumerate(series,1) if not r["meals"]],
                           max_hunger=max(r["hunger"] for r in series),
                           max_thirst=max(r["thirst"] for r in series),
                           min_hp=min(r["hp"] for r in series), survived=series[-1]["alive"],
                           stationary_minutes=max(d["longest_stationary_walk_minutes"].get(uid,0) for d in days),
                           retry_samples=sum(d["retry_samples"].get(uid,0) for d in days),
                           workshop_days=Counter(r["workshop"]["status"] for r in series if r["workshop"]))
    payments = Counter()
    for e in events:
        if "copper" in e:
            payments[e["kind"]] += e["copper"]
    batches = [e for e in events if e.get("action") == "profession_process"]
    def bounds(key):
        values = [d[key] for d in days if d.get(key) is not None]
        return [min(values), max(values)] if values else []

    return dict(village=opening["village"], industries=opening["industries"],
                population=[opening["population"],days[-1]["population"]],
                days=len(days), checkpoints=len(files), start=opening["start"], end=days[-1]["minute"],
                shortages=[i for i,d in enumerate(days,1) if any(h["food_shortage"] for h in d["households"].values())],
                shifts=sum(d["shifts"] for d in days), market_cash=bounds("market_cash"),
                price_range=bounds("staple_price"), cash_gini=bounds("cash_gini"),
                max_routes=max(d["routes"] for d in days), counts=Counter(e["kind"] for e in events),
                value_copper=payments, batches=Counter(e["process"] for e in batches),
                median_seconds_first_last_week=[round(median(d["seconds"] for d in week),3)
                                                for week in (days[:7],days[-7:])],
                households=homes, residents=people)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--days", type=int, default=33)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = {seed.name:summarize(seed,args.days) for seed in sorted(args.root.iterdir()) if seed.is_dir()}
    if not result:
        parser.error("No village folders found")
    text = json.dumps(result, indent=2, sort_keys=True)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text+"\n", encoding="utf8")
    else:
        print(text)


if __name__ == "__main__":
    main()
