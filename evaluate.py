"""Measure triage accuracy against the hand-labelled tickets in data/labeled_test.csv.

Run:  python evaluate.py
"""
import csv
from collections import Counter
from pathlib import Path

from app.triage import triage

FIELDS = ["category", "priority", "sentiment", "team"]


def main(path: str = "data/labeled_test.csv") -> None:
    rows = list(csv.DictReader(Path(path).open(encoding="utf-8")))
    correct = Counter()
    all_four = 0
    misses = []
    for r in rows:
        pred = triage(r["subject"], r["body"])
        ok = {f: getattr(pred, f) == r[f] for f in FIELDS}
        for f, v in ok.items():
            correct[f] += v
        all_four += all(ok.values())
        for f, v in ok.items():
            if not v:
                misses.append((r["id"], r["subject"], f, r[f], getattr(pred, f)))

    n = len(rows)
    print(f"Tickets evaluated: {n}\n")
    for f in FIELDS:
        print(f"{f:<10} {correct[f]:>2}/{n}  {correct[f] / n:6.1%}")
    print(f"{'all four':<10} {all_four:>2}/{n}  {all_four / n:6.1%}")
    avg = sum(correct.values()) / (n * len(FIELDS))
    print(f"\nOverall field accuracy: {avg:.1%}")
    if misses:
        print("\nMistakes (id, subject, field, expected -> predicted):")
        for m in misses:
            print(f"  {m[0]}  {m[1]:<24} {m[2]:<9} {m[3]} -> {m[4]}")


if __name__ == "__main__":
    main()
