# Corpus: the five annual reports used in this study

`moutai_2024_excerpt.pdf` is included in the repository. It is the 4-page
excerpt supplied with the group's data package (printed pages 58-61 of the
2024 annual report), and it is the only file `run_regression.py` needs, so
the in-domain safety check reproduces with no download.

The other four are public annual reports, downloaded from CNINFO. They are
excluded from the repository to keep it small (23 MB together). Download each
one and save it under the filename in the first column; the filenames must
match exactly, because `run_benchmark.py` and `run_boundary_test.py` open
them by name.

| Save as | SHA-256 | Source |
|---|---|---|
| `yili_2024.pdf` | `a82a81e52f52da3cd1b7f38ded08625dc18e3d4522b15d3ef76bf921e54c1f43` | https://static.cninfo.com.cn/finalpage/2025-04-30/1223421123.PDF |
| `wuliangye_2024.pdf` | `b737191a758994a35e9442d46847de771fe48b758feb9a7f35601def922435e7` | https://static.cninfo.com.cn/finalpage/2025-04-26/1223311527.PDF |
| `vanke_2024.pdf` | `734370d32036c1a18716e42f2e96c0f6ffd8a48c1fe115ecda945a09eb416ac0` | https://static.cninfo.com.cn/finalpage/2025-04-01/1222974139.PDF |
| `gree_2024.pdf` | `c7184706caf5f57c04a795990967cfc4f4253024e02f8bdaffe2b260df2c6006` | https://static.cninfo.com.cn/finalpage/2025-04-28/1223330631.PDF |

Verify a download before using it:

```bash
shasum -a 256 yili_2024.pdf
```

The Moutai excerpt in this folder has:

```
3a4165eeb4352431eb92166424dd1fa012362c2f7f7d25ebaee154a2e3d0c58d
```

`run_regression.py` needs only `moutai_2024_excerpt.pdf` and will run in a
fresh clone. `run_benchmark.py`, `run_boundary_test.py` and
`run_cost_and_identity.py` cover all five reports and need all five files.
