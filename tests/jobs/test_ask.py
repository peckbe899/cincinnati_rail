"""``Scheduler.ask`` and ``peek`` (I2.1b, the options table): goals asked for from a request that must not plan. The
planning is handed to the background planner; what is current is only kept fresh for longer; and every change of an
asked goal's standing ends in a ``result`` event, also when its key did not move, when a plan failed, and when a job it
needs failed. The moment a write may move it, before anything is planned, a ``result`` event of status ``stale`` says
so. ``peek`` reads where a goal stands and never plans; ``release`` lets go of what one asker asked for."""

from __future__ import annotations

import threading
import time
from collections import Counter
from typing import Any

import pytest

from region.core.errors import Invalid
from region.core.protocols import Output
from region.core.view import View
from region.jobs.registry import Registry, builtin_types
from tests.jobs import jobtypes as jt
from tests.jobs.fakes import FakeStore
from tests.jobs.test_scheduler import settle, until

MAIN = View()
A = View(layer="a")
B = View(layer="b")
PLANNERS: list[tuple[str, str]] = []
"""``(job type, thread name)`` of every plan of ``Leaf``."""
RUNS: Counter = Counter()
DOUBTS: list[tuple[str, str, str]] = []
"""The ``stale`` events of ``a.leaf``."""
BROKEN: set[str] = set()
"""Scopes ``Mid`` cannot run now, for a reason that is not in its inputs."""


class TooSteep(Invalid):
    code = "too_steep"


class Mid:
    """Reads a thing. 13 is refused (``Invalid``); a scope in ``BROKEN`` fails for another reason. Its output is the
    whole part of ``v`` only, so 1.0 to 1.5 stops here."""

    name = "a.mid"
    version = "1"
    scope = "thing"
    host = "thread"
    priority = 3
    timeout_s = 30.0

    def plan(self, ctx: Any, scope_id: str) -> dict[str, Any]:
        rec = ctx.read("thing", scope_id)
        return {"id": scope_id, "v": rec["data"]["v"] if rec else 0}

    def run(self, inputs: dict[str, Any], rt: Any) -> Output:
        RUNS[self.name] += 1
        if inputs["v"] == 13:
            raise TooSteep("the train stalls at 1+300 on 13 per mille")
        if inputs["id"] in BROKEN:
            raise RuntimeError("the disk is full")
        ev = jt.GATES.get("mid")
        while ev is not None and not ev.wait(0.01):
            if rt.cancelled():
                return Output(meta={})
        return Output(meta={"v": int(inputs["v"])})


class Leaf:
    """Copies ``a.mid``'s answer; never reads the thing itself."""

    name = "a.leaf"
    version = "1"
    scope = "thing"
    host = "thread"
    priority = 4
    timeout_s = 30.0

    def plan(self, ctx: Any, scope_id: str) -> dict[str, Any]:
        PLANNERS.append((self.name, threading.current_thread().name))
        if scope_id == "nowhere":
            raise ValueError("there is no such thing")
        return {"mid": ctx.need("a.mid", scope_id)}

    def run(self, inputs: dict[str, Any], rt: Any) -> Output:
        RUNS[self.name] += 1
        return Output(meta={"copy": rt.upstream(inputs["mid"]).meta["v"]})


@pytest.fixture(autouse=True)
def _clean():
    PLANNERS.clear()
    RUNS.clear()
    BROKEN.clear()
    DOUBTS.clear()


@pytest.fixture
def hub(make_sched):
    """``(store, sched, events)`` with a thing T (1.0) and the layers a and b; ``events`` holds the ``result`` events
    of ``a.leaf`` that say how it settled, as ``(view, status, key)``; those that say it may move are in ``DOUBTS``."""
    store = FakeStore()
    store.set("thing", "T", {"v": 1.0})
    store.add_layer("a")
    store.add_layer("b")
    sched = make_sched(store, registry=Registry([*builtin_types(), Mid(), Leaf()]))
    events: list[tuple[str, str, str]] = []

    def on(kind: str, p: dict[str, Any]) -> None:
        if kind == "result" and p["type"] == "a.leaf":
            (DOUBTS if p["status"] == "stale" else events).append((p["view"], p["status"], p["key"]))

    sched.subscribe(on)
    return store, sched, events


