"""What is asked for always ends in what the records say (I2.1b): whatever overtakes what in the scheduler, a row is
never left with the figures of a design that was taken back, never left "updating" or "pending" with nothing on its
way, and never planned over and over. A chain of three jobs, ``c.one`` (reads the thing), ``c.two`` and ``c.three``."""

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
RUNS: Counter = Counter()
PLANS: Counter = Counter()
BROKEN: set[str] = set()
"""Job types that cannot run now, for a reason that is not in their inputs."""
NO_PLAN: set[str] = set()
"""Job types that cannot be planned now."""
SLOW: dict[str, float] = {}
"""How long a plan of a job type takes, after it has read what it reads."""


class One:
    name = "c.one"
    version = "1"
    scope = "thing"
    host = "thread"
    priority = 3
    timeout_s = 30.0

    def plan(self, ctx: Any, scope_id: str) -> dict[str, Any]:
        PLANS[self.name] += 1
        out = self.read(ctx, scope_id)
        time.sleep(SLOW.get(self.name, 0))
        if self.name in NO_PLAN:
            raise Invalid("this line has two sections")
        return out

    def read(self, ctx: Any, scope_id: str) -> dict[str, Any]:
        rec = ctx.read("thing", scope_id)
        return {"v": rec["data"]["v"] if rec else 0}

    def run(self, inputs: dict[str, Any], rt: Any) -> Output:
        RUNS[self.name] += 1
        gate = jt.GATES.get(self.name)
        while gate is not None and not gate.wait(0.01):
            if rt.cancelled():
                return Output(meta={})
        if self.name in BROKEN:
            raise RuntimeError("the disk is full")
        v = inputs["v"] if "v" in inputs else rt.upstream(inputs["up"]).meta["v"]
        if v == 13:
            raise Invalid("the train stalls at 1+300 on 13 per mille")
        return Output(meta={"v": v})


class Two(One):
    name = "c.two"
    up = "c.one"

    def read(self, ctx: Any, scope_id: str) -> dict[str, Any]:
        return {"up": ctx.need(self.up, scope_id)}


class Three(Two):
    name = "c.three"
    up = "c.two"
    priority = 4


class Other(Two):
    """Another reader of ``c.one``."""

    name = "c.other"


TYPES = ("c.one", "c.two", "c.three")


def registry() -> Registry:
    return Registry([*builtin_types(), One(), Two(), Three(), Other()])


@pytest.fixture(autouse=True)
def _clean():
    for x in (RUNS, PLANS, BROKEN, NO_PLAN, SLOW):
        x.clear()


@pytest.fixture
def hub(make_sched):
    """``(store, sched, heard)``: a thing T (1), the layers a and b, and the ``(view, status)`` of every ``result``
    event of ``c.three``."""
    store = FakeStore()
    store.set("thing", "T", {"v": 1})
    store.add_layer("a")
    store.add_layer("b")
    sched = make_sched(store, registry=registry())
    heard: list[tuple[str, str]] = []

    def on(kind: str, p: dict[str, Any]) -> None:
        if kind == "result" and p["type"] == "c.three":
            heard.append((p["view"], p["status"]))

    sched.subscribe(on)
    settle(sched)
    return store, sched, heard


def row(view: View = MAIN, type_: str = "c.three") -> tuple[str, str, View]:
    return (type_, "T", view)


def states(sched, view: View = MAIN) -> list[str]:
    rows = sched.cache.query("SELECT type, state FROM goal WHERE scope = 'T' AND view = ?", (view.token(),))
    found = {r["type"]: r["state"] for r in rows}
    return [found.get(t, "-") for t in TYPES]


def edit(store, sched, v: float, view: View = MAIN) -> None:
    store.set("thing", "T", {"v": v}, layer=view.layer)
    sched.notify()


def value(sched, view: View = MAIN, type_: str = "c.three") -> Any:
    p = sched.peek(*row(view, type_))
    assert p["state"] == "ok", p
    return sched.result_meta(p["key"])["meta"]["v"]


def quiet(sched) -> None:
    settle(sched)
    time.sleep(0.3)


# ------------------------------------------------------------------------------------ an older plan never wins


