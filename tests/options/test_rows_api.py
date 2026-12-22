"""``POST /x/options/routes/{id}/rows`` over the real records, a running scheduler and real engines (plan sections 3.1
and 4.1): it answers at once and plans nothing itself, a scenario that is main costs nothing, an edit moves its own
row only, a design the train cannot climb keeps its design figures, and what it cannot answer is refused."""

from __future__ import annotations

import time
from collections import Counter
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from region.core.view import View
from tests.importers.helpers import fresh_copy
from tests.options import helpers as H

HEAD = {"X-CR-Client": "options-test", "Content-Type": "application/json"}
SAVE, WAIT = "bend-moved", 120.0


class Hub:
    """A store, a scheduler and the app over them, with what the test counts: the threads that planned, the jobs that
    ran, and the ``result`` events of the two options jobs."""

    def __init__(self, root: Path, engine: Any) -> None:
        from fastapi.testclient import TestClient

        from region.api import create_app
        from region.jobs.scheduler import Scheduler

        self.store = fresh_copy(root)
        self.rid, self.sid = H.ids_of(self.store)
        self.jobs = Scheduler(self.store, root / "cache" / "cache.db", engine, poll_s=0.05)
        self.plans: Counter = Counter()
        real = self.jobs.planner._plan

        def spy(type_name: str, scope: str, view: View, stack: tuple = ()) -> Any:
            import threading

            self.plans[threading.current_thread().name.split("_")[0]] += 1
            return real(type_name, scope, view, stack)

        self.jobs.planner._plan = spy
        self.events: list[dict[str, Any]] = []
        self.jobs.subscribe(lambda kind, p: self.events.append(p) if kind == "result" else None)
        self.jobs.start()
        self.client = TestClient(create_app(self.store, self.jobs, engine), base_url="http://127.0.0.1:8766")
        self.client.__enter__()

    def post(self, layers: list[str], route: str | None = None, **body: Any) -> Any:
        url = f"/api/v1/x/options/routes/{route or self.rid}/rows"
        return self.client.post(url, json={"layers": layers, **body}, headers=HEAD)

    def rows(self, layers: list[str], **body: Any) -> dict[str, dict[str, Any]]:
        r = self.post(layers, **body)
        assert r.status_code == 200, r.text
        assert r.headers["cache-control"] == "no-store"
        return {row["layer"]: row for row in r.json()["rows"]}

    def settled(self, layers: list[str]) -> dict[str, dict[str, Any]]:
        """The rows once nothing is on its way."""
        deadline = time.monotonic() + WAIT
        self.rows(layers)
        while time.monotonic() < deadline:
            rows = self.rows(layers, ask=False)
            if all(row[h]["state"] in ("ok", "error") for row in rows.values() for h in ("times", "design")):
                assert self.jobs.wait_idle(WAIT)
                time.sleep(0.3)
                return self.rows(layers, ask=False)
            time.sleep(0.05)
        raise AssertionError(f"not settled: {rows}")

    def ran(self) -> Counter:
        """Jobs that were started, by ``(type, view)``."""
        q = "SELECT type, view, COUNT(*) FROM job WHERE started IS NOT NULL GROUP BY type, view"
        return Counter({(t, v): n for t, v, n in self.jobs.cache.query(q)})

    def close(self) -> None:
        self.client.__exit__(None, None, None)
        self.jobs.stop()
        self.store.close()


@pytest.fixture(scope="module")
def hub(pool, tmp_path_factory) -> Iterator[Hub]:
    from region.core import fsio

    root = tmp_path_factory.mktemp("options-hub")
    with fsio.allow_writes(root):
        h = Hub(root, pool)
        try:
            H.make_scenarios(h.store)
            assert h.jobs.wait_idle(WAIT)
            yield h
        finally:
            h.close()


def test_the_first_ask_answers_at_once_and_the_rows_fill(hub):
    """In the order the tests are written: the cold table first, so the later ones find it warm."""
    with hub.jobs.foreground():  # a save or an import is going on
        t = time.perf_counter()
        first = hub.rows(H.LAYERS)
        assert time.perf_counter() - t < 1.0
    assert {c["state"] for r in first.values() for c in (r["times"], r["design"])} == {"pending"}
    assert {(c["key"], c["error"]) for r in first.values() for c in (r["times"], r["design"])} == {(None, None)}
    rows = hub.settled(H.LAYERS)
    # every plan was made on the scheduler's own threads, none on the request's
    assert hub.plans and all(name.startswith("jobs-") for name in hub.plans), hub.plans

    from region.ext.options.contract import OptionsRows

    answer = hub.post(H.LAYERS, ask=False).json()
    OptionsRows.model_validate(answer)
    assert (answer["route_id"], answer["section_id"]) == (hub.rid, hub.sid)
    assert [r["layer"] for r in answer["rows"]] == H.LAYERS
    assert answer["rows"][0]["view"] == "main|-|canon"
    for r in rows.values():
        assert r["design"]["state"] == "ok"
        assert r["design"]["data"] == hub.jobs.result_meta(r["design"]["key"])["meta"]

    # the scenario that is main has main's keys and ran nothing
    assert rows[H.SAME]["times"] == rows["main"]["times"] and rows[H.SAME]["design"] == rows["main"]["design"]
    assert [k for k in hub.ran() if k[1].startswith(H.SAME) and k[0] != "noop"] == []
    # three runs that gave an answer and one that could not, none twice
    assert {k[1].split("|")[0]: n for k, n in hub.ran().items() if k[0] == "railsim.run"} == {
        "main": 1,
        H.BENT: 1,
        H.REMOVED: 1,
        H.STALLED: 1,
    }


