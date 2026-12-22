"""A train that cannot climb a grade (``region/ext/railsim/standstill.py``): said at once with where it stands, and no
number of a run that gets through is touched.

railsim's own simulator steps such a train at rest a million times (some 8 s a direction) and then sets it down at the
next stop, so the run answers with a time that is too short. The line is Line 6 as railsim builds it (the KMZ, read
here as the reference), with a ramp laid on it between two stops."""

from __future__ import annotations

import re
import time
from typing import Any

import numpy as np
import pytest

from region.core.errors import Invalid
from tests.railsim import parity as P
from tests.railsim.test_adapter import Files, legacy_route, legacy_route_input


def _parts(rise: float = 0.0, at: float = 0.0, length: float = 300.0) -> dict[str, Any]:
    """The RouteInput and settings of Line 6 with ``rise`` metres gained over ``length`` from ``at`` (a step up:
    forward climbs it, the other way runs down it)."""
    from region.ext.railsim.legacy import run_settings

    meta, arrays = legacy_route_input(legacy_route())
    s = arrays["s_m"]
    arrays = {**arrays, "rail_z_m": arrays["rail_z_m"] + np.clip((s - at) / length, 0.0, 1.0) * rise}
    return {
        "meta": meta,
        "arrays": arrays,
        "settings": run_settings(Files(), {"id": None, "data": {"key": "Line_6"}}, None),
    }


def _between(k: int) -> float:
    """A place 400 m past the ``k``th stop's centre, clear of both platforms."""
    st = legacy_route().stations
    assert st[k + 1].s - st[k].s > 900
    return float(st[k].s) + 400.0


def _wide_gap() -> int:
    st = legacy_route().stations
    return next(k for k in range(3, len(st) - 1) if st[k + 1].s - st[k].s > 1200)


def test_a_grade_the_train_cannot_climb_is_said_at_once():
    from region.ext.railsim.adapter import run_route
    from region.ext.railsim.standstill import Stalled

    at = _between(_wide_gap())
    p = _parts(rise=150.0, at=at)  # 500 per mille
    t = time.perf_counter()
    with pytest.raises(Stalled) as e:
        run_route(p["meta"], p["arrays"], p["settings"])
    assert time.perf_counter() - t < 3.0  # railsim's own million steps take some 8 s
    assert isinstance(e.value, Invalid) and e.value.code == "stalled"
    (row,) = e.value.extra["stalls"]
    assert row["dir"] == 1 and row["toward"] == legacy_route().stations[-1].name
    assert at < row["c_m"] < at + 300 + 150  # its front on the ramp, or its tail still on it
    assert 140 < row["limit_permille"] < 160 < row["grade_permille"] <= 510
    assert re.fullmatch(
        r"the train stalls at \d+\+\d{3} on \d+ per mille toward .+ \(it can start on at most \d+ there\)",
        e.value.detail,
    )


def test_both_directions_are_named_when_the_train_stalls_both_ways():
    from region.ext.railsim.adapter import run_route
    from region.ext.railsim.standstill import Stalled

    at = _between(_wide_gap())
    p = _parts()
    s = p["arrays"]["s_m"]
    p["arrays"]["rail_z_m"] = p["arrays"]["rail_z_m"] + 150.0 * np.clip(1 - np.abs(s - at - 300) / 300, 0, 1)
    with pytest.raises(Stalled) as e:
        run_route(p["meta"], p["arrays"], p["settings"])
    assert [r["dir"] for r in e.value.extra["stalls"]] == [1, -1]
    assert " and at " in e.value.detail


def test_railsim_itself_stands_still_there_for_good():
    """The place ``Stalled`` names is where railsim's own simulator stops getting anywhere: the plain ``Simulator`` on
    the same track asks for the forces at rest at that same front, thousands of times running, clock and all."""
    from railsim.dynamics import Simulator, Stop
    from region.ext.railsim import adapter
    from region.ext.railsim.standstill import GuardedSimulator, Stalled

    p = _parts(rise=150.0, at=_between(_wide_gap()))
    parts = adapter.build(p["meta"], p["arrays"], p["settings"])
    from railsim import app

    seq, stop_s, dwell, jumps = app._stops_for(parts["route"], parts["train"], False, parts["dwell_of"])
    stops = [Stop(s, st.name, d, j) for s, st, d, j in zip(stop_s, seq, dwell, jumps, strict=True)]
    td = parts["route"].track_data(2.0)

    class Enough(Exception):
        pass

    class Watched(Simulator):
        rest = 0
        front = 0.0

        def _idx(self, s: float) -> int:
            self.rest = self.rest + 1 if s == self.front else 0
            self.front = s
            if self.rest > 5000:
                raise Enough
            return super()._idx(s)

    plain = Watched(parts["train"], td, parts["driver"])
    with pytest.raises(Enough):
        plain.run(stops)
    with pytest.raises(Stalled) as e:
        GuardedSimulator(parts["train"], td, parts["driver"]).run(stops)
    assert e.value.front_m == plain.front


