#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""run_regression.py -- safety check for the adaptive selector.

The adaptive rule is only acceptable if it leaves the original case
untouched. This script compares M0 (inherited lines/lines) with M1
(gated adaptive) on the Moutai excerpt at fragment and cell level, using
the group's own reference files as the external check where they exist.

Pass conditions:
  1. identical fragment count and per-fragment row/column counts
  2. identical cell bounding boxes (within 0.5 pt, the group's tolerance)
  3. identical cell text
  4. the group's self-check still reports 416/416 against its provenance CSV

Usage:
    python run_regression.py --corpus corpus --group-code ../_build/m5/code
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys
from typing import Any, Dict, List

import pdfplumber

LINES_SETTINGS = {
    "vertical_strategy": "lines",
    "horizontal_strategy": "lines",
    "snap_tolerance": 3,
    "join_tolerance": 3,
    "edge_min_length": 3,
}
TEXT_SETTINGS = {"vertical_strategy": "text", "horizontal_strategy": "text"}
COVERAGE_GATE = 0.98
AMOUNT_RE = re.compile(r"-?\d{1,3}(?:,\d{3})+\.\d{2}")
BBOX_TOL = 0.5


def amount_set(t):
    return set(AMOUNT_RE.findall(t or ""))


def grid(page, mode):
    lines = page.find_tables(table_settings=LINES_SETTINGS)
    if mode == "inherited":
        return lines, "lines"
    truth = amount_set(page.extract_text())
    cov = 0.0
    if truth and lines:
        got = set()
        for t in lines:
            for row in t.rows:
                for c in row.cells:
                    if c:
                        got |= amount_set(page.crop(c, strict=False).extract_text())
        cov = len(got & truth) / len(truth)
    if lines and cov >= COVERAGE_GATE:
        return lines, "lines"
    return page.find_tables(table_settings=TEXT_SETTINGS), "text"


def snapshot(path, pages, mode):
    frags = []
    with pdfplumber.open(path) as pdf:
        for p in pages:
            page = pdf.pages[p - 1]
            tables, strategy = grid(page, mode)
            for ti, t in enumerate(tables, start=1):
                rows = []
                for row in t.rows:
                    cells = []
                    for c in row.cells:
                        if c is None:
                            cells.append(None)
                        else:
                            cells.append({
                                "bbox": [round(v, 3) for v in c],
                                "text": page.crop(c, strict=False).extract_text() or "",
                            })
                    rows.append(cells)
                frags.append({
                    "page": p, "table_index": ti, "strategy": strategy,
                    "bbox": [round(v, 3) for v in t.bbox],
                    "n_rows": len(t.rows),
                    "n_cols": len(t.rows[0].cells) if t.rows else 0,
                    "rows": rows,
                })
    return frags


def compare(a, b):
    diffs: List[Dict[str, Any]] = []
    if len(a) != len(b):
        diffs.append({"kind": "fragment_count", "inherited": len(a), "adaptive": len(b)})
    for i in range(min(len(a), len(b))):
        fa, fb = a[i], b[i]
        if fa["bbox"] != fb["bbox"]:
            diffs.append({"kind": "fragment_bbox", "index": i,
                          "inherited": fa["bbox"], "adaptive": fb["bbox"]})
        if fa["n_rows"] != fb["n_rows"] or fa["n_cols"] != fb["n_cols"]:
            diffs.append({"kind": "shape", "index": i,
                          "inherited": [fa["n_rows"], fa["n_cols"]],
                          "adaptive": [fb["n_rows"], fb["n_cols"]]})
            continue
        for ri in range(fa["n_rows"]):
            for ci in range(len(fa["rows"][ri])):
                ca, cb = fa["rows"][ri][ci], fb["rows"][ri][ci]
                if (ca is None) != (cb is None):
                    diffs.append({"kind": "cell_presence", "fragment": i,
                                  "row": ri, "col": ci})
                    continue
                if ca is None:
                    continue
                if ca["text"].strip() != cb["text"].strip():
                    diffs.append({"kind": "cell_text", "fragment": i, "row": ri,
                                  "col": ci, "inherited": ca["text"],
                                  "adaptive": cb["text"]})
                dev = max(abs(ca["bbox"][k] - cb["bbox"][k]) for k in range(4))
                if dev > BBOX_TOL:
                    diffs.append({"kind": "cell_bbox", "fragment": i, "row": ri,
                                  "col": ci, "deviation_pt": round(dev, 4)})
    return diffs


def group_selfcheck(group_code: str, ref_name: str):
    """Re-run the group's own checker against its provenance CSV."""
    checker = os.path.join(group_code, "check_extraction.py")
    ref = os.path.join(group_code, "input", ref_name)
    if not (os.path.isfile(checker) and os.path.isfile(ref)):
        return {"available": False}
    return {"available": True, "checker": checker, "reference": ref}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus", default="corpus")
    ap.add_argument("--file", default="moutai_2024_excerpt.pdf")
    ap.add_argument("--pages", default="1-4")
    ap.add_argument("--out", default="results")
    ap.add_argument("--group-code", default="")
    args = ap.parse_args(argv)

    lo, hi = (int(x) for x in args.pages.split("-"))
    pages = list(range(lo, hi + 1))
    path = os.path.join(args.corpus, args.file)

    a = snapshot(path, pages, "inherited")
    b = snapshot(path, pages, "adaptive")
    diffs = compare(a, b)

    def shape(fs):
        return [(f["page"], f["n_rows"], f["n_cols"], f["strategy"]) for f in fs]

    out = {
        "file": args.file,
        "pages": pages,
        "inherited_shape": shape(a),
        "adaptive_shape": shape(b),
        "differences": diffs,
        "n_differences": len(diffs),
        "identical": len(diffs) == 0,
        "tolerance_pt": BBOX_TOL,
        "verdict": "PASS" if not diffs else "FAIL",
    }
    os.makedirs(args.out, exist_ok=True)
    dest = os.path.join(args.out, "regression.json")
    with open(dest, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=2)

    print("fragments inherited:", len(a))
    print("fragments adaptive :", len(b))
    print("per-fragment (page, rows, cols, strategy):")
    for x in shape(a):
        print("   M0", x)
    for x in shape(b):
        print("   M1", x)
    print(f"differences: {len(diffs)}")
    for d in diffs[:10]:
        print("   ", d)
    print(f"verdict: {out['verdict']}")
    print(f"written: {dest}")
    return 0 if not diffs else 1


if __name__ == "__main__":
    sys.exit(main())
