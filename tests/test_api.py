import json
import shutil
import sys
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.api.app import create_app
from backend.api.jobs import JobPool

REPO = Path(__file__).resolve().parents[1]
FX = Path(__file__).parent / "fixtures"


@pytest.fixture
def repo(tmp_path):
    shutil.copytree(REPO / "designs" / "mac8", tmp_path / "designs" / "mac8")
    run = tmp_path / "runs" / "github" / "123" / "20261127T000000Z-mac8-sky130"
    (run / "logs").mkdir(parents=True)
    (run / "logs" / "00-synth.log").write_text("Yosys 0.68+post\n<script>alert(1)</script>\n")
    manifest = {"run_id": run.name, "design": "mac8", "pdk": "sky130", "library": "sky130_fd_sc_hd",
                "design_hash": "x", "executor": "docker", "started_at": "2026-11-27T00:00:00+00:00",
                "finished_at": "2026-11-27T00:01:00+00:00",
                "stages": [{"name": "synth", "command": ["make"], "status": "ok", "log": "logs/00-synth.log"},
                           {"name": "lvs", "command": ["make"], "status": "ok", "metrics": [
                               {"name": "lvs_match", "value": 1, "unit": "bool", "fidelity": "signoff-tool",
                                "source": "KLayout LVS", "stage": "lvs"}]}]}
    (run / "manifest.json").write_text(json.dumps(manifest))
    return tmp_path


def client(repo, pool=None):
    return TestClient(create_app(repo, pool))


def test_runs_list_and_detail(repo):
    c = client(repo)
    runs = c.get("/api/runs").json()
    # the fixture run has an LVS match but no DRC/finish metrics, so the gate cannot admit it
    assert runs[0]["status"] == "not admitted:incomplete" and runs[0]["github_run"] == "123"
    assert runs[0]["key_metrics"][0]["fidelity"] == "signoff-tool"
    assert c.get(f"/api/runs/{runs[0]['run_id']}").json()["design"] == "mac8"
    assert c.get("/api/runs/nope").status_code == 404


def test_logs_are_plain_text(repo):
    r = client(repo).get("/api/runs/20261127T000000Z-mac8-sky130/logs/synth")
    assert r.headers["content-type"].startswith("text/plain") and "<script>" in r.text


def test_path_traversal_is_rejected(repo):
    c = client(repo)
    assert c.get("/api/runs/..%2F..%2Fetc/logs/synth").status_code == 404
    assert c.get("/api/runs/20261127T000000Z-mac8-sky130/logs/..%2Fmanifest").status_code == 404


def test_job_requests_are_validated(repo):
    c = client(repo)
    assert c.post("/api/jobs", json={"design": "../../etc", "until": "lvs"}).status_code == 400
    assert c.post("/api/jobs", json={"design": "designs/mac8", "until": "rm -rf"}).status_code == 400
    assert c.post("/api/jobs", json={"design": "designs/mac8", "where": "shell"}).status_code == 400


def test_job_streams_output_over_websocket(repo):
    fake = [sys.executable, "-c", "import sys; [print('line', i, flush=True) for i in range(3)]; print(sys.argv[1:])"]
    c = client(repo, JobPool(repo, die_argv=fake))
    with c:
        job = c.post("/api/jobs", json={"design": "designs/mac8", "until": "synth", "where": "dry-run"}).json()
        with c.websocket_connect(f"/ws/jobs/{job['id']}") as ws:
            msgs = []
            while not (msgs and msgs[-1].get("done")):
                msgs.append(ws.receive_json())
        lines = [m["line"] for m in msgs if "line" in m]
        assert lines[1:4] == ["line 0", "line 1", "line 2"]
        assert "'--dry-run'" in lines[4] and msgs[-1]["status"] == "ok"
        time.sleep(0.05)
        assert c.get("/api/jobs").json()[0]["status"] == "ok"


def test_sources_only_writes_files_the_design_names(repo):
    c = client(repo)
    files = {f["path"] for f in c.get("/api/designs/mac8/sources").json()}
    assert files == {"src/mac8.v", "constraint.sdc"}
    assert c.put("/api/designs/mac8/sources/config.mk", json={"text": "x"}).status_code == 400
    assert c.put("/api/designs/mac8/sources/../../etc/passwd", json={"text": "x"}).status_code in (400, 404)
    assert c.get("/api/designs/..%2F..%2Fetc/sources").status_code == 404
    r = c.put("/api/designs/mac8/sources/src/mac8.v", json={"text": "// edited\n"})
    assert r.status_code == 200 and (repo / "designs/mac8/src/mac8.v").read_text() == "// edited\n"


