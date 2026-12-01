#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""run_benchmark.py -- individual-study benchmark for CDT501.

Question: does the group's extraction module generalise to annual reports it
was never developed on, and can a reference-free per-page grid selection
recover the loss without damaging the original case?

Conditions, identical inputs, only the grid-selection rule differs:

  M0  inherited      lines/lines on every page, as the group shipped it
  M0b text-only      text/text on every page, the naive fallback that
                     recovers columns and doubles rows
  M1  adaptive       choose per page the first candidate that passes BOTH
                     gates, preferring lines/lines
  M2  adaptive+derived   same, with a fourth candidate that supplies explicit
                     horizontal lines from the text baselines, for tables
                     printed without per-row ruling lines

Candidate grids, tried in this order:
  1. lines/lines            ruling lines both ways (the group's setting)
  2. text/text              character alignment both ways
  3. text vertical, lines horizontal
  4. text vertical, explicit horizontal from word baselines     (M2 only)

Two reference-free gates decide whether a candidate is acceptable. Their
denominators are the page's own text layer, which pdfminer produces before
any table detection runs, so neither can be satisfied by copying an answer.

  G1 amount coverage   share of the page's distinct amounts that appear
                       inside the candidate's grids. Fails when a grid
                       collapses columns, leaving half the amounts outside.
  G2 row integrity     rows carrying an amount, divided by printed text lines
                       carrying an amount, required to fall in [0.9, 1.3].
                       Fails low when ruling lines are mistaken for row
                       separators and the whole table becomes one row, and
                       fails high when horizontal lines are dropped and each
                       printed line is split into several rows.

Both gates are needed. Coverage alone accepts a grid that keeps every amount
while doubling every row; row integrity alone accepts a grid that has the
right number of rows but only half the columns.

Usage:
    python run_benchmark.py --corpus corpus --out results
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any, Dict, List, Optional, Tuple

import pdfplumber

from lib_extract import (
    AMOUNT_RE, LINES_SETTINGS, TEXT_SETTINGS, amount_set, coverage, find_lines,
)

COVERAGE_GATE = 0.98
INTEGRITY_LOW = 0.9
INTEGRITY_HIGH = 1.3

MIXED_SETTINGS = {
    "vertical_strategy": "text",
    "horizontal_strategy": "lines",
    "snap_tolerance": 3,
    "join_tolerance": 3,
    "edge_min_length": 3,
}

METHODS = ("inherited", "text-only", "adaptive", "adaptive+derived")

REGIONS = [
    ("Moutai 2024 (in-domain)", "moutai_2024_excerpt.pdf", [1, 2, 3, 4]),
    ("Yili 2024", "yili_2024.pdf", [87, 88, 89, 90]),
    ("Wuliangye 2024", "wuliangye_2024.pdf", [56, 57, 58, 59]),
    ("Vanke 2024", "vanke_2024.pdf", [151, 152, 153, 154]),
    ("Gree 2024", "gree_2024.pdf", [111, 112, 117, 118]),
]


# ------------------------------------------------------------------ metrics

def printed_amount_lines(page) -> int:
    text = page.extract_text() or ""
    return sum(1 for ln in text.split("\n") if AMOUNT_RE.search(ln))


def rows_with_amount(page, tables) -> int:
    n = 0
    for t in tables:
        for row in t.rows:
            blob = " ".join(
                (page.crop(c, strict=False).extract_text() or "") if c else ""
                for c in row.cells
            )
            if AMOUNT_RE.search(blob):
                n += 1
    return n


def row_integrity(page, tables) -> Optional[float]:
    n_print = printed_amount_lines(page)
    if not n_print:
        return None
    return rows_with_amount(page, tables) / n_print


# ---------------------------------------------------------- candidate grids

def explicit_horizontal_from_baselines(page) -> List[float]:
    """Word baselines as horizontal separators, for tables printed without
    per-row ruling lines.

    Very close baselines (same printed line, different glyph heights) are
    merged first, otherwise every superscript would create a row boundary.
    """
    words = page.extract_words()
    if not words:
        return []
    ys = sorted({round(w["bottom"], 1) for w in words})
    merged: List[float] = []
    for y in ys:
        if not merged or y - merged[-1] > 2.0:
            merged.append(y)
    return merged


def candidates(page, allow_derived: bool):
    out = [("lines", LINES_SETTINGS), ("text", TEXT_SETTINGS), ("mixed", MIXED_SETTINGS)]
    if allow_derived:
        hs = explicit_horizontal_from_baselines(page)
        if hs:
            out.append(("derived", {
                "vertical_strategy": "text",
                "horizontal_strategy": "explicit",
                "explicit_horizontal_lines": hs,
                "snap_tolerance": 3,
                "join_tolerance": 3,
                "edge_min_length": 3,
            }))
    return out


def select(page, method) -> Tuple[List[Any], str, int, Dict[str, Any]]:
    truth = amount_set(page.extract_text())
    if method == "inherited":
        tables = find_lines(page)
        return tables, "lines", 1, {
            "coverage": round(coverage(page, tables, truth), 4),
            "integrity": (round(row_integrity(page, tables), 3)
                          if row_integrity(page, tables) is not None else None),
        }

    # Unconditional character alignment: the naive fallback. It must not be
    # routed through the gate loop, or it would quietly become the adaptive
    # condition and the comparison in the paper would lose its middle term.
    if method == "text-only":
        tables = page.find_tables(table_settings=TEXT_SETTINGS)
        integ = row_integrity(page, tables)
        return tables, "text", 1, {
            "coverage": round(coverage(page, tables, truth), 4),
            "integrity": round(integ, 3) if integ is not None else None,
        }

    allow_derived = method == "adaptive+derived"
    fallback = None
    evaluated = 0
    for name, settings in candidates(page, allow_derived):
        evaluated += 1
        try:
            tables = page.find_tables(table_settings=settings)
        except Exception:
            continue
        if not tables:
            continue
        cov = coverage(page, tables, truth)
        integ = row_integrity(page, tables)
        stats = {"coverage": round(cov, 4),
                 "integrity": round(integ, 3) if integ is not None else None}
        ok_cov = cov >= COVERAGE_GATE
        ok_int = integ is not None and INTEGRITY_LOW <= integ <= INTEGRITY_HIGH
        if ok_cov and ok_int:
            return tables, name, evaluated, stats
        if fallback is None and ok_cov:
            fallback = (tables, name, stats)
    if fallback:
        return fallback[0], fallback[1], evaluated, fallback[2]
    tables = find_lines(page)
    return tables, "lines", evaluated, {
        "coverage": round(coverage(page, tables, truth), 4),
        "integrity": None,
    }


def run_page(page, method):
    truth = amount_set(page.extract_text())
    tables, strategy, n_eval, stats = select(page, method)
    n_print = printed_amount_lines(page)
    n_rows = rows_with_amount(page, tables)
    return {
        "strategy_used": strategy,
        "strategies_evaluated": n_eval,
        "amounts_in_text": len(truth),
        "coverage": round(coverage(page, tables, truth), 4),
        "n_fragments": len(tables),
        "max_cols": max((len(t.rows[0].cells) for t in tables if t.rows), default=0),
        "printed_amount_lines": n_print,
        "rows_with_amount": n_rows,
        "row_integrity": round(n_rows / n_print, 3) if n_print else None,
    }


def summarise(pages: List[Dict[str, Any]]) -> Dict[str, Any]:
    cov = [p["coverage"] for p in pages]
    ints = [p["row_integrity"] for p in pages if p["row_integrity"] is not None]
    return {
        "coverage_mean": round(sum(cov) / len(cov), 4) if cov else None,
        "coverage_min": round(min(cov), 4) if cov else None,
        "pages_below_half": sum(1 for c in cov if c < 0.5),
        "row_integrity_mean": round(sum(ints) / len(ints), 3) if ints else None,
        "row_integrity_min": round(min(ints), 3) if ints else None,
        "row_integrity_max": round(max(ints), 3) if ints else None,
        "pages_inflated": sum(1 for i in ints if i > INTEGRITY_HIGH),
        "pages_collapsed": sum(1 for i in ints if i < INTEGRITY_LOW),
        "total_fragments": sum(p["n_fragments"] for p in pages),
        "max_cols": max((p["max_cols"] for p in pages), default=0),
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus", default="corpus")
    ap.add_argument("--out", default="results")
    args = ap.parse_args(argv)

    os.makedirs(args.out, exist_ok=True)
    report = {
        "coverage_gate": COVERAGE_GATE,
        "integrity_window": [INTEGRITY_LOW, INTEGRITY_HIGH],
        "settings": {"lines": LINES_SETTINGS, "text": TEXT_SETTINGS,
                     "mixed": MIXED_SETTINGS},
        "methods": list(METHODS),
        "reports": [],
    }

    for label, fname, pages in REGIONS:
        path = os.path.join(args.corpus, fname)
        entry: Dict[str, Any] = {"label": label, "file": fname, "pages": pages,
                                 "missing": not os.path.isfile(path), "methods": {}}
        if not entry["missing"]:
            with pdfplumber.open(path) as pdf:
                entry["n_pdf_pages"] = len(pdf.pages)
                for method in METHODS:
                    rows = []
                    for p in pages:
                        if p - 1 < len(pdf.pages):
                            rows.append({"page": p, **run_page(pdf.pages[p - 1], method)})
                    entry["methods"][method] = {"pages": rows, **summarise(rows)}
        report["reports"].append(entry)

    dest = os.path.join(args.out, "benchmark.json")

    missing = [r["label"] for r in report["reports"] if r["missing"]]
    if missing:
        # Do not overwrite the committed results with a partial run. A missing
        # held-out report would silently drop rows from benchmark.json and any
        # number derived from it. Write the partial run to a separate name and
        # fail, so a caller cannot mistake it for the real result.
        partial = os.path.join(args.out, "benchmark_partial.json")
        with open(partial, "w", encoding="utf-8") as fh:
            json.dump(report, fh, ensure_ascii=False, indent=2)
        print(f"ERROR: {len(missing)} report(s) missing from {args.corpus}/:")
        for name in missing:
            print(f"  - {name}")
        print("Download them first; see experiment/corpus/README.md.")
        print(f"Partial output written to {partial}, NOT to {dest}.")
        return 2

    with open(dest, "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=2)

    print(f"{'report':26s} {'method':17s} {'cov':>5s} {'min':>5s} "
          f"{'integ':>6s} {'lo':>5s} {'hi':>5s} {'cols':>4s} {'frag':>4s}")
    for r in report["reports"]:
        if r["missing"]:
            print(f"{r['label']:26s} MISSING")
            continue
        for m in METHODS:
            s = r["methods"][m]
            print(f"{r['label']:26s} {m:17s} {s['coverage_mean']:5.3f} "
                  f"{s['coverage_min']:5.3f} {s['row_integrity_mean']:6.2f} "
                  f"{s['row_integrity_min']:5.2f} {s['row_integrity_max']:5.2f} "
                  f"{s['max_cols']:4d} {s['total_fragments']:4d}")
    print(f"\nwritten: {dest}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
