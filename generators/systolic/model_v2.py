"""Cycle models of the accelerator v2 arrays (`v2.py`) and the GEMM schedules that drive both the models and the RTL.

The models update every register on the same clock edge from the values held before it, exactly as the RTL does,
so a schedule run through a model and through the simulated RTL must give the same results, cycle for cycle.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np


def _split(b: np.ndarray, width: int) -> tuple[np.ndarray, np.ndarray]:
    h = width // 2
    return b & ((1 << h) - 1), b >> h  # unsigned low half, signed (arithmetic) high half


class _Pipe:
    """The MAC pipeline of every PE: `push` takes this edge's operands and returns the product to accumulate now."""

    def __init__(self, shape, width: int, pipe: int):
        self.width, self.pipe = width, pipe
        self.p = np.zeros(shape, dtype=np.int64)
        self.lo = np.zeros(shape, dtype=np.int64)
        self.hi = np.zeros(shape, dtype=np.int64)

    def push(self, a: np.ndarray, b: np.ndarray) -> np.ndarray:
        if self.pipe == 0:
            return a * b
        out = self.p
        if self.pipe == 1:
            self.p = a * b
        else:
            blo, bhi = _split(b, self.width)
            self.p = self.lo + (self.hi << (self.width // 2))
            self.lo, self.hi = a * blo, a * bhi
        return out

    def clear(self) -> None:
        self.p[:] = 0
        self.lo[:] = 0
        self.hi[:] = 0


class WSModelV2:
    def __init__(self, rows: int, cols: int, width: int, pipe: int):
        self.R, self.C = rows, cols
        z = np.zeros((rows, cols), dtype=np.int64)
        self.a, self.w, self.psum = z.copy(), z.copy(), z.copy()
        self.pipe = _Pipe((rows, cols), width, pipe)

    def step(self, cyc: Cycle) -> np.ndarray:
        w_old = self.w
        if cyc.load:
            self.w = np.vstack([np.asarray(cyc.north, dtype=np.int64)[None, :], self.w[:-1]])
        if cyc.en:
            a_in = np.hstack([np.asarray(cyc.west, dtype=np.int64)[:, None], self.a[:, :-1]])
            psum_in = np.vstack([np.zeros((1, self.C), dtype=np.int64), self.psum[:-1]])
            self.psum = psum_in + self.pipe.push(a_in, w_old)
            self.a = a_in
        return self.psum[-1].copy()


class OSModelV2:
    def __init__(self, rows: int, cols: int, width: int, pipe: int):
        self.R, self.C = rows, cols
        z = np.zeros((rows, cols), dtype=np.int64)
        self.a, self.b, self.acc = z.copy(), z.copy(), z.copy()
        self.pipe = _Pipe((rows, cols), width, pipe)

    def step(self, cyc: Cycle) -> np.ndarray:
        if cyc.clr:
            self.a[:], self.b[:], self.acc[:] = 0, 0, 0
            self.pipe.clear()
        elif cyc.drain:
            self.acc = np.vstack([np.zeros((1, self.C), dtype=np.int64), self.acc[:-1]])
        elif cyc.en:
            a_in = np.hstack([np.asarray(cyc.west, dtype=np.int64)[:, None], self.a[:, :-1]])
            b_in = np.vstack([np.asarray(cyc.north, dtype=np.int64)[None, :], self.b[:-1]])
            self.acc = self.acc + self.pipe.push(a_in, b_in)
            self.a, self.b = a_in, b_in
        return self.acc[-1].copy()


def model(dataflow: str, rows: int, cols: int, width: int, pipe: int):
    return (WSModelV2 if dataflow == "ws" else OSModelV2)(rows, cols, width, pipe)


@dataclass
class Cycle:
    west: list[int]
    north: list[int]
    capture: list[tuple[int, int]]  # (m, n) whose result is on the south output[n] after this edge
    load: bool = False  # ws
    en: bool = False
    clr: bool = False  # os
    drain: bool = False  # os


def ws_schedule(A: np.ndarray, W: np.ndarray, rows: int, cols: int, pipe: int) -> list[Cycle]:
    """A (M x K) @ W (K x N), K <= rows, N <= cols: `rows` load cycles, then M + rows + cols - 2 + pipe streaming."""
    M, K = A.shape
    K2, N = W.shape
    if K != K2 or K > rows or N > cols:
        raise ValueError(f"GEMM {M}x{K} @ {K2}x{N} does not fit a {rows}x{cols} weight-stationary array")
    Wp = np.zeros((rows, cols), dtype=np.int64)
    Wp[:K, :N] = W
    sched = [Cycle([0] * rows, [int(x) for x in Wp[rows - 1 - t]], [], load=True) for t in range(rows)]
    for t in range(M + rows + cols - 2 + pipe):
        west = [int(A[t - k, k]) if 0 <= t - k < M and k < K else 0 for k in range(rows)]
        cap = [(t - pipe - (rows - 1) - n, n) for n in range(N) if 0 <= t - pipe - (rows - 1) - n < M]
        sched.append(Cycle(west, [0] * cols, cap, en=True))
    return sched


def os_schedule(A: np.ndarray, B: np.ndarray, rows: int, cols: int, pipe: int) -> list[Cycle]:
    """A (M x K) @ B (K x N), M <= rows, N <= cols, K <= rows: one clear, K + rows + cols - 2 + pipe streaming,
    rows - 1 drain cycles (the bottom row is visible after the last streaming edge)."""
    M, K = A.shape
    K2, N = B.shape
    if K != K2 or M > rows or N > cols or K > rows:
        raise ValueError(f"GEMM {M}x{K} @ {K2}x{N} does not fit a {rows}x{cols} output-stationary array")
    sched = [Cycle([0] * rows, [0] * cols, [], clr=True)]
    T = K + rows + cols - 2 + pipe
    for t in range(T):
        west = [int(A[r, t - r]) if r < M and 0 <= t - r < K else 0 for r in range(rows)]
        north = [int(B[t - c, c]) if c < N and 0 <= t - c < K else 0 for c in range(cols)]
        cap = [(rows - 1, n) for n in range(N)] if t == T - 1 and rows - 1 < M else []
        sched.append(Cycle(west, north, cap, en=True))
    for i in range(1, rows):
        r = rows - 1 - i
        sched.append(Cycle([0] * rows, [0] * cols, [(r, n) for n in range(N)] if r < M else [], drain=True))
    return sched


def schedule(dataflow: str, A, B, rows: int, cols: int, pipe: int) -> list[Cycle]:
    return (ws_schedule if dataflow == "ws" else os_schedule)(np.asarray(A), np.asarray(B), rows, cols, pipe)


def run(step, sched: list[Cycle], M: int, N: int) -> np.ndarray:
    """Drive `step(cycle) -> south output` through a schedule and collect C."""
    out = np.zeros((M, N), dtype=np.int64)
    for cyc in sched:
        south = step(cyc)
        for m, n in cyc.capture:
            out[m, n] = south[n]
    return out


def cycles(dataflow: str, M: int, K: int, rows: int, cols: int, pipe: int) -> int:
    """Cycles for one tile (WS: M streams, K <= rows; OS: K streams, M <= rows)."""
    if dataflow == "ws":
        return rows + M + rows + cols - 2 + pipe
    return 1 + K + rows + cols - 2 + pipe + rows - 1
