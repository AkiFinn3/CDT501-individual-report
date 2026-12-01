# Yu Dejiang · 3230424 · CDT501 Individual Final Paper

Cross-Report Robustness of a Cross-Page Financial Table Extractor:
Two Reference-Free Gates for Grid Selection

Code, results and figures: **https://github.com/AkiFinn3/CDT501-individual-report**

---

## 1. What to submit on Moodle

| File | Role |
|---|---|
| `YuDejiang_3230424_CrossPagePDFTableExtraction.pdf` | The paper, 7 pages excluding references (limit is 10). Submit this one. |
| `YuDejiang_3230424_CrossPagePDFTableExtraction.docx` | Same document in Word, if a DOCX is preferred. |

Both were generated from the same source; the PDF was exported from the DOCX
with LibreOffice, so the page count is the real layout, not an estimate.

The paper points to the GitHub repository above as the location of the code,
so the link in Section 1 of the paper resolves to this material.

---

## 2. What else is in this folder, and why

`experiment/` holds the code and the raw output behind every number in the
paper. Nothing in the tables or figures was typed in by hand: each value is
read from a JSON file in `experiment/results/`, and the JSON files are written
by the five scripts below.

The document builder is not included, because it needs the lecturer's
template file to run. The paper itself is in the folder as DOCX and PDF.

```
experiment/
├── lib_extract.py             shared grid-selection rule (both gates)
├── run_benchmark.py           M0 / M0b / M1 / M2 on 5 reports -> results/benchmark.json
├── run_boundary_test.py       title vocabulary test     -> results/boundary_test.json
├── run_cost_and_identity.py   timing + accounting identity
├── run_regression.py          in-domain safety check   -> results/regression.json
├── make_figures.py            Figures 1 and 2
├── corpus/                    annual report PDFs (see corpus/README.md)
├── results/                   measured output, JSON
└── figures/                   the two figures used in the paper
```

### Corpus note

`corpus/moutai_2024_excerpt.pdf` is included, so `run_regression.py` runs in a
fresh clone with no download. The other four annual reports are public CNINFO
filings and are excluded to keep the repository small (23 MB together).
`corpus/README.md` lists their download URLs and SHA-256.

---

## 3. Reproduce

```bash
git clone https://github.com/AkiFinn3/CDT501-individual-report.git
cd CDT501-individual-report

# The four held-out reports are not in the repo; fetch them first.
# See experiment/corpus/README.md for the URLs and SHA-256.
# run_regression.py needs only the included Moutai excerpt.

python3 -m venv .venv
.venv/bin/pip install pdfplumber==0.11.10 python-docx matplotlib

cd experiment
../.venv/bin/python run_regression.py        --corpus corpus --out results
../.venv/bin/python run_benchmark.py         --corpus corpus --out results
../.venv/bin/python run_boundary_test.py     --corpus corpus --out results
../.venv/bin/python run_cost_and_identity.py --corpus corpus --out results --repeats 5
MPLCONFIGDIR=/tmp/mplcfg ../.venv/bin/python make_figures.py --results results --out figures
```

Expected terminal output for `run_benchmark.py`:

```
report                     method              cov   min  integ    lo    hi cols frag
Moutai 2024 (in-domain)    inherited         1.000 1.000   1.00  1.00  1.00    4    5
Moutai 2024 (in-domain)    text-only         0.750 0.000   1.98  0.00  2.89    4    5
Moutai 2024 (in-domain)    adaptive          1.000 1.000   1.00  1.00  1.00    4    5
...
Vanke 2024                 inherited         0.513 0.490   0.92  0.83  0.97    2    4
Vanke 2024                 text-only         1.000 1.000   2.00  2.00  2.00    4    4
Vanke 2024                 adaptive          1.000 1.000   1.00  1.00  1.00    4    4
Gree 2024                  inherited         0.496 0.484   0.04  0.03  0.04    2    4
Gree 2024                  text-only         1.000 1.000   1.69  1.00  1.97    4    4
Gree 2024                  adaptive          1.000 1.000   1.69  1.00  1.97    4    4
```

