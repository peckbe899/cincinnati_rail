"""The options feature's contracts: ``options_times/0`` and ``options_design/0`` (the two jobs' results) and
``options_rows/0`` (the endpoint's answer), as pydantic models, so ``openapi.json`` and the app's generated types carry
them; and ``times_of`` and ``design_of``, which copy the members out of the results they come from.

**Copy, never derive.** Every number is the number of the result it comes from, not rounded. The one thing made here is
the tally of the findings: how many there are of each origin, kind and severity, so a row does not carry some hundred
findings with their places. Which of them the line sheet lists, and how it counts them, is the app's to know.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

TIMES = "options_times/0"
DESIGN = "options_design/0"
ROWS = "options_rows/0"
MAX_LAYERS = 12
"""The most rows one table shows, the base included."""


class _Closed(BaseModel):
    model_config = ConfigDict(extra="forbid")


class OptionsDirection(_Closed):
    dir: int = Field(description="1 is rising section chainage, -1 falling.")
    label: str
    from_: str = Field(alias="from")
    to: str
    stops: int
    running_s: float
    dwell_s: float
    trip_s: float
    scheduled_s: float | None
    average_kmh: float
    max_kmh: float


class OptionsTimes(_Closed):
    """``options_times/0``: the members of a route's saved run the options table shows."""

    contract: Literal["options_times/0"]
    year: int | None
    era: str | None
    train: str
    directions: list[OptionsDirection]
    round_trip_s: float
    curves: list[tuple[float, float, float]] = Field(
        description="The curves the run uses, each [c0_m, c1_m, radius_m]."
    )


class OptionsDeepest(_Closed):
    d: float = Field(description="Metres from the ground down to the rail.")
    c: float = Field(description="Section chainage, metres.")


class OptionsHighest(_Closed):
    h: float = Field(description="Metres from the ground up to the rail.")
    c: float = Field(description="Section chainage, metres.")


class OptionsSummary(_Closed):
    len: dict[str, float] = Field(description="Metres of line by drawn structure type.")
    maxG: float = Field(
        description="The steepest straight between bends, per mille; the sign is that of rising chainage."
    )
    maxGc: float | None
    deepest: OptionsDeepest | None
    highest: OptionsHighest | None
    sumps: int


class OptionsStation(_Closed):
    platform_id: str
    name: str
    c_m: float
    depth_m: float | None = Field(description="Ground minus rail at the platform centre (below 0 above ground).")
    type: str | None
    deleted: bool


class OptionsFlags(_Closed):
    from_: Literal["solve", "station"] = Field(alias="from")
    kind: str
    sev: str
    pending: bool = Field(description="A crossing with a line whose profile is not set yet.")
    deleted: bool = Field(description="A finding of a removed station.")
    n: int


class OptionsDesignOf(_Closed):
    source: Literal["saved", "default", "partial"]
    note: str
    reframed: bool


class OptionsDesign(_Closed):
    """``options_design/0``: the members of a section's whole solve and station facts the options table shows."""

    contract: Literal["options_design/0"]
    section_id: str
    length_m: float
    summary: OptionsSummary
    stations: list[OptionsStation]
    flags: list[OptionsFlags]
    design: OptionsDesignOf
    ground_source: str | None = Field(description="line_file or region.")
    stations_note: str | None = Field(description="Why the station figures are missing; null when they are here.")


CellState = Literal["ok", "updating", "pending", "error"]


class OptionsTimesCell(_Closed):
    state: CellState = Field(
        description="ok: current. updating: the last known value, a new one on its way. pending: none yet. "
        "error: it could not be worked out, see error."
    )
    key: str | None = Field(description="The result data is the meta of; null when there is no data.")
    error: str | None = Field(description="Why, in plain words; null unless state is error.")
    data: OptionsTimes | None


class OptionsDesignCell(_Closed):
    state: CellState
    key: str | None
    error: str | None
    data: OptionsDesign | None


