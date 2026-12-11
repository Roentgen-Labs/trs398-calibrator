"""Ionization chamber catalogue with Rev.1 kQ data and forgiving name lookup.

The 23 chamber types of TRS-398 Rev.1 Table 16 come first. Two widely used chambers that are not in the
code of practice follow, with published kQ fits in the same functional form. All other chambers are matched
to one of the 23 and use its Rev.1 values, or have no sound match and need a kQ from the user
(``match``; see :mod:`trs398.matches`). ``in_rev1`` is True for the first group only.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from difflib import get_close_matches
from functools import cache
from typing import Any, Iterable, TypeVar

from . import data
from .beam_quality import interpolate, kq_fit
from .constants import TPR_CO60, TPR_TABLE_MAX, TPR_TABLE_MIN
from .matches import ChamberMatch, need_kq

AnyChamber = TypeVar("AnyChamber", bound=Any)  #: photon or electron chamber
#: where the photon kQ data come from, as named in notes
PHOTON_TABLES = "Table 16 / Eq. (34)"


MISSING = "If yours is missing, choose 'Other cylindrical chamber' (or 'Other plane-parallel chamber') and enter its kQ."


class ChamberNotFound(LookupError):
    """Raised when a chamber name cannot be resolved. ``suggestions`` holds close matches."""

    def __init__(self, query: str, suggestions: list["Chamber"] | None = None, ambiguous: bool = False,
                 message: str = ""):
        self.query = query
        self.suggestions = suggestions or []
        self.ambiguous = ambiguous
        names = ", ".join(c.name for c in self.suggestions[:8])
        if len(self.suggestions) > 8:
            names += f" and {len(self.suggestions) - 8} more"
        if ambiguous:
            msg = f"{query!r} matches several chambers: {names}"
        elif names:
            msg = f"No chamber called {query!r}. Did you mean: {names}? {MISSING}"
        else:
            msg = f"No chamber called {query!r} in the chamber list. {MISSING}"
        super().__init__(message or msg)


@dataclass(frozen=True)
class Chamber:
    id: str
    name: str
    manufacturer: str
    model: str
    a: float | None  #: Eq. (34) parameters; None if the chamber has no match (kQ must be entered)
    b: float | None
    kq_table: tuple[float, ...]
    tpr_columns: tuple[float, ...]
    cavity_length_cm: float | None = None
    reference_class: bool = True
    note: str = ""
    aliases: tuple[str, ...] = field(default_factory=tuple)
    #: TPR20,10 at which the fit equals 1 (0.57 in Rev.1; 0.572 in some publications)
    tpr_co60: float = TPR_CO60
    #: False for chambers whose kQ is not in TRS-398 Rev.1 Table 16 (see ``source``)
    in_rev1: bool = True
    source: str = "TRS-398 Rev.1 Table 16 / Eq. (34)"
    #: id of the most similar Rev.1 Table 16 chamber, used as a cross-check
    similar_to: str | None = None
    #: TPR20,10 range of the data behind the fit
    fit_range: tuple[float, float] = (TPR_TABLE_MIN, TPR_TABLE_MAX)
    #: the Rev.1 chamber whose kQ is used, for chambers without data of their own
    match: ChamberMatch | None = None
    cavity_radius_mm: float | None = None

    @property
    def has_kq(self) -> bool:
        """False if no Rev.1 chamber is a sound match: kQ has to be entered."""
        return self.a is not None

    def match_note(self) -> str:
        """The statement on whose kQ is used, or why there is none; empty for chambers with their own data."""
        return "" if self.match is None else self.match.note(self.name, PHOTON_TABLES)

    def kq(self, tpr2010: float) -> float:
        """kQ,Q0 (Q0 = 60Co) from the analytical fit (Rev.1 Eq. 34 form)."""
        if self.a is None or self.b is None:
            assert self.match is not None
            raise ValueError(need_kq(self.match, self.name, PHOTON_TABLES))
        return kq_fit(tpr2010, self.a, self.b, self.tpr_co60)

    @property
    def has_table(self) -> bool:
        return bool(self.kq_table)

    def kq_from_table(self, tpr2010: float) -> float:
        """kQ,Q0 by linear interpolation in Rev.1 Table 16 (TPR20,10 0.56-0.82)."""
        if not self.kq_table:
            raise ValueError(f"{self.name} is not in TRS-398 Rev.1 Table 16")
        return interpolate(tpr2010, self.tpr_columns, self.kq_table)

    def legacy_kq_2000(self, tpr2010: float) -> float | None:
        """Superseded TRS-398 (2000) Table 14 value, or None if this chamber was not listed."""
        legacy = data.photon_kq_legacy()
        for row in legacy["chambers"]:
            if row["id"] == self.id:
                cols = legacy["tpr_columns"]
                if not cols[0] <= tpr2010 <= cols[-1]:
                    return None
                return interpolate(tpr2010, cols, row["kq_table"])
        return None

    def similar_chamber(self) -> "Chamber | None":
        return None if self.similar_to is None else get_chamber(self.similar_to)

    def search_keys(self) -> set[str]:
        keys = {self.id, self.name, self.model, f"{self.manufacturer} {self.model}", *self.aliases}
        keys |= {f"{self.manufacturer} {alias}" for alias in self.aliases}
        return {_norm(k) for k in keys if k}


def _norm(text: str) -> str:
    text = text.lower().replace("ö", "o")
    return re.sub(r"[^a-z0-9]", "", text)


@cache
def all_chambers() -> tuple[Chamber, ...]:
    """Rev.1 Table 16 chambers, followed by the supplementary chambers (``in_rev1`` False)."""
    table = data.photon_kq()
    cols = tuple(table["tpr_columns"])
    out = []
    for row in table["chambers"]:
        length_mm = row.get("cavity_length_mm")
        out.append(
            Chamber(
                id=row["id"],
                name=row["name"],
                manufacturer=row["manufacturer"],
                model=row["model"],
                a=row["a"],
                b=row["b"],
                kq_table=tuple(row["kq_table"]),
                tpr_columns=cols,
                cavity_length_cm=None if length_mm is None else length_mm / 10.0,
                reference_class=row["reference_class"],
                note=row["note"],
                aliases=tuple(row["aliases"]),
            )
        )
    extra = data.photon_kq_supplementary()
    lo, hi = extra["tpr_fit_range"]
    for row in extra["chambers"]:
        length_mm = row.get("cavity_length_mm")
        out.append(
            Chamber(
                id=row["id"],
                name=row["name"],
                manufacturer=row["manufacturer"],
                model=row["model"],
                a=row["a"],
                b=row["b"],
                kq_table=(),
                tpr_columns=(),
                cavity_length_cm=None if length_mm is None else length_mm / 10.0,
                reference_class=row["reference_class"],
                note=row["note"],
                aliases=tuple(row["aliases"]),
                tpr_co60=row["tpr_co60"],
                in_rev1=False,
                source="Alissa et al. 2022, Phys. Med. 94:17-23",
                similar_to=row.get("similar_to"),
                fit_range=(lo, hi),
            )
        )
    rev1 = {ch.id: ch for ch in out if ch.in_rev1}
    names = {ch.id: ch.name for ch in rev1.values()}
    for row in data.chamber_matches()["chambers"]:
        if row["type"] != "cylindrical":
            continue
        match = ChamberMatch.from_row(row["photon"], names)
        to = rev1[match.chamber_id] if match.chamber_id else None
        length_mm = row["cavity_length_mm"]
        out.append(
            Chamber(
                id=row["id"],
                name=row["name"],
                manufacturer=row["manufacturer"],
                model=row["model"],
                a=to.a if to else None,
                b=to.b if to else None,
                kq_table=to.kq_table if to else (),
                tpr_columns=to.tpr_columns if to else (),
                cavity_length_cm=None if length_mm is None else length_mm / 10.0,
                reference_class=row["reference_class"],
                note=row["note"],
                aliases=tuple(row["aliases"]),
                in_rev1=False,
                source=f"TRS-398 Rev.1 {PHOTON_TABLES}, values of the {to.name}" if to else "to be entered",
                match=match,
                cavity_radius_mm=row["cavity_radius_mm"],
            )
        )
    return tuple(out)


def rev1_chambers() -> tuple[Chamber, ...]:
    """Only the 23 chamber types of TRS-398 Rev.1 Table 16."""
    return tuple(c for c in all_chambers() if c.in_rev1)


def library_order(chambers: Iterable[AnyChamber]) -> list[AnyChamber]:
    """Alphabetical, so that each manufacturer's chambers are together; "Other chamber" comes last."""
    return sorted(chambers, key=lambda c: (c.id.startswith("other_"), c.name.lower()))