def test_a_steep_grade_it_can_climb_runs_and_every_number_is_railsims():
    """The guarded run is ``app.run_direction``'s, bit for bit, on Line 6 as it is and with 80 per mille more under one
    leg, which it climbs."""
    from railsim import app
    from region.ext.railsim import adapter

    at = _between(_wide_gap())
    trips = []
    for rise in (0.0, 24.0):
        p = _parts(rise=rise, at=at)
        parts = adapter.build(p["meta"], p["arrays"], p["settings"])
        for rev in (False, True):
            args = (parts["route"], parts["train"], parts["driver"], parts["dwell_of"], rev)
            kw = {"ds": 2.0, "stop_position": "far_end", "reversal_min_s": 240.0}
            ours, theirs = adapter.run_direction(*args, **kw), app.run_direction(*args, **kw)
            assert ours.label == theirs.label and ours.stop_s == theirs.stop_s and ours.dwell == theirs.dwell
            for name in ("t", "s", "v", "a", "front_limit"):
                assert getattr(ours.run, name).tobytes() == getattr(theirs.run, name).tobytes(), (rise, rev, name)
            for name in ("arrivals", "departures", "energy_traction_kwh", "energy_regen_kwh"):
                assert getattr(ours.run, name) == getattr(theirs.run, name), (rise, rev, name)
            if not rev:
                trips.append(ours.run.arrivals[-1])
    assert trips[1] != trips[0]  # the ramp was on the track


def test_a_train_that_can_only_just_start_is_never_called_stalled():
    """From rest on one long grade: up to 98 % of the grade the sentence calls the most it can start on, the train gets
    away and every number is railsim's; at 102 % it stalls. So the guard hides no run that would finish."""
    from railsim.dynamics import Simulator, Stop, TrackData
    from region.ext.railsim import adapter
    from region.ext.railsim.standstill import GuardedSimulator, Stalled

    p = _parts()
    parts = adapter.build(p["meta"], p["arrays"], p["settings"])
    s = np.arange(0.0, 2002.0, 2.0)

    def on(permille: float) -> tuple[Any, Any, list[Any]]:
        flat = np.zeros(len(s))
        td = TrackData(2.0, s, flat + 20.0, s * permille / 1000, flat, flat.astype(bool))
        return parts["train"], td, [Stop(300.0, "low", 0.0), Stop(1700.0, "high", 0.0)]

    def guarded(permille: float) -> Any:
        train, td, stops = on(permille)
        return GuardedSimulator(train, td, parts["driver"]).run(stops)

    with pytest.raises(Stalled) as e:
        guarded(400.0)
    assert e.value.front_m == 300.0 and e.value.grade_permille == pytest.approx(400)
    limit = e.value.limit_permille
    assert 140 < limit < 160
    for share in (0.7, 0.9, 0.98):
        train, td, stops = on(share * limit)
        ours, theirs = guarded(share * limit), Simulator(train, td, parts["driver"]).run(stops)
        assert ours.arrivals == theirs.arrivals and ours.s[-1] == 1700.0, share
        for name in ("t", "s", "v", "a"):
            assert getattr(ours, name).tobytes() == getattr(theirs, name).tobytes(), (share, name)
    with pytest.raises(Stalled):
        guarded(1.02 * limit)


def test_the_draft_runner_answers_a_stall_and_keeps_it():
    """422 ``stalled`` with the sentence, the same for the same draft without a second run, and the runner is free for
    the next draft."""
    from region.ext.railsim.draft import DRAFT_RUN, DraftRunner
    from region.ext.railsim.standstill import Stalled

    p = _parts(rise=150.0, at=_between(_wide_gap()))

    def execute(payload: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
        out = DRAFT_RUN.run(payload, None)
        return dict(out.meta), dict(out.arrays)

    runner = DraftRunner(execute=execute)
    for _ in range(2):
        with pytest.raises(Stalled, match=r"^the train stalls at ") as e:
            runner.run("tab", "sec", "k1", p)
        assert e.value.status == 422 and e.value.to_problem()["code"] == "stalled"
        assert len(e.value.to_problem()["stalls"]) == 1
    assert runner.runs == 1
    flat = _parts()
    meta, _arrays, cached, _ms = runner.run("tab", "sec", "k2", flat)
    assert not cached and P.compare(P.runtimes("cin_line_6"), meta)["directions"][0]["trip"] == pytest.approx(
        0, abs=1e-3
    )
    runner.close()
