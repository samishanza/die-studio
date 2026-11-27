"""Cycle-accurate Python model of array4x4, plus the skewed GEMM schedule that makes it compute A @ B."""

from __future__ import annotations

N, ACC_BITS = 4, 20


def to_signed(v: int, bits: int) -> int:
    v &= (1 << bits) - 1
    return v - (1 << bits) if v >> (bits - 1) else v


class Array4x4Model:
    def __init__(self):
        self.a = [[0] * N for _ in range(N)]  # a_out register of PE(i, j)
        self.b = [[0] * N for _ in range(N)]
        self.acc = [[0] * N for _ in range(N)]

    def step(self, a_west: list[int], b_north: list[int], en: bool = True, clear: bool = False) -> None:
        if not en:
            return
        a_in = [[a_west[i] if j == 0 else self.a[i][j - 1] for j in range(N)] for i in range(N)]
        b_in = [[b_north[j] if i == 0 else self.b[i - 1][j] for j in range(N)] for i in range(N)]
        for i in range(N):
            for j in range(N):
                self.acc[i][j] = 0 if clear else to_signed(self.acc[i][j] + a_in[i][j] * b_in[i][j], ACC_BITS)
        self.a, self.b = a_in, b_in


def gemm_schedule(A: list[list[int]], B: list[list[int]]) -> list[tuple[list[int], list[int]]]:
    """Edge inputs per cycle: row i of A delayed by i cycles, column j of B delayed by j cycles."""
    K = len(B)
    cycles = K + 2 * (N - 1)
    sched = []
    for t in range(cycles):
        aw = [A[i][t - i] if 0 <= t - i < K else 0 for i in range(N)]
        bn = [B[t - j][j] if 0 <= t - j < K else 0 for j in range(N)]
        sched.append((aw, bn))
    return sched


def matmul(A, B):
    return [[to_signed(sum(A[i][k] * B[k][j] for k in range(len(B))), ACC_BITS) for j in range(N)] for i in range(N)]
