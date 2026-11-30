from backend.flow.github_export import allocate


def test_allocate_preregistered():
    counts = {"mac8": 328, "ws3x3": 84, "ws2x2": 77, "ws4x4": 56, "array4x4": 1, "ws8x8": 1, "ws16x16": 1,
              "cim16x4": 1}
    a = allocate(counts)
    assert a == {"mac8": 15, "ws3x3": 4, "ws2x2": 4, "ws4x4": 3, "array4x4": 1, "ws8x8": 1, "ws16x16": 1,
                 "cim16x4": 1}
    assert sum(a.values()) == 30


def test_research_and_outcome_endpoints(tmp_path):
    from fastapi.testclient import TestClient

    from backend.api.app import create_app
    (tmp_path / "docs/research/external").mkdir(parents=True)
    (tmp_path / "docs/research/2026-11-29-x.md").write_text("# X note\n")
    (tmp_path / "docs/research/external/chip-tdl-2026-11-30-summary.md").write_text("# chip-tdl summary\n")
    c = TestClient(create_app(tmp_path))
    names = [d["name"] for d in c.get("/api/research").json()]
    assert names == ["2026-11-29-x", "external/chip-tdl-2026-11-30-summary"]
    assert c.get("/api/research/external/chip-tdl-2026-11-30-summary").text.startswith("# chip-tdl")
    assert c.get("/api/research/../../etc/passwd").status_code == 404