def test_a_design_the_train_cannot_climb_keeps_its_design_and_says_where(hub):
    row = hub.settled(H.LAYERS)[H.STALLED]
    assert row["design"]["state"] == "ok" and row["design"]["data"]["stations"]
    assert row["times"]["state"] == "error" and row["times"]["data"] is None and row["times"]["key"] is None
    assert row["times"]["error"].startswith("the train stalls at ") and row["times"]["error"].endswith(" there)")
    errors = [e for e in hub.events if e["type"] == "options.times" and e["status"] == "error"]
    assert {e["view"] for e in errors} == {row["view"]}
    before, plans = hub.ran(), Counter(hub.plans)
    hub.rows([H.STALLED], ask=False)
    time.sleep(0.3)
    assert hub.jobs.wait_idle(WAIT) and hub.ran() == before and hub.plans == plans
    # asking again does not run what the inputs already answered
    again = hub.rows([H.STALLED])
    assert again[H.STALLED]["times"]["error"] == row["times"]["error"]
    time.sleep(0.3)
    assert hub.jobs.wait_idle(WAIT) and hub.ran() == before


def test_a_second_ask_plans_nothing_and_runs_nothing(hub):
    want = hub.settled(H.LAYERS)
    plans, before = Counter(hub.plans), hub.ran()
    assert hub.rows(H.LAYERS) == want
    time.sleep(0.3)
    assert hub.jobs.wait_idle(WAIT)
    assert hub.plans == plans and hub.ran() == before


def test_an_edit_moves_its_own_row_only(hub):
    was = hub.settled(H.LAYERS)
    before = hub.ran()
    hub.events.clear()
    H.move_bend(hub.store, H.view(SAVE), 15000.0, 1.0)
    hub.jobs.notify()
    deadline = time.monotonic() + WAIT
    while time.monotonic() < deadline and not any(e["type"] == "options.times" for e in hub.events):
        time.sleep(0.02)
    now = hub.settled(H.LAYERS)
    for layer in H.LAYERS:
        if layer != SAVE:
            assert now[layer] == was[layer], layer
    assert now[SAVE]["times"]["key"] != was[SAVE]["times"]["key"]
    assert now[SAVE]["design"]["key"] != was[SAVE]["design"]["key"]
    started = hub.ran() - before
    assert {v for _t, v in started} == {H.view(SAVE).token()}
    assert started[("railsim.run", H.view(SAVE).token())] == 1
    ours = [e for e in hub.events if e["type"].startswith("options.")]
    # both halves were said to be in doubt first, with the key they had, and no other row was
    doubts = {(e["type"], e["view"], e["key"]) for e in ours if e["status"] == "stale"}
    assert doubts == {(f"options.{h}", H.view(SAVE).token(), was[SAVE][h]["key"]) for h in ("times", "design")}
    mine = [(e["type"], e["key"]) for e in ours if e["status"] != "stale"]
    assert set(mine) == {("options.times", now[SAVE]["times"]["key"]), ("options.design", now[SAVE]["design"]["key"])}


def test_a_released_row_runs_out_in_a_minute_and_the_other_tab_keeps_its_own(hub):
    hub.settled(H.LAYERS)
    token = H.view(SAVE).token()

    def left(t: str) -> float:
        row = hub.jobs.cache.one("SELECT expires FROM goal WHERE type = ? AND view = ?", (t, token))
        return row[0] - time.time()

    def let_go(client: str, pane: str = "") -> None:
        url = f"/api/v1/x/options/routes/{hub.rid}/release"
        r = hub.client.post(url, json={"layers": [SAVE], "pane": pane}, headers={**HEAD, "X-CR-Client": client})
        assert r.status_code == 204, r.text

    url = f"/api/v1/x/options/routes/{hub.rid}/rows"
    hub.client.post(url, json={"layers": [SAVE], "pane": "p2"}, headers={**HEAD, "X-CR-Client": "other-tab"})
    let_go("options-test")
    let_go("other-tab", "p1")  # a tab made as a copy of that one has its client id
    chain = ("options.times", "options.design", "railsim.run", "profiles.solve_structure")
    assert all(left(t) > 300 for t in chain)
    let_go("other-tab", "p2")
    assert all(0 < left(t) <= 60 for t in chain), {t: left(t) for t in chain}
    before = hub.ran()
    assert hub.rows([SAVE])[SAVE]["times"]["state"] == "ok"
    assert all(left(t) > 300 for t in chain)
    assert hub.jobs.wait_idle(WAIT) and hub.ran() == before


def test_what_it_cannot_answer_is_refused(hub):
    thirteen = hub.post(["main"] * 13)
    assert thirteen.status_code == 422
    unknown = hub.post(["main", "no-such-layer"])
    assert unknown.status_code == 422 and "no-such-layer" in unknown.text
    # which one, so that the table can go on without it
    assert [e["path"] for e in unknown.json()["errors"]] == ["/layers/1"]
    assert hub.post([]).status_code == 422
    assert hub.post(["main"], month=5).status_code == 422  # a month without its year
    assert hub.post(["main"], route="01K0000000000000000000NONE").status_code == 404
