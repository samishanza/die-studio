"""Every number Die Studio shows is a Metric with a fidelity tag and units.

Fidelity is ordered: signoff-tool > educational > estimate. A value may be derived
only into an equal or lower fidelity, never promoted.
"""

from __future__ import annotations

from enum import Enum
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field


class Fidelity(str, Enum):
    SIGNOFF_TOOL = "signoff-tool"  # OpenSTA, OpenROAD, Magic/Netgen, Yosys reports
    EDUCATIONAL = "educational"  # our own engines in backend/engines/
    ESTIMATE = "estimate"  # pre-route, wireload, ML prediction, abstract models

    @property
    def rank(self) -> int:
        return {"signoff-tool": 2, "educational": 1, "estimate": 0}[self.value]


class Metric(BaseModel):
    model_config = ConfigDict(frozen=True)

    name: str
    value: float
    unit: str
    fidelity: Fidelity
    source: str = Field(description="Tool or engine that produced it, e.g. 'OpenSTA 2.x report_wns'")
    stage: Optional[str] = None

    def derive(self, name: str, value: float, unit: str, source: str,
               fidelity: Optional[Fidelity] = None) -> "Metric":
        """A metric computed from this one. Fidelity defaults to this one's and may only go down."""
        fid = fidelity or self.fidelity
        if fid.rank > self.fidelity.rank:
            raise ValueError(
                f"cannot promote {self.name} from {self.fidelity.value} to {fid.value}"
            )
        return Metric(name=name, value=value, unit=unit, fidelity=fid, source=source, stage=self.stage)


def combine_fidelity(*metrics: Metric) -> Fidelity:
    """A value computed from several metrics is only as trustworthy as the weakest input."""
    if not metrics:
        raise ValueError("no metrics")
    return min((m.fidelity for m in metrics), key=lambda f: f.rank)
