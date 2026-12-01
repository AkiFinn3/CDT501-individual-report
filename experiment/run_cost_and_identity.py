#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""run_cost_and_identity.py -- cost measurement and an independent
semantic check for the adaptive selector.

Part 1 (cost): wall-clock time per report for M0 and M1, repeated, so the
improvement can be reported together with its price.

Part 2 (identity): the accounting identity
      资产总计 = 负债合计 + 所有者权益合计
evaluated per *statement*, because the three totals sit on different pages
of one statement.

Two details that decide whether this check is real:

  * The total label is matched against a cell's whole text, not searched
    inside a joined row. Otherwise "负债合计" also matches "流动负债合计"
    and "所有者权益合计" also matches "归属于母公司所有者权益合计", and
    the reported difference becomes a matching artefact rather than a
    finding. Both were observed during development and are excluded here.
  * Labels may wrap across lines inside the cell, so whitespace and line
    breaks are normalised before comparison.

Usage:
    python run_cost_and_identity.py --corpus corpus --out results
"""

from __future__ import annotations

import argparse
import json
import os
import re
import statistics
import sys
import time
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List, Optional

import pdfplumber

from lib_extract import AMOUNT_RE, COVERAGE_GATE, choose_grid, select

STATEMENTS = [
    {
        "label": "Moutai 2024 (in-domain)",
        "file": "moutai_2024_excerpt.pdf",
        "statements": [{"scope": "consolidated", "pages": [1, 2, 3, 4]}],
    },
    {
        "label": "Yili 2024",
        "file": "yili_2024.pdf",
        "statements": [{"scope": "consolidated", "pages": [87, 88]}],
    },
    {
        "label": "Wuliangye 2024",
        "file": "wuliangye_2024.pdf",
        "statements": [{"scope": "consolidated", "pages": [56, 57, 58]}],
    },
    {
        "label": "Vanke 2024",
        "file": "vanke_2024.pdf",
        "statements": [{"scope": "consolidated", "pages": [151, 152]}],
    },
    {
        "label": "Gree 2024",
        "file": "gree_2024.pdf",
        "statements": [{"scope": "consolidated", "pages": [111, 112]}],
    },
]

# Exact label text, after whitespace normalisation. Deliberately excludes
# 归属于母公司所有者权益...合计 (equity attributable to owners of the parent),
# which is a component, not the total.
TOTAL_LABELS = {
    "assets": ["资产总计"],
    "liabilities": ["负债合计"],
    "equity": ["所有者权益（或股东权益）合计", "所有者权益合计", "股东权益合计"],
}


def norm(s: str) -> str:
    return re.sub(r"\s+", "", s or "")


def to_decimal(s: str) -> Optional[Decimal]:
    try:
        return Decimal(s.replace(",", ""))
    except (InvalidOperation, AttributeError):
        return None


def row_amounts(page, row) -> List[Decimal]:
    """Amounts in a row, left to right, skipping the label column."""
    vals: List[Decimal] = []
    for c in row.cells:
        if c is None:
            continue
        txt = page.crop(c, strict=False).extract_text() or ""
        for m in AMOUNT_RE.finditer(txt):
            d = to_decimal(m.group(0))
            if d is not None:
                vals.append(d)
    return vals


def totals_from_pages(pdf, pages, mode) -> Dict[str, Any]:
    """First value per identity term, matched on exact cell label."""
    found: Dict[str, Decimal] = {}
    per_page = []
    for p in pages:
        page = pdf.pages[p - 1]
        tables, strategy, _ = choose_grid(page, mode)
        page_found: Dict[str, str] = {}
        for t in tables:
            for row in t.rows:
                labels = [
                    norm(page.crop(c, strict=False).extract_text() or "") if c else ""
                    for c in row.cells
                ]
                if not labels:
                    continue
                # The label may not sit in the first column: Wuliangye's
                # nine-column layout puts a stray single character to the
                # left of the item name, so match any cell exactly.
                for key, wanted in TOTAL_LABELS.items():
                    if key in found:
                        continue
                    hit = next((i for i, v in enumerate(labels) if v in wanted), None)
                    if hit is None:
                        continue
                    amts = row_amounts(page, row)
                    if amts:
                        found[key] = amts[0]
                        page_found[key] = str(amts[0])
        per_page.append({"page": p, "strategy": strategy, "found": page_found})
    return {"totals": found, "pages": per_page}


def time_cases(corpus, mode, repeats=3):
    out = []
    for case in STATEMENTS:
        pages = [p for st in case["statements"] for p in st["pages"]]
        path = os.path.join(corpus, case["file"])
        with pdfplumber.open(path) as pdf:
            objs = [pdf.pages[p - 1] for p in pages]
            for o in objs:      # warm the parser so first-call cost is not timed
                choose_grid(o, mode)
            samples = []
            for _ in range(repeats):
                t0 = time.perf_counter()
                for page in objs:
                    choose_grid(page, mode)
                samples.append((time.perf_counter() - t0) * 1000.0)
        out.append({
            "label": case["label"],
            "pages": len(pages),
            "repeats": repeats,
            "ms_samples": [round(s, 2) for s in samples],
            "ms_mean": round(statistics.mean(samples), 2),
            "ms_sd": round(statistics.stdev(samples), 2) if len(samples) > 1 else 0.0,
            "ms_per_page": round(statistics.mean(samples) / len(pages), 2),
        })
    return out


def identity_check(corpus, mode):
    rows = []
    for case in STATEMENTS:
        path = os.path.join(corpus, case["file"])
        per_statement = []
        with pdfplumber.open(path) as pdf:
            for st in case["statements"]:
                res = totals_from_pages(pdf, st["pages"], mode)
                vals = res["totals"]
                status = "insufficient"
                diff = None
                if all(k in vals for k in ("assets", "liabilities", "equity")):
                    diff = vals["assets"] - vals["liabilities"] - vals["equity"]
                    status = "pass" if abs(diff) <= Decimal("0.02") else "fail"
                per_statement.append({
                    "scope": st["scope"],
                    "pages": st["pages"],
                    "pages_detail": res["pages"],
                    "totals": {k: str(v) for k, v in vals.items()},
                    "difference": str(diff) if diff is not None else None,
                    "status": status,
                })
        rows.append({"label": case["label"], "statements": per_statement})
    return rows


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus", default="corpus")
    ap.add_argument("--out", default="results")
    ap.add_argument("--repeats", type=int, default=3)
    args = ap.parse_args(argv)

    # Fail before the long timing loop if the corpus is incomplete: otherwise a
    # traceback minutes in leaves a half-written result that looks real.
    needed = [c["file"] for c in STATEMENTS]
    missing = [f for f in needed if not os.path.isfile(os.path.join(args.corpus, f))]
    if missing:
        print(f"ERROR: {len(missing)} corpus file(s) missing from {args.corpus}/:")
        for name in missing:
            print(f"  - {name}")
        print("Download them first; see experiment/corpus/README.md.")
        return 2

    os.makedirs(args.out, exist_ok=True)
    cost = {m: time_cases(args.corpus, m, args.repeats)
            for m in ("inherited", "adaptive")}

    # A single timing session is not stable enough to quote: the repair ratio
    # moves by several tenths between sessions on a shared machine. Run the
    # whole measurement 3 times and record the spread, so the number quoted in
    # the paper can be a range rather than one lucky run.
    sessions = []
    for _ in range(3):
        sessions.append({m: time_cases(args.corpus, m, args.repeats)
                         for m in ("inherited", "adaptive")})
    stability = []
    for i, case in enumerate(STATEMENTS):
        ratios = []
        for ses in sessions:
            a = ses["inherited"][i]["ms_mean"]
            b = ses["adaptive"][i]["ms_mean"]
            ratios.append(round(b / a, 2) if a else None)
        vals = [r for r in ratios if r is not None]
        stability.append({
            "label": case["label"],
            "ratios": ratios,
            "ratio_mean": round(statistics.mean(vals), 2) if vals else None,
            "ratio_min": min(vals) if vals else None,
            "ratio_max": max(vals) if vals else None,
        })
    ident = {m: identity_check(args.corpus, m)
             for m in ("inherited", "adaptive")}

    out = {"repeats": args.repeats, "coverage_gate": COVERAGE_GATE,
           "cost": cost, "identity": ident, "stability": stability}
    dest = os.path.join(args.out, "cost_and_identity.json")
    with open(dest, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=2)

    print("COST (ms per report, repeated)")
    print(f"{'report':26s} {'M0 mean':>9s} {'M0 sd':>7s} {'M1 mean':>9s} "
          f"{'M1 sd':>7s} {'ratio':>6s}")
    for i, case in enumerate(STATEMENTS):
        a, b = cost["inherited"][i], cost["adaptive"][i]
        ratio = b["ms_mean"] / a["ms_mean"] if a["ms_mean"] else 0
        print(f"{case['label']:26s} {a['ms_mean']:9.2f} {a['ms_sd']:7.2f} "
              f"{b['ms_mean']:9.2f} {b['ms_sd']:7.2f} {ratio:6.2f}")

    print("\nIDENTITY  assets = liabilities + equity, per statement")
    for mode in ("inherited", "adaptive"):
        for r in ident[mode]:
            for st in r["statements"]:
                print(f"  {mode:9s} {r['label']:26s} {st['status']:12s} "
                      f"diff={st['difference']}")
    for mode in ("inherited", "adaptive"):
        p = sum(1 for r in ident[mode] for s in r["statements"] if s["status"] == "pass")
        f = sum(1 for r in ident[mode] for s in r["statements"] if s["status"] == "fail")
        i = sum(1 for r in ident[mode] for s in r["statements"] if s["status"] == "insufficient")
        print(f"{mode:10s} pass {p} fail {f} insufficient {i}")
    print("\nSTABILITY of the repair ratio over 3 sessions (min-mean-max)")
    for st in stability:
        print(f"  {st['label']:26s} {st['ratios']} -> "
              f"{st['ratio_min']}-{st['ratio_max']} (mean {st['ratio_mean']})")
    print(f"\nwritten: {dest}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