class OptionsRow(_Closed):
    layer: str
    view: str = Field(description="The view token its result events carry.")
    times: OptionsTimesCell
    design: OptionsDesignCell


class OptionsRows(_Closed):
    """``options_rows/0``: one line in several scenarios, a row each, in the order asked."""

    contract: Literal["options_rows/0"]
    route_id: str
    section_id: str
    length_m: float
    rows: list[OptionsRow]


class OptionsReleaseIn(_Closed):
    layers: list[str] = Field(min_length=1, max_length=MAX_LAYERS, description="main and scenarios, a row each.")
    year: int | None = None
    month: int | None = Field(None, ge=1, le=12)
    tl: Literal["canon", "real"] = "canon"
    pane: str = Field("", max_length=40, description="Which table asks, when a client has several.")


class OptionsRowsIn(OptionsReleaseIn):
    ask: bool = Field(True, description="Have what is missing worked out, and keep the rows fresh for watch_s.")
    watch_s: float = Field(600, gt=0, le=86400)


DIRECTION = (
    "dir",
    "label",
    "from",
    "to",
    "stops",
    "running_s",
    "dwell_s",
    "trip_s",
    "scheduled_s",
    "average_kmh",
    "max_kmh",
)
SUMMARY = ("len", "maxG", "maxGc", "deepest", "highest", "sumps")
STATION = ("platform_id", "name", "c_m", "depth_m", "type", "deleted")


def times_of(run: Mapping[str, Any]) -> dict[str, Any]:
    """``options_times/0`` out of a ``run_result/0``."""
    return {
        "contract": TIMES,
        "year": run["year"],
        "era": (run.get("era") or {}).get("name"),
        "train": run["train"]["name"],
        "directions": [{k: d[k] for k in DIRECTION} for d in run["directions"]],
        "round_trip_s": run["round_trip_s"],
        "curves": [[c["c0_m"], c["c1_m"], c["radius_m"]] for c in run["curves"]],
    }


def _tally(origin: str, flags: Iterable[tuple[Mapping[str, Any], bool]]) -> list[dict[str, Any]]:
    n = Counter((str(f["kind"]), str(f["sev"]), bool(f.get("pending")), deleted) for f, deleted in flags)
    return [
        {"from": origin, "kind": kind, "sev": sev, "pending": pending, "deleted": deleted, "n": count}
        for (kind, sev, pending, deleted), count in sorted(n.items())
    ]


def design_of(
    section_id: str,
    length_m: float,
    solve: Mapping[str, Any],
    facts: Mapping[str, Any] | None,
    stations_note: str | None = None,
) -> dict[str, Any]:
    """``options_design/0`` out of the meta of ``profiles.solve_structure`` and of ``profiles.station_facts`` (None,
    with the reason in ``stations_note``, for a line whose station facts are not of the design the sheet draws)."""
    stations = (facts or {}).get("stations") or []
    summary = solve["summary"]
    design = solve["design"]
    return {
        "contract": DESIGN,
        "section_id": section_id,
        "length_m": length_m,
        "summary": {k: summary.get(k) for k in SUMMARY},
        "stations": [{k: s[k] for k in STATION} for s in stations],
        "flags": [
            *_tally("solve", ((f, False) for f in solve["flags"])),
            *_tally("station", ((f, bool(s["deleted"])) for s in stations for f in s["flags"])),
        ],
        "design": {k: design[k] for k in ("source", "note", "reframed")},
        # a solve that says nothing of its ground read the line file's (region/ext/profiles/jobs.py, "The ground")
        "ground_source": (solve.get("ground_source") or {}).get("source") or "line_file",
        "stations_note": stations_note,
    }


__all__ = [
    "DESIGN",
    "MAX_LAYERS",
    "ROWS",
    "TIMES",
    "OptionsDesign",
    "OptionsReleaseIn",
    "OptionsRows",
    "OptionsRowsIn",
    "OptionsTimes",
    "design_of",
    "times_of",
]
