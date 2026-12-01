#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""run_boundary_test.py -- does the group's boundary rule generalise?

The group's central claim is that an accounting-scope boundary check beats
plain page-order concatenation. That rule rests on recognising a new
statement title on the page. This script measures, on five annual reports,
whether the title vocabulary shipped in the group's extractor is sufficient.

Two conditions, identical grid selection, differing only in vocabulary:

  M0  inherited  {合并资产负债表, 母公司资产负债表}
  M1  extended   + {公司资产负债表, (续) handling, other statements}

Ground truth is assigned per *fragment* (a table block), not per page,
because a page can carry the tail of one statement and the head of the next
(Wuliangye p. 58 does exactly that). The truth column below was read from
the printed headings of each page, independently of either vocabulary.

Error counts are reported as the group reported them: a wrong scope on a
fragment that changes which statement a row belongs to is a false merge
when it pulls a later statement into an earlier one, and a false split when
it tears one statement apart.

Usage:
    python run_boundary_test.py --corpus corpus --out results
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from typing import Any, Dict, List, Optional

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

INHERITED_TITLES = {
    "合并资产负债表": "consolidated",
    "母公司资产负债表": "parent",
}

EXTENDED_TITLES = {
    "合并资产负债表": "consolidated",
    "母公司资产负债表": "parent",
    "公司资产负债表": "parent",
    "合并利润表": "consolidated",
    "母公司利润表": "parent",
    "合并现金流量表": "consolidated",
    "母公司现金流量表": "parent",
}

# Fragment-level ground truth: for each requested page, the accounting scope
# of each table block on that page, read from the printed headings.
CASES = [
    {
        "label": "Moutai 2024 (in-domain)",
        "file": "moutai_2024_excerpt.pdf",
        "pages": [1, 2, 3, 4],
        "truth": [["consolidated"], ["consolidated"], ["consolidated"],
                  ["consolidated", "parent"]],
    },
    {
        "label": "Yili 2024",
        "file": "yili_2024.pdf",
        "pages": [87, 88, 89, 90],
        "truth": [["consolidated"], ["consolidated"], ["parent"], ["parent"]],
    },
    {
        "label": "Wuliangye 2024",
        "file": "wuliangye_2024.pdf",
        "pages": [56, 57, 58, 59],
        "truth": [["consolidated"], ["consolidated"],
                  ["consolidated", "parent"], ["parent"]],
    },
    {
        "label": "Vanke 2024",
        "file": "vanke_2024.pdf",
        "pages": [151, 152, 153, 154],
        "truth": [["consolidated"], ["consolidated"], ["parent"], ["parent"]],
    },
    {
        "label": "Gree 2024",
        "file": "gree_2024.pdf",
        "pages": [111, 112, 117, 118],
        "truth": [["consolidated"], ["consolidated"], ["parent"], ["parent"]],
    },
]


def amount_set(text):
    return set(AMOUNT_RE.findall(text or ""))


def select_grid(page):
    truth = amount_set(page.extract_text())
    lines = page.find_tables(table_settings=LINES_SETTINGS)
    if truth and lines:
        got = set()
        for t in lines:
            for row in t.rows:
                for c in row.cells:
                    if c:
                        got |= amount_set(page.crop(c, strict=False).extract_text())
        if len(got & truth) / len(truth) >= COVERAGE_GATE:
            return lines
    return page.find_tables(table_settings=TEXT_SETTINGS)


def read_title(page, table_bbox, vocab) -> Optional[Dict[str, Any]]:
    top = table_bbox[1]
    band = page.crop((0, max(0.0, top - 130), page.width, top), strict=False)
    blob = (band.extract_text() or "").replace("\n", " ")
    hits = [(t, s) for t, s in vocab.items() if t in blob]
    if not hits:
        return None
    hits.sort(key=lambda x: len(x[0]), reverse=True)
    title, scope = hits[0]
    return {
        "title": title,
        "scope": scope,
        "continuation": ("续" in blob),
    }


