"""A random stress test of the scheduler: three threads do at random what people and the hub do at once, and when they
stop, everything must end where the records say.

One **editor** saves, undoes, creates and archives scenarios, puts an older database back, breaks and mends a job, and
starts the hub again. Two **clients** (two browser tabs) ask for rows and let them go, open sheets that watch at other
priorities and for other whiles, submit and cancel. The jobs are tiny and stand on each other up to five deep
(``x.one`` to ``x.four`` and ``x.wide``, which needs something else when a note says so); scenarios with the same
records share keys; some inputs are refused for good (by the run, or by the plan) and some runs fail for a reason that
passes. ``Shaker`` stops threads for a moment at the seams of the scheduler, where one thing can overtake another.

Every few steps all three stop, and ``check`` waits until nothing moves any more and then wants:

1. every goal that is still watched is settled, and no job is left;
2. its key and its value are those of a new scheduler with an empty cache on the same records, and the value is the one
   worked out by hand (``truth``); a goal may only still hold an error that has passed when the job that failed, or was
   cancelled, was never asked for again;
3. what each client heard last of each row it shows is where that row stands;
4. no key was worked out again without a reason (its answer was there, it was already running, its inputs were refused
   and nobody asked for it by name);
5. nothing is planned any more, and no job was put back in the queue over and over;
6. the scheduler's lists are empty, those of what was asked for too once the clients have let go of their rows;
7. the scheduler logged no error.

At the end everything that failed for a passing reason is asked for again, and must have its answer.

A seed fixes what is done and about when, not how the threads run: a failure prints its seed and a short trace, and
may need a few runs of that seed to come back. More seeds::

    CRHUB_STRESS=1000:300 python -m pytest tests/jobs/test_stress.py -m slow -k more
"""

from __future__ import annotations

import collections
import contextlib
import json
import logging
import os
import random
import re
import sys
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from region.core.errors import Invalid, NotFound
from region.core.protocols import Output
from region.core.view import View
from region.jobs.registry import Registry, builtin_types
from region.jobs.scheduler import Scheduler
from tests.jobs.fakes import FakeStore

SEEDS = (14, 24, 26, 34, 40)
"""Run with the suite."""
MORE = range(100, 140)
"""Run under the slow marker."""
STEPS = 5
"""How many things each of the three does before all is checked: what is wrong after a few steps may be put right by the
next save."""
ROUNDS, MORE_ROUNDS = 3, 6
"""How often that is done for a seed of the suite, and for one of the others."""
CALM_S = 0.25
STUCK_S = 5.0

THINGS = ("A", "B")
REFUSED, NO_PLAN = 13, 99
STALLS = "the train stalls on 13 per mille"
SPLIT = "this line has two sections"
DISK = "the disk is full"
STOPPED = "the work was cancelled"

BROKEN: set[tuple[str, str]] = set()
"""``(job type, scope)`` whose run fails now, for a reason that is not in its inputs."""
PACE = 0.02
"""The longest a run takes."""

Goal = tuple[str, str, str]
"""``(type, scope, view token)``."""


# --------------------------------------------------------------------------------------------------- the jobs


class One:
    """The whole part of a thing's ``v`` (1 and 1.5 are the same to what stands on it). 13 is refused."""

    name = "x.one"
    version = "1"
    scope = "thing"
    host = "thread"
    priority = 3
    timeout_s = 30.0

    def plan(self, ctx: Any, scope_id: str) -> dict[str, Any]:
        rec = ctx.read("thing", scope_id)
        return {"at": scope_id, "v": rec["data"]["v"] if rec else 0}

    def run(self, inputs: dict[str, Any], rt: Any) -> Output:
        time.sleep(random.random() * PACE)
        if (self.name, inputs["at"]) in BROKEN:
            raise RuntimeError(DISK)
        ups = [rt.upstream(ref).meta["v"] for ref in inputs.get("ups", ())]
        return Output(meta={"v": self.work(inputs, ups)})

    def work(self, inputs: dict[str, Any], ups: list[int]) -> int:
        if inputs["v"] == REFUSED:
            raise Invalid(STALLS)
        return int(inputs["v"])