def leaf(view: View = MAIN, scope: str = "T") -> tuple[str, str, View]:
    return ("a.leaf", scope, view)


def goal(sched, type_: str, view: View = MAIN, scope: str = "T") -> dict[str, Any]:
    row = sched.cache.one("SELECT * FROM goal WHERE type = ? AND scope = ? AND view = ?", (type_, scope, view.token()))
    return dict(row) if row is not None else {}


def edit(store, sched, v: float, view: View = MAIN) -> None:
    store.set("thing", "T", {"v": v}, layer=view.layer)
    sched.notify()


def quiet(sched) -> None:
    """Idle, and time for a late event to arrive (the scheduler's monitor looks every 0.1 s)."""
    settle(sched)
    time.sleep(0.3)


# ------------------------------------------------------------------------------------------------------- the asking


def test_ask_plans_nothing_on_the_calling_thread_and_answers_while_the_foreground_is_held(hub):
    _store, sched, events = hub
    with sched.foreground():
        t = time.perf_counter()
        sched.ask([leaf(), leaf(A)], priority=4, ttl_s=600)
        assert time.perf_counter() - t < 0.2
        assert [sched.peek(*leaf(v))["state"] for v in (MAIN, A)] == ["pending", "pending"]
    until(lambda: len(events) == 2, what="both answers")
    assert PLANNERS
    assert threading.current_thread().name not in {name for _t, name in PLANNERS}
    assert {(v, s) for v, s, _k in events} == {(MAIN.token(), "ok"), (A.token(), "ok")}
    assert events[0][2] == events[1][2]  # the same content, the same key: worked out once
    assert RUNS == {"a.mid": 1, "a.leaf": 1}


def test_an_unchanged_key_still_sends_its_result_event(hub):
    """The table is opened again after its watch ran out: nothing moved, and each cell hears so."""
    _store, sched, events = hub
    sched.ask([leaf()], ttl_s=0.3)
    until(lambda: len(events) == 1, what="the first answer")
    key = events[0][2]
    time.sleep(0.4)
    assert sched.peek(*leaf()) == {"state": "updating", "key": key, "error": None}  # not watched: not sure
    sched.ask([leaf()], ttl_s=600)
    until(lambda: len(events) == 2, what="the answer for an unchanged key")
    quiet(sched)
    assert events == [(MAIN.token(), "ok", key)] * 2
    assert sched.peek(*leaf()) == {"state": "ok", "key": key, "error": None}
    assert RUNS == {"a.mid": 1, "a.leaf": 1}


def test_a_failed_plan_is_said(hub):
    _store, sched, events = hub
    sched.ask([leaf(scope="nowhere")])
    until(lambda: events, what="the error")
    assert events[0][:2] == (MAIN.token(), "error")
    p = sched.peek(*leaf(scope="nowhere"))
    assert p["state"] == "error" and "there is no such thing" in p["error"]


def test_a_current_goal_is_only_watched_for_longer(hub):
    """A second ask of what is current plans nothing, and the goals it stands on are kept as long as it is."""
    _store, sched, events = hub
    sched.ask([leaf()], ttl_s=60)
    until(lambda: events, what="the answer")
    quiet(sched)
    n, before = len(PLANNERS), goal(sched, "a.mid")["expires"]
    sched.ask([leaf()], ttl_s=6000)
    quiet(sched)
    assert len(PLANNERS) == n and len(events) == 1
    for t in ("a.leaf", "a.mid"):
        assert goal(sched, t)["expires"] > before + 5000, t


