import pytest
from pydantic import ValidationError

from backend.model.metric import Fidelity, Metric, combine_fidelity
from backend.store.diskguard import DiskSpaceError, require_free


def wns(fid=Fidelity.SIGNOFF_TOOL):
    return Metric(name="wns", value=-0.12, unit="ns", fidelity=fid, source="OpenSTA")


def test_fidelity_serialises_as_tag():
    assert wns().model_dump()["fidelity"] == "signoff-tool"


def test_derive_keeps_or_lowers_fidelity():
    m = wns().derive("wns_ps", -120.0, "ps", "unit conversion")
    assert m.fidelity is Fidelity.SIGNOFF_TOOL
    assert wns().derive("x", 1, "ns", "s", Fidelity.ESTIMATE).fidelity is Fidelity.ESTIMATE


def test_derive_never_promotes():
    with pytest.raises(ValueError):
        wns(Fidelity.EDUCATIONAL).derive("x", 1, "ns", "s", Fidelity.SIGNOFF_TOOL)


def test_combined_fidelity_is_the_weakest():
    assert combine_fidelity(wns(), wns(Fidelity.ESTIMATE)) is Fidelity.ESTIMATE


def test_metrics_are_immutable():
    with pytest.raises(ValidationError):
        wns().value = 0  # type: ignore[misc]


def test_disk_guard_refuses_below_floor_and_says_how_much():
    with pytest.raises(DiskSpaceError) as e:
        require_free("pull image", needed_gb=25, _free=4.6)
    assert "25.0 GB" in str(e.value) and "20.4 GB more" in str(e.value)


def test_disk_guard_floor_is_5gb_even_if_less_requested():
    with pytest.raises(DiskSpaceError):
        require_free("run flow", needed_gb=1, _free=4.9)
    assert require_free("run flow", needed_gb=1, _free=6) == 6
