#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""lib_extract.py -- shared extraction primitives for the individual study.

One implementation of the grid-selection rule, so that every script in this
folder measures the same thing.

Selection is decided per page, from the page alone, by two reference-free
gates. Their denominators are the page's own text layer, which pdfminer
produces before any table detection runs, so neither can be satisfied by
copying an answer.

  G1 amount coverage   share of the page's distinct amounts that appear
                       inside the candidate's grids. Fails when a grid
                       collapses columns, leaving half the amounts outside.
  G2 row integrity     rows carrying an amount / printed text lines carrying
                       an amount, required to fall in [0.9, 1.3]. Fails low
                       when ruling lines are mistaken for row separators and
                       the whole table becomes one row; fails high when
                       horizontal lines are dropped and each printed line is
                       split into several rows.

Candidate grids, tried in order:
  1. lines/lines                  ruling lines both ways (the group's setting)
  2. text/text                    character alignment both ways
  3. text vertical + lines horizontal
  4. text vertical + explicit horizontal from word baselines   (optional)

Both gates are needed. Coverage alone accepts a grid that keeps every amount
while doubling every row; row integrity alone accepts a grid that has the
right number of rows but only half the columns.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

import pdfplumber

AMOUNT_RE = re.compile(r"-?\d{1,3}(?:,\d{3})+\.\d{2}")

LINES_SETTINGS = {
    "vertical_strategy": "lines",
    "horizontal_strategy": "lines",
    "snap_tolerance": 3,
    "join_tolerance": 3,
    "edge_min_length": 3,
}
TEXT_SETTINGS = {"vertical_strategy": "text", "horizontal_strategy": "text"}
MIXED_SETTINGS = {
    "vertical_strategy": "text",
    "horizontal_strategy": "lines",
    "snap_tolerance": 3,
    "join_tolerance": 3,
    "edge_min_length": 3,
}

COVERAGE_GATE = 0.98
INTEGRITY_LOW = 0.9
INTEGRITY_HIGH = 1.3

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


def amount_set(text: Optional[str]) -> set:
    return set(AMOUNT_RE.findall(text or ""))


def table_region_text(page, table) -> str:
    try:
        return page.crop(tuple(table.bbox), strict=False).extract_text() or ""
    except Exception:
        return ""


def coverage(page, tables, truth: set) -> float:
    if not truth:
        return 0.0
    got = set()
    for t in tables:
        got |= amount_set(table_region_text(page, t))
    return len(got & truth) / len(truth)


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


def explicit_horizontal_from_baselines(page) -> List[float]:
    """Word baselines as horizontal separators, for tables printed without
    per-row ruling lines. Baselines within 2 pt are merged first, otherwise
    every superscript would create a row boundary."""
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


def find_lines(page):
    return page.find_tables(table_settings=LINES_SETTINGS)


def select(page, method: str = "inherited") -> Tuple[List[Any], str, int, Dict[str, Any]]:
    """Return (tables, strategy_name, candidates_evaluated, stats).

    method 'inherited'      lines/lines unconditionally, as the group shipped
    method 'text-only'      text/text unconditionally, the naive fallback
    method 'adaptive'       first candidate passing both gates
    method 'adaptive+derived' same, with the baselines candidate available
    """
    truth = amount_set(page.extract_text())

    if method == "inherited":
        tables = find_lines(page)
        integ = row_integrity(page, tables)
        return tables, "lines", 1, {
            "coverage": round(coverage(page, tables, truth), 4),
            "integrity": round(integ, 3) if integ is not None else None,
        }

    # Unconditional character alignment. Included as its own condition because
    # the paper argues that coverage alone would accept this output: it
    # recovers every column and still doubles the rows.
    if method == "text-only":
        tables = page.find_tables(table_settings=TEXT_SETTINGS)
        integ = row_integrity(page, tables)
        return tables, "text", 1, {
            "coverage": round(coverage(page, tables, truth), 4),
            "integrity": round(integ, 3) if integ is not None else None,
        }

    fallback = None
    evaluated = 0
    for name, settings in candidates(page, method == "adaptive+derived"):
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
    integ = row_integrity(page, tables)
    return tables, "lines", evaluated, {
        "coverage": round(coverage(page, tables, truth), 4),
        "integrity": round(integ, 3) if integ is not None else None,
    }


def choose_grid(page, mode: str = "inherited"):
    """Backward-compatible triples for the older scripts."""
    tables, strategy, evaluated, _ = select(page, mode)
    return tables, strategy, evaluated


def read_title(page, table_bbox, vocabulary: Dict[str, str]) -> Optional[Dict[str, Any]]:
    top = table_bbox[1]
    band = page.crop((0, max(0.0, top - 130), page.width, top), strict=False)
    blob = (band.extract_text() or "").replace("\n", " ")
    hits = [(t, s) for t, s in vocabulary.items() if t in blob]
    if not hits:
        return None
    hits.sort(key=lambda x: len(x[0]), reverse=True)
    title, scope = hits[0]
    return {"title": title, "scope": scope, "continuation": ("续" in blob)}


def read_unit(page, table_bbox) -> Optional[str]:
    top = table_bbox[1]
    band = page.crop((0, max(0.0, top - 130), page.width, top), strict=False)
    blob = (band.extract_text() or "").replace("\n", " ")
    m = re.search(r"(?<!编制)单位\s*[：:]\s*([^\s币]+)", blob)
    return m.group(1) if m else None


def header_row_index(page, table) -> Optional[int]:
    for ri, row in enumerate(table.rows[:3]):
        vals = [
            (page.crop(c, strict=False).extract_text() or "").strip() if c else ""
            for c in row.cells
        ]
        joined = " ".join(vals)
        if "项目" in joined and ("2024" in joined or "2023" in joined):
            return ri
    return None
