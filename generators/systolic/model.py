"""Cycle-accurate Python model of the weight-stationary array, and the GEMM schedule both it and the RTL follow."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np


@dataclass
class WSModel:
    rows: int
    cols: int
    a: np.ndarray = field(init=False)
    w: np.ndarray = field(init=False)
    psum: np.ndarray = field(init=False)

    def __post_init__(self):
        self.a = np.zeros((self.rows, self.cols), dtype=np.int64)
        self.w = np.zeros_like(self.a)
        self.psum = np.zeros_like(self.a)

    def step(self, load: bool, en: bool, a_west, w_north) -> np.ndarray:
        """One clock edge. Returns psum_south after the edge."""
        R, C = self.rows, self.cols
        w_old = self.w  # every register updates on the same edge: compute uses the weights held before it
        if load:
            self.w = np.vstack([np.asarray(w_north, dtype=np.int64)[None, :], self.w[:-1]])
        if en:
            a_in = np.hstack([np.asarray(a_west, dtype=np.int64)[:, None], self.a[:, :-1]])
            psum_in = np.vstack([np.zeros((1, C), dtype=np.int64), self.psum[:-1]])
            self.psum = psum_in + a_in * w_old
            self.a = a_in
        return self.psum[R - 1].copy()


@dataclass
class Cycle:
    load: bool
    en: bool
    a_west: list[int]
    w_north: list[int]
    capture: list[tuple[int, int]]  # (m, n) pairs whose result is on psum_south[n] after this edge


def gemm_schedule(A: np.ndarray, Wt: np.ndarray, rows: int, cols: int) -> list[Cycle]:
    """Cycles to compute A (M x K) @ Wt (K x N) with K <= rows, N <= cols."""
    M, K = A.shape
    K2, N = Wt.shape
    if K != K2 or K > rows or N > cols:
        raise ValueError(f"GEMM {M}x{K} @ {K2}x{N} does not fit a {rows}x{cols} array in one tile")
    Wp = np.zeros((rows, cols), dtype=np.int64)
    Wp[:K, :N] = Wt
    sched = [Cycle(True, False, [0] * rows, [int(x) for x in Wp[rows - 1 - t]], []) for t in range(rows)]
    for t in range(M + rows + cols - 2):
        a_west = [int(A[t - k, k]) if 0 <= t - k < M and k < K else 0 for k in range(rows)]
        cap = [(t - (rows - 1) - n, n) for n in range(N) if 0 <= t - (rows - 1) - n < M]
        sched.append(Cycle(False, True, a_west, [0] * cols, cap))
    return sched


def run(step, A: np.ndarray, Wt: np.ndarray, rows: int, cols: int) -> tuple[np.ndarray, int]:
    """Drive `step(load, en, a_west, w_north) -> psum_south` through the schedule; return (C, cycles)."""
    sched = gemm_schedule(A, Wt, rows, cols)
    out = np.zeros((A.shape[0], Wt.shape[1]), dtype=np.int64)
    for cyc in sched:
        south = step(cyc.load, cyc.en, cyc.a_west, cyc.w_north)
        for m, n in cyc.capture:
            out[m, n] = south[n]
    return out, len(sched)


def cycles(M: int, rows: int, cols: int) -> int:
    """Cycles for one tile: `rows` to load weights, then M + rows + cols - 2 to stream and drain."""
    return rows + M + rows + cols - 2
