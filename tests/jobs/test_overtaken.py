"""One thing overtakes another in the scheduler: each order here was found by the random stress test
(``tests/jobs/test_stress.py``) and is forced, so it comes back every time. The jobs are the chain of
``tests/jobs/test_ask_ends.py`` (``c.one`` reads the thing, ``c.two`` and ``c.three`` stand on it)."""

from __future__ import annotations

import threading
import time
from typing import Any

import pytest

from region.core.errors import Invalid, NotFound
from region.core.view import View
from tests.jobs import jobtypes as jt
from tests.jobs.test_ask_ends import (  # noqa: F401 - hub and _clean are fixtures
    BROKEN,
    MAIN,
    NO_PLAN,
    RUNS,
    A,
    _clean,
    edit,
    hub,
    quiet,
    row,
    states,
    value,
)
from tests.jobs.test_scheduler import settle, until

GONE = View(layer="gone")


def goal(sched, type_: str, view: View = MAIN) -> dict[str, Any]:
    sql = "SELECT * FROM goal WHERE type = ? AND scope = 'T' AND view = ?"
    return dict(sched.cache.one(sql, (type_, view.token())))


def job_of(sched, type_: str) -> dict[str, Any]:
    return next(j for j in sched.jobs() if j["type"] == type_)


def listen(sched, type_: str = "c.three") -> list[tuple[str, str]]:
    """``(event, state or status)`` of everything that is said of the type from now on."""
    out: list[tuple[str, str]] = []

    def on(kind: str, p: dict[str, Any]) -> None:
        if p["type"] == type_:
            out.append((kind, p["state"] if kind == "job" else p["status"]))

    sched.subscribe(on)
    return out


@pytest.fixture
def held(hub, monkeypatch):  # noqa: F811
    """The invalidator looks at nothing until the function this gives is called."""
    _store, sched, _heard = hub
    with monkeypatch.context() as m:
        m.setattr(sched, "_invalidate_once", lambda: None)
        yield m.undo


# ------------------------------------------------------------------------------------------------- what is said


def test_events_are_sent_in_the_order_they_came_about(hub):  # noqa: F811
    """The thread that sends "queued" is held up, and another has the result to send: a row that heard "queued" last
    would wait for ever."""
    _store, sched, _heard = hub
    go, slow = threading.Event(), threading.Event()
    heard: list[str] = []

    def on(_kind: str, p: dict[str, Any]) -> None:
        if p["key"] == "1":
            slow.set()
            go.wait(5)
        heard.append(p["key"])

    sched.subscribe(on)
    threads = []
    for key in ("1", "2"):
        with sched._lock:
            sched._result_event("c.three", "T", MAIN.token(), key, "error", None)
        threads.append(threading.Thread(target=sched._flush))
        threads[-1].start()
        assert slow.wait(5)
    time.sleep(0.1)
    go.set()
    for t in threads:
        t.join(5)
    until(lambda: len(heard) == 2, what="both events")
    assert heard == ["1", "2"]


def test_a_job_of_the_rows_own_that_ends_with_the_key_it_had_is_said_to_be_over(hub):  # noqa: F811
    """The row's plan was made before what it needs landed, and is applied when the row has its answer: its job is
    queued again and finds the answer there. No result event comes of that, and the row had heard "queued"."""
    _store, sched, _heard = hub
    before = sched.planner.plan("c.three", "T", MAIN)
    assert before.missing
    sched.ask([row()])
    quiet(sched)
    heard = listen(sched)
    sched._drain([("want", before, 4, "upstream", None)])
    quiet(sched)
    assert ("job", "queued") in heard
    assert heard[-1] == ("result", "ok")


