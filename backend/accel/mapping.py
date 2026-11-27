"""Map GEMM, 2-D convolution and attention onto an R x C weight-stationary array.

Functional mapping is exact (tests run it through the cycle model and compare with NumPy). Cycle counts come from the
array's schedule (`generators.systolic.model.cycles`, equal to the simulated schedule length); runtime in seconds
also needs a clock frequency, so every derived performance number is tagged `estimate`.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass

import numpy as np

from generators.systolic.model import WSModel, cycles, run


@dataclass
class GemmShape:
    name: str
    M: int
    K: int
    N: int

    @property
    def macs(self) -> int:
        return self.M * self.K * self.N


@dataclass
class Mapping:
    shape: GemmShape
    rows: int
    cols: int
    k_tiles: int
    n_tiles: int
    cycles: int
    utilization: float  # useful MACs / (cycles * rows * cols)
    bytes_moved: int  # int8 A and W in, accumulator-width C out, each once per tile that needs it

    def as_dict(self) -> dict:
        d = asdict(self)
        d["shape"] = asdict(self.shape)
        d["macs"] = self.shape.macs
        return d


def map_gemm(shape: GemmShape, rows: int, cols: int, acc_bytes: int) -> Mapping:
    """Tile K over rows and N over cols. Each (k, n) tile reloads its weights and streams all M rows of A."""
    kt, nt = math.ceil(shape.K / rows), math.ceil(shape.N / cols)
    cyc = kt * nt * cycles(shape.M, rows, cols)
    a_bytes = shape.M * shape.K * nt  # A is streamed once per column tile
    w_bytes = shape.K * shape.N
    c_bytes = shape.M * shape.N * acc_bytes * kt  # partial sums leave once per K tile and are added off-array
    util = shape.macs / (cyc * rows * cols)
    return Mapping(shape, rows, cols, kt, nt, cyc, util, a_bytes + w_bytes + c_bytes)


def gemm_tiled(A: np.ndarray, W: np.ndarray, rows: int, cols: int) -> np.ndarray:
    """Run A @ W through the cycle model tile by tile, summing K-tile partial sums off-array. Exact."""
    M, K = A.shape
    _, N = W.shape
    out = np.zeros((M, N), dtype=np.int64)
    for k0 in range(0, K, rows):
        for n0 in range(0, N, cols):
            part, _ = run(WSModel(rows, cols).step, A[:, k0:k0 + rows], W[k0:k0 + rows, n0:n0 + cols], rows, cols)
            out[:, n0:n0 + cols] += part
    return out


def conv2d_shape(name: str, h: int, w: int, cin: int, cout: int, k: int, stride: int = 1, pad: int = 0) -> GemmShape:
    """im2col: one GEMM row per output pixel, one GEMM column per output channel."""
    ho, wo = (h + 2 * pad - k) // stride + 1, (w + 2 * pad - k) // stride + 1
    return GemmShape(name, ho * wo, k * k * cin, cout)


def im2col(x: np.ndarray, k: int, stride: int = 1, pad: int = 0) -> np.ndarray:
    """x: (H, W, Cin) -> (Ho*Wo, k*k*Cin), rows in raster order, columns ordered (ky, kx, cin)."""
    x = np.pad(x, ((pad, pad), (pad, pad), (0, 0)))
    H, W, _ = x.shape
    ho, wo = (H - k) // stride + 1, (W - k) // stride + 1
    cols = [x[i * stride:i * stride + k, j * stride:j * stride + k, :].reshape(-1) for i in range(ho) for j in range(wo)]
    return np.stack(cols)


def conv2d_reference(x: np.ndarray, wt: np.ndarray, stride: int = 1, pad: int = 0) -> np.ndarray:
    """Direct convolution, (H, W, Cin) * (k, k, Cin, Cout) -> (Ho, Wo, Cout), by explicit loops."""
    k, cout = wt.shape[0], wt.shape[3]
    x = np.pad(x, ((pad, pad), (pad, pad), (0, 0)))
    H, W, _ = x.shape
    ho, wo = (H - k) // stride + 1, (W - k) // stride + 1
    y = np.zeros((ho, wo, cout), dtype=np.int64)
    for i in range(ho):
        for j in range(wo):
            patch = x[i * stride:i * stride + k, j * stride:j * stride + k, :]
            for o in range(cout):
                y[i, j, o] = int((patch.astype(np.int64) * wt[:, :, :, o]).sum())
    return y


def attention_shapes(seq: int, d_model: int, heads: int) -> list[GemmShape]:
    """One self-attention layer as GEMMs. Softmax and scaling run off-array (on the host)."""
    dh = d_model // heads
    shapes = [GemmShape(f"{p} projection", seq, d_model, d_model) for p in ("Q", "K", "V")]
    shapes += [GemmShape(f"QK^T (x{heads} heads)", seq, dh, seq)] * heads
    shapes += [GemmShape(f"AV (x{heads} heads)", seq, seq, dh)] * heads
    shapes.append(GemmShape("output projection", seq, d_model, d_model))
    return shapes


WORKLOADS: dict[str, list[GemmShape]] = {
    "GEMM 64x64x64": [GemmShape("GEMM", 64, 64, 64)],
    "GEMM 256x256x256": [GemmShape("GEMM", 256, 256, 256)],
    "conv 3x3, 32x32x16 -> 32": [conv2d_shape("conv3x3", 32, 32, 16, 32, 3, pad=1)],
    "conv 1x1, 16x16x64 -> 64": [conv2d_shape("conv1x1", 16, 16, 64, 64, 1)],
    "attention L=128, d=64, 4 heads": attention_shapes(128, 64, 4),
}