def test_a_plan_that_waited_while_the_design_went_back_is_not_applied(hub):
    """Closed, saved, opened again, undone: the plan made for the saved design is still on the background's list, at
    the released priority, when the row asked for again has long got the design that was there before."""
    store, sched, _heard = hub
    sched.ask([row()])
    settle(sched)
    edit(store, sched, 2)
    settle(sched)
    old = {t: sched.planner.plan(t, "T", MAIN, reuse=True) for t in TYPES}
    edit(store, sched, 1)
    settle(sched)
    assert value(sched) == 1
    for t in TYPES:
        sched._defer(9, ("want", old[t], 9, "invalidated", None))
    quiet(sched)
    assert [value(sched, type_=t) for t in TYPES] == [1, 1, 1]
    sched.ask([row()])
    quiet(sched)
    assert value(sched) == 1


def test_a_goal_planned_while_what_it_needs_was_elsewhere_is_brought_back(hub):
    """A save and its undo, taken in one after the other: the row was planned in between, on the save's design, and
    what it needs only after the undo, so that never moved and had nothing to say. When it is found where it was, the
    goals that were planned on another answer of it are planned again."""
    store, sched, _heard = hub
    sched.ask([row()])
    settle(sched)
    was = sched.peek(*row())["key"]
    edit(store, sched, 2)
    settle(sched)
    between = sched.peek(*row())["key"]
    edit(store, sched, 1)
    settle(sched)
    assert sched.peek(*row())["key"] == was != between
    with sched._lock, sched.cache.tx() as con:
        con.execute("UPDATE goal SET want_key = ?, latest_key = ? WHERE type = 'c.three'", (between, between))
    n = Counter(PLANS)
    two = dict(sched.cache.one("SELECT * FROM goal WHERE type = 'c.two'"))
    sched._drain([("replan", two, "invalidated")])
    settle(sched)
    assert value(sched) == 1
    assert PLANS == n  # what was planned before is only looked up


def test_a_row_planned_alone_on_a_save_that_was_undone_is_brought_back(hub):
    """The row at the end of the chain was planned in the moment between a save and its undo, and nothing it stands on
    was: they never moved, so no news of them comes. The undo itself finds the row."""
    store, sched, _heard = hub
    sched.ask([row()])
    settle(sched)
    edit(store, sched, 2)
    settle(sched)
    between = sched.peek(*row())["key"]
    edit(store, sched, 1)
    settle(sched)
    with sched._lock, sched.cache.tx() as con:
        con.execute("UPDATE goal SET want_key = ?, latest_key = ? WHERE type = 'c.three'", (between, between))
    assert value(sched) == 2
    sched.invalidate(["rec:T"])  # the news of the undo
    settle(sched)
    assert value(sched) == 1


def test_a_waiting_job_is_taken_over_and_not_cancelled_by_its_own_goal(hub, monkeypatch):
    """What a job waits for has landed, and its goal is planned before the job itself is: the job goes on with the key.
    A cancelled one reads as a failure on the table, which then asks the hub what went wrong."""
    _store, sched, _heard = hub
    ended: list[tuple[str, str]] = []
    sched.subscribe(lambda kind, p: ended.append((p["type"], p["state"])) if kind == "job" else None)
    jt.gate("c.one")
    sched.watch_goal(*row(type_="c.two"))
    until(lambda: states(sched)[:2] == ["running", "waiting"])
    job = next(j["id"] for j in sched.jobs() if j["type"] == "c.two")
    monkeypatch.setattr(sched, "_ready", lambda *a: [])
    jt.GATES["c.one"].set()
    until(lambda: states(sched)[0] == "ok")
    sched._drain([("replan", dict(sched.cache.one("SELECT * FROM goal WHERE type = 'c.two'")), "upstream")])
    settle(sched)
    assert value(sched, type_="c.two") == 1
    assert ("c.two", "cancelled") not in ended
    assert sched.job(job)["state"] == "done"


