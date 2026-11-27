import json

import numpy as np
import pytest

from backend.explore.core import GP, MAC8_REF, MAC8_SPACE, grid_points, hypervolume, parego_batch, pareto_mask
from backend.explore.study import Evaluation, Study, read_evaluation
from backend.flow.knobs import sdc_with_period, validate


def test_pareto_mask():
    F = np.array([[1, 5], [2, 2], [5, 1], [3, 3], [2, 2.5]])
    assert pareto_mask(F).tolist() == [True, True, True, False, False]


def test_hypervolume_exact():
    assert hypervolume(np.array([[1.0, 1.0]]), np.array([3.0, 3.0])) == pytest.approx(4.0)
    # two boxes overlapping in [1,2]x[1,2]: 2x1 + 1x2 ... union of [1,3]x[2,3] and [2,3]x[1,3] = 3
    assert hypervolume(np.array([[1.0, 2.0], [2.0, 1.0]]), np.array([3.0, 3.0])) == pytest.approx(3.0)
    assert hypervolume(np.array([[1.0, 1.0, 1.0]]), np.array([2.0, 3.0, 4.0])) == pytest.approx(6.0)
    assert hypervolume(np.array([[5.0, 1.0]]), np.array([3.0, 3.0])) == 0.0  # outside the reference box


def test_hypervolume_matches_monte_carlo():
    rng = np.random.default_rng(0)
    F = rng.random((8, 3))
    ref = np.ones(3)
    S = rng.random((200_000, 3))
    dominated = np.zeros(len(S), dtype=bool)
    for f in F:
        dominated |= np.all(S >= f, axis=1)
    assert hypervolume(F, ref) == pytest.approx(dominated.mean(), abs=5e-3)


def test_grid_fits_budget():
    g = grid_points(MAC8_SPACE, 18)
    assert len(g) == 18 and g.min() == 0 and g.max() == 1


def test_every_point_in_the_cube_decodes_to_valid_settings():
    rng = np.random.default_rng(1)
    for u in rng.random((500, 3)):
        validate(MAC8_SPACE.decode(u))  # raises if PLACE_DENSITY <= utilisation or a knob is out of range
    s = MAC8_SPACE.decode(np.array([0.5, 0.5, 0.5]))
    assert np.allclose(MAC8_SPACE.encode(s), [0.5, 0.5, 0.5], atol=0.02)


def test_gp_interpolates_a_smooth_function():
    rng = np.random.default_rng(2)
    X = rng.random((30, 2))
    y = np.sin(3 * X[:, 0]) + X[:, 1] ** 2
    m, s = GP(X, y).predict(X)
    assert np.max(np.abs(m - y)) < 0.05
    _far, sfar = GP(X, y).predict(np.array([[5.0, 5.0]]))
    assert sfar[0] > s.max()  # uncertainty grows away from the data


def test_parego_batch_is_in_the_cube_and_spread():
    rng = np.random.default_rng(3)
    X = rng.random((8, 3))
    F = np.column_stack([X[:, 0] * 10 + 3, 1e-3 * (1 - X[:, 0]), 10_000 + 20_000 * X[:, 1]])
    picks = parego_batch(MAC8_SPACE, X, F, np.ones(8, bool), X[:, 0] - 0.2, MAC8_REF, 4, rng, candidates=500)
    assert picks.shape == (4, 3) and picks.min() >= 0 and picks.max() <= 1
    assert len({tuple(np.round(p, 3)) for p in picks}) == 4


def test_sdc_period_override():
    sdc = "current_design x\nset clk_period 20.0\ncreate_clock -period $clk_period [get_ports clk]\n"
    assert "set clk_period 7.5\n" in sdc_with_period(sdc, 7.5)
    with pytest.raises(ValueError):
        sdc_with_period("create_clock -period 10 [get_ports clk]", 5)


def test_study_round_trip_and_hv_curve(tmp_path):
    st = Study("t", "designs/mac8", "random", 4, 2, 0)
    st.evaluations = [
        Evaluation("a", 1, {}, [0, 0, 0], admitted=True,
                   objectives={"clock_period_ns": 10, "power_w": 4e-4, "die_area_um2": 12_000}),
        Evaluation("b", 1, {}, [1, 1, 1], admitted=False, refusal="timing_violated", setup_wns=-0.3),
    ]
    p = tmp_path / "s.json"
    st.save(p)
    back = Study.load(p)
    assert back.evaluations[1].refusal == "timing_violated"
    hv = back.hv_curve()
    assert hv[0] > 0 and hv[1] == hv[0]  # a refused point never adds hypervolume