class Two(One):
    """``x.one`` and the thing's note. A note of 99 cannot be planned."""

    name = "x.two"

    def plan(self, ctx: Any, scope_id: str) -> dict[str, Any]:
        note = _note(ctx, scope_id)
        if note == NO_PLAN:
            raise Invalid(SPLIT)
        return {"at": scope_id, "note": note, "ups": [ctx.need("x.one", scope_id)]}

    def work(self, inputs: dict[str, Any], ups: list[int]) -> int:
        return ups[0] * 10 + inputs["note"]


class Three(One):
    """Half of ``x.two``: many a change stops here. Runs in the dispatcher's own thread."""

    name = "x.three"
    host = "inline"

    def plan(self, ctx: Any, scope_id: str) -> dict[str, Any]:
        return {"at": scope_id, "ups": [ctx.need("x.two", scope_id)]}

    def work(self, inputs: dict[str, Any], ups: list[int]) -> int:
        return ups[0] // 2


class Four(One):
    """Two ways up to ``x.one``."""

    name = "x.four"
    priority = 4

    def plan(self, ctx: Any, scope_id: str) -> dict[str, Any]:
        return {"at": scope_id, "ups": [ctx.need("x.three", scope_id), ctx.need("x.one", scope_id)]}

    def work(self, inputs: dict[str, Any], ups: list[int]) -> int:
        return ups[0] * 1000 + ups[1]


class Wide(One):
    """Of both things (``A+B``): the first one's ``x.four``, and what it needs of the second is in the first's note."""

    name = "x.wide"
    priority = 4

    def plan(self, ctx: Any, scope_id: str) -> dict[str, Any]:
        a, b = scope_id.split("+")
        other = "x.two" if _note(ctx, a) % 2 else "x.one"
        return {"at": scope_id, "ups": [ctx.need("x.four", a), ctx.need(other, b)]}

    def work(self, inputs: dict[str, Any], ups: list[int]) -> int:
        return ups[0] + ups[1] * 7


def _note(ctx: Any, thing: str) -> int:
    rec = ctx.read("note", f"n{thing}")
    return rec["data"]["v"] if rec else 0


ROWS = (("x.four", "A"), ("x.wide", "A+B"), ("x.wide", "B+A"), ("x.two", "B"))
"""What the clients' tables show of a scenario."""
ALL = tuple((t, s) for t in ("x.one", "x.two", "x.three", "x.four") for s in THINGS) + ROWS[1:3]


def registry() -> Registry:
    return Registry([*builtin_types(), One(), Two(), Three(), Four(), Wide()])


def truth(store: FakeStore, t: str, s: str, layer: str) -> int | set[str]:
    """What a job must come to, from the records alone: its value, or the reasons it may give for having none."""

    def v(kind: str, id: str) -> float:
        try:
            return store.get(kind, id, View(layer))["data"]["v"]
        except NotFound:
            return 0

    if layer not in store.parents:
        return {f"no layer {layer}"}
    note = int(v("note", f"n{s[0]}"))
    if t == "x.one":
        x = v("thing", s)
        return {STALLS} if x == REFUSED else int(x)
    if t == "x.two":
        needs = [("x.one", s)]
    elif t == "x.three":
        needs = [("x.two", s)]
    elif t == "x.four":
        needs = [("x.three", s), ("x.one", s)]
    else:
        needs = [("x.four", s[0]), ("x.two" if note % 2 else "x.one", s[2])]
    ups = [truth(store, *n, layer) for n in needs]
    bad = {why for u in ups if isinstance(u, set) for why in u}
    if t == "x.two" and note == NO_PLAN:
        bad.add(SPLIT)
    if bad:
        return bad
    if t == "x.two":
        return ups[0] * 10 + note
    if t == "x.three":
        return ups[0] // 2
    return ups[0] * 1000 + ups[1] if t == "x.four" else ups[0] + ups[1] * 7


# --------------------------------------------------------------------------------------------------- the store


