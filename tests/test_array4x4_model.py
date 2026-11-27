import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from designref import load_ref

_r = load_ref("array4x4")
N, Array4x4Model, gemm_schedule, matmul = _r.N, _r.Array4x4Model, _r.gemm_schedule, _r.matmul


def run(A, B):
    m = Array4x4Model()
    for aw, bn in gemm_schedule(A, B):
        m.step(aw, bn)
    return m.acc


def test_skewed_schedule_computes_matmul():
    rng = random.Random(3)
    for K in (1, 2, 4, 7, 16):
        A = [[rng.randint(-128, 127) for _ in range(K)] for _ in range(N)]
        B = [[rng.randint(-128, 127) for _ in range(N)] for _ in range(K)]
        assert run(A, B) == matmul(A, B)


def test_accumulator_wraps_like_the_rtl():
    A, B = [[-128] * 40 for _ in range(N)], [[-128] * N for _ in range(40)]
    assert run(A, B)[0][0] == 40 * 16384 - (1 << 20)


def test_disabled_cycles_hold_state():
    m = Array4x4Model()
    m.step([1, 0, 0, 0], [1, 0, 0, 0])
    m.step([5, 5, 5, 5], [5, 5, 5, 5], en=False)
    assert m.acc[0][0] == 1 and m.a[0][0] == 1