def test_an_answer_read_while_older_news_is_on_its_way_is_said_again_after_it(hub):  # noqa: F811
    """A row is asked for just after its job ended. The answer says that it is current; "queued", said before the row
    was asked for, arrives after that."""
    _store, sched, _heard = hub
    sched.watch_goal(*row(), ttl_s=600)
    settle(sched)
    heard, go, slow = listen(sched), threading.Event(), threading.Event()
    sched.subscribe(lambda *_a: (slow.set(), go.wait(5)))
    old = {"id": "J", "type": "c.three", "scope": "T", "view": MAIN.token(), "state": "queued"}
    with sched._lock:
        sched._job_event({**old, "id": "I", "type": "c.one"})
    first = threading.Thread(target=sched._flush)
    first.start()
    assert slow.wait(5)
    with sched._lock:
        sched._job_event(old)
    sched.ask([row()])
    assert sched.peek(*row())["state"] == "ok"
    go.set()
    first.join(5)
    until(lambda: heard and heard[-1] == ("result", "ok"), timeout=5, what="the last word")
    assert ("job", "queued") in heard


def test_a_row_says_why_it_fails_now_and_not_why_it_failed_before(hub):  # noqa: F811
    store, sched, _heard = hub
    BROKEN.add("c.one")
    sched.watch_goal(*row(type_="c.one"), ttl_s=600)
    settle(sched)
    assert "the disk is full" in sched.peek(*row(type_="c.one"))["error"]
    BROKEN.clear()
    NO_PLAN.add("c.one")
    edit(store, sched, 2)
    settle(sched)
    assert sched.peek(*row(type_="c.one"))["error"] == "this line has two sections"


def test_a_queued_job_that_cannot_be_planned_says_only_why(hub):  # noqa: F811
    _store, sched, _heard = hub
    jt.gate("c.one")
    sched.watch_goal(*row(type_="c.two"), ttl_s=600)
    sched._not_planned("c.two", "T", MAIN.token(), job_of(sched, "c.two")["id"], Invalid("this line has two sections"))
    assert sched.peek(*row(type_="c.two"))["error"] == "this line has two sections"
    jt.GATES["c.one"].set()
    settle(sched)


# -------------------------------------------------------------------------------- work handed on for a job


def test_work_handed_on_for_a_job_that_has_ended_does_not_start_it_again(hub):  # noqa: F811
    _store, sched, _heard = hub
    jt.gate("c.one")
    sched.watch_goal(*row(type_="c.two"), ttl_s=600)
    waiting = job_of(sched, "c.two")
    raw = dict(sched.cache.one("SELECT * FROM job WHERE id = ?", (waiting["id"],)))
    jt.GATES["c.one"].set()
    settle(sched)
    assert sched.job(waiting["id"])["state"] == "done"
    heard, n = listen(sched, "c.two"), len(sched.job_log(waiting["id"]))
    sched._drain([("replan_job", raw)])
    settle(sched)
    assert heard == []
    assert len(sched.job_log(waiting["id"])) == n


def test_a_failure_told_late_leaves_a_job_that_was_planned_since(hub, monkeypatch):  # noqa: F811
    """What a job waited for failed, and the job is among those to be told. Before it is, it has a plan and runs."""
    _store, sched, _heard = hub
    for t in ("c.one", "c.two"):
        jt.gate(t)
    sched.watch_goal(*row(type_="c.two"), ttl_s=600)
    job, fail = job_of(sched, "c.two")["id"], sched._fail_row

    def fail_late(jid: str, *a: Any, **k: Any) -> Any:
        jt.GATES["c.one"].set()
        until(lambda: states(sched)[1] == "running", what="the job to run")
        return fail(jid, *a, **k)

    monkeypatch.setattr(sched, "_fail_row", fail_late)
    sched._fail_waiting("job:c.one/T", MAIN.token(), "it broke", sure=True)
    assert sched.job(job)["state"] == "running"
    jt.GATES["c.two"].set()
    settle(sched)
    assert value(sched, type_="c.two") == 1 and RUNS["c.two"] == 1


