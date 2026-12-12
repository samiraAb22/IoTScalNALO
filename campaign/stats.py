#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
IoTScal-NALO - paired statistics of Section 'Protocol and Statistics'.

Because all approaches receive the same arrivals for a given repetition, two
approaches are compared through their paired difference
delta_k = m_k^A - m_k^B, reported as the mean with its 95% confidence interval
(Eq. 10) and the p-value of the paired t-test.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional, Sequence

import numpy as np
import pandas as pd
from scipy import stats


@dataclass
class Paired:
    a: str
    b: str
    metric: str
    n: int
    mean_a: float
    mean_b: float
    diff: float
    ci_low: float
    ci_high: float
    p_value: float

    @property
    def significant(self) -> bool:
        return self.p_value < 0.05

    def text(self, unit: str = "") -> str:
        star = "*" if self.significant else "ns"
        return (f"{self.diff:+.2f}{unit} [{self.ci_low:+.2f}, {self.ci_high:+.2f}] "
                f"(p={self.p_value:.4f} {star}, n={self.n})")


def mean_ci(values: Sequence[float], conf: float = 0.95):
    v = np.asarray([x for x in values if x is not None and np.isfinite(x)], dtype=float)
    if v.size == 0:
        return float("nan"), float("nan"), float("nan")
    m = float(v.mean())
    if v.size < 2:
        return m, m, m
    half = float(stats.t.ppf(0.5 + conf / 2, v.size - 1) * v.std(ddof=1) / np.sqrt(v.size))
    return m, m - half, m + half


def fmt_ci(values: Sequence[float], digits: int = 1) -> str:
    m, lo, hi = mean_ci(values)
    if not np.isfinite(m):
        return "-"
    return f"{m:.{digits}f} ± {max(0.0, (hi - lo) / 2):.{digits}f}"


def paired(df: pd.DataFrame, metric: str, a: str, b: str,
           keys: Optional[List[str]] = None, pair_on: str = "seed",
           approach_col: str = "approach") -> Optional[Paired]:
    """Compare approach `a` with approach `b` on `metric`, repetition by repetition."""
    keys = keys or []
    sub = df[df[approach_col].isin([a, b])]
    if sub.empty or metric not in sub.columns:
        return None
    idx = keys + [pair_on]
    # several runs can share the same key (for instance several delays); they are
    # averaged first so that each repetition appears once on both sides
    pa = sub[sub[approach_col] == a].groupby(idx)[metric].mean()
    pb = sub[sub[approach_col] == b].groupby(idx)[metric].mean()
    common = pa.index.intersection(pb.index)
    if len(common) < 2:
        return None
    va = pa.loc[common].astype(float).values
    vb = pb.loc[common].astype(float).values
    ok = np.isfinite(va) & np.isfinite(vb)
    va, vb = va[ok], vb[ok]
    if va.size < 2:
        return None
    d = va - vb
    m, lo, hi = mean_ci(d)
    t, p = stats.ttest_rel(va, vb)
    return Paired(a=a, b=b, metric=metric, n=int(va.size),
                  mean_a=float(va.mean()), mean_b=float(vb.mean()),
                  diff=m, ci_low=lo, ci_high=hi, p_value=float(p))


def table(df: pd.DataFrame, metric: str, rows: str, cols: str,
          digits: int = 1) -> pd.DataFrame:
    """Mean ± half the 95% interval, as the result tables of the paper print it."""
    out = {}
    for col_val, g in df.groupby(cols):
        out[col_val] = {row_val: fmt_ci(gg[metric].values, digits)
                        for row_val, gg in g.groupby(rows)}
    return pd.DataFrame(out)


def numeric_table(df: pd.DataFrame, metric: str, rows: str, cols: str) -> pd.DataFrame:
    return df.pivot_table(index=rows, columns=cols, values=metric, aggfunc="mean")