def find_chambers(query: str, limit: int = 5) -> list[Chamber]:
    """Chambers whose names resemble ``query``, best first."""
    q = _norm(str(query))
    if not q:
        return []
    exact, partial = [], []
    for ch in all_chambers():
        keys = ch.search_keys()
        if q in keys:
            exact.append(ch)
        elif any(q in k for k in keys):
            partial.append(ch)
    if exact or partial:
        return (exact + partial)[:limit]
    index = {k: ch for ch in all_chambers() for k in ch.search_keys()}
    close = get_close_matches(q, index, n=limit * 3, cutoff=0.6)
    seen, result = set(), []
    for key in close:
        ch = index[key]
        if ch.id not in seen:
            seen.add(ch.id)
            result.append(ch)
    return result[:limit]


def get_chamber(query: "str | Chamber") -> Chamber:
    """Resolve a chamber by id, model, name or alias (e.g. ``"30013"``, ``"NE2571"``, ``"FC65-G"``).

    Raises :class:`ChamberNotFound` (with suggestions) when nothing or more than one chamber matches.
    """
    if isinstance(query, Chamber):
        return query
    q = _norm(str(query))
    exact = [ch for ch in all_chambers() if q in ch.search_keys()]
    if len(exact) == 1:
        return exact[0]
    if len(exact) > 1:
        raise ChamberNotFound(query, exact, ambiguous=True)
    partial = [ch for ch in all_chambers() if q and any(q in k for k in ch.search_keys())]
    if len(partial) == 1:
        return partial[0]
    if len(partial) > 1:
        raise ChamberNotFound(query, partial, ambiguous=True)
    from .electrons import electron_chambers

    for e in electron_chambers():
        if not e.cylindrical and q in e.search_keys():
            raise ChamberNotFound(query, message=f"{e.name} is a plane-parallel chamber: TRS-398 Rev.1 has no kQ for it in "
                                                 "high-energy photon beams. Use a cylindrical chamber.")
    raise ChamberNotFound(query, find_chambers(query))