def test_a_view_that_shares_a_job_is_not_forgotten_when_the_job_goes_on_for_the_other(hub, monkeypatch):  # noqa: F811
    """Two scenarios want the same key and share its job. The one the job was made for is saved, and the dispatcher,
    which has no plan for the job any more (the hub was started again), plans it anew: on the saved design."""
    store, sched, _heard = hub
    store.set("thing", "T", {"v": 5}, layer="a")
    store.set("thing", "T", {"v": 5})
    settle(sched)
    with monkeypatch.context() as m:
        m.setattr(sched, "_pick", lambda: None)
        sched.watch_goal(*row(type_="c.one"), ttl_s=600)
        sched.watch_goal(*row(A, "c.one"), ttl_s=600)
        shared = goal(sched, "c.one")["want_key"]
        assert goal(sched, "c.one", A)["want_key"] == shared
        assert len(sched.jobs()) == 1
        sched._plans.clear()
        edit(store, sched, 6)
        until(lambda: goal(sched, "c.one")["want_key"] != shared, what="the save to be planned")
        until(lambda: not sched._behind())
        sched._plans.clear()
    settle(sched)
    assert value(sched, type_="c.one") == 6
    assert value(sched, A, "c.one") == 5


def test_a_goal_that_wants_what_a_job_has_just_given_up_gets_a_job(hub, held, monkeypatch):  # noqa: F811
    """A run ends when its inputs have moved, and is to go on with the new ones. Before that is written down, another
    scenario comes to want the old inputs: nobody is working on them any more."""
    store, sched, _heard = hub
    store.set("thing", "T", {"v": 5}, layer="a")
    store.set("thing", "T", {"v": 5})
    jt.gate("c.one")
    sched.watch_goal(*row(type_="c.one"), ttl_s=600)
    until(lambda: states(sched)[0] == "running", what="the job to run")
    store.set("thing", "T", {"v": 2})
    late: list[tuple[list, dict]] = []
    with monkeypatch.context() as m:
        real = sched._drain
        m.setattr(sched, "_drain", lambda items, **k: late.append((items, k)))
        jt.GATES["c.one"].set()
        until(
            lambda: any(i[0] == "want" and i[3] == "stale" for items, _k in late for i in items), what="the run to end"
        )
        m.setattr(sched, "_drain", real)
        sched.watch_goal(*row(A, "c.one"), ttl_s=600)
        for items, k in late:
            real(items, **k)
    sched.cache.set_cursor("invalidator", store.last_seq())  # the save was dealt with: no news of it helps
    held()
    settle(sched)
    assert (states(sched)[0], states(sched, A)[0]) == ("ok", "ok")
    assert (value(sched, type_="c.one"), value(sched, A, "c.one")) == (2, 5)


def test_a_job_that_waits_is_not_put_in_the_queue_again_for_what_it_waits_for(hub):  # noqa: F811
    _store, sched, _heard = hub
    jt.gate("c.one")
    sched.watch_goal(*row(), ttl_s=600)
    until(lambda: states(sched) == ["running", "waiting", "waiting"])
    heard = listen(sched)
    for _ in range(5):
        sched._drain([("replan", goal(sched, "c.three"), "upstream")])
    assert heard == []
    jt.GATES["c.one"].set()
    settle(sched)
    assert value(sched) == 1


# ------------------------------------------------------------------------------------------- what is kept


def test_a_run_whose_new_inputs_cannot_be_planned_is_no_failure_of_its_own(hub, held):  # noqa: F811
    """While the job runs, a save makes a design that cannot be planned. The save is undone: the design that ran is as
    good as it was, and does not answer with the other one's error."""
    store, sched, _heard = hub
    jt.gate("c.one")
    sched.watch_goal(*row(type_="c.one"), ttl_s=600)
    until(lambda: states(sched)[0] == "running", what="the job to run")
    key = goal(sched, "c.one")["want_key"]
    NO_PLAN.add("c.one")
    store.set("thing", "T", {"v": 2})
    jt.GATES["c.one"].set()
    until(lambda: states(sched)[0] == "error", what="the run to end")
    assert sched.peek(*row(type_="c.one"))["error"] == "this line has two sections"
    assert sched.cache.one("SELECT 1 FROM result WHERE key = ? AND status = 'error'", (key,)) is None
    NO_PLAN.clear()
    store.set("thing", "T", {"v": 1})
    held()
    settle(sched)
    assert value(sched, type_="c.one") == 1


