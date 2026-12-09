"""Ionization chamber catalogue with Rev.1 kQ data and forgiving name lookup."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from difflib import get_close_matches
from functools import cache

from . import data
from .beam_quality import interpolate, kq_fit


class ChamberNotFound(LookupError):
    """Raised when a chamber name cannot be resolved. ``suggestions`` holds close matches."""

    def __init__(self, query: str, suggestions: list["Chamber"] | None = None, ambiguous: bool = False):
        self.query = query
        self.suggestions = suggestions or []
        self.ambiguous = ambiguous
        names = ", ".join(c.name for c in self.suggestions)
        if ambiguous:
            msg = f"{query!r} matches several chambers: {names}"
        elif names:
            msg = f"No chamber called {query!r}. Did you mean: {names}?"
        else:
            msg = f"No chamber called {query!r} in TRS-398 Rev.1 Table 16"
        super().__init__(msg)


@dataclass(frozen=True)
class Chamber:
    id: str
    name: str
    manufacturer: str
    model: str
    a: float
    b: float
    kq_table: tuple[float, ...]
    tpr_columns: tuple[float, ...]
    cavity_length_cm: float | None = None
    reference_class: bool = True
    note: str = ""
    aliases: tuple[str, ...] = field(default_factory=tuple)

    def kq(self, tpr2010: float) -> float:
        """kQ,Q0 (Q0 = 60Co) from the Rev.1 analytical fit."""
        return kq_fit(tpr2010, self.a, self.b)

    def kq_from_table(self, tpr2010: float) -> float:
        """kQ,Q0 by linear interpolation in Rev.1 Table 16 (TPR20,10 0.56-0.82)."""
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

    def search_keys(self) -> set[str]:
        keys = {self.id, self.name, self.model, f"{self.manufacturer} {self.model}", *self.aliases}
        keys |= {f"{self.manufacturer} {alias}" for alias in self.aliases}
        return {_norm(k) for k in keys if k}


def _norm(text: str) -> str:
    text = text.lower().replace("ö", "o")
    return re.sub(r"[^a-z0-9]", "", text)


@cache
def all_chambers() -> tuple[Chamber, ...]:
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
    return tuple(out)


def find_chambers(query: str, limit: int = 5) -> list[Chamber]:
    """Chambers whose names resemble ``query``, best first."""
    q = _norm(query)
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
    q = _norm(query)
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
    raise ChamberNotFound(query, find_chambers(query))
