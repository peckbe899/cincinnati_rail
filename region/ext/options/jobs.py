"""The options feature's job types (scope: a route; host: a thread; priority 4, behind the open sheet's chain):

- ``options.times@1`` needs ``railsim.run`` and copies the members the options table shows (``contract.times_of``);
- ``options.design@1`` needs ``profiles.solve_structure`` and ``profiles.station_facts`` of the route's one section
  and copies the summary, the stations and a tally of the findings (``contract.design_of``).

Two jobs, so the design figures arrive before the run, and a design the train cannot climb (a failed run) still shows
them. They have goals of their own, so the table never changes how urgent the sheet's are. Both are a few milliseconds
of copying: a scenario whose upstream results are main's has main's keys here too, and runs neither.

**A line drawn on a design that is not its saved profile** (Lines 10, 11 and 13 have no saved levels; Line 2b was
saved against other stops). ``profiles.station_facts`` reads the profile as saved, while the sheet lays the design in
first, so its depths would not be the sheet's. The whole solve says which design it drew (its ``design``): when that is
not the saved one, the stations are left out and ``stations_note`` says why.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from region.core.errors import Invalid, NotFound
from region.core.protocols import Output

from . import contract as K

TIMES = "options.times"
DESIGN = "options.design"
RUN = "railsim.run"
SOLVE_STRUCTURE = "profiles.solve_structure"
STATION_FACTS = "profiles.station_facts"
CODE_FILES = ("repo://region/ext/options/contract.py",)

NO_LEVELS = (
    "this line has no saved station levels: the sheet draws it on a default design, and its station figures are not "
    "worked out for the table"
)
SOME_LEVELS = (
    "some stations of this line have no saved level: the sheet draws them at a default one, and the station figures "
    "are not worked out for the table"
)
OLD_FRAME = (
    "this line's profile was saved against other stops: the sheet draws it moved onto the present ones, and its "
    "station figures are not worked out for the table"
)


def one_section(ctx: Any, route_id: str) -> dict[str, Any]:
    """The route's section (a run stands for one, as in ``railsim.run``)."""
    if ctx.read("route", route_id) is None:
        raise NotFound(f"no route {route_id}", kind="route", id=route_id)
    found = ctx.list("section", parent=route_id)
    if len(found) != 1:
        raise Invalid(f"route {route_id} has {len(found)} sections; the options table shows lines of one section")
    return found[0]


def stations_note(design: Mapping[str, Any]) -> str | None:
    """Why the saved profile's station facts are not those of the design the sheet draws, or None when they are."""
    if design.get("reframed"):
        return OLD_FRAME
    return {"default": NO_LEVELS, "partial": SOME_LEVELS}.get(str(design.get("source")))


class OptionsTimes:
    """``options.times@1`` (see the module doc)."""

    name = TIMES
    version = "1"
    scope = "route"
    host = "thread"
    priority = 4
    timeout_s = 30.0
    code_files = CODE_FILES

    def plan(self, ctx: Any, scope_id: str) -> dict[str, Any]:
        return {"run": ctx.need(RUN, scope_id)}

    def run(self, inputs: dict[str, Any], rt: Any) -> Output:
        return Output(meta=K.times_of(rt.upstream(inputs["run"]).meta))


class OptionsDesign:
    """``options.design@1`` (see the module doc)."""

    name = DESIGN
    version = "1"
    scope = "route"
    host = "thread"
    priority = 4
    timeout_s = 30.0
    code_files = CODE_FILES

    def plan(self, ctx: Any, scope_id: str) -> dict[str, Any]:
        sec = one_section(ctx, scope_id)
        return {
            "section_id": sec["id"],
            "length_m": sec["data"]["length_m"],
            "solve": ctx.need(SOLVE_STRUCTURE, sec["id"]),
            "facts": ctx.need(STATION_FACTS, sec["id"]),
        }

    def run(self, inputs: dict[str, Any], rt: Any) -> Output:
        solve = rt.upstream(inputs["solve"]).meta
        note = stations_note(solve["design"])
        facts = rt.upstream(inputs["facts"]).meta if note is None else None
        return Output(meta=K.design_of(inputs["section_id"], inputs["length_m"], solve, facts, note))


OPTIONS_TIMES = OptionsTimes()
OPTIONS_DESIGN = OptionsDesign()
JOB_TYPES = [OPTIONS_TIMES, OPTIONS_DESIGN]

__all__ = ["DESIGN", "JOB_TYPES", "OPTIONS_DESIGN", "OPTIONS_TIMES", "TIMES", "OptionsDesign", "OptionsTimes"]
