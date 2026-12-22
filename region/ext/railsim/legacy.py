"""The declared fallbacks: what the records do not hold yet, read from railsim's own files through ``ctx.file``.

Every Metro route has a line config ``configs/metro/<stem>.yaml`` (``config_stem``: ``Line_6`` is ``cin_line_6``,
``CVG_Express`` is ``cvg_express``). From it, and from the era file it names and the rolling stock library, the
jobs take:

- station dwell classes and PSD (``stations.info``, ``stations.defaults``), until they are platform or service
  records (I2.4);
- the era of the view's year (``load_era``'s rule: the era whose ``years`` cover it; the default train is the latest
  fleet entry at or before it) and its overlay;
- the train, load factor, rail condition, driver, dwell model, padding, turnback and reference times.

``merged_config`` is railsim's own merge (``app.deep_merge``: program defaults < era overlay < line config) with the
blocks that reach a KMZ, a DEM or the network dropped (``kmz``, ``track``, ``profile``), so nothing downstream can.
Each file is read through ``ctx.file`` (its sha256 enters the key) and parsed here; ``run`` gets plain dicts.

**The ``railsim.*`` params** (registered 22 Dec 2026 at the values the code used, section 5 of the plan) stand where
railsim's program defaults stood (``Setting``, ``apply_params``). A figure a line's own config or its era sets apart
from that default is that line's: the registry's value, which speaks for every line, does not replace it (CVG
Express is laid out for 124 mph with longer spirals; the fourteen numbered lines and 2b write the default out, so
they follow the registry). A param scoped to the route (or its section) is Ben's word on that line and wins over
both (one equal to the registry's value cannot be told from it: change the line config then). A param no record holds
raises ``NotFound`` and records no dependency; its value then comes from the file this module already read, so the key
still names what was read.
"""

from __future__ import annotations

import copy
import threading
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from region.core.errors import Invalid, NotFound

CONFIG = "repo://configs/metro/{stem}.yaml"
ROLLING_STOCK = "repo://data/rollingstock/metro.yaml"
DROPPED = ("kmz", "track", "profile")
"""Line config blocks the run never reads: the KMZ, its track folders, and the ground and Metro profile sources."""
PRESENT_YEAR = 2026
"""The year of a view at the present when the era file names no ``default_year``."""

_memo: dict[tuple[str, int, int], Any] = {}
_memo_lock = threading.Lock()


def config_stem(route_key: str) -> str:
    """The line config of a route key: ``Line_6`` to ``cin_line_6``, ``Line_2b`` to ``cin_line_2b``,
    ``CVG_Express`` to ``cvg_express``."""
    key = str(route_key)
    if key.startswith("Line_"):
        return "cin_line_" + key[len("Line_") :].lower()
    return key.lower()


def read_yaml(path: Path) -> Any:
    """A YAML file parsed once per (path, size, mtime) in this process; a deep copy each time."""
    import yaml

    p = Path(path)
    try:
        st = p.stat()
    except FileNotFoundError:
        raise NotFound(f"{p.name} is missing", kind="file", id=str(p)) from None
    k = (str(p), st.st_size, st.st_mtime_ns)
    with _memo_lock:
        hit = _memo.get(k)
    if hit is None:
        loader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
        hit = yaml.load(p.read_text(encoding="utf-8"), Loader=loader)  # noqa: S506 - a safe loader
        with _memo_lock:
            if len(_memo) > 64:
                _memo.clear()
            _memo[k] = hit
    return copy.deepcopy(hit)


def line_config(ctx: Any, route_key: str) -> tuple[str, dict[str, Any]]:
    """``(stem, config)`` of a route's line config, read through ``ctx.file``; ``Invalid`` when there is none."""
    stem = config_stem(route_key)
    uri = CONFIG.format(stem=stem)
    path = ctx.file(uri)
    if not Path(path).is_file():
        raise Invalid(f"route {route_key} has no line config ({uri}); railsim has nothing to run it with")
    cfg = read_yaml(path)
    if not isinstance(cfg, dict):
        raise Invalid(f"{uri} is not a YAML mapping")
    return stem, cfg


def era_of(ops: Mapping[str, Any], year: int | None) -> tuple[dict[str, Any], str | None, int, str]:
    """``(era, default train, year, year_source)``: railsim's ``operations.load_era`` on a parsed era file."""
    source = "view"
    if year is None:
        year = ops.get("default_year")
        source = "default_year"
        if year is None:
            year, source = PRESENT_YEAR, "present"
    year = int(year)
    era = next((e for e in ops.get("eras", []) or [] if e["years"][0] <= year <= e["years"][1]), None)
    if era is None:
        raise Invalid(f"{ops.get('system', 'the era file')} has no operating era covering {year}")
    train = None
    for f in sorted(ops.get("fleet", []) or [], key=lambda f: f["from"]):
        if f["from"] <= year:
            train = f["train"]
    return copy.deepcopy(era), train, year, source