def test_read_evaluation_uses_the_gate(tmp_path):
    from pathlib import Path
    full = json.loads((Path(__file__).parent / "fixtures/orfs-mac8-full/6_report.json").read_text())
    m = {"run_id": "r", "design": "mac8", "pdk": "sky130", "library": "x", "design_hash": "x", "executor": "t",
         "started_at": "2026-11-27T00:00:00+00:00", "finished_at": "2026-11-27T00:01:00+00:00",
         "parameters": {"clock_period_ns": 20.0},
         "stages": [{"name": "finish", "command": [], "status": "ok", "metrics": [
             {"name": k, "value": full[f"finish__{k.replace('.', '__')}"], "unit": "x", "fidelity": "signoff-tool",
              "source": "t", "stage": "finish"} for k in ("timing.setup.ws", "power.total", "design.die.area")]}]}
    (tmp_path / "manifest.json").write_text(json.dumps(m))
    r = read_evaluation(tmp_path / "manifest.json")
    assert r["refusal"] == "incomplete" and not r["admitted"]  # no DRC/LVS recorded: the gate does not admit
    assert r["objectives"]["clock_period_ns"] == 20.0


def test_mann_whitney_exact():
    from backend.explore.stats import mann_whitney_greater
    u, p = mann_whitney_greater([5, 6, 7, 8, 9], [0, 1, 2, 3, 4])
    assert u == 25 and p == pytest.approx(1 / 252)  # complete separation: one labelling of C(10, 5)
    _, p_same = mann_whitney_greater([1, 2, 3], [1, 2, 3])
    assert p_same > 0.4


def test_shifted_grid_stays_a_grid_in_the_cube():
    g = grid_points(MAC8_SPACE, 24, np.array([0.3, 0.5, 0.9]))
    assert len(g) == 24 and g.min() > 0 and g.max() < 1
    assert len(np.unique(g[:, 0])) * len(np.unique(g[:, 1])) * len(np.unique(g[:, 2])) == 24


def test_ws_space_decodes_to_designs_and_valid_settings():
    from backend.explore.spaces import SPACES
    sp = SPACES["wsarray"]
    sizes = []
    for u in np.random.default_rng(5).random((600, 4)):
        point = sp.space.decode(u)
        design, settings = sp.split(point)
        validate(settings)
        assert design == f"designs/ws{point['ARRAY']}x{point['ARRAY']}" and "ARRAY" not in settings
        sizes.append(point["ARRAY"])
    counts = np.bincount(sizes)[2:]
    assert counts.min() > 0.8 * counts.max()  # sizes drawn about equally often
    obj = sp.evaluate({"power.total": 1e-3, "design.die.area": 1e5}, {"ARRAY": 4}, 10.0)
    assert obj["ns_per_op"] == pytest.approx(10 / 32)


def test_batch_prune_keeps_uploaded_files(tmp_path, monkeypatch):
    from backend.explore import batch_runner
    monkeypatch.setattr(batch_runner, "REPO", tmp_path)
    res = tmp_path / "runs" / "r1" / "orfs" / "results" / "sky130hd" / "d" / "base"
    res.mkdir(parents=True)
    (tmp_path / "runs" / "r1" / "orfs" / "objects" / "x").mkdir(parents=True)
    for n in ("3_place.odb", "6_1_merged.gds", "6_final.odb", "6_final.v", "6_final.gds"):
        (res / n).write_text("x")
    batch_runner.prune("r1")
    assert not (tmp_path / "runs" / "r1" / "orfs" / "objects").exists()
    assert sorted(p.name for p in res.iterdir()) == ["6_final.gds", "6_final.odb", "6_final.v"]
    batch_runner.prune("../..")  # anything outside runs/<folder> is left alone
    assert (res / "6_final.v").exists()


def test_batch_prune_root_owned_files_never_stop_the_batch(tmp_path, monkeypatch):
    import subprocess

    from backend.explore import batch_runner
    monkeypatch.setattr(batch_runner, "REPO", tmp_path)
    (tmp_path / "runs" / "r1" / "orfs" / "objects").mkdir(parents=True)

    def denied(*a, **k):
        raise PermissionError("root-owned")
    monkeypatch.setattr(batch_runner.shutil, "rmtree", denied)
    calls = []
    monkeypatch.setattr(batch_runner.subprocess, "run",
                        lambda cmd, **k: calls.append(cmd) or subprocess.CompletedProcess(cmd, 1, "", "boom"))
    monkeypatch.delenv("IMAGE", raising=False)
    batch_runner.prune("r1")  # no image: logged, no exception
    assert calls == []
    monkeypatch.setenv("IMAGE", "openroad/orfs@sha256:abc")
    batch_runner.prune("r1")  # the docker delete fails: still no exception
    assert calls[0][:2] == ["docker", "run"] and "openroad/orfs@sha256:abc" in calls[0]
    assert calls[0][-1].startswith("rm -rf /w/objects")
