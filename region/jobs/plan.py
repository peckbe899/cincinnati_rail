"""Plans: what a job read through ``PlanCtx``, and the key that makes (decisions 9.16 and 9.19).

A job type's ``plan(ctx, scope_id)`` reads only through the ``PlanContext`` it is given. Every read is recorded as
a ref with its content hash, and exactly those refs make the job's key and, once a result is committed, its rows in
``result_dep``:

- ``read(kind, id)`` gives ``rec:<id>`` with the record's content hash (``None`` when it does not resolve: an
  absence is a dependency too, so creating the record invalidates the plan);
- ``list(kind, **filters)`` gives ``rec:<id>`` for each record returned, plus one query ref
  ``rec:<kind>?<filters as canonical JSON>`` hashed over the ``[id, hash]`` pairs, so a record joining or leaving
  the answer changes the key;
- ``param(path, scope)`` gives ``param:<path>`` (``param:<path>@<scope>`` when scoped) with the hash of the value;
- ``file(uri)`` gives ``file:<uri>`` with the file's sha256 (``None`` when it is missing);
- ``need(type, scope)`` gives ``job:<type>/<scope>`` with the upstream result's ``output_hash`` (early cutoff);
- ``axis(name)`` declares a view axis; only declared axes (and a type's static ``axes``) enter the key.

**Plans never write.** The store a plan reads through is a ``ReadOnlyStore``: it forwards reads and refuses every
write with ``JobWriteRefused``. ``PlanContext`` and ``hosts.RunContext`` have no write method at all.
"""

from __future__ import annotations

import copy
import pickle
import threading
from collections import OrderedDict
from collections.abc import Callable, Iterable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from region.core import fsio, paths
from region.core.errors import EngineUnavailable, Invalid, NotFound
from region.core.protocols import Store, parse_ref, ref_file, ref_job, ref_param, ref_rec
from region.core.view import AXES, View

from . import keys

PARAM_KIND = "param"
"""The record kind whose events invalidate every ``param:`` dependency."""


class JobWriteRefused(PermissionError):
    """A job tried to write through what its plan or run context gave it. Jobs return outputs; they never write."""


_WRITE_METHODS = ("write", "put", "patch", "delete", "revert", "restore", "apply_import")


class ReadOnlyStore:
    """The only face of the ``Store`` a plan sees: ``get``, ``list``, ``hash_of``, ``legacy`` and ``history`` are
    forwarded; ``write``, ``put``, ``patch``, ``delete``, ``revert``, ``restore`` and ``apply_import`` raise
    ``JobWriteRefused``. The real store is held in closures, not in an attribute. ``_reader`` forwards the store's
    thread reader when it has one: the param resolver keys its per-write cache on it (``region.ext.rules.params``),
    and a reader is ``query_only``, so nothing can be written through it."""

    __slots__ = ("get", "list", "hash_of", "legacy", "history", "_reader")

    def __init__(self, store: Store) -> None:
        def get(kind: str, id: str, view: View, *, at: int | None = None) -> dict[str, Any]:
            return store.get(kind, id, view, at=at)

        def list_(kind: str, view: View, **filters: Any) -> tuple[list[dict[str, Any]], str | None]:
            return store.list(kind, view, **filters)

        def hash_of(ref: str, view: View) -> str | None:
            return store.hash_of(ref, view)

        def legacy(lkind: str, key: str) -> str | None:
            return store.legacy(lkind, key)

        def history(kind: str, id: str, view: View) -> list[dict[str, Any]]:
            return store.history(kind, id, view)

        object.__setattr__(self, "get", get)
        object.__setattr__(self, "list", list_)
        object.__setattr__(self, "hash_of", hash_of)
        object.__setattr__(self, "legacy", legacy)
        object.__setattr__(self, "history", history)
        reader = getattr(store, "_reader", None)
        if callable(reader):
            object.__setattr__(self, "_reader", reader)

    def __setattr__(self, name: str, value: Any) -> None:
        raise JobWriteRefused("a job's store is read-only")

    def _refuse(self, *args: Any, **kwargs: Any) -> Any:
        raise JobWriteRefused("jobs never write input tables: return outputs from run instead")

    write = put = patch = delete = revert = restore = apply_import = _refuse