def test_a_refused_design_that_is_saved_again_is_not_run_again(hub):  # noqa: F811
    """Refused, taken back, and saved once more: the refusal is known. Whoever watches hears of it all the same."""
    store, sched, _heard = hub
    sched.watch_goal(*row(type_="c.one"), ttl_s=600)
    settle(sched)
    heard = listen(sched, "c.one")
    edit(store, sched, 13)
    settle(sched)
    edit(store, sched, 1)
    settle(sched)
    edit(store, sched, 13)
    settle(sched)
    assert RUNS["c.one"] == 2
    assert heard[-1] == ("result", "error")
    assert "13 per mille" in sched.peek(*row(type_="c.one"))["error"]


def test_whoever_watches_hears_that_an_error_is_over_when_the_answer_is_the_old_one(hub):  # noqa: F811
    store, sched, _heard = hub
    sched.watch_goal(*row(type_="c.one"), ttl_s=600)
    settle(sched)
    heard = listen(sched, "c.one")
    edit(store, sched, 13)
    settle(sched)
    assert heard[-1] == ("result", "error")
    edit(store, sched, 1)
    settle(sched)
    assert heard[-1] == ("result", "ok")


def test_what_a_row_stands_on_is_planned_when_its_own_watch_had_run_out(hub):  # noqa: F811
    """The first of the chain was watched for a while, and was saved after that. A row that needs it is opened: it is
    watched again, and so is planned again, also when another scenario has worked the new design out already."""
    store, sched, _heard = hub
    sched.watch_goal(*row(type_="c.one"), ttl_s=0.1)
    settle(sched)
    time.sleep(0.15)
    edit(store, sched, 2)
    sched.watch_goal(*row(A, "c.one"), ttl_s=600)
    settle(sched)
    sched.watch_goal(*row(type_="c.two"), ttl_s=600)
    settle(sched)
    assert value(sched, type_="c.two") == 2
    assert value(sched, type_="c.one") == 2


def test_a_row_let_go_before_its_turn_is_not_taken_for_current_later(hub):  # noqa: F811
    """Its watch had run out and a save went by. It is asked for and let go of before it is planned, and asked for
    again: nobody has looked at it since the save."""
    store, sched, _heard = hub
    one = row(type_="c.one")
    sched.ask([one], ttl_s=0.1)
    quiet(sched)
    edit(store, sched, 2)
    settle(sched)
    assert goal(sched, "c.one")["latest_key"]
    with sched.foreground():
        sched.ask([one])
        sched.release([one])
    quiet(sched)
    assert sched.peek(*one)["state"] == "updating"
    sched.ask([one])
    quiet(sched)
    assert value(sched, type_="c.one") == 2


def test_a_scenario_that_is_not_there_is_not_a_design_without_records(hub):  # noqa: F811
    """A database is put back to before the scenario was made, and the scenario is made again: no save says so, and
    what was planned while it was gone would stand."""
    store, sched, _heard = hub
    with pytest.raises(NotFound):
        sched.watch_goal(*row(GONE, "c.one"), ttl_s=600)
    assert sched.peek(*row(GONE, "c.one"))["state"] == "error"
    store.add_layer("gone")
    sched.ask([row(GONE, "c.one")])
    quiet(sched)
    assert value(sched, GONE, "c.one") == 1


def test_nothing_is_kept_of_rows_that_are_all_let_go(hub):  # noqa: F811
    _store, sched, _heard = hub
    sched.ask([row(), row(A)])
    quiet(sched)
    sched.release([row(), row(A)])
    until(lambda: not (sched._turns or sched._asked_moved or sched._asked), timeout=3, what="the lists to empty")


def test_a_hub_that_stops_does_not_wait_for_a_job_that_has_ended(hub):  # noqa: F811
    _store, sched, _heard = hub
    jt.gate("c.one")
    sched.watch_goal(*row(type_="c.one"), ttl_s=600)
    until(lambda: states(sched)[0] == "running", what="the job to run")
    t = time.monotonic()
    sched.stop()
    assert time.monotonic() - t < 1.5
