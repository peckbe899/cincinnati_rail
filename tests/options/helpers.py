"""Shared steps of the options tests: Line 6 with scenarios on it, each made by one edit as Ben would make it, and the
script that writes ``fixtures/rows_line6.json`` from the real jobs:

    .venv/bin/python -m tests.options.helpers

The fixture is one answer of the endpoint (``options_rows/0``): main, a scenario with a moved bend point, one with a
removed station, one that is main on this line, and one whose bend point the train cannot climb. The app's unit tests
read it too, so its shape is the contract between the two."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path
from typing import Any

from region.core.view import View
from tests.importers.helpers import MAIN, all_records, fresh_copy, section_of
from tests.railsim.conftest import route_of

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "rows_line6.json"
BENT, REMOVED, SAME, STALLED = "bend-moved", "one-station-less", "same-as-main", "too-steep"
LAYERS = ["main", BENT, REMOVED, SAME, STALLED]
STATION = "Forest"
"""The station the scenario ``one-station-less`` takes away."""


def view(layer: str) -> View:
    return View(layer=layer)


def scenario(store: Any, name: str) -> View:
    store.create_layer(name, tier="scenario", parent="main", by="ben")
    return view(name)


def ids_of(store: Any, line: str = "Line_6") -> tuple[str, str]:
    """``(route id, section id)``."""
    return route_of(store, line)["id"], section_of(store, line)["id"]


def edit_profile(store: Any, v: View, change: Any, line: str = "Line_6") -> dict[str, Any]:
    """Save the line's profile in the view with ``change(data)`` made to it."""
    sid = section_of(store, line)["id"]
    rec = all_records(store, "profile", v, parent=sid)[0]
    data = json.loads(json.dumps(rec["data"]))
    change(data)
    return store.put(
        {"kind": "profile", "id": rec["id"], "data": data, "geom": rec.get("geom")},
        v,
        if_match=f'"{rec["layer"]}:{rec["version"]}"',
        by="ben",
    )


def nearest(data: dict[str, Any], c: float) -> int:
    return min(range(len(data["pvi"])), key=lambda i: abs(data["pvi"][i][0] - c))


def move_bend(store: Any, v: View, c: float, dz: float) -> None:
    """Move the bend point nearest chainage ``c`` up by ``dz`` metres."""

    def change(data: dict[str, Any]) -> None:
        data["pvi"][nearest(data, c)][1] += dz

    edit_profile(store, v, change)


def platform(store: Any, name: str, line: str = "Line_6") -> str:
    sid = section_of(store, line)["id"]
    return next(p["id"] for p in all_records(store, "platform", MAIN, parent=sid) if p["data"]["name"] == name)


def remove_station(store: Any, v: View, name: str) -> None:
    pid = platform(store, name)

    def change(data: dict[str, Any]) -> None:
        data["del"] = [*(data.get("del") or []), pid]

    edit_profile(store, v, change)


def make_scenarios(store: Any) -> None:
    move_bend(store, scenario(store, BENT), 15000.0, 3.0)
    remove_station(store, scenario(store, REMOVED), STATION)
    scenario(store, SAME)
    move_bend(store, scenario(store, STALLED), 26200.0, 90.0)


def registry() -> Any:
    from region.ext.options.jobs import JOB_TYPES
    from tests.railsim.conftest import registry as chain_registry

    reg = chain_registry()
    for jt in JOB_TYPES:
        reg.register(jt)
    return reg


def chain(store: Any, engine: Any) -> Any:
    """Plans and runs the options jobs with all they need, in this process (``tests/railsim/conftest.py``)."""
    from tests.railsim.conftest import Chain

    return Chain(store, engine, reg=registry())


def rows_by_hand(store: Any, engine: Any, layers: list[str] | None = None) -> dict[str, Any]:
    """The endpoint's answer made without the hub: every job run in this process."""
    from region.core.errors import Invalid
    from region.ext.options.contract import ROWS

    rid, sid = ids_of(store)
    ch = chain(store, engine)
    rows = []
    for layer in layers or LAYERS:
        v = view(layer)
        row: dict[str, Any] = {"layer": layer, "view": v.token()}
        for half in ("times", "design"):
            try:
                plan, out = ch.compute(f"options.{half}", rid, v)
                row[half] = {"state": "ok", "key": plan.key, "error": None, "data": out.meta}
            except Invalid as e:  # the train cannot climb this design: the row says so
                row[half] = {"state": "error", "key": None, "error": e.detail, "data": None}
        rows.append(row)
    length = float(section_of(store, "Line_6")["data"]["length_m"])
    return {"contract": ROWS, "route_id": rid, "section_id": sid, "length_m": length, "rows": rows}


def main() -> None:
    from region.core import fsio
    from region.enginehost import Pool

    with tempfile.TemporaryDirectory(prefix="crhub-options-") as d, fsio.allow_writes(d), Pool(size=2) as pool:
        pool.start()
        store = fresh_copy(Path(d))
        try:
            make_scenarios(store)
            out = rows_by_hand(store, pool)
        finally:
            store.close()
    FIXTURE.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(out, indent=1, ensure_ascii=False) + "\n"
    FIXTURE.write_text(text, encoding="utf-8", newline="\n")
    for r in out["rows"]:
        t, g = r["times"], r["design"]["data"]
        trips = [x["trip_s"] for x in t["data"]["directions"]] if t["data"] else t["error"]
        print(r["layer"], trips, g["summary"]["maxG"], sum(not s["deleted"] for s in g["stations"]))


if __name__ == "__main__":
    main()
