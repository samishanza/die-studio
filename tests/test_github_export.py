from backend.flow.github_export import allocate


def test_allocate_preregistered():
    counts = {"mac8": 328, "ws3x3": 84, "ws2x2": 77, "ws4x4": 56, "array4x4": 1, "ws8x8": 1, "ws16x16": 1,
              "cim16x4": 1}
    a = allocate(counts)
    assert a == {"mac8": 15, "ws3x3": 4, "ws2x2": 4, "ws4x4": 3, "array4x4": 1, "ws8x8": 1, "ws16x16": 1,
                 "cim16x4": 1}
    assert sum(a.values()) == 30