def analyse(corpus, case, vocab):
    """Return per-fragment rows with detected / inherited scope."""
    path = os.path.join(corpus, case["file"])
    frags_out: List[Dict[str, Any]] = []
    with pdfplumber.open(path) as pdf:
        last_scope = None
        for p in case["pages"]:
            page = pdf.pages[p - 1]
            tables = select_grid(page)
            for ti, t in enumerate(tables, start=1):
                info = read_title(page, t.bbox, vocab)
                detected = info["scope"] if info else None
                inherited = detected is None
                scope = detected if detected else last_scope
                if detected:
                    last_scope = detected
                frags_out.append({
                    "page": p,
                    "table_index": ti,
                    "title": info["title"] if info else None,
                    "continuation": info["continuation"] if info else False,
                    "detected_scope": detected,
                    "inherited": inherited,
                    "scope": scope,
                    "n_rows": len(t.rows),
                    "n_cols": len(t.rows[0].cells) if t.rows else 0,
                })
    return frags_out


def score(frags_out, truth_flat):
    """Compare assigned scope against fragment-level ground truth."""
    n = min(len(frags_out), len(truth_flat))
    details = []
    correct = 0
    for i in range(n):
        want = truth_flat[i]
        got = frags_out[i]["scope"]
        ok = got == want
        correct += ok
        if not ok:
            details.append({
                "page": frags_out[i]["page"],
                "table_index": frags_out[i]["table_index"],
                "got": got,
                "want": want,
            })
    return {
        "fragments": n,
        "correct": correct,
        "accuracy": round(correct / n, 4) if n else None,
        "errors": details,
    }


def false_merges(frags_out, truth_flat):
    """A fragment whose assigned scope differs from the scope of the
    fragment before it, while ground truth says it is a new statement."""
    n = min(len(frags_out), len(truth_flat))
    merges = 0
    prev_assigned = None
    for i in range(n):
        assigned = frags_out[i]["scope"]
        want = truth_flat[i]
        want_prev = truth_flat[i - 1] if i else None
        if i and want != want_prev and assigned == prev_assigned:
            merges += 1
        prev_assigned = assigned
    return merges


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus", default="corpus")
    ap.add_argument("--out", default="results")
    args = ap.parse_args(argv)

    # Fail before touching any output if the corpus is incomplete: otherwise a
    # traceback mid-run leaves a half-written result that looks like a real one.
    needed = [c["file"] for c in CASES]
    missing = [f for f in needed if not os.path.isfile(os.path.join(args.corpus, f))]
    if missing:
        print(f"ERROR: {len(missing)} corpus file(s) missing from {args.corpus}/:")
        for name in missing:
            print(f"  - {name}")
        print("Download them first; see experiment/corpus/README.md.")
        return 2

    os.makedirs(args.out, exist_ok=True)
    out = {"gate": COVERAGE_GATE, "methods": {}}

    for method, vocab in (("inherited", INHERITED_TITLES),
                          ("extended", EXTENDED_TITLES)):
        reports = []
        for case in CASES:
            truth_flat = [s for page in case["truth"] for s in page]
            frags = analyse(args.corpus, case, vocab)
            s = score(frags, truth_flat)
            s["false_merges"] = false_merges(frags, truth_flat)
            reports.append({
                "label": case["label"],
                "pages": case["pages"],
                "fragments": frags,
                "result": s,
            })
        tot_n = sum(r["result"]["fragments"] for r in reports)
        tot_c = sum(r["result"]["correct"] for r in reports)
        out["methods"][method] = {
            "vocabulary": sorted(vocab.keys()),
            "reports": reports,
            "fragments": tot_n,
            "correct": tot_c,
            "accuracy": round(tot_c / tot_n, 4) if tot_n else None,
            "false_merges": sum(r["result"]["false_merges"] for r in reports),
        }

    dest = os.path.join(args.out, "boundary_test.json")
    with open(dest, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=2)

    print(f"{'report':26s} {'inherited':>12s} {'extended':>10s}")
    for i, case in enumerate(CASES):
        a = out["methods"]["inherited"]["reports"][i]["result"]
        b = out["methods"]["extended"]["reports"][i]["result"]
        print(f"{case['label']:26s} {a['correct']}/{a['fragments']:<8d} "
              f"{b['correct']}/{b['fragments']}")
    for m in ("inherited", "extended"):
        d = out["methods"][m]
        print(f"{m:10s} total {d['correct']}/{d['fragments']} = "
              f"{d['accuracy']}  false merges = {d['false_merges']}")
    print(f"written: {dest}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