class Scenarios(FakeStore):
    """The fake store with scenarios that can be archived, and whose database can be put back whole. As in the hub's
    store, a scenario made or archived is no event of the outbox."""

    def __init__(self) -> None:
        super().__init__()
        self.open: list[str] = []
        self.made = 0

    def create(self) -> str:
        with self._lock:
            self.made += 1
            slug = f"s{self.made}"
            self.add_layer(slug)
            self.open.append(slug)
            return slug

    def archive(self, slug: str) -> None:
        with self._lock:
            self.open.remove(slug)

    def picture(self) -> tuple:
        with self._lock:
            return self.snapshot(), dict(self.parents), list(self.open), self.made, self.last_seq()

    def put_back(self, old: tuple) -> None:
        with self._lock:
            revs, parents, open_, made, seq = old
            self.parents, self.open, self.made = dict(parents), list(open_), made
            self.restore_db(revs, seq)

    def value(self, kind: str, id: str, layer: str) -> float | None:
        """The value in the layer's own records (None: it shows its parent's)."""
        rec = self.revs[layer].get(id)
        return None if rec is None or rec["deleted"] else rec["data"]["v"]


# --------------------------------------------------------------------------------------------- shaking and counting


class Shaker:
    """Stops a thread for a moment before or after a step of the scheduler, now and then, and counts the plans and the
    steps that are being done, so that "nothing moves" can be told. A step the scheduler does not have is skipped."""

    SEAMS = (
        "_apply _drain _work_item _ready _fail_waiting _fail_row _affected _doubt _commit _fail _hand_on _plan_asked "
        "_not_planned _start_over _on_end _dispatch_one _tell_asked _flush"
    ).split()
    LOOPS = ("_dispatch_one", "_tell_asked", "_flush")
    """What the scheduler's loops do all the time, also when there is nothing to do: not counted."""

    def __init__(self, rng: random.Random) -> None:
        self.rng = rng
        self.on = True
        self.plans = 0
        self.busy = 0
        self.moved = time.monotonic()
        self.lock = threading.Lock()

    def pause(self) -> None:
        with self.lock:
            x = self.rng.random() if self.on else 1.0
        if x < 0.1:
            time.sleep(x * 0.25)
        elif x < 0.25:
            time.sleep(0.0005)

    def take(self, sched: Scheduler) -> Scheduler:
        for name in self.SEAMS:
            if hasattr(sched, name):
                setattr(sched, name, self._wrap(getattr(sched, name), quiet=name in self.LOOPS))
        plan = self._wrap(sched.planner.plan)

        def counted(*a: Any, **k: Any) -> Any:
            self.plans += 1
            return plan(*a, **k)

        sched.planner.plan = counted
        return sched

    def _wrap(self, step: Any, quiet: bool = False) -> Any:
        def shaken(*a: Any, **k: Any) -> Any:
            if quiet:
                self.pause()
                return step(*a, **k)
            with self.lock:
                self.busy += 1
            try:
                self.pause()
                out = step(*a, **k)
                self.pause()
                return out
            finally:
                with self.lock:
                    self.busy -= 1

        return shaken


class Client:
    """A browser tab: the rows it shows and what it last heard of each, as the options table keeps them (an answer to
    a request counts only when nothing was heard of the row since it was asked)."""

    def __init__(self, name: str) -> None:
        self.name = name
        self.rows: dict[Goal, tuple[str, str | None]] = {}
        self.revs: collections.Counter[Goal] = collections.Counter()
        self.lock = threading.Lock()
        self.turn = threading.Lock()
        """A tab sends its requests one after the other."""
        self.lost = False
        """The hub started again: what it said meanwhile is gone, and every row is to be asked for again."""
        self.story: collections.deque[str] = collections.deque(maxlen=400)

    def hear(self, kind: str, p: dict[str, Any]) -> None:
        k = (p["type"], p["scope"], p["view"])
        with self.lock:
            if k not in self.rows:
                return
            if kind == "result":
                now = {"ok": ("ok", p["key"]), "error": ("error", None)}.get(p["status"], ("moving", None))
            elif p["state"] in ("queued", "running"):
                now = ("moving", None)
            else:
                return  # its result event follows
            self.revs[k] += 1
            self.rows[k] = now
            self.story.append(f"{_at()} {self.name} hears {_name(k)} {kind} {now[0]} {(now[1] or '')[:8]}")

    def ask(self, sched: Scheduler, wanted: list[Goal]) -> None:
        with self.turn:
            self._ask(sched, wanted)

    def release(self, sched: Scheduler, gone: list[Goal]) -> None:
        with self.turn:
            with self.lock:
                for k in gone:
                    self.rows.pop(k, None)
            sched.release([(t, s, View.parse(v)) for t, s, v in gone], asker=self.name)

    def _ask(self, sched: Scheduler, wanted: list[Goal]) -> None:
        with self.lock:
            for k in wanted:
                self.rows.setdefault(k, ("moving", None))
            revs = {k: self.revs[k] for k in wanted}
        sched.ask([(t, s, View.parse(v)) for t, s, v in wanted], ttl_s=600, asker=self.name)
        for k in wanted:
            p = sched.peek(k[0], k[1], View.parse(k[2]))
            with self.lock:
                if k in self.rows and self.revs[k] == revs[k]:
                    now = {"ok": ("ok", p["key"]), "error": ("error", None)}.get(p["state"], ("moving", None))
                    self.rows[k] = now
                    self.story.append(f"{_at()} {self.name} reads {_name(k)} {now[0]} {(now[1] or '')[:8]}")