def merged_config(user: Mapping[str, Any], era: Mapping[str, Any] | None) -> dict[str, Any]:
    """railsim's merge for the Metro program (defaults < era overlay < line config), less ``DROPPED``."""
    from railsim import app, metro

    cfg = app.deep_merge(app.deep_merge(metro.DEFAULTS, dict((era or {}).get("overlay") or {})), dict(user))
    for k in DROPPED:
        cfg.pop(k, None)
    return cfg


@dataclass(frozen=True)
class Setting:
    """One ``railsim.*`` param: where railsim's config holds it (``block`` None is the top level) and railsim's own
    default, which a config that says nothing runs at."""

    path: str
    block: str | None
    key: str
    default: float | str


GEOMETRY = (
    Setting("railsim.geometry.line_speed", "geometry", "line_speed_mph", 55),
    Setting("railsim.geometry.max_cant", "geometry", "max_cant_in", 6.0),
    Setting("railsim.geometry.design_cant_deficiency", "geometry", "design_cant_deficiency_in", 3.0),
    Setting("railsim.geometry.min_spiral_m", "geometry", "min_spiral_m", 20.0),
    Setting("railsim.geometry.min_reverse_tangent_m", "geometry", "min_reverse_tangent_m", 30.0),
    Setting("railsim.geometry.min_radius_m", "geometry", "min_radius_m", 25.0),
    Setting("railsim.geometry.group_dev_tol_m", "geometry", "group_dev_tol_m", 10.0),
    Setting("railsim.geometry.corner_offset_tol_m", "geometry", "corner_offset_tol_m", 30.0),
    Setting("railsim.geometry.simplify_tol_m", "geometry", "simplify_tol_m", 3.0),
)
"""What the horizontal fit is laid out for. The run reads the line speed too (the limit off the curves)."""
RUN = (
    Setting("railsim.speed.cant_deficiency", "speed", "cant_deficiency_in", 3.0),
    Setting("railsim.speed.increment", "speed", "increment_mph", 5),
    Setting("railsim.speed.min_zone_m", "speed", "min_zone_m", 150.0),
    Setting("railsim.speed.max_deficiency_rate", "speed", "max_deficiency_rate_mm_s", 55.0),
    Setting("railsim.padding.percent", "padding", "percent", 3.0),
    Setting("railsim.padding.final_leg_s", "padding", "final_leg_s", 0.0),
    Setting("railsim.driver.dt_s", "driver", "dt", 0.2),
)
ATO_MARGIN = Setting("railsim.driver.ato_margin", "driver", "ato_margin_mph", 2.0)
OPTIONS = {
    "load_factor": Setting("railsim.load_factor", None, "load_factor", 0.5),
    "rail_condition": Setting("railsim.rail_condition", None, "rail_condition", "dry"),
    "grid_m": Setting("railsim.grid_m", None, "grid_m", 2.0),
    "stop_position": Setting("railsim.stop_position", "stations", "stop_position", "far_end"),
    "reversal_min_s": Setting("railsim.reversal_min_s", "stations", "reversal_min_s", 240.0),
}
"""The run options (``RunSettings.options``), by name."""


def setting(ctx: Any, s: Setting, scope: str | None, cfg: Mapping[str, Any]) -> Any:
    """The value of one param for ``scope`` over a merged config (see the module doc): the param scoped to the line,
    else the config's own figure where it is not railsim's default, else the registry's, else the config's or the
    default. The config's own object comes back where the two are equal, so a registered default changes nothing."""
    block = cfg if s.block is None else (cfg.get(s.block) or {})
    now = block.get(s.key, s.default)
    try:
        value = ctx.param(s.path, scope)
    except NotFound:
        return now
    if value != now and now != s.default:
        if scope is None:
            return now
        try:
            for_all = ctx.param(s.path, None)
        except NotFound:
            return value
        if value == for_all:
            return now
    return now if value == now else value


def apply_params(ctx: Any, cfg: dict[str, Any], settings: tuple[Setting, ...], scope: str | None) -> dict[str, Any]:
    """``cfg`` with each setting's value written in where it differs from what the config runs at (``setting``)."""
    for s in settings:
        assert s.block is not None
        block = dict(cfg.get(s.block) or {})
        value = setting(ctx, s, scope, cfg)
        if value != block.get(s.key, s.default):
            block[s.key] = float(value)
            cfg[s.block] = block
    return cfg


