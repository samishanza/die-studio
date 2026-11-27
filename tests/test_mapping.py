import numpy as np
import pytest

from backend.accel.mapping import (
    GemmShape,
    attention_shapes,
    conv2d_reference,
    conv2d_shape,
    gemm_tiled,
    im2col,
    map_gemm,
)

rng = np.random.default_rng(11)


def r8(shape):
    return rng.integers(-128, 128, size=shape, dtype=np.int64)


@pytest.mark.parametrize("R,C", [(4, 4), (8, 8)])
def test_tiled_gemm_is_exact(R, C):
    A, W = r8((9, 13)), r8((13, 11))  # K and N not multiples of the array
    assert np.array_equal(gemm_tiled(A, W, R, C), A @ W)


def test_conv_through_the_array_equals_direct_convolution():
    x, wt = r8((6, 6, 3)), r8((3, 3, 3, 5))
    for stride, pad in [(1, 0), (1, 1), (2, 1)]:
        A = im2col(x, 3, stride, pad)
        y = gemm_tiled(A, wt.reshape(-1, 5), 4, 4)
        ref = conv2d_reference(x, wt, stride, pad)
        assert np.array_equal(y.reshape(ref.shape), ref)
        assert conv2d_shape("c", 6, 6, 3, 5, 3, stride, pad).M == ref.shape[0] * ref.shape[1]


def test_attention_gemms_reproduce_scores_and_context():
    L, d, h = 8, 8, 2
    X, Wq, Wk, Wv = r8((L, d)), r8((d, d)), r8((d, d)), r8((d, d))
    Q, K = gemm_tiled(X, Wq, 4, 4), gemm_tiled(X, Wk, 4, 4)
    assert np.array_equal(Q, X @ Wq)
    dh = d // h
    S = gemm_tiled(Q[:, :dh] % 128, (K[:, :dh] % 128).T, 4, 4)  # values kept in int8 range for the array
    assert np.array_equal(S, (Q[:, :dh] % 128) @ (K[:, :dh] % 128).T)
    V = gemm_tiled(X, Wv, 4, 4) % 128
    P = S % 128  # stands in for the (host-side) softmax re-quantised to int8
    assert np.array_equal(gemm_tiled(P, V[:, :dh], 4, 4), P @ V[:, :dh])
    shapes = attention_shapes(L, d, h)
    assert sum(s.macs for s in shapes) == 4 * L * d * d + 2 * L * L * d


def test_mapping_counts():
    m = map_gemm(GemmShape("g", 16, 8, 8), 4, 4, acc_bytes=3)
    assert (m.k_tiles, m.n_tiles) == (2, 2)
    assert m.cycles == 4 * (4 + 16 + 4 + 4 - 2)
    assert 0 < m.utilization <= 1
    assert m.bytes_moved == 16 * 8 * 2 + 8 * 8 + 16 * 8 * 3 * 2