def test_runs_without_extract_say_so(repo):
    r = client(repo).get("/api/runs/20261127T000000Z-mac8-sky130/heatmaps")
    assert r.status_code == 404 and "extract" in r.json()["detail"]


def _signoff_run(repo):
    """Lay the real mac8 sign-off fixture out as a run folder, the way the flow writes it."""
    import gzip
    sig = FX / "orfs-mac8-signoff"
    run = repo / "runs" / "github" / "123" / "20261127T000000Z-mac8-sky130"
    base = run / "orfs" / "results" / "sky130hd" / "mac8" / "base"
    logs = run / "orfs" / "logs" / "sky130hd" / "mac8" / "base"
    ext = run / "orfs" / "reports" / "sky130hd" / "mac8" / "base" / "die_extract"
    for d in (base, logs, ext):
        d.mkdir(parents=True, exist_ok=True)
    for name in ("6_final.v", "6_final.spef", "6_final.def", "1_2_yosys.v"):
        (base / name).write_bytes(gzip.decompress((sig / f"{name}.gz").read_bytes()))
    for name in ("6_final.sdc", "1_synth.sdc"):
        shutil.copy(sig / name, base / name)
    for name in ("6_report.json", "5_1_grt.json", "5_2_route.json"):
        shutil.copy(sig / name, logs / name)
    for name in ("power.txt", "instance_slack.tsv", "heatmap_Routing.csv"):
        shutil.copy(sig / name, ext / name)
    return run.name


def test_engine_endpoints_put_ours_beside_the_tool(repo):
    rid = _signoff_run(repo)
    c = client(repo)
    assert [r["run_id"] for r in c.get("/api/engines/runs").json()] == [rid]
    sta = c.get(f"/api/runs/{rid}/engines/sta").json()
    assert sta["ours"]["setup_wns"]["fidelity"] == "educational" and sta["ref"]["setup_wns"]["fidelity"] == "signoff-tool"
    assert abs(sta["agreement"]["setup_wns"]) < 0.05
    pw = c.get(f"/api/runs/{rid}/engines/power").json()
    assert abs(pw["agreement"]["Total"]) < 0.05
    rt = c.get(f"/api/runs/{rid}/engines/router").json()
    assert rt["ref_grt"]["fidelity"] == "estimate" and rt["ref_routed"]["fidelity"] == "signoff-tool"
    sy = c.get(f"/api/runs/{rid}/engines/synth?adder=ripple&goal=area").json()
    assert sy["equivalence"]["mismatches"] == 0 and sy["ref"]["wns"]["fidelity"] == "educational"
    # cached: the second call is read back, not recomputed
    assert c.get(f"/api/runs/{rid}/engines/sta").json()["seconds"] == sta["seconds"]


def test_engine_parameters_are_validated(repo):
    rid = _signoff_run(repo)
    c = client(repo)
    assert c.get(f"/api/runs/{rid}/engines/power?model=magic").status_code == 422
    assert c.get(f"/api/runs/{rid}/engines/router?adjustment=0.99").status_code == 422
    assert c.get(f"/api/runs/{rid}/engines/synth?adder=carry_save").status_code == 422
    assert c.get("/api/runs/nope/engines/sta").status_code == 404


def test_explore_summary_compares_only_full_budget_studies(repo):
    from backend.explore.study import Evaluation, Study
    d = repo / "explore" / "studies"

    def study(name, strategy, budget, seed):
        ev = [Evaluation(f"r1-{k}", 1, {}, [0.5] * 4, run_id=f"x{k}", admitted=True,
                         objectives={"ns_per_op": 1.0, "power_w": 6e-3, "die_area_um2": 2e5}) for k in range(budget)]
        Study(name, "designs/ws2x2", strategy, budget, budget, seed, ev, space="wsarray").save(d / f"{name}.json")

    study("a", "random", 4, 1)
    study("b", "bo", 4, 1)
    study("pilot", "random", 2, 9)  # a smaller pilot is not a seed of the comparison
    out = client(repo).get("/api/explore/summary?space=wsarray").json()
    assert out["budget"] == 4 and out["final"]["random"]["seeds"] == 1
    assert set(out["runs_to_reach"]["random"]) == {"0.6", "0.62", "0.63"}
    assert client(repo).get("/api/explore/summary?space=nope").status_code == 404