def _ato_margin(ctx: Any, cfg: dict[str, Any], scope: str | None) -> dict[str, Any]:
    """The ATO's margin under the limit, where neither the config nor the era's signalling sets one (railsim's CBTC,
    ETCS and SACEM presets do; manual driving has a margin of its own)."""
    from railsim.operations import SIGNALLING

    driver = cfg.get("driver") or {}
    system = (cfg.get("signalling") or {}).get("system", "none")
    if driver.get("mode", "ato") != "ato" or "speed_margin_kmh" in SIGNALLING.get(system, {}):
        return cfg
    if any(k.startswith("ato_margin") and k != ATO_MARGIN.key for k in driver):
        return cfg
    return apply_params(ctx, cfg, (ATO_MARGIN,), scope)


def run_settings(ctx: Any, route: Mapping[str, Any], year: int | None) -> dict[str, Any]:
    """Everything ``railsim.run`` takes besides the RouteInput: the merged config, the era, the train (its rolling
    stock entry) and the run options, from the line config, the era file and the rolling stock (all through
    ``ctx.file``) and the ``railsim.*`` params (``setting``)."""
    rd = route.get("data") or {}
    rid = route.get("id")
    stem, user = line_config(ctx, str(rd.get("key")))
    era: dict[str, Any] | None = None
    era_train = None
    ops_uri = None
    hint = "view" if year is not None else ("config" if user.get("year") is not None else None)
    year = year if year is not None else user.get("year")
    year_source = hint or "none"
    if user.get("operations"):
        ops_uri = "repo://" + str(user["operations"]).replace("\\", "/")
        ops = read_yaml(ctx.file(ops_uri))
        era, era_train, year, year_source = era_of(ops, year)
        year_source = hint or year_source
    valid = user.get("years")
    if valid and year is not None and not (valid[0] <= int(year) <= valid[1]):
        raise Invalid(f"{user.get('name', stem)} only runs in {valid[0]} to {valid[1]}, not in {year}")
    cfg = merged_config(user, era)
    key = cfg.get("train") or era_train
    if not key:
        raise Invalid(f"{stem}: no train for {year} (no `train:` in the config, no fleet entry in the era file)")
    library = read_yaml(ctx.file(ROLLING_STOCK))
    if not isinstance(library, dict) or not isinstance(library.get(key), dict):
        raise Invalid(f"{stem}: train {key!r} is not in {ROLLING_STOCK}")
    cfg = _ato_margin(ctx, apply_params(ctx, cfg, (*GEOMETRY, *RUN), rid), rid)
    options: dict[str, Any] = {k: setting(ctx, s, rid, cfg) for k, s in OPTIONS.items()}
    for k, v in options.items():
        options[k] = str(v) if k in ("rail_condition", "stop_position") else float(v)
    pad = dict(cfg.get("padding") or {})
    cfg["padding"] = {
        **pad,
        "percent": float(pad.get("percent", 0.0)),
        "final_leg_s": float(pad.get("final_leg_s", 0.0)),
    }
    sources = {
        "config": CONFIG.format(stem=stem).replace("repo://", ""),
        "train": ROLLING_STOCK.replace("repo://", ""),
        "classes": CONFIG.format(stem=stem).replace("repo://", ""),
    }
    if ops_uri:
        sources["era"] = ops_uri.replace("repo://", "")
    return {
        "config": stem,
        "name": cfg.get("name", stem),
        "year": year,
        "year_source": year_source,
        "era": None
        if era is None
        else {
            "name": era.get("name"),
            "goa": era.get("goa"),
            "years": list(era.get("years") or []),
            "signalling": ((era.get("overlay") or {}).get("signalling") or {}).get("system"),
        },
        "train_key": key,
        "train": library[key],
        "cfg": cfg,
        "options": options,
        "sources": sources,
    }


def geometry_config(ctx: Any, route_key: str, scope: str | None = None) -> dict[str, Any]:
    """The geometry block the horizontal fit reads: metro defaults < the line config's ``geometry``, with the
    ``railsim.geometry.*`` params for ``scope``, the route (``setting``). The eras never overlay geometry, so the fit
    has no year."""
    from railsim import app, metro

    _stem, user = line_config(ctx, route_key)
    g = app.deep_merge(metro.DEFAULTS["geometry"], dict(user.get("geometry") or {}))
    return dict(apply_params(ctx, {"geometry": g}, GEOMETRY, scope)["geometry"])


def station_info(cfg: Mapping[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """``(defaults, info by station name)`` of the line config's ``stations`` block."""
    st = cfg.get("stations") or {}
    return dict(st.get("defaults") or {}), {str(k): dict(v or {}) for k, v in (st.get("info") or {}).items()}


__all__ = [
    "CONFIG",
    "DROPPED",
    "GEOMETRY",
    "OPTIONS",
    "ROLLING_STOCK",
    "RUN",
    "Setting",
    "apply_params",
    "config_stem",
    "era_of",
    "geometry_config",
    "line_config",
    "merged_config",
    "read_yaml",
    "run_settings",
    "setting",
    "station_info",
]