_T0 = time.monotonic()


def _at() -> str:
    return f"{time.monotonic() - _T0:9.3f}"


def _name(k: Goal) -> str:
    return f"{k[0]}/{k[1]} in {View.parse(k[2]).layer}"


def _words(p: dict[str, Any]) -> str:
    """Why a goal has no answer, without what was put before it when it was handed on."""
    return re.sub(r"^(?:upstream failed: |planning (?:\S+ )?failed: )+", "", p["error"] or p["state"])


class _Errors(logging.Handler):
    def __init__(self) -> None:
        super().__init__(logging.ERROR)
        self.said: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.said.append(record.getMessage() + (f": {record.exc_info[1]!r}" if record.exc_info else ""))


# ------------------------------------------------------------------------------------------------------ the world


class World:
    """One run: the store, the scheduler (a new one after each restart), the editor and the two clients."""

    def __init__(self, seed: int, root: Path) -> None:
        self.seed, self.root = seed, root
        self.store = Scenarios()
        for i, t in enumerate(THINGS):
            self.store.set("thing", t, {"v": i + 1})
            self.store.set("note", f"n{t}", {"v": i})
        self.store.create()
        self.shaker = Shaker(random.Random(f"{seed}/shaker"))
        self.clients = [Client("one"), Client("two")]
        self.trace: list[str] = []
        self.wrong: list[str] = []
        self.values = [1, 1.5, 2, 3]
        self.undo: list[tuple[str, str, str, float | None]] = []
        self.pictures: list[tuple] = []
        # a restart waits for the requests that are being answered, and holds the next ones back
        self.gate = threading.Condition()
        self.inside = 0
        self.sched = self._start()
        self.known: dict[Goal, tuple[str | None, Any]] = {}

    def _start(self) -> Scheduler:
        sched = Scheduler(
            self.store, self.root / "cache.db", None, registry=registry(), poll_s=0.02, on_event=self._event
        )
        return self.shaker.take(sched).start()

    def _event(self, kind: str, p: dict[str, Any]) -> None:
        self.shaker.moved = time.monotonic()
        for c in self.clients:
            c.hear(kind, p)
        self.shaker.pause()

    def note(self, who: str, what: str) -> None:
        self.trace.append(f"{_at()} {who}: {what}")

    # ------------------------------------------------------------------------------------------- the three actors

    @contextlib.contextmanager
    def request(self) -> Iterator[Scheduler]:
        with self.gate:
            self.inside += 1
        try:
            yield self.sched
        finally:
            with self.gate:
                self.inside -= 1
                self.gate.notify_all()

    def act(self, who: str, step: Any, rng: random.Random) -> None:
        try:
            for _ in range(STEPS):
                step(rng)
                self.shaker.moved = time.monotonic()
                time.sleep(rng.choice((0, 0, 0.002, 0.01, 0.03, 0.08)))
        except Exception as e:  # noqa: BLE001 - said with the trace
            self.wrong.append(f"{who} stopped: {type(e).__name__}: {e}")

    def edit(self, rng: random.Random) -> None:
        x = rng.random()
        if x < 0.5:
            self.save(rng)
            if rng.random() < 0.35:
                time.sleep(rng.choice((0, 0.005, 0.02, 0.05)))
                self.take_back()
        elif x < 0.66:
            self.take_back()
        elif x < 0.73 and len(self.store.open) < 4:
            self.note("editor", f"creates {self.store.create()}")
        elif x < 0.77 and len(self.store.open) > 1:
            slug = rng.choice(self.store.open)
            self.note("editor", f"archives {slug}")
            self.store.archive(slug)
            gone = View(slug).token()
            with self.request() as sched:
                for c in self.clients:
                    c.release(sched, [k for k in list(c.rows) if k[2] == gone])
        elif x < 0.82:
            self.note("editor", "keeps a picture of the database")
            self.pictures.append(self.store.picture())
        elif x < 0.87 and self.pictures:
            old = rng.choice(self.pictures)
            self.note("editor", f"puts the database back to seq {old[4]}, scenarios {old[2]}")
            self.undo.clear()
            self.store.put_back(old)
            self.pictures = [p for p in self.pictures if p[4] <= old[4]]
            with self.request() as sched:
                sched.notify()
        elif x < 0.95:
            what = (rng.choice(("x.one", "x.three")), rng.choice(THINGS))
            self.note("editor", f"{'mends' if what in BROKEN else 'breaks'} {what[0]}/{what[1]}")
            BROKEN.symmetric_difference_update({what})
        else:
            self.restart()

    def save(self, rng: random.Random) -> None:
        kind = rng.choice(("thing", "thing", "note"))
        id = rng.choice(THINGS) if kind == "thing" else f"n{rng.choice(THINGS)}"
        layer = rng.choice(["main", *self.store.open])
        x = rng.random()
        if x < 0.17:
            v: float = REFUSED if kind == "thing" else NO_PLAN
        elif x < 0.6:
            v = rng.choice(self.values[-4:])
        else:
            v = len(self.values) + 1
            self.values.append(v)
        self.undo.append((kind, id, layer, self.store.value(kind, id, layer)))
        self._write(kind, id, layer, int(v) if kind == "note" else v, hold=rng.random() < 0.5)

    def take_back(self) -> None:
        if self.undo:
            kind, id, layer, v = self.undo.pop()
            if layer == "main" or layer in self.store.open:
                self._write(kind, id, layer, v, hold=True)

    def _write(self, kind: str, id: str, layer: str, v: float | None, *, hold: bool) -> None:
        """A save over the API holds the foreground, an import from the command line does not."""
        self.note("editor", f"{kind} {id} in {layer} = {v}")
        with self.request() as sched, sched.foreground() if hold else contextlib.nullcontext():
            if v is not None:
                self.store.set(kind, id, {"v": v}, layer=layer)
            elif self.store.value(kind, id, layer) is not None:
                self.store.set(kind, id, self.store.get(kind, id, View())["data"], layer=layer)
            sched.notify()

    def restart(self) -> None:
        with self.gate:
            self.gate.wait_for(lambda: self.inside == 0)
            self.note("editor", "stops the hub")
            self.sched.stop()
            for c in self.clients:
                with c.lock:
                    c.lost = True
                    c.rows = dict.fromkeys(c.rows, ("moving", None))
            self.sched = self._start()
            self.note("editor", "the hub is back")

    def use(self, c: Client, rng: random.Random) -> None:
        with self.request() as sched:
            if c.lost:
                c.lost = False
                self.note(c.name, "asks for every row again")
                c.ask(sched, list(c.rows))
                return
            x = rng.random()
            layers = ["main", *self.store.open]
            if x < 0.4:
                views = rng.sample(layers, rng.randint(1, len(layers)))
                rows = rng.sample(ROWS, rng.randint(1, 2))
                wanted = [(t, s, View(v).token()) for v in views for t, s in rows]
                self.note(c.name, f"asks for {', '.join(_name(k) for k in wanted)}")
                c.ask(sched, wanted)
            elif x < 0.52 and c.rows:
                gone = rng.sample(sorted(c.rows), rng.randint(1, len(c.rows)))
                self.note(c.name, f"lets go of {', '.join(_name(k) for k in gone)}")
                c.release(sched, gone)
            elif x < 0.88:
                t, s = rng.choice(ALL)
                view, pr, ttl = View(rng.choice(layers)), rng.choice((0, 1, 2, 3, 5)), rng.choice((0.1, 0.5, 600, None))
                watch = rng.random() < 0.7
                name = _name((t, s, view.token()))
                self.note(c.name, f"watches {name} at {pr} for {ttl} s" if watch else f"submits {name} at {pr}")
                # planned on the caller's thread, so what cannot be planned is refused here
                with contextlib.suppress(Invalid, NotFound):
                    if watch:
                        sched.watch_goal(t, s, view, priority=pr, ttl_s=ttl)
                    else:
                        sched.submit(t, s, view, priority=pr)
            else:
                jobs = sched.jobs(active=True)
                if jobs:
                    j = rng.choice(jobs)
                    self.note(c.name, f"cancels {j['state']} {_name((j['type'], j['scope'], j['view']))}")
                    sched.cancel(j["id"])

    # ------------------------------------------------------------------------------------------------- the check

    def run(self, rounds: int) -> None:
        actors = [("editor", self.edit)]
        actors += [(c.name, lambda rng, c=c: self.use(c, rng)) for c in self.clients]
        chance = {who: random.Random(f"{self.seed}/{who}") for who, _step in actors}
        for _ in range(rounds):
            threads = [threading.Thread(target=self.act, args=(who, step, chance[who])) for who, step in actors]
            for t in threads:
                t.start()
            for t in threads:
                t.join(60)
            if any(t.is_alive() for t in threads):
                self.wrong.append("a request hangs")
            for c in self.clients:
                if c.lost:
                    c.lost = False
                    c.ask(self.sched, list(c.rows))
            self.note("all", "stopped")
            BROKEN.clear()
            self.known.clear()
            self.check(passed=True)
        self.again()
        self.check(passed=False)
        for c in self.clients:
            c.release(self.sched, list(c.rows))
        self.quiet()
        self.lists(asked=False)
        if self.wrong:
            pytest.fail(self.report(self.wrong), pytrace=False)

    def again(self) -> None:
        """Whoever sees an error asks again: the tables their rows, a sheet what it watches."""
        self.note("all", "ask again for what failed")
        for c in self.clients:
            c.ask(self.sched, [k for k, (state, _key) in c.rows.items() if state == "error"])
        for g in self.live():
            if g["state"] in ("error", "cancelled"):
                with contextlib.suppress(Invalid, NotFound):
                    self.sched.watch_goal(g["type"], g["scope"], View.parse(g["view"]), g["priority"], 600)

    def quiet(self) -> None:
        """Wait until nothing moves: no event, and no plan either, for ``CALM_S``. What has not ended when nothing has
        moved for ``STUCK_S`` never will."""
        end = time.monotonic() + 60
        plans, since = -1, time.monotonic()
        while time.monotonic() < end:
            time.sleep(0.02)
            now = time.monotonic()
            if self.shaker.busy or self.shaker.plans != plans or self.shaker.moved > since:
                plans, since = self.shaker.plans, now
                continue
            settled = self.sched._idle() and not any(s == "moving" for c in self.clients for s, _k in c.rows.values())
            if now - since > (CALM_S if settled else STUCK_S):
                return
        self.wrong.append("the scheduler never comes to rest")

    def live(self) -> list[dict[str, Any]]:
        """The goals that are watched, but for those whose watch is about to run out."""
        now = time.time() + 5
        rows = self.sched.cache.query("SELECT * FROM goal WHERE watch = 1 AND (expires IS NULL OR expires > ?)", (now,))
        return [dict(r) for r in rows]

    def check(self, *, passed: bool) -> None:
        """``passed``: an error that has passed may still stand where nobody asked again."""
        self.quiet()
        sched, wrong = self.sched, self.wrong
        for j in sched.jobs(active=True):
            wrong.append(f"job left {j['state']}: {_name((j['type'], j['scope'], j['view']))}, key {j['key']}")
        found = {(g["type"], g["scope"], g["view"]): g for g in self.live()}
        self.known.update(self.fresh([k for k in found if k not in self.known]))
        for k, g in found.items():
            want, p = truth(self.store, k[0], k[1], View.parse(k[2]).layer), self.stands(k)
            key, value = self.known[k]
            if g["state"] is None and not any(k in c.rows for c in self.clients):
                continue  # asked for and let go before its turn came: nobody waits for it, and it runs out unplanned
            if (value not in want) if isinstance(want, set) else value != want:
                wrong.append(f"the new scheduler says {value!r} for {_name(k)}, the records {want!r}")
            if g["state"] in ("queued", "running", "waiting"):
                wrong.append(f"{_name(k)} is left {g['state']}")
            elif isinstance(want, set):
                if p[0] != "error" or not (p[1] in want or (passed and self.excused(g))):
                    wrong.append(f"{_name(k)} is {p}, and should be refused: {want}")
            elif p != ("ok", key):
                if not (passed and p[0] == "error" and self.excused(g)):
                    wrong.append(f"{_name(k)} is {p}, and should be {value} ({key})")
            elif sched.result_meta(key)["meta"]["v"] != value:
                wrong.append(f"{_name(k)} is {sched.result_meta(key)['meta']}, and should be {value}")
        for c in self.clients:
            for k, (state, key) in c.rows.items():
                p = self.stands(k)
                if k not in found:
                    wrong.append(f"{c.name} shows {_name(k)}, which nobody watches")
                elif (state, key) != (p if p[0] == "ok" else (p[0], None)):
                    wrong.append(f"{c.name} last heard {state} {key} of {_name(k)}, which is {p}")
        self.twice()
        self.lists(asked=True)
        if wrong:
            pytest.fail(self.report(wrong), pytrace=False)

    def stands(self, k: Goal) -> tuple[str, str | None]:
        """Where a goal stands: ``("ok", key)`` or ``("error", why)``."""
        p = self.sched.peek(k[0], k[1], View.parse(k[2]))
        if p["state"] == "error":
            return "error", _words(p)
        return p["state"], p["key"]

    def excused(self, g: dict[str, Any] | None, depth: int = 0) -> bool:
        """Whether the error of a goal has passed but nobody has asked again since: its own run failed for a reason
        that is over, or it was cancelled, or its scenario was not there for a while, or that is so of a goal it stands
        on or waited for."""
        if g is None or depth > 6:
            return False
        if g["state"] == "cancelled" or str(g["error"]).startswith("no layer "):
            return True
        res = self.sched.cache.one("SELECT status, error FROM result WHERE key = ?", (g["want_key"],))
        if g["state"] == "error" and res is not None and res["status"] == "error" and DISK in res["error"]:
            return True
        layer = View.parse(g["view"]).layer
        a = g["scope"][0]
        needs = {
            "x.one": [],
            "x.two": [("x.one", a)],
            "x.three": [("x.two", a)],
            "x.four": [("x.three", a), ("x.one", a)],
            "x.wide": [("x.four", a), ("x.two", g["scope"][-1]), ("x.one", g["scope"][-1])],
        }[g["type"]]
        for t, s in needs:
            up = self.sched.cache.one(
                "SELECT * FROM goal WHERE type = ? AND scope = ? AND view = ?", (t, s, View(layer).token())
            )
            if self.excused(dict(up) if up is not None else None, depth + 1):
                return True
        return False

    def fresh(self, wanted: list[Goal]) -> dict[Goal, tuple[str | None, Any]]:
        """``(key, value)`` of each goal from a new scheduler with an empty cache on the same records; ``(None, why)``
        when it is refused."""
        global PACE
        pace, PACE = PACE, 0
        path = self.root / f"fresh{time.monotonic_ns()}" / "cache.db"
        out: dict[Goal, tuple[str | None, Any]] = {}
        if not wanted:
            return out
        try:
            with Scheduler(self.store, path, None, registry=registry(), poll_s=0.02) as sched:
                for t, s, v in wanted:
                    with contextlib.suppress(Invalid, NotFound):
                        sched.watch_goal(t, s, View.parse(v), priority=1)
                assert sched.wait_idle(30), "the new scheduler does not come to rest"
                for t, s, v in wanted:
                    p = sched.peek(t, s, View.parse(v))
                    if p["state"] == "ok":
                        out[(t, s, v)] = (p["key"], sched.result_meta(p["key"])["meta"]["v"])
                    else:
                        out[(t, s, v)] = (None, _words(p))
        finally:
            PACE = pace
        return out

    def twice(self) -> None:
        """Read in the job log what was run, and why: each key once, unless the run before it came to nothing."""
        sql = "SELECT l.job, l.level, l.msg, j.type FROM job_log l JOIN job j ON j.id = l.job ORDER BY l.seq"
        at: dict[str, tuple[str | None, str]] = {}  # job: the key it is for, and why
        ended: dict[str, tuple[str, str]] = {}  # key: the job of its last run, and how that went
        queued: collections.Counter[str] = collections.Counter()
        for r in self.sched.cache.query(sql):
            jid, msg = r["job"], r["msg"]
            m = re.match(r"(?:re-)?queued \((\w+)\)(?: key (\S+))?", msg)
            key, why = at.get(jid, (None, ""))
            if m:
                queued[jid] += 1
                if key in ended and ended[key] == (jid, "runs"):
                    ended[key] = (jid, "stale")
                at[jid] = (m[2], m[1])
            elif msg.startswith("running on") and key:
                last = ended.get(key)
                what = f"{r['type']} {key} ran again ({why})"
                if last is not None and last[1] == "done":
                    self.wrong.append(f"{what}, and its answer was there")
                elif last is not None and last[1] == "runs" and last[0] != jid:
                    self.wrong.append(f"{what}, while it was running")
                elif last is not None and last[1] == "refused" and why not in ("submit", "goal"):
                    self.wrong.append(f"{what}, and its inputs had been refused")
                ended[key] = (jid, "runs")
            elif key in ended and ended[key][0] == jid:
                if msg.startswith("done in"):
                    ended[key] = (jid, "done")
                elif r["level"] == "error":
                    ended[key] = (jid, "refused" if STALLS in msg else "failed")
                elif msg.startswith(("cancelled:", "failed:", "done:")):
                    ended[key] = (jid, "cancelled")
        for jid, n in queued.items():
            if n > 25:
                self.wrong.append(f"job {jid} was put in the queue {n} times")

    def lists(self, *, asked: bool) -> None:
        """What the scheduler keeps about work in hand is empty when there is none."""
        names = "_plans _running _finishing _events _sending _later _handed _asking _asked_moved _sorting"
        for name in [*names.split(), "_fg_holds", "_fg_threads", *([] if asked else ["_asked", "_turns"])]:
            left = getattr(self.sched, name, None)
            if left:
                self.wrong.append(f"{name} still holds {left!r:.300}")
        if asked:
            kept, shown = set(getattr(self.sched, "_asked", ())), {k for c in self.clients for k in c.rows}
            if kept != shown:
                self.wrong.append(f"asked for and not shown {kept - shown}, shown and not asked for {shown - kept}")

    def report(self, wrong: list[str]) -> str:
        """The seed, what is wrong, and a short trace: what was done last, and what the clients heard last."""
        out = [f"seed {self.seed}: {len(wrong)} thing(s) wrong", *(f"  {w}" for w in wrong[:8])]
        out += ["what was done:", *(f"  {x}" for x in self.trace[-40:])]
        named = [k for k in {k for c in self.clients for k in c.rows} if any(_name(k) in w for w in wrong)]
        if named:
            heard = sorted(x for c in self.clients for x in c.story if any(_name(k) in x for k in named))
            out += ["what was heard:", *(f"  {x}" for x in heard[-12:])]
        with contextlib.suppress(Exception):
            for g in self.live():
                if any(_name((g["type"], g["scope"], g["view"])) in w for w in wrong[:8]):
                    row = {n: g[n] for n in ("state", "want_key", "latest_key", "error", "priority", "auto")}
                    out.append(f"goal {g['type']}/{g['scope']} in {View.parse(g['view']).layer}: {json.dumps(row)}")
        return "\n".join(out)


def stress(seed: int, root: Path, rounds: int = MORE_ROUNDS) -> None:
    root.mkdir(parents=True, exist_ok=True)
    BROKEN.clear()
    errors, log_ = _Errors(), logging.getLogger("region.jobs")
    log_.addHandler(errors)
    was = sys.getswitchinterval()
    sys.setswitchinterval(0.0005)
    world = World(seed, root)
    try:
        world.run(rounds)
        assert not errors.said, world.report([f"logged: {x}" for x in errors.said])
    finally:
        sys.setswitchinterval(was)
        log_.removeHandler(errors)
        world.shaker.on = False
        world.sched.stop()
        BROKEN.clear()


def more_seeds() -> list[int]:
    first, _, n = os.environ.get("CRHUB_STRESS", "").partition(":")
    return list(range(int(first), int(first) + int(n or 1))) if first else list(MORE)


@pytest.mark.parametrize("seed", SEEDS)
def test_whatever_overtakes_what_everything_ends_where_the_records_say(seed, write_root):
    stress(seed, write_root / "var" / "cache", ROUNDS)


@pytest.mark.slow
@pytest.mark.parametrize("seed", more_seeds())
def test_more_of_the_same(seed, write_root):
    stress(seed, write_root / "var" / "cache")