@pytest.mark.parametrize("how", ["submit", "watch"])
def test_a_wait_ends_when_the_design_goes_back_to_the_answer_that_is_there(hub, how):
    """A save starts the first of the chain, and the rest is written down as waiting for it. The save is undone before
    it lands: the first has its old answer again, which never left it, and what waits is told all the same."""
    store, sched, _heard = hub
    sched.ask([row()])
    settle(sched)
    jt.gate("c.one")
    edit(store, sched, 2)
    until(lambda: states(sched)[0] == "running")
    if how == "submit":
        sched.submit(*row())
    else:
        sched.watch_goal(*row())
    until(lambda: states(sched)[2] == "waiting")
    edit(store, sched, 1)
    settle(sched)
    assert states(sched) == ["ok", "ok", "ok"]
    assert value(sched) == 1


@pytest.mark.parametrize("how", ["submit", "watch", "ask"])
def test_a_save_taken_in_while_a_plan_is_made_is_not_lost(hub, how):
    """The save lands, and the invalidator has dealt with it, between a plan's reads and the plan being applied."""
    store, sched, _heard = hub
    sched.watch_goal("c.one", "T", MAIN, priority=1, ttl_s=600)
    settle(sched)
    real, done = sched.planner.plan, []

    def plan(type_name, *a, **k):
        out = real(type_name, *a, **k)
        if type_name == "c.one" and not done:
            done.append(1)
            edit(store, sched, 7)
            until(lambda: not sched._behind(), what="the save to be taken in")
        return out

    sched.planner.plan = plan
    if how == "submit":
        sched.submit("c.one", "T", MAIN)
    elif how == "watch":
        sched.watch_goal("c.one", "T", MAIN, priority=1, ttl_s=600)
    else:
        with sched.cache.tx() as con:
            con.execute("UPDATE goal SET expires = 1 WHERE type = 'c.one'")  # its watch has run out
        sched.ask([row(type_="c.one")])
    quiet(sched)
    assert done
    assert value(sched, type_="c.one") == 7


# ----------------------------------------------------------------------------- a failure reaches all who wait


def test_every_row_that_shares_a_failed_run_says_why(hub):
    store, sched, _heard = hub
    for v in (A, B):
        store.set("thing", "T", {"v": 13}, layer=v.layer)
    settle(sched)
    jt.gate("c.one")
    sched.ask([row(A), row(B)])
    until(lambda: states(sched, A) == ["running", "waiting", "waiting"] == states(sched, B), what="both to wait")
    jt.GATES["c.one"].set()
    quiet(sched)
    for v in (A, B):
        p = sched.peek(*row(v))
        assert (p["state"], p["error"]) == ("error", "the train stalls at 1+300 on 13 per mille"), v
    assert RUNS["c.one"] == 1
    assert sched.jobs(active=True) == []


def test_a_shared_job_that_cannot_be_planned_any_more_leaves_nobody_queued(hub, monkeypatch):
    """The dispatcher plans a queued job again after a restart; when that fails, the other view that wants the same
    key has no job left: it is planned again for itself."""
    store, sched, _heard = hub
    sched.watch_goal("c.one", "T", A, priority=3, ttl_s=600)
    sched.watch_goal("c.one", "T", B, priority=3, ttl_s=600)
    settle(sched)
    with sched._lock, sched.cache.tx() as con:  # as a hub that stopped with the shared job in its queue leaves it
        key = sched.planner.plan("c.one", "T", A).key
        con.execute("DELETE FROM result")
        con.execute("UPDATE goal SET state = 'queued', latest_key = NULL, want_key = ?", (key,))
        real = sched.planner.plan

        def plan(type_name, scope, view, *a, **k):
            if view == A:
                raise Invalid("the scenario is gone")
            return real(type_name, scope, view, *a, **k)

        monkeypatch.setattr(sched.planner, "plan", plan)
        con.execute(
            "INSERT INTO job (id, type, scope, view, key, state, priority, host, reason, created) "
            "VALUES ('J', 'c.one', 'T', ?, ?, 'queued', 3, 'thread', 'restart', 'now')",
            (A.token(), key),
        )
    sched._wake.set()
    until(lambda: states(sched, B)[0] == "ok", what="the other view's own answer")
    settle(sched)
    assert states(sched, A)[0] == "error"