def test_ask_never_makes_a_goal_less_urgent_or_shorter_watched(hub):
    """An ask at 4 leaves a goal watched at 0 or 2, its own or one it needs, as urgent and watched as long as it was,
    also when that goal has to be worked out again."""
    store, sched, events = hub
    sched.watch_goal("a.mid", "T", MAIN, priority=2, ttl_s=6000)
    sched.watch_goal("a.leaf", "T", MAIN, priority=0, ttl_s=6000)
    settle(sched)
    before = {t: (goal(sched, t)["priority"], goal(sched, t)["expires"]) for t in ("a.leaf", "a.mid")}
    until_then = before["a.mid"][1]
    assert before["a.leaf"][0] == 0 and before["a.mid"][0] <= 2
    sched.ask([leaf()], priority=4, ttl_s=60)
    quiet(sched)
    assert {t: (goal(sched, t)["priority"], goal(sched, t)["expires"]) for t in before} == before

    # a goal of the ask's own whose upstream is watched by a pane, and has no answer yet
    jt.gate("mid")
    store.set("thing", "T", {"v": 7.0}, layer="a")
    sched.watch_goal("a.mid", "T", A, priority=2, ttl_s=6000)
    sched.ask([leaf(A)], priority=4, ttl_s=60)
    until(lambda: goal(sched, "a.leaf", A).get("state") == "waiting", what="the leaf to wait for its upstream")
    time.sleep(0.2)
    jt.GATES["mid"].set()
    settle(sched)
    assert goal(sched, "a.mid", A)["priority"] == 2
    assert goal(sched, "a.mid", A)["expires"] > until_then - 100
    assert events[-1][:2] == (A.token(), "ok")


def test_the_first_view_asked_is_planned_and_run_before_the_next(hub):
    """Rows fill from the top: what the first view needs is planned before the last view's own plan."""
    store, sched, _events = hub
    views = [View(layer=f"r{i}") for i in range(6)]
    for i, v in enumerate(views):
        store.add_layer(v.layer)
        store.set("thing", "T", {"v": 20.0 + i}, layer=v.layer)
    settle(sched)
    order: list[str] = []
    real = sched.planner.plan

    def spy(type_name, scope, view, stack=(), *, reuse=False):
        # each plan the scheduler asks for (one that is kept is not made again, but what it leads to is done here)
        order.append(view.layer)
        return real(type_name, scope, view, stack, reuse=reuse)

    sched.planner.plan = spy
    with sched.foreground():
        sched.ask([leaf(v) for v in views])
    settle(sched)
    # each view's leaf, then its upstream, before the next view's leaf
    firsts = [order.index(v.layer) for v in views]
    assert firsts == sorted(firsts)
    assert order[:2] == ["r0", "r0"]


# ------------------------------------------------------------------------------------------ what happens afterwards


def test_an_edit_moves_only_the_views_that_read_it(hub):
    store, sched, events = hub
    store.set("thing", "T", {"v": 5.0}, layer="a")
    settle(sched)
    sched.ask([leaf(), leaf(A), leaf(B)])
    until(lambda: len(events) == 3, what="three answers")
    quiet(sched)
    events.clear()
    n = len(PLANNERS)
    edit(store, sched, 6.0, A)
    until(lambda: events, what="the new answer")
    quiet(sched)
    assert [e[:2] for e in events] == [(A.token(), "ok")]
    assert len(PLANNERS) - n <= 3
    assert sched.result_meta(events[0][2])["meta"] == {"copy": 6}


def test_a_change_that_stops_upstream_still_ends_in_an_event(hub):
    """The upstream ran again and gave the same answer: the asked goal's key never moved, and it says so once the work
    is over, so a cell marked as updating is cleared."""
    store, sched, events = hub
    sched.ask([leaf()])
    until(lambda: events, what="the first answer")
    key = events[0][2]
    quiet(sched)
    gate = jt.gate("mid")
    edit(store, sched, 1.5)
    until(lambda: sched.peek(*leaf())["state"] == "updating", what="the mark")
    assert sched.peek(*leaf())["key"] == key
    gate.set()
    until(lambda: len(events) == 2, what="the event of an unchanged key")
    quiet(sched)
    assert events == [(MAIN.token(), "ok", key)] * 2
    assert RUNS == {"a.mid": 2, "a.leaf": 1}


