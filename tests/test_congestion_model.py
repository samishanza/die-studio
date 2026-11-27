from pathlib import Path

import numpy as np
import pytest

from backend.ml.congestion import Net, Scaler, build_graph, gcell_scores, load_macros

REPO = Path(__file__).resolve().parents[1]
FIX = Path(__file__).parent / "fixtures" / "orfs-mac8-signoff"


@pytest.fixture(scope="module")
def graph():
    return build_graph("mac8", FIX / "6_final.def.gz", FIX / "6_final.v.gz", FIX / "heatmap_Routing.csv",
                       load_macros(REPO / "backend/pdk/sky130hd"))


def test_graph_from_a_real_run(graph):
    assert graph.meta["cells"] > 350 and graph.n_edges > 400
    assert 0 < graph.y.mean() < 1.5
    assert np.isfinite(graph.X).all()


def test_propagate_transpose_is_the_adjoint(graph):
    rng = np.random.default_rng(0)
    Z, G = rng.normal(size=(len(graph.y), 3)), rng.normal(size=(len(graph.y), 3))
    assert np.sum(graph.propagate(Z) * G) == pytest.approx(np.sum(Z * graph.propagate_T(G)), rel=1e-9)


@pytest.mark.parametrize("use_graph", [True, False])
def test_gradients_match_finite_differences(graph, use_graph):
    X = Scaler([graph.X])(graph.X)
    net = Net(X.shape[1], hidden=6, graph=use_graph, seed=1)
    # cells on no signal net propagate to exactly 0; with zero biases they would sit on the ReLU kink, where a
    # finite difference is one-sided. Move the biases off zero so the check compares like with like.
    net.p["b1"] += 0.05
    net.p["b2"] += 0.05
    _, gr = net.grads(graph, X, graph.y)
    for k, i in (("W1", (2, 3)), ("W2", (1, 4)), ("w", (5,)), ("b1", (0,)), ("b2", (2,))):
        old, eps = net.p[k][i], 1e-6
        net.p[k][i] = old + eps
        lp = np.mean((net.predict(graph, X) - graph.y) ** 2)
        net.p[k][i] = old - eps
        lm = np.mean((net.predict(graph, X) - graph.y) ** 2)
        net.p[k][i] = old
        assert gr[k][i] == pytest.approx((lp - lm) / (2 * eps), rel=1e-4, abs=1e-9)


def test_training_reduces_loss(graph):
    X = Scaler([graph.X])(graph.X)
    net = Net(X.shape[1], hidden=8, seed=0)
    losses = net.fit([graph], [X], epochs=60)
    assert losses[-1] < 0.5 * losses[0]
    assert gcell_scores(graph, net.predict(graph, X))["gcells"] > 50