def test_cancelling_what_a_row_waits_for_ends_the_wait_and_an_ask_tries_again(hub):
    _store, sched, heard = hub
    jt.gate("c.one")
    sched.ask([row(), row(A)])
    until(lambda: states(sched) == ["running", "waiting", "waiting"] == states(sched, A), what="the rows to wait")
    job = next(j for j in sched.jobs() if j["state"] == "running")
    sched.cancel(job["id"])
    until(lambda: len(heard) >= 2, what="both rows to hear")
    for v in (MAIN, A):
        p = sched.peek(*row(v))
        assert (p["state"], p["error"]) == ("error", "the work was cancelled")
    assert sched.jobs(active=True) == []
    jt.GATES["c.one"].set()
    sched.ask([row()])
    until(lambda: sched.peek(*row())["state"] == "ok", what="the answer")


def test_cancelling_a_waiting_job_does_not_leave_its_goal_waiting(hub):
    _store, sched, _heard = hub
    jt.gate("c.one")
    sched.ask([row()])
    until(lambda: states(sched) == ["running", "waiting", "waiting"], what="the row to wait")
    job = next(j for j in sched.jobs() if j["type"] == "c.two")
    sched.cancel(job["id"])
    until(lambda: sched.peek(*row())["state"] == "error", what="the row to say so")
    assert states(sched)[1:] == ["cancelled", "error"]
    jt.GATES["c.one"].set()
    settle(sched)
    sched.ask([row()])
    until(lambda: sched.peek(*row())["state"] == "ok", what="the answer")


# ------------------------------------------------------------------------------- the event that ends a doubt


def test_a_second_tab_does_not_swallow_the_event_that_ends_the_doubt(hub):
    store, sched, heard = hub
    store.set("thing", "T", {"v": 5}, layer="a")  # its own record: a save in main puts it in doubt, and moves nothing
    settle(sched)
    sched.ask([row(A)], asker="one")
    quiet(sched)
    assert heard == [(A.token(), "ok")]
    with sched.foreground():
        edit(store, sched, 2)
        until(lambda: heard[-1] == (A.token(), "stale"), what="the doubt")
        until(lambda: not sched._behind(), what="the save to be taken in")
        sched.ask([row(A)], asker="two")
    quiet(sched)
    assert sched.peek(*row(A))["state"] == "ok"
    assert heard == [(A.token(), "ok"), (A.token(), "stale"), (A.token(), "ok")]


def test_a_goal_the_invalidator_is_planning_is_not_called_current(hub):
    """A restored database: the pane's goals are planned in the invalidator's own thread, and until that is done the
    row that stands on one holds old figures."""
    store, sched, heard = hub
    sched.ask([row()])
    sched.watch_goal("c.one", "T", MAIN, priority=0, ttl_s=600)
    quiet(sched)
    assert value(sched) == 1
    heard.clear()
    SLOW["c.one"] = 1.0
    before = PLANS["c.one"]
    revs = store.snapshot()
    revs["main"]["T"] = {**revs["main"]["T"], "data": {"v": 9}, "hash": "9" * 64}
    store.restore_db(revs, store.last_seq())
    sched.notify()
    until(lambda: PLANS["c.one"] > before, what="the planning to begin")
    seen = []
    while SLOW["c.one"] and sched.cache.one("SELECT state FROM goal WHERE type = 'c.one'")["state"] == "ok":
        p = sched.peek(*row())
        if p["state"] == "ok":
            seen.append(sched.result_meta(p["key"])["meta"]["v"])
            if seen[-1] == 9:
                break
        time.sleep(0.02)
    SLOW.clear()
    quiet(sched)
    assert 1 not in seen
    assert value(sched) == 9
    assert [s for _v, s in heard] == ["stale", "ok"]


# --------------------------------------------------------------------------------------- a plan that fails


def test_a_row_that_cannot_be_planned_is_not_planned_over_and_over(hub):
    store, sched, heard = hub
    sched.ask([row()])
    settle(sched)
    edit(store, sched, 13)  # refused: the row's newest job fails while it waits
    quiet(sched)
    assert sched.peek(*row())["state"] == "error"
    edit(store, sched, 1)  # worked out before: no new job
    quiet(sched)
    assert value(sched) == 1
    NO_PLAN.add("c.three")
    sched.release([row()])
    with sched.cache.tx() as con:
        con.execute("UPDATE goal SET expires = 1 WHERE type = 'c.three'")
    store.set("thing", "other", {"v": 1})  # so the kept plan is no longer good
    settle(sched)
    before = PLANS["c.three"]
    heard.clear()
    sched.ask([row()])
    until(lambda: heard, what="the error")
    time.sleep(1.5)
    assert PLANS["c.three"] - before == 1 and len(heard) == 1
    assert sched.peek(*row())["error"] == "this line has two sections"