def test_a_failure_upstream_reaches_the_asked_goal_and_goes_when_the_edit_does(hub):
    store, sched, events = hub
    sched.ask([leaf()])
    until(lambda: events, what="the first answer")
    key = events[0][2]
    edit(store, sched, 13.0)
    until(lambda: len(events) == 2, what="the failure")
    assert events[1][:2] == (MAIN.token(), "error")
    p = sched.peek(*leaf())
    assert p["state"] == "error" and p["key"] is None
    assert p["error"] == "the train stalls at 1+300 on 13 per mille"
    edit(store, sched, 1.0)  # back to a design that was worked out before
    until(lambda: len(events) == 3, what="the answer that was there before")
    quiet(sched)
    assert events[2:] == [(MAIN.token(), "ok", key)]
    assert sched.peek(*leaf()) == {"state": "ok", "key": key, "error": None}


def test_a_refused_design_is_answered_without_running_it_again(hub):
    """The inputs were refused (``Invalid``): asking again, from this view or from one with the same content, starts
    nothing, and says why. An unrelated save does not leave the row waiting for ever."""
    store, sched, events = hub
    store.set("thing", "T", {"v": 13.0})
    settle(sched)
    sched.ask([leaf()])
    until(lambda: events, what="the failure")
    quiet(sched)
    assert RUNS["a.mid"] == 1
    sched.ask([leaf()], ttl_s=900)
    quiet(sched)
    assert RUNS["a.mid"] == 1 and sched.peek(*leaf())["state"] == "error"
    sched.ask([leaf(A)])
    until(lambda: (A.token(), "error") in [e[:2] for e in events], what="the other view's failure")
    assert RUNS["a.mid"] == 1
    assert "13 per mille" in sched.peek(*leaf(A))["error"]
    store.set("thing", "other", {"v": 1})  # a save that is not about this goal
    sched.notify()
    quiet(sched)
    assert sched.jobs(active=True) == [] and sched.peek(*leaf())["state"] == "error"
    assert RUNS["a.mid"] == 1


def test_another_failure_is_tried_again_when_asked(hub):
    store, sched, events = hub
    BROKEN.add("T")
    sched.ask([leaf()])
    until(lambda: events, what="the failure")
    quiet(sched)
    assert events[-1][1] == "error" and "the disk is full" in sched.peek(*leaf())["error"]
    BROKEN.clear()
    sched.peek(*leaf())  # reading starts nothing
    quiet(sched)
    assert RUNS["a.mid"] == 1
    sched.ask([leaf()])
    until(lambda: events[-1][1] == "ok", what="the answer")
    assert RUNS["a.mid"] == 2 and sched.peek(*leaf())["state"] == "ok"


def test_a_failure_another_pane_mended_reaches_the_asked_goal(hub):
    """The upstream failed for a passing reason, and the sheet's own watch had it run again: the row follows."""
    _store, sched, events = hub
    BROKEN.add("T")
    sched.ask([leaf()])
    until(lambda: events, what="the failure")
    quiet(sched)
    BROKEN.clear()
    sched.watch_goal("a.mid", "T", MAIN, priority=2, ttl_s=600)
    until(lambda: events[-1][1] == "ok", what="the answer")


# --------------------------------------------------------------------------------- what may move is said at once


def test_a_write_says_which_asked_goals_may_move_before_anything_is_planned(hub):
    """The planning waits (here for the foreground, on a busy hub for its turn), and until then the rows would show old
    figures as if they were current: the goals a write may move are said to be in doubt as soon as it is taken in."""
    store, sched, events = hub
    store.set("thing", "T", {"v": 5.0}, layer="a")
    settle(sched)
    sched.ask([leaf(), leaf(A), leaf(B)])
    until(lambda: len(events) == 3, what="three answers")
    quiet(sched)
    keys = {v: k for v, _s, k in events}
    events.clear()
    n = len(PLANNERS)
    with sched.foreground():
        edit(store, sched, 2.0)  # main: b looks through to it; a has a record of its own, which only a plan can tell
        until(lambda: len(DOUBTS) == 3, what="the rows in doubt")
        time.sleep(0.2)
        assert len(PLANNERS) == n and events == []
        assert {(v, k) for v, _s, k in DOUBTS} == set(keys.items())
        assert {sched.peek(*leaf(v))["state"] for v in (MAIN, A, B)} == {"updating"}
        edit(store, sched, 3.0)  # said once, not once per write, while it is in doubt
        time.sleep(0.2)
        assert len(DOUBTS) == 3
    until(lambda: len(events) == 3, what="the new answers")
    quiet(sched)
    assert {(v, s) for v, s, _k in events} == {(v.token(), "ok") for v in (MAIN, A, B)}
    assert {v for v, _s, k in events if k == keys[v]} == {A.token()}
    assert len(DOUBTS) == 3
    # a write in one scenario is no doubt about another
    edit(store, sched, 4.0, A)
    until(lambda: len(events) == 4, what="the answer of that row")
    quiet(sched)
    assert [d[:2] for d in DOUBTS[3:]] == [(A.token(), "stale")]