ParamResolver = Callable[[ReadOnlyStore, View, str, "str | None"], Any]
"""Resolves a param for a plan: ``(store, view, path, scope) -> value``; raises ``NotFound`` for an unknown path."""


def all_records(store: ReadOnlyStore | Store, kind: str, view: View, **filters: Any) -> list[dict[str, Any]]:
    """Every record of ``kind`` in ``view`` (following ``list``'s pages)."""
    out: list[dict[str, Any]] = []
    after = filters.pop("after", None)
    limit = filters.pop("limit", None)
    while True:
        page, after = store.list(kind, view, **filters, limit=limit or 500, after=after)
        out.extend(page)
        if limit is not None or after is None:
            return out


def resolve_param(store: ReadOnlyStore, view: View, path: str, scope: str | None = None) -> Any:
    """The default param resolver: the rules feature's (``region.ext.rules.params.resolve``, decision 9.25: the
    section, then its route, then the system; then the years), so a job, a route and the scheduler's default never
    answer differently. A caller can still pass its own resolver as ``Scheduler(params=...)``."""
    from region.ext.rules.params import resolve

    return resolve(store, view, path, scope)


def _jsonable(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    if isinstance(value, (set, frozenset)):
        return sorted(_jsonable(v) for v in value)
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if hasattr(value, "item"):
        return value.item()
    return str(value)


def query_ref(kind: str, filters: dict[str, Any]) -> str:
    """The ref of a list query: ``rec:<kind>?<filters as canonical JSON>`` (ids are ULIDs, so no id holds ``?``)."""
    f = {k: v for k, v in filters.items() if v is not None}
    if "ids" in f:
        f["ids"] = sorted(str(i) for i in f["ids"])
    return f"rec:{kind}?" + fsio.canonical_json(_jsonable(f)).decode("utf-8")


def query_prefix(kind: str) -> tuple[str, str]:
    """The ref range ``[lo, hi)`` holding every query ref of ``kind`` (``?`` sorts just before ``@``)."""
    return f"rec:{kind}?", f"rec:{kind}@"


@dataclass
class Plan:
    """What one ``plan`` call read and returned, and the key it makes (``None`` while an upstream is missing)."""

    type: str
    version: str
    scope: str
    view: View
    host: str
    priority: int
    inputs: Any
    deps: Sequence[Sequence[Any]]
    kinds: dict[str, str]
    axes: dict[str, Any]
    needs: dict[str, tuple[str, str]]
    missing: list[str]
    code: str
    engine_build: str | None
    contracts: dict[str, Any]
    key: str | None
    upstream_keys: dict[str, str] = field(default_factory=dict)
    at: tuple[int, str | None] | None = None
    """The store's newest seq and its epoch before the first read (None when the store cannot tell)."""

    @property
    def complete(self) -> bool:
        return self.key is not None


@dataclass(frozen=True)
class _Kept:
    """A complete plan the planner keeps: the plan without its inputs, its inputs as bytes, and the store's state it
    was made at. Bytes and pairs of strings are nothing for the garbage collector to walk (as lists, a few hundred
    plans held the whole hub up for a fifth of a second at each full collection), and each job that takes the inputs
    gets a copy of its own."""

    plan: Plan
    inputs: bytes
    state: Any

    @classmethod
    def of(cls, plan: Plan, state: Any) -> _Kept:
        bare = replace(plan, inputs=None, deps=tuple((ref, h) for ref, h in plan.deps))
        return cls(bare, pickle.dumps(plan.inputs, pickle.HIGHEST_PROTOCOL), state)

    def whole(self) -> Plan:
        return replace(self.plan, inputs=pickle.loads(self.inputs))


class PlanContext:
    """``region.core.protocols.PlanCtx`` for one plan. Records every read; offers no write."""

    __slots__ = (
        "view",
        "__planner",
        "__type",
        "__scope",
        "__stack",
        "__deps",
        "__kinds",
        "__axes",
        "__needs",
        "__missing",
        "__upkeys",
    )

    def __init__(self, planner: Planner, job_type: Any, scope: str, view: View, stack: tuple) -> None:
        self.view = view
        self.__planner = planner
        self.__type = job_type
        self.__scope = scope
        self.__stack = stack
        self.__deps: list[tuple[str, str | None]] = []
        self.__kinds: dict[str, str] = {}
        self.__axes: set[str] = set()
        self.__needs: dict[str, tuple[str, str]] = {}
        self.__missing: list[str] = []
        self.__upkeys: dict[str, str] = {}

    def _dep(self, ref: str, h: str | None, kind: str | None) -> None:
        self.__deps.append((ref, h))
        if kind is not None:
            self.__kinds[ref] = kind

    def read(self, kind: str, id: str) -> dict[str, Any] | None:
        self.__planner._step()
        try:
            rec = self.__planner.store.get(kind, id, self.view)
        except NotFound:
            rec = None
        self._dep(ref_rec(id), rec["hash"] if rec is not None else None, kind)
        return rec

    def list(self, kind: str, **filters: Any) -> list[dict[str, Any]]:
        self.__planner._step()
        recs = all_records(self.__planner.store, kind, self.view, **dict(filters))
        for r in recs:
            self._dep(ref_rec(r["id"]), r["hash"], r.get("kind") or kind)
        listing = [[r["id"], r["hash"]] for r in recs]
        self._dep(query_ref(kind, filters), fsio.content_hash(listing), kind)
        return recs

    def param(self, path: str, scope: str | None = None) -> Any:
        value = self.__planner.params(self.__planner.store, self.view, path, scope)
        ref = ref_param(path if scope is None else f"{path}@{scope}")
        self._dep(ref, keys.value_hash(value), None)
        return copy.deepcopy(value)

    def file(self, uri: str) -> Path:
        local = paths.resolve(uri)
        self._dep(ref_file(uri), self.__planner.file_hash(local), None)
        return local

    def need(self, job_type: str, scope_id: str) -> str:
        ref = ref_job(job_type, scope_id)
        stack = self.__stack + ((self.__type.name, self.__scope),)
        up_key, h = self.__planner.upstream(job_type, scope_id, self.view, stack)
        if h is None:
            self.__missing.append(ref)
        elif up_key is not None:
            self.__upkeys[ref] = up_key
        self.__needs[ref] = (job_type, scope_id)
        self._dep(ref, h, None)
        return ref

    def axis(self, name: str) -> Any:
        if name not in AXES:
            raise Invalid(f"{name!r} is not a view axis ({', '.join(AXES)})")
        self.__axes.add(name)
        return getattr(self.view, name)

    def _collected(self) -> tuple[list, dict, set, dict, list, dict]:
        return self.__deps, self.__kinds, self.__axes, self.__needs, self.__missing, self.__upkeys


class Planner:
    """Runs plans over a store (read-only) and the cache (file hashes, upstream results)."""

    def __init__(
        self,
        store: Store,
        *,
        registry: Any,
        file_hash: Callable[[Path], str | None],
        upstream_output: Callable[[str], str | None],
        engine_info: Callable[[], tuple[str, dict[str, Any]]],
        params: ParamResolver | None = None,
    ) -> None:
        self.store = ReadOnlyStore(store)
        self._state = _store_state(store)
        self._chain = getattr(store, "chain", None)
        self._memo: OrderedDict[tuple[str, str, str], _Kept] = OrderedDict()
        self._memo_lock = threading.Lock()
        self._locks: dict[tuple[str, str, str], threading.Lock] = {}
        self.registry = registry
        self.file_hash = file_hash
        self.upstream_output = upstream_output
        self.engine_info = engine_info
        self.params: ParamResolver = params or resolve_param
        self.pause: Callable[[tuple[str, ...]], None] | None = None
        """Called before each step of a plan (the plan asked for, each upstream it plans, each record read and list)
        with the job types whose plan locks this thread holds then: the scheduler's background work waits there while
        a live import or a pane's work goes first (``Scheduler.foreground``)."""
        self._held = threading.local()

    def plan(self, type_name: str, scope: str, view: View, stack: tuple = (), *, reuse: bool = False) -> Plan:
        """Plan ``type_name`` for ``scope`` in ``view``: run its ``plan`` and compute the key. A complete plan is kept
        for the upstream reads of later plans (``upstream``, see ``MEMO``). With ``reuse`` a kept plan of the same job
        is returned while everything it read is as it was (as ``upstream`` does): two tabs asking for the same job,
        one after the other, plan it once."""
        self._step()
        with self._lock_of(type_name, scope, view), self._holding(type_name):
            if reuse:
                kept = self._kept(type_name, scope, view, self._state() if self._state is not None else None)
                if kept is not None:
                    return kept.whole()
            return self._plan_keep(type_name, scope, view, stack)

    def outdated(self, plan: Plan, seq: int) -> bool:
        """Whether ``plan`` was made before the write ``seq``, or on a database that was put back since. Plan again
        then: something it read may have moved."""
        if plan.at is None or self._state is None:
            return False
        now = self._state()
        return plan.at != now and (plan.at[0] < seq or plan.at[1] != now[1])

    def _step(self) -> None:
        if self.pause is not None:
            self.pause(tuple(getattr(self._held, "types", ())))

    @contextmanager
    def _holding(self, type_name: str) -> Iterator[None]:
        held = getattr(self._held, "types", None)
        if held is None:
            held = self._held.types = []
        held.append(type_name)
        try:
            yield
        finally:
            held.pop()

    def _lock_of(self, type_name: str, scope: str, view: View) -> threading.Lock:
        """One lock per ``(type, scope, view)``: two threads planning the same job take turns, so the second reads the
        first's kept plan in ``upstream`` instead of planning it again at the same time (the scheduler's dispatcher,
        invalidator and host threads all plan). The jobs form a DAG, so the locks are always taken upstream-ward."""
        k = (type_name, scope, view.token())
        with self._memo_lock:
            lock = self._locks.get(k)
            if lock is None:
                lock = self._locks[k] = threading.Lock()
            return lock

    def _plan_keep(self, type_name: str, scope: str, view: View, stack: tuple) -> Plan:
        state = self._state() if self._state is not None else None
        out = self._plan(type_name, scope, view, stack)
        out.at = state
        if state is not None and out.key is not None:
            kept = _Kept.of(out, state)
            with self._memo_lock:
                k = (out.type, out.scope, view.token())
                self._memo[k] = kept
                self._memo.move_to_end(k)
                while len(self._memo) > MEMO:
                    self._memo.popitem(last=False)
        return out

    def _kept(self, type_name: str, scope: str, view: View, state: Any, depth: int = 0) -> _Kept | None:
        """The kept plan of ``(type, scope, view)`` while everything it read is as it was, else None: the store's
        seq and epoch, the hash of each file it read, the engine build (engine jobs), and for each upstream its kept
        plan (recursively) with the same key and the output hash this plan saw."""
        if state is None or depth > 64:
            return None
        with self._memo_lock:
            hit = self._memo.get((type_name, scope, view.token()))
        if hit is None:
            return None
        if hit.state != state:
            return None
        plan = hit.plan
        if plan.host == "engine":
            try:
                if self.engine_info()[0] != plan.engine_build:
                    return None
            except Exception:  # noqa: BLE001 - no engine now: plan again, which says so
                return None
        for ref, h in plan.deps:
            kind, rest = parse_ref(ref)
            if kind == "file":
                if self.file_hash(paths.resolve(rest)) != h:
                    return None
            elif kind == "job":
                utype, uscope = plan.needs[ref]
                up = self._kept(utype, uscope, view, state, depth + 1)
                if up is None or up.plan.key != plan.upstream_keys.get(ref):
                    return None
                if self.upstream_output(up.plan.key or "") != h:
                    return None
        return hit

    def _plan(self, type_name: str, scope: str, view: View, stack: tuple = ()) -> Plan:
        jt = self.registry.get(type_name)
        if callable(self._chain):
            # a scenario that is not there (a restored database) is no design without records: NotFound, and no plan
            self._chain(view.layer)
        ctx = PlanContext(self, jt, scope, view, stack)
        inputs = jt.plan(ctx, scope)
        deps, kinds, axes_read, needs, missing, upkeys = ctx._collected()
        declared = set(getattr(jt, "axes", ()) or ()) | axes_read
        axes = view.key_axes(declared)
        code = keys.code_hash(jt)
        if jt.host == "engine":
            engine_build, contracts = self.engine_info()
        else:
            engine_build, contracts = None, {}
        refs = keys.normalize_refs(deps)
        key = None
        if not missing:
            key = keys.key(jt.name, jt.version, code, refs, axes, engine_build, contracts)
        return Plan(
            type=jt.name,
            version=jt.version,
            scope=scope,
            view=view,
            host=jt.host,
            priority=int(jt.priority),
            inputs=inputs,
            deps=refs,
            kinds=dict(kinds),
            axes=axes,
            needs=dict(needs),
            missing=list(dict.fromkeys(missing)),
            code=code,
            engine_build=engine_build,
            contracts=dict(contracts),
            key=key,
            upstream_keys=dict(upkeys),
        )

    def upstream(self, type_name: str, scope: str, view: View, stack: tuple) -> tuple[str | None, str | None]:
        """``(upstream key, output_hash)`` of an upstream job in ``view``: ``output_hash`` is ``None`` until an ok
        result exists for the upstream's current key."""
        if (type_name, scope) in stack:
            chain = " -> ".join(f"{t}/{s}" for t, s in stack + ((type_name, scope),))
            raise Invalid(f"job dependency cycle: {chain}")
        self._step()
        with self._lock_of(type_name, scope, view), self._holding(type_name):
            kept = self._kept(type_name, scope, view, self._state() if self._state is not None else None)
            up = kept.plan if kept is not None else self._plan_keep(type_name, scope, view, stack)
        if up.key is None:
            return None, None
        return up.key, self.upstream_output(up.key)


MEMO = 256
"""How many complete plans the planner keeps for upstream reads (each holds its inputs, packed)."""


def _store_state(store: Any) -> Callable[[], tuple[int, str | None]] | None:
    """A function giving the store's state as plans see it (its newest seq and its epoch), or None when the store
    cannot tell (then nothing is kept)."""
    seq = getattr(store, "last_seq", None)
    if not callable(seq):
        return None
    epoch = getattr(store, "epoch", None)

    def state() -> tuple[int, str | None]:
        return (int(seq()), epoch() if callable(epoch) else None)

    return state


def no_engine_info() -> tuple[str, dict[str, Any]]:
    raise EngineUnavailable("no engine is configured for this hub", reason="closed")


def iter_deps(plan: Plan) -> Iterable[tuple[str, str | None, str | None]]:
    """``(ref, hash, kind)`` rows for ``result_dep``."""
    for ref, h in plan.deps:
        yield ref, h, plan.kinds.get(ref)


__all__ = [
    "JobWriteRefused",
    "PARAM_KIND",
    "ParamResolver",
    "Plan",
    "PlanContext",
    "Planner",
    "ReadOnlyStore",
    "all_records",
    "iter_deps",
    "no_engine_info",
    "query_prefix",
    "query_ref",
    "resolve_param",
]