# ------------------------------------------------------------------------- a failure that has passed is over


def broken_once(sched) -> None:
    BROKEN.add("c.one")
    sched.watch_goal(*row(), priority=2, ttl_s=600)
    until(lambda: states(sched) == ["error"] * 3, what="the failure")
    settle(sched)
    assert RUNS["c.one"] == 1
    BROKEN.clear()


@pytest.mark.parametrize("how", ["watch", "submit"])
def test_a_passing_failure_upstream_is_tried_again_by_a_watch_and_a_submit(hub, how):
    _store, sched, _heard = hub
    broken_once(sched)
    if how == "watch":
        sched.watch_goal(*row(), priority=2, ttl_s=600)
    else:
        sched.submit(*row(), priority=2)
    settle(sched)
    assert states(sched) == ["ok"] * 3 and RUNS["c.one"] == 2


def test_a_passing_failure_is_tried_again_once_when_the_hub_starts(hub, make_sched):
    store, sched, _heard = hub
    broken_once(sched)
    sched.stop()
    again = make_sched(store, registry=registry())
    settle(again)
    assert states(again) == ["ok"] * 3 and RUNS["c.one"] == 2


def test_a_refused_design_is_not_tried_again_by_a_watch_or_a_start(hub, make_sched):
    store, sched, _heard = hub
    edit(store, sched, 13)
    sched.watch_goal(*row(), priority=2, ttl_s=600)
    settle(sched)
    sched.watch_goal(*row(), priority=2, ttl_s=600)
    settle(sched)
    sched.stop()
    again = make_sched(store, registry=registry())
    settle(again)
    assert states(again) == ["error"] * 3 and RUNS["c.one"] == 1


@pytest.mark.parametrize("asked", [True, False])
def test_what_failed_for_another_ones_sake_comes_back_with_it(hub, asked):
    """The middle of the chain fails because the first was refused. The save is undone, and the first has the answer it
    had before: the middle has its own back too, and the row does not go on showing an error that is over."""
    store, sched, _heard = hub
    sched.ask([row()])
    settle(sched)
    if not asked:
        sched.release([row()])
    edit(store, sched, 13)
    until(lambda: states(sched)[0] == "error")
    sched.watch_goal(*row(type_="c.two"))
    until(lambda: states(sched)[1] == "error")
    quiet(sched)
    edit(store, sched, 1)
    quiet(sched)
    assert states(sched) == ["ok", "ok", "ok"]
    assert value(sched, type_="c.two") == 1
    assert value(sched) == 1


def test_a_failure_told_late_does_not_fail_what_is_mended_by_then(hub, monkeypatch):
    """The first of the chain is refused, and before what waits for it is told, the save is undone and the first has
    its answer again: what waits is planned on that and not failed for a reason that is over."""
    store, sched, _heard = hub
    sched.ask([row()])
    settle(sched)
    tell = sched._fail_waiting
    ready = sched._ready
    late: list[str] = []

    def tell_late(ref, view, text, **k):
        if ref == "job:c.one/T" and not late:
            edit(store, sched, 1)
            until(lambda: states(sched)[0] == "ok", what="the first's own answer back")
            time.sleep(0.2)
            late.append(ref)
        tell(ref, view, text, **k)

    jt.gate("c.one")
    edit(store, sched, 13)
    until(lambda: states(sched)[0] == "running")
    # the news that the first is back finds nobody waiting yet
    monkeypatch.setattr(sched, "_ready", lambda *a: ready(*a) if late else [])
    sched.watch_goal(*row())
    until(lambda: states(sched)[2] == "waiting")
    monkeypatch.setattr(sched, "_fail_waiting", tell_late)
    jt.GATES["c.one"].set()
    until(lambda: late, what="the failure to be told")
    quiet(sched)
    assert states(sched) == ["ok", "ok", "ok"]
    assert value(sched) == 1


