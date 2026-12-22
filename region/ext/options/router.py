"""The options feature's API, mounted under ``/api/v1/x/options/``:

- ``POST /routes/{id}/rows``: one line in up to twelve layers, a row each with its run times and its design
  (``options_rows/0``), read from the cache. The request plans nothing and runs nothing. With ``ask`` (the default) the
  goals behind the rows are handed to the hub (``Scheduler.ask``): what is missing is planned in the background, the
  first row first, and every row is kept fresh for ``watch_s``. New values arrive as ``result`` events of
  ``options.times`` and ``options.design`` with the row's view; ``GET /results/{key}`` then has the data. An event of
  status ``stale`` says that a value may move (a save has touched what it is made of); the event of how it settles
  follows. With ``ask`` false it only reads (why a row failed, say).
- ``POST /routes/{id}/release``: the table is closed, or a row taken out of it. What this table (``X-CR-Client`` and
  ``pane``) asked for and nobody else did is no longer kept fresh after a minute, and until then waits behind
  everything else.

422 for more than twelve layers or a layer the hub does not have; 404 for an unknown route. Never cached.
"""

from __future__ import annotations

import json
import re
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import Response

from region.api import models as M
from region.api.context import hub_of
from region.api.http import json_response
from region.core.errors import Invalid, NotFound
from region.core.view import View

from .contract import ROWS, OptionsReleaseIn, OptionsRows, OptionsRowsIn
from .jobs import DESIGN, TIMES, one_section

router = APIRouter(tags=["options"])

_WRAPPED = re.compile(r"^(?:upstream failed: |planning \S+ failed: )+")
"""What the scheduler puts before a failure's own words when it hands them on."""


def _views(body: OptionsReleaseIn) -> list[View]:
    return [View(layer=slug, year=body.year, month=body.month, timeline=body.tl) for slug in body.layers]


def _goals(views: list[View], route_id: str) -> list[tuple[str, str, View]]:
    """The goals behind the rows, the design of a row before its run: it is there sooner."""
    return [(t, route_id, v) for v in views for t in (DESIGN, TIMES)]


def _asker(request: Request, body: OptionsReleaseIn) -> str:
    return f"{request.headers.get('x-cr-client') or ''} {body.pane}"


def _cell(jobs: Any, type_name: str, route_id: str, view: View) -> dict[str, Any]:
    if jobs is None:
        return {"state": "pending", "key": None, "error": None, "data": None}
    p = jobs.peek(type_name, route_id, view)
    row = jobs.cache.one("SELECT meta FROM result WHERE key = ?", (p["key"],)) if p["key"] else None
    error = p["error"]
    return {
        "state": p["state"],
        "key": p["key"],
        "error": _WRAPPED.sub("", error) if error else None,
        "data": json.loads(row[0]) if row is not None else None,
    }


@router.post(
    "/routes/{route_id}/rows",
    response_model=OptionsRows,
    response_model_by_alias=True,
    responses=M.problems(404, 422),
    summary="One line in several scenarios, a row each",
)
def rows(route_id: str, body: OptionsRowsIn, request: Request) -> Response:
    from region.ext.profiles.inputs import StoreReads

    hub = hub_of(request)
    if hub.store is None:
        raise NotFound("this hub has no store")
    known = {lay["slug"] for lay in hub.store.layers()}
    unknown = [
        {"path": f"/layers/{i}", "message": f"no layer {slug!r}"}
        for i, slug in enumerate(body.layers)
        if slug not in known
    ]
    if unknown:
        raise Invalid("a layer the hub does not have", errors=unknown)
    views = _views(body)
    sec = one_section(StoreReads(hub.store, views[0], getattr(request.app.state, "params", None)), route_id)
    jobs = hub.jobs
    if jobs is not None and body.ask:
        jobs.ask(_goals(views, route_id), ttl_s=body.watch_s, asker=_asker(request, body))
    out = {
        "contract": ROWS,
        "route_id": route_id,
        "section_id": sec["id"],
        "length_m": sec["data"]["length_m"],
        "rows": [
            {
                "layer": v.layer,
                "view": v.token(),
                "times": _cell(jobs, TIMES, route_id, v),
                "design": _cell(jobs, DESIGN, route_id, v),
            }
            for v in views
        ],
    }
    return json_response(out, headers={"Cache-Control": "no-store"})


@router.post(
    "/routes/{route_id}/release",
    status_code=204,
    response_class=Response,
    responses=M.problems(422),
    summary="Rows this tab no longer shows",
)
def release(route_id: str, body: OptionsReleaseIn, request: Request) -> Response:
    jobs = hub_of(request).jobs
    if jobs is not None:
        jobs.release(_goals(_views(body), route_id), asker=_asker(request, body))
    return Response(status_code=204)


__all__ = ["router"]