def test_a_write_that_moves_nothing_asked_for_is_not_a_doubt_and_one_that_changes_nothing_ends(hub):
    store, sched, events = hub
    sched.ask([leaf()])
    until(lambda: events, what="the answer")
    quiet(sched)
    store.set("thing", "other", {"v": 1})
    sched.notify()
    quiet(sched)
    assert DOUBTS == [] and len(events) == 1
    edit(store, sched, 1.0)  # saved again as it was
    until(lambda: len(events) == 1 + len(DOUBTS), what="the end of any doubt")
    quiet(sched)
    assert len(events) == 1 + len(DOUBTS) and sched.peek(*leaf())["state"] == "ok"


# ------------------------------------------------------------------------------------------------- letting go


def expires_in(sched, type_: str, view: View = MAIN) -> float:
    return goal(sched, type_, view)["expires"] - time.time()


def test_a_released_goal_and_what_only_it_needs_run_out_soon_and_wait_for_everything_else(hub):
    _store, sched, events = hub
    sched.ask([leaf(), leaf(A)], asker="tab", ttl_s=600)
    until(lambda: len(events) == 2, what="two answers")
    quiet(sched)
    sched.release([leaf(A)], asker="tab")
    for t in ("a.leaf", "a.mid"):
        assert 0 < expires_in(sched, t, A) <= 60 and goal(sched, t, A)["priority"] == 9, t
        assert expires_in(sched, t) > 500 and goal(sched, t)["priority"] == 4, t
    # opened again within the minute: current, nothing planned, kept as long and as urgent as before
    n = len(PLANNERS)
    sched.ask([leaf(A)], asker="tab", ttl_s=600)
    quiet(sched)
    assert len(PLANNERS) == n and sched.peek(*leaf(A))["state"] == "ok"
    for t in ("a.leaf", "a.mid"):
        assert expires_in(sched, t, A) > 500 and goal(sched, t, A)["priority"] == 4, t


def test_another_tab_and_another_pane_keep_what_they_need(hub):
    _store, sched, events = hub
    sched.ask([leaf()], asker="one", ttl_s=600)
    sched.ask([leaf()], asker="two", ttl_s=600)
    until(lambda: events, what="the answer")
    quiet(sched)
    sched.release([leaf()], asker="one")
    sched.release([leaf()], asker="one")
    assert expires_in(sched, "a.leaf") > 500 and goal(sched, "a.leaf")["priority"] == 4
    # a pane watches the upstream for itself: only the leaf goes
    sched.watch_goal("a.mid", "T", MAIN, priority=2, ttl_s=600)
    sched.release([leaf()], asker="two")
    assert expires_in(sched, "a.leaf") <= 60
    assert expires_in(sched, "a.mid") > 500 and goal(sched, "a.mid")["priority"] == 2


def test_a_released_row_that_has_not_been_started_is_not_planned(hub):
    store, sched, _events = hub
    store.set("thing", "T", {"v": 8.0}, layer="a")
    settle(sched)
    with sched.foreground():
        sched.ask([leaf(), leaf(A)], asker="tab")
        sched.release([leaf(A)], asker="tab")
    quiet(sched)
    assert sched.peek(*leaf())["state"] == "ok"
    assert RUNS == {"a.mid": 1, "a.leaf": 1}
    sched.ask([leaf(A)], asker="tab")
    quiet(sched)
    assert sched.peek(*leaf(A))["state"] == "ok"