def test_a_failure_told_while_a_save_is_sorted_is_mended_with_it(hub, monkeypatch):
    """The other order: the invalidator has looked up what the undone save touches, and only then does the wait fail,
    while the first is still refused. When the first has its answer back, so has what failed for its sake."""
    store, sched, _heard = hub
    sched.ask([row()])
    settle(sched)
    tell, affected = sched._fail_waiting, sched._affected
    looked = threading.Event()

    def tell_late(ref, view, text, **k):
        if ref == "job:c.one/T":
            looked.wait(20)
        tell(ref, view, text, **k)

    def look(*a, **k):
        found = affected(*a, **k)
        if states(sched)[1] == "waiting":
            looked.set()
            until(lambda: states(sched)[1] == "error", what="the wait to fail")
        return found

    jt.gate("c.one")
    edit(store, sched, 13)
    until(lambda: states(sched)[0] == "running")
    sched.watch_goal(*row(type_="c.two"))
    until(lambda: states(sched)[1] == "waiting")
    monkeypatch.setattr(sched, "_fail_waiting", tell_late)
    monkeypatch.setattr(sched, "_affected", look)
    jt.GATES["c.one"].set()
    until(lambda: states(sched)[0] == "error")
    edit(store, sched, 1)
    until(looked.is_set, what="the save to be looked up")
    quiet(sched)
    assert states(sched) == ["ok", "ok", "ok"]
    assert value(sched) == 1


def test_a_goal_that_never_had_an_answer_comes_back_with_what_failed_it(hub):
    store, sched, _heard = hub
    edit(store, sched, 13)
    sched.watch_goal(*row(type_="c.two"))
    quiet(sched)
    assert states(sched)[:2] == ["error", "error"]
    edit(store, sched, 1)
    quiet(sched)
    assert value(sched, type_="c.two") == 1


def test_a_failure_mended_two_steps_up_reaches_the_row(hub):
    _store, sched, heard = hub
    BROKEN.add("c.one")
    sched.ask([row()])
    until(lambda: heard, what="the failure")
    quiet(sched)
    BROKEN.clear()
    sched.submit("c.one", "T", MAIN)
    until(lambda: heard[-1] == (MAIN.token(), "ok"), what="the answer")
    assert states(sched) == ["ok"] * 3


# ------------------------------------------------------------------------------------ a watch that never ends


def test_a_passing_watch_does_not_end_the_watch_the_hub_keeps_for_ever(hub):
    store, sched, _heard = hub
    sched.ensure_watched("c.two", "T", MAIN, priority=5)
    settle(sched)
    sched.watch_goal("c.other", "T", MAIN, priority=4, ttl_s=0.5)  # needs c.one too, and is more urgent
    sched.watch_goal("c.one", "T", MAIN, priority=2, ttl_s=0.5)  # and a pane that watches it by itself
    settle(sched)
    time.sleep(0.6)
    edit(store, sched, 9)
    settle(sched)
    assert value(sched, type_="c.two") == 9


def test_a_short_watch_of_what_a_row_stands_on_does_not_cut_the_rows_own_short(hub):
    store, sched, _heard = hub
    sched.ask([row()], ttl_s=600)
    settle(sched)
    sched.watch_goal("c.two", "T", MAIN, priority=2, ttl_s=0.3)
    sched.watch_goal("c.three", "T", MAIN, priority=2, ttl_s=0.3)
    settle(sched)
    time.sleep(0.4)
    edit(store, sched, 9)
    settle(sched)
    assert value(sched) == 9


def test_the_hub_takes_over_a_goal_a_pane_already_watches(hub):
    store, sched, _heard = hub
    sched.watch_goal("c.two", "T", MAIN, priority=2, ttl_s=0.5)
    settle(sched)
    assert sched.ensure_watched("c.two", "T", MAIN, priority=5) is True
    assert sched.ensure_watched("c.two", "T", MAIN, priority=5) is False
    g = dict(sched.cache.one("SELECT * FROM goal WHERE type = 'c.two'"))
    assert g["expires"] is None and g["priority"] == 2
    time.sleep(0.6)
    edit(store, sched, 9)
    settle(sched)
    assert value(sched, type_="c.two") == 9