`text-only` (M0b) is the naive fallback and is reported because it is the
condition that shows why amount coverage alone is not a sufficient gate: it
captures every amount on Vanke and Gree while doubling every row on all five
reports.

`run_regression.py` must print `differences: 0` and `verdict: PASS`. That is
the check that the repair did not damage the group's validated case. It needs
only `corpus/moutai_2024_excerpt.pdf`, which is in the repository, so it runs
in a fresh clone with no download.

If a corpus file is missing, `run_benchmark.py`, `run_boundary_test.py` and
`run_cost_and_identity.py` exit with status **2** before writing anything, and
list the missing filenames. `run_benchmark.py` writes its partial run to
`benchmark_partial.json` rather than overwriting `benchmark.json`, so a
half-finished run can never be mistaken for the committed result.

---

## 4. Environment used

Python 3.12 · pdfplumber 0.11.10 · pdfminer.six 20260107 ·
matplotlib 3.11.2 · python-docx 1.2.0 · macOS arm64.

The group's original work recorded Python 3.14.7 and pdfplumber 0.11.10; the
extraction behaviour relevant to this study is reproduced exactly with the
versions above, which I verified by regenerating the group's own
5 fragments / 137 rows / 548 cells before running any new experiment.

---

## 5. Source of the corpus

All five PDFs are public annual reports downloaded from CNINFO
(`static.cninfo.com.cn`). SHA-256:

| File | In repo | SHA-256 |
|---|---|---|
| `moutai_2024_excerpt.pdf` | yes | `3a4165eeb4352431eb92166424dd1fa012362c2f7f7d25ebaee154a2e3d0c58d` |
| `yili_2024.pdf` | no | `a82a81e52f52da3cd1b7f38ded08625dc18e3d4522b15d3ef76bf921e54c1f43` |
| `wuliangye_2024.pdf` | no | `b737191a758994a35e9442d46847de771fe48b758feb9a7f35601def922435e7` |
| `vanke_2024.pdf` | no | `734370d32036c1a18716e42f2e96c0f6ffd8a48c1fe115ecda945a09eb416ac0` |
| `gree_2024.pdf` | no | `c7184706caf5f57c04a795990967cfc4f4253024e02f8bdaffe2b260df2c6006` |

The Moutai file is the 4-page excerpt supplied with the group's data package
(printed pp. 58-61 of the 2024 annual report), not a re-download. Download
URLs for the four excluded files are in `experiment/corpus/README.md`.

---

## 6. What is inherited and what is mine

Inherited from the group (cited in the paper as Huang et al., 2026):

- the extraction module and its coordinate convention
- the 130 pt title band and the statement-scope idea
- the Moutai reference CSVs used for the regression check

Mine:

- the five-report corpus and its selection criteria
- both metrics (amount coverage, row integrity) and their definitions
- the two-gate selection rule and its four candidate grids
- the fragment-level boundary test, the accounting-identity check, the
  cost measurement, and every value reported in the paper

---

## 7. Honest notes for the marker

- The repair is **partial**. Row structure on Gree remains wrong on two of
  four pages, and the accounting identity fails there for that reason. The
  paper reports this as a limitation rather than hiding it.
- The adaptive rule costs up to **28.7x** the baseline on pages that need
  repair. This is reported as the price of the fix, not as a win.
- The thresholds (0.98, 0.9, 1.3) were fixed before the held-out reports were
  scored, but they were chosen by inspection rather than derived from a
  distribution. The paper states this.
- Three measurement bugs were found and fixed during the work; the
  attribution section of the paper lists them, because they are the reason
  the reported numbers can be trusted.
- One further bug was found *after* the paper was first drafted: the
  `text-only` condition was accidentally routed through the adaptive gate
  loop, so it silently measured the adaptive condition and reported row
  integrity 1.00 on Vanke where the true value is 2.00. The paper's argument
  depends on that number, so the condition was given its own branch, every
  table and figure was regenerated, and the corrected value is what appears
  in the submitted PDF.
