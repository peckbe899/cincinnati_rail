"""The two options jobs over the real records (plan section 4.1): they copy members and work out nothing, their keys
follow the results they copy, and a line drawn on another design than its saved one says so."""

from __future__ import annotations

import json
from collections import Counter
from typing import Any

import pytest

from region.jobs.contract import check_contract
from region.jobs.registry import check_job_type, default_registry
from tests.importers.helpers import MAIN, fresh_copy, read_only
from tests.options import helpers as H


def _jobs():
    from region.ext.options import jobs as J

    return J


def _models():
    from region.ext.options import contract as K

    return K


def test_the_two_job_types_are_valid_and_found():
    J = _jobs()
    assert [(jt.name, jt.scope, jt.host, jt.priority) for jt in J.JOB_TYPES] == [
        ("options.times", "route", "thread", 4),
        ("options.design", "route", "thread", 4),
    ]
    reg = default_registry()
    for jt in J.JOB_TYPES:
        assert check_job_type(jt) == [], jt.name
        assert jt.name in reg


def test_both_keep_the_job_contract_on_line_6(pool):
    J = _jobs()
    with read_only() as store:
        rid, _sid = H.ids_of(store)
        for jt in J.JOB_TYPES:
            check_contract(jt, store, rid, MAIN, engine=pool, registry=H.registry())


def test_every_member_is_the_upstream_results_own(pool):
    """Line 6, main: each number is the very number of the run, the solve or the station facts, unrounded, and the
    tally adds up to their lists of findings."""
    with read_only() as store:
        rid, sid = H.ids_of(store)
        ch = H.chain(store, pool)
        times = ch.compute("options.times", rid, MAIN)[1].meta
        design = ch.compute("options.design", rid, MAIN)[1].meta
        run = ch.compute("railsim.run", rid, MAIN)[1].meta
        solve = ch.compute("profiles.solve_structure", sid, MAIN)[1].meta
        facts = ch.compute("profiles.station_facts", sid, MAIN)[1].meta
    K = _models()
    K.OptionsTimes.model_validate(times)
    K.OptionsDesign.model_validate(design)

    assert (times["year"], times["era"], times["train"]) == (run["year"], run["era"]["name"], run["train"]["name"])
    assert times["round_trip_s"] == run["round_trip_s"]
    assert len(times["directions"]) == 2
    for mine, theirs in zip(times["directions"], run["directions"], strict=True):
        assert mine == {k: theirs[k] for k in mine} and set(mine) == set(K.DIRECTION)
    assert times["curves"] == [[c["c0_m"], c["c1_m"], c["radius_m"]] for c in run["curves"]] and times["curves"]

    assert design["section_id"] == sid and design["stations_note"] is None
    assert design["summary"] == {k: solve["summary"][k] for k in design["summary"]}
    assert design["design"] == {k: solve["design"][k] for k in ("source", "note", "reframed")}
    assert len(design["stations"]) == len(facts["stations"]) == 33
    for mine, theirs in zip(design["stations"], facts["stations"], strict=True):
        assert mine == {k: theirs[k] for k in mine} and set(mine) == set(K.STATION)

    count = Counter()
    for f in design["flags"]:
        count[(f["from"], f["kind"], f["sev"], f["pending"], f["deleted"])] += f["n"]
    want = Counter(("solve", f["kind"], f["sev"], bool(f.get("pending")), False) for f in solve["flags"])
    want += Counter(
        ("station", f["kind"], f["sev"], False, s["deleted"]) for s in facts["stations"] for f in s["flags"]
    )
    assert count == want and len(design["flags"]) == len(count)


def test_a_scenario_equal_to_main_has_mains_keys(pool, write_root):
    store = fresh_copy(write_root)
    try:
        rid, _sid = H.ids_of(store)
        ch = H.chain(store, pool)
        first = [ch.compute(t, rid, MAIN)[0].key for t in ("options.times", "options.design")]
        runs = dict(ch.runs)
        v = H.scenario(store, "same")
        assert [ch.compute(t, rid, v)[0].key for t in ("options.times", "options.design")] == first
        assert ch.runs == runs
        # a bend point moved there gives it keys of its own, and leaves main's
        H.move_bend(store, v, 15000.0, 3.0)
        moved = [ch.compute(t, rid, v)[0].key for t in ("options.times", "options.design")]
        assert not set(moved) & set(first)
        assert [ch.settle(t, rid, MAIN).key for t in ("options.times", "options.design")] == first
    finally:
        store.close()


@pytest.mark.parametrize(
    ("line", "words"), [("Line_10", "no saved station levels"), ("Line_2b", "saved against other stops")]
)
def test_a_line_drawn_on_another_design_never_shows_the_saved_profiles_stations(pool, line, words):
    """The sheet lays the design in before it works out its stations, the hub's station facts read the profile as
    saved: the row leaves the stations out and says why. What comes from the whole solve is shown."""
    with read_only() as store:
        rid, sid = H.ids_of(store, line)
        ch = H.chain(store, pool)
        design = ch.compute("options.design", rid, MAIN)[1].meta
        solve = ch.compute("profiles.solve_structure", sid, MAIN)[1].meta
    _models().OptionsDesign.model_validate(design)
    assert design["stations"] == [] and words in design["stations_note"]
    assert not [f for f in design["flags"] if f["from"] == "station"]
    assert design["summary"]["maxG"] == solve["summary"]["maxG"] and sum(f["n"] for f in design["flags"]) == len(
        solve["flags"]
    )


def test_the_fixture_is_an_answer_of_the_endpoint():
    """``rows_line6.json``, which the app's tests read too: the shape of ``options_rows/0``, and the five cases."""
    d: dict[str, Any] = json.loads(H.FIXTURE.read_text(encoding="utf-8"))
    _models().OptionsRows.model_validate(d)
    assert [r["layer"] for r in d["rows"]] == H.LAYERS
    main, bent, less, same, stalled = d["rows"]
    assert same["times"] == main["times"] and same["design"] == main["design"]
    assert bent["times"]["key"] != main["times"]["key"] and bent["design"]["key"] != main["design"]["key"]

    def live(r: dict[str, Any]) -> int:
        return sum(not s["deleted"] for s in r["design"]["data"]["stations"])

    assert live(less) == live(main) - 1
    assert stalled["times"]["state"] == "error" and stalled["times"]["data"] is None
    assert stalled["times"]["error"].startswith("the train stalls at ")
    assert stalled["design"]["state"] == "ok" and stalled["design"]["data"]["summary"]["maxG"] > 400
