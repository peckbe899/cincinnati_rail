"""Goals: the ``(type, scope, view)`` triples the hub keeps answers for (section 6, "Invalidation").

A goal row exists for every triple someone asked about. ``watch_goal`` makes it watched: the scheduler re-plans it
whenever one of its dependencies changes, until ``expires``. A plain ``submit`` makes an unwatched row, so
``result(type, scope, view)`` can answer later. ``want_key`` is the key last planned for the goal; ``latest_key`` the
key of its newest committed ok result. ``pinned`` goals keep their results through eviction. ``auto`` marks an
upstream goal that a downstream goal's ``need()`` registered; it is watched when its downstream goal is.

These helpers run inside the caller's cache transaction (``Cache.tx()``) and never commit by themselves.
"""

from __future__ import annotations

import sqlite3
from typing import Any

from .cache import now_iso, now_s


def get(con: sqlite3.Connection, type: str, scope: str, view: str) -> dict[str, Any] | None:
    row = con.execute("SELECT * FROM goal WHERE type = ? AND scope = ? AND view = ?", (type, scope, view)).fetchone()
    return dict(row) if row is not None else None


def is_live(row: dict[str, Any] | sqlite3.Row) -> bool:
    """Whether a goal row is watched and its watch has not run out."""
    return bool(row["watch"]) and (row["expires"] is None or row["expires"] > now_s())


def upsert(
    con: sqlite3.Connection,
    type: str,
    scope: str,
    view: str,
    *,
    priority: int,
    watch: bool | None = None,
    expires: float | None | bool = False,
    pinned: bool | None = None,
    auto: bool = False,
) -> dict[str, Any]:
    """Create the goal or update it. ``watch``, ``pinned`` and ``expires`` change only when given (``expires=False``
    means unchanged). A watch never ends sooner because the goal is watched again for a shorter while (one watched for
    ever keeps no expiry): someone else counts on it. A new priority replaces the old one only when the goal is not
    watched or is more urgent. An upstream goal (``auto``) that is watched already keeps the more urgent of the two
    priorities: a watch on something that needs it never makes the pane that watches it wait longer."""
    now = now_iso()
    old = get(con, type, scope, view)
    if old is None:
        con.execute(
            "INSERT INTO goal (type, scope, view, priority, watch, expires, pinned, auto, created, updated) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                type,
                scope,
                view,
                int(priority),
                int(bool(watch)),
                None if expires is False else expires,
                int(bool(pinned)),
                int(auto),
                now,
                now,
            ),
        )
    else:
        new_watch = old["watch"] if watch is None else int(bool(watch))
        kept = bool(auto and watch and is_live(old))
        if watch and not kept:
            new_priority = int(priority)
        elif old["watch"]:
            new_priority = min(int(old["priority"]), int(priority))
        else:
            new_priority = int(priority)
        if expires is False:
            new_expires = old["expires"]
        elif watch and old["watch"] and old["expires"] is None:
            # a goal watched for ever (the live hub's background goals, and what they stand on) stays so when a pane
            # watches it, or something that needs it, for a while
            new_expires = None
        elif watch and expires is not None and is_live(old):
            new_expires = max(float(old["expires"]), float(expires))
        else:
            new_expires = expires
        new_pinned = old["pinned"] if pinned is None else int(bool(pinned))
        new_auto = 0 if (watch and not auto) else old["auto"]
        con.execute(
            "UPDATE goal SET priority = ?, watch = ?, expires = ?, pinned = ?, auto = ?, updated = ? "
            "WHERE type = ? AND scope = ? AND view = ?",
            (new_priority, new_watch, new_expires, new_pinned, new_auto, now, type, scope, view),
        )
    found = get(con, type, scope, view)
    assert found is not None
    return found


def set_state(con: sqlite3.Connection, type: str, scope: str, view: str, **members: Any) -> None:
    """Update ``want_key``, ``latest_key``, ``state`` and ``error`` of one goal."""
    allowed = {"want_key", "latest_key", "state", "error"}
    bad = set(members) - allowed
    if bad:
        raise ValueError(f"cannot set goal members {sorted(bad)}")
    if not members:
        return
    cols = ", ".join(f"{k} = ?" for k in members)
    con.execute(
        f"UPDATE goal SET {cols}, updated = ? WHERE type = ? AND scope = ? AND view = ?",
        (*members.values(), now_iso(), type, scope, view),
    )