# -------------------------------------------------------------------------------------- a more urgent watch, later


def test_a_more_urgent_watch_takes_the_goals_it_stands_on_along(hub):
    """The table asked first (4) and then the sheet watches the same thing at 2: what it stands on is done at 2 too,
    or its answer would come after every other row's."""
    store, sched, events = hub
    sched.ask([leaf()], priority=4)
    until(lambda: events, what="the answer")
    quiet(sched)
    sched.watch_goal("a.leaf", "T", MAIN, priority=2, ttl_s=60)
    assert goal(sched, "a.mid")["priority"] == 2
    # also while the work is on its way: the queued job goes forward with its goal
    jt.gate("mid")
    store.set("thing", "T", {"v": 9.0}, layer="a")
    sched.ask([leaf(A)], priority=4)
    until(lambda: goal(sched, "a.mid", A).get("state") == "running", what="the upstream to run")
    sched.watch_goal("a.leaf", "T", A, priority=2, ttl_s=60)
    assert goal(sched, "a.mid", A)["priority"] == 2
    row = sched.cache.one("SELECT priority FROM job WHERE type = 'a.mid' AND state = 'running'")
    assert row["priority"] == 2
    jt.GATES["mid"].set()
    settle(sched)


# ------------------------------------------------------------------------------------------------- starting again


def test_a_hub_that_starts_again_plans_the_background_goals_behind(hub, make_sched, cache_path):
    """A table open in the last ten minutes left some hundred watched goals: they are planned again after the hub
    answers, not before, and a pane's own goals first."""
    store, sched, events = hub
    layers = [View(layer=f"r{i}") for i in range(6)]
    for i, v in enumerate(layers):
        store.add_layer(v.layer)
        store.set("thing", "T", {"v": 20.0 + i}, layer=v.layer)
    sched.ask([leaf(v) for v in layers])
    until(lambda: len(events) == 6, what="six answers")
    settle(sched)
    sched.stop()
    store.set("thing", "T", {"v": 40.0}, layer="r3")  # written while the hub was off
    PLANNERS.clear()
    again = make_sched(store, registry=Registry([*builtin_types(), Mid(), Leaf()]))
    assert threading.current_thread().name not in {name for _t, name in PLANNERS}
    settle(again)
    assert PLANNERS and {name for _t, name in PLANNERS} == {"jobs-background"}
    p = again.peek(*leaf(layers[3]))
    assert p["state"] == "ok" and again.result_meta(p["key"])["meta"] == {"copy": 40}


def test_work_still_on_the_list_when_the_hub_stops_is_dropped_without_an_error(hub, caplog):
    """The next start plans every watched goal again, so the item is not lost; the log keeps errors that are ones."""
    _store, sched, _events = hub
    sched.ask([leaf()])
    settle(sched)
    sched.stop()
    sched._drain([("ready", "a.leaf", "T", True), ("ready", "a.leaf", "T", True)])
    assert [r.getMessage() for r in caplog.records if r.levelname == "ERROR"] == []


# --------------------------------------------------------------------------------------------------------- peek


def test_peek_reads_and_never_plans(hub):
    _store, sched, _events = hub
    assert sched.peek(*leaf()) == {"state": "pending", "key": None, "error": None}
    assert PLANNERS == [] and goal(sched, "a.leaf") == {}


def test_nothing_runs_while_nothing_is_asked(hub):
    """A hub nobody asks does none of this work: no goal is looked at."""
    store, sched, _events = hub
    seen = []
    real = sched._standing
    sched._standing = lambda *a, **k: (seen.append(a), real(*a, **k))[1]
    sched.watch_goal("a.leaf", "T", MAIN, priority=1, ttl_s=600)
    edit(store, sched, 3.0)
    quiet(sched)
    assert seen == []
    sched.ask([leaf(A)])
    quiet(sched)
    seen.clear()
    time.sleep(0.5)
    assert seen == []  # settled: idle again
