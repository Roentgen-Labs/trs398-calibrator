"""Chambers without their own TRS-398 Rev.1 values, matched to the closest chamber that has them.

Rev.1 tabulates kQ for 23 chamber types in photon beams and 16 in electron beams. Any other chamber in the
library is matched to one of these by the rule of AAPM TG-51 (1999), Section XI: wall material first, then
cavity radius, aluminium electrode and wall thickness. Each match has a grade, the reason for it and, where one
is published, the difference between the kQ of the two chambers (``data/chamber_matches.json``). Chambers
with no sound match stay in the library, but their kQ has to be entered.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from typing import Any, Literal, Mapping

Grade = Literal["equivalent", "close", "approximate", "none"]

#: Largest difference in kQ (percent) allowed for each grade; also the half-width assumed for its uncertainty.
GRADE_LIMIT_PCT: dict[str, float] = {"equivalent": 0.0, "close": 0.5, "approximate": 1.0}
GRADE_TEXT = {"equivalent": "the same design", "close": "a close match", "approximate": "an approximate match only"}


@dataclass(frozen=True)
class ChamberMatch:
    """The TRS-398 Rev.1 chamber whose kQ is used for a chamber that is not in the Rev.1 tables."""

    grade: Grade
    chamber_id: str | None = None  #: None when there is no sound match
    chamber_name: str = ""
    basis: str = ""  #: why the two are comparable
    difference_pct: float | None = None  #: largest difference between their published kQ
    difference_source: str = ""
    reason: str = ""  #: why there is no match

    @classmethod
    def from_row(cls, row: Mapping[str, Any], names: Mapping[str, str]) -> "ChamberMatch":
        if row["to"] is None:
            return cls("none", reason=row["reason"])
        return cls(row["grade"], row["to"], names[row["to"]], row["basis"], row["difference_pct"], row["difference_source"])

    @property
    def found(self) -> bool:
        return self.chamber_id is not None

    @property
    def level(self) -> Literal["info", "warning"]:
        return "warning" if self.grade == "approximate" else "info"

    @property
    def uncertainty_pct(self) -> float:
        """Standard uncertainty added by the match: rectangular, half-width = limit of the grade."""
        return GRADE_LIMIT_PCT.get(self.grade, 0.0) / math.sqrt(3.0)

    def summary(self) -> str:
        """One line for lists and tables."""
        return f"{self.chamber_name} ({self.grade} match)" if self.found else "no match: enter kQ"

    def note(self, chamber_name: str, tables: str, listed: bool = False, used: str = "") -> str:
        """The statement printed on the worksheet.

        ``tables``: the Rev.1 tables for this beam type; ``used``: the one the values come from, if not all;
        ``listed``: the chamber has data for the other beam type in Rev.1.
        """
        missing = f"has no values in TRS-398 Rev.1 {tables}" if listed else "is not listed in TRS-398 Rev.1"
        if not self.found:
            return f"{chamber_name} {missing} and no listed chamber is a sound match. {self.reason}"
        text = (f"{chamber_name} {missing}. kQ,Q0 is taken from TRS-398 Rev.1 (2024) {used or tables} for the {self.chamber_name}, "
                f"which is {GRADE_TEXT[self.grade]}: {self.basis}.")
        if self.difference_pct is not None:
            size = f"differ by up to {self.difference_pct:.2f}%" if self.difference_pct >= 0.005 else "are the same"
            text += f" Published kQ values of the two {size} ({self.difference_source})."
        elif self.grade != "equivalent":
            text += " No published comparison of their kQ is on file."
        return text + (" Matched by the rule of AAPM TG-51 (1999), Section XI: confirm it once against a chamber that is "
                       "listed in Rev.1.")

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def need_kq(match: ChamberMatch, chamber_name: str, tables: str, listed: bool = False) -> str:
    """Error text for a chamber with no match and no kQ entered."""
    return match.note(chamber_name, tables, listed) + (
        "" if "enter" in match.reason.lower() else " Enter its kQ,Q0 and the source (kq_override and kq_source in an input file).")


def with_match_uncertainty(budget: dict[str, Any], match: ChamberMatch | None) -> dict[str, Any]:
    """A Rev.1 uncertainty budget with the contribution of the chamber match added as a last step."""
    if match is None or match.uncertainty_pct == 0.0:
        return budget
    u = match.uncertainty_pct
    step = {"step": "Chamber match (added by this software, not part of the Rev.1 table)", "combined": u,
            "components": [(f"kQ of the {match.chamber_name} used for another chamber, {match.grade} match: "
                            f"+/-{GRADE_LIMIT_PCT[match.grade]:g}% rectangular", u)]}
    return {**budget, "steps": [*budget["steps"], step], "combined_total": math.hypot(budget["combined_total"], u)}