def watched(con: sqlite3.Connection, *, keys: set[str] | None = None, errors: bool = False) -> list[dict[str, Any]]:
    """Watched, unexpired goals: all of them, or those whose wanted or latest key is in ``keys`` (plus, with
    ``errors``, those whose last plan failed, which have no dependencies on record)."""
    now = now_s()
    base = "SELECT * FROM goal WHERE watch = 1 AND (expires IS NULL OR expires > ?)"
    if keys is None:
        return [dict(r) for r in con.execute(base + " ORDER BY priority, type, scope, view", (now,))]
    found: dict[tuple[str, str, str], dict[str, Any]] = {}
    key_list = sorted(keys)
    for i in range(0, len(key_list), 400):
        chunk = key_list[i : i + 400]
        marks = ",".join("?" * len(chunk))
        sql = base + f" AND (want_key IN ({marks}) OR latest_key IN ({marks}))"
        for r in con.execute(sql, (now, *chunk, *chunk)):
            found[(r["type"], r["scope"], r["view"])] = dict(r)
    if errors:
        for r in con.execute(base + " AND state = 'error'", (now,)):
            found[(r["type"], r["scope"], r["view"])] = dict(r)
    return sorted(found.values(), key=lambda g: (g["priority"], g["type"], g["scope"], g["view"]))


def out_of_step(con: sqlite3.Connection, type: str, scope: str, views: set[str]) -> list[dict[str, Any]]:
    """The watched, unexpired goals in ``views`` that were planned on another output of ``(type, scope)`` than its goal
    has now, the most urgent first. A goal planned on the same output is not among them, whatever ran again."""
    ref = f"job:{type}/{scope}"
    found = []
    for view in views:
        now = con.execute(
            "SELECT r.output_hash FROM goal u JOIN result r ON r.key = u.latest_key AND r.status = 'ok' "
            "WHERE u.type = ? AND u.scope = ? AND u.view = ?",
            (type, scope, view),
        ).fetchone()
        if now is not None:
            # the goals of the view first: they are far fewer than the results that ever stood on this one
            found += con.execute(
                "SELECT g.* FROM goal g CROSS JOIN result_dep d "
                "ON d.key = COALESCE(g.want_key, g.latest_key) AND d.ref = ? AND d.ref_hash IS NOT ? "
                "WHERE g.view = ? AND g.watch = 1 AND (g.expires IS NULL OR g.expires > ?)",
                (ref, now[0], view, now_s()),
            )
    return sorted((dict(r) for r in found), key=lambda g: (g["priority"], g["type"], g["scope"], g["view"]))


def astray(con: sqlite3.Connection, views: set[str]) -> list[dict[str, Any]]:
    """The watched, unexpired goals in ``views`` that were planned on another output of any job than that job's goal has
    now (``out_of_step`` for every job of the views at once)."""
    found = []
    for view in views:
        found += con.execute(
            "SELECT DISTINCT g.* FROM goal g CROSS JOIN result_dep d "
            "ON d.key = COALESCE(g.want_key, g.latest_key) AND d.ref >= 'job:' AND d.ref < 'job;' "
            "CROSS JOIN goal u ON u.type = substr(d.ref, 5, instr(d.ref, '/') - 5) "
            "AND u.scope = substr(d.ref, instr(d.ref, '/') + 1) AND u.view = g.view "
            "CROSS JOIN result r ON r.key = u.latest_key AND r.status = 'ok' AND r.output_hash IS NOT d.ref_hash "
            "WHERE g.view = ? AND g.watch = 1 AND (g.expires IS NULL OR g.expires > ?)",
            (view, now_s()),
        )
    return [dict(r) for r in found]


def failed_with(con: sqlite3.Connection, words: str, views: set[str] | None) -> list[dict[str, Any]]:
    """The watched, unexpired goals in ``views`` (None: every view) that failed before they had a key, with an error
    that begins with ``words``."""
    rows = con.execute(
        "SELECT * FROM goal WHERE state = 'error' AND want_key IS NULL AND watch = 1 "
        "AND (expires IS NULL OR expires > ?) ORDER BY priority, type, scope, view",
        (now_s(),),
    )
    return [dict(r) for r in rows if str(r["error"]).startswith(words) and (views is None or r["view"] in views)]


def pending(con: sqlite3.Connection) -> list[dict[str, Any]]:
    """Watched, unexpired goals whose answer is being worked on (queued, running, or waiting on an upstream)."""
    rows = con.execute(
        "SELECT type, scope, view, state, priority FROM goal WHERE watch = 1 AND (expires IS NULL OR expires > ?) "
        "AND state IN ('queued', 'running', 'waiting') ORDER BY priority, type, scope, view",
        (now_s(),),
    )
    return [dict(r) for r in rows]


CHAIN = """
WITH RECURSIVE up(type, scope, key) AS (
  SELECT type, scope, COALESCE(latest_key, want_key) FROM goal WHERE type = :type AND scope = :scope AND view = :view
  UNION
  SELECT g.type, g.scope, COALESCE(g.want_key, g.latest_key)
  FROM up JOIN result_dep d ON d.key = up.key AND d.ref >= 'job:' AND d.ref < 'job;'
  JOIN goal g ON g.type = substr(d.ref, 5, instr(d.ref, '/') - 5)
    AND g.scope = substr(d.ref, instr(d.ref, '/') + 1) AND g.view = :view
)
SELECT DISTINCT g.type, g.scope, g.state, g.error, g.want_key, g.watch, g.expires, g.priority
FROM up JOIN goal g ON g.type = up.type AND g.scope = up.scope AND g.view = :view
WHERE NOT (g.type = :type AND g.scope = :scope)
"""


def chain(con: Any, type: str, scope: str, view: str) -> list[dict[str, Any]]:
    """The goals a goal's newest result stands on, and theirs in turn, in its view (the ``job:`` refs of their
    results). A read: ``con`` is a connection or a ``Cache``."""
    run = getattr(con, "query", None) or (lambda sql, args: con.execute(sql, args).fetchall())
    return [dict(r) for r in run(CHAIN, {"type": type, "scope": scope, "view": view})]


def let_go(con: sqlite3.Connection, view: str, own: set[tuple[str, str]], *, priority: int, expires: float) -> None:
    """Nobody needs the goals ``own`` (``(type, scope)`` in ``view``) any more: they, and each upstream goal (``auto``)
    that only they stand on, run out at ``expires`` and go behind everything until then, their queued jobs too. While
    a goal of the view still waits to learn what it needs, the upstreams are left as they are; a goal watched for ever
    always is."""
    rows = con.execute(
        "SELECT * FROM goal WHERE view = ? AND watch = 1 AND (expires IS NULL OR expires > ?)", (view, now_s())
    ).fetchall()
    live = {(r["type"], r["scope"]): dict(r) for r in rows}
    out = {k for k in own if k in live}
    if not any(g["state"] == "waiting" for k, g in live.items() if k not in own):
        needed: set[tuple[str, str]] = set()
        for k, g in live.items():
            if k not in own and not g["auto"]:
                needed.update((u["type"], u["scope"]) for u in chain(con, *k, view))
        for k in own:
            for u in chain(con, *k, view):
                up = (u["type"], u["scope"])
                if up in live and live[up]["auto"] and up not in needed:
                    out.add(up)
    now = now_iso()
    for t, s in out:
        g = live[(t, s)]
        if g["expires"] is None:
            continue
        con.execute(
            "UPDATE goal SET priority = ?, expires = ?, updated = ? WHERE type = ? AND scope = ? AND view = ?",
            (max(priority, int(g["priority"])), min(expires, float(g["expires"])), now, t, s, view),
        )
        # a job another view still wants stays where it is
        con.execute(
            "UPDATE job SET priority = MAX(priority, ?) WHERE state = 'queued' AND type = ? AND scope = ? AND view = ? "
            "AND NOT EXISTS (SELECT 1 FROM goal o WHERE o.type = job.type AND o.want_key = job.key AND o.watch = 1 "
            "AND o.priority < ? AND (o.expires IS NULL OR o.expires > ?))",
            (priority, t, s, view, priority, now_s()),
        )


def wanting(con: sqlite3.Connection, type: str, key: str) -> list[dict[str, Any]]:
    """Goals of ``type`` whose wanted key is ``key``."""
    return [dict(r) for r in con.execute("SELECT * FROM goal WHERE type = ? AND want_key = ?", (type, key))]


__all__ = [
    "astray",
    "chain",
    "failed_with",
    "get",
    "is_live",
    "let_go",
    "out_of_step",
    "pending",
    "set_state",
    "upsert",
    "wanting",
    "watched",
]
