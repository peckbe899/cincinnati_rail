"""The ``railsim.*`` params of ``rules/registry.yaml`` (Ben, 22 December 2026: at the values the code used, nothing in
the results changes) and how a run reads them (``region/ext/railsim/legacy.py``).

- Registered or not, every line's settings are the same, in every era.
- A changed registry value reaches the numbered lines; a figure a line has of its own (CVG Express) or an era's
  signalling sets stands; a param scoped to a line wins over both."""

from __future__ import annotations

import copy
from typing import Any

import pytest

from region.core.errors import NotFound
from region.ext.railsim import legacy as L
from region.rules import load
from tests.railsim.parity import STEMS, route_key_of
from tests.railsim.test_adapter import Files

UNREAD = {"railsim.stop_short_m", "railsim.background"}
"""Registered, and read by nothing yet: the first is fixed in railsim's code, the second is not built. Both say so."""
ROUTE_ID = "01ROUTE0000000000000000000"


class Registered(Files):
    """``Files`` with the registry's params, some changed: ``{path: value}`` or ``{(path, scope): value}``."""

    def __init__(self, over: dict[Any, Any] | None = None) -> None:
        self.values = {(p.path, None): p.value for p in load().params.values()}
        for k, v in (over or {}).items():
            self.values[k if isinstance(k, tuple) else (k, None)] = v

    def param(self, path: str, scope: str | None = None) -> Any:
        for k in ((path, scope), (path, None)):
            if k in self.values:
                return copy.deepcopy(self.values[k])
        raise NotFound(path)


def _settings(ctx: Any, stem: str, year: int | None = None) -> dict[str, Any]:
    return L.run_settings(ctx, {"id": ROUTE_ID, "data": {"key": route_key_of(stem)}}, year)


def _all() -> list[L.Setting]:
    return [*L.GEOMETRY, *L.RUN, L.ATO_MARGIN, *L.OPTIONS.values()]


def test_the_registry_holds_every_setting_at_the_value_railsim_uses():
    from railsim import metro

    params = {p.path: p for p in load().params.values() if p.path.startswith("railsim.")}
    assert len(_all()) == 22 and set(params) == {s.path for s in _all()} | UNREAD
    for s in _all():
        assert params[s.path].value == s.default, s.path
        block = metro.DEFAULTS if s.block is None else metro.DEFAULTS.get(s.block) or {}
        assert block.get(s.key, s.default) == s.default, s.path  # railsim's own default, where it states one
    for path in UNREAD:
        assert "nothing" in params[path].meaning, path
    ground = {p.path: p.value for p in load().params.values() if p.path.startswith("ground.")}
    assert ground == {"ground.source": "line_file", "ground.sample_window_m": 1000}


@pytest.mark.parametrize("stem", STEMS)
def test_registering_the_params_changes_no_setting(stem):
    bare, reg = Files(), Registered()
    for year in (None,) if stem == "cvg_express" else (None, 1910, 1950, 1990, 2010):
        assert _settings(reg, stem, year) == _settings(bare, stem, year), year
    key = route_key_of(stem)
    assert L.geometry_config(reg, key, ROUTE_ID) == L.geometry_config(bare, key, ROUTE_ID)


def test_a_changed_value_reaches_the_numbered_lines_and_not_the_line_with_its_own():
    ctx = Registered({"railsim.geometry.line_speed": 60, "railsim.speed.min_zone_m": 200, "railsim.load_factor": 0.8})
    six, cvg = _settings(ctx, "cin_line_6"), _settings(ctx, "cvg_express")
    assert six["cfg"]["geometry"]["line_speed_mph"] == 60 and six["cfg"]["speed"]["min_zone_m"] == 200
    assert L.geometry_config(ctx, "Line_6", ROUTE_ID)["line_speed_mph"] == 60  # the fit and the run agree
    assert cvg["cfg"]["geometry"]["line_speed_mph"] == 124 and cvg["cfg"]["speed"]["min_zone_m"] == 300
    for scope in (ROUTE_ID, None):
        assert L.geometry_config(ctx, "CVG_Express", scope)["line_speed_mph"] == 124
    assert six["options"]["load_factor"] == cvg["options"]["load_factor"] == 0.8  # CVG has none of its own


def test_a_param_scoped_to_the_line_wins_over_its_config():
    path = "railsim.geometry.line_speed"
    ctx = Registered({(path, ROUTE_ID): 110})
    assert L.geometry_config(ctx, "CVG_Express", ROUTE_ID)["line_speed_mph"] == 110
    assert _settings(ctx, "cvg_express")["cfg"]["geometry"]["line_speed_mph"] == 110
    assert _settings(ctx, "cin_line_6")["cfg"]["geometry"]["line_speed_mph"] == 110


def test_the_ato_margin_is_the_eras_where_its_signalling_sets_one():
    from region.ext.railsim.adapter import train_of

    def margin(ctx: Any, year: int | None) -> float:
        from railsim import metro
        from railsim.operations import apply_driver_config

        s = _settings(ctx, "cin_line_6", year)
        return apply_driver_config(metro.make_driver(s["cfg"], train_of(s)), s["cfg"]).speed_margin

    bare, changed = Files(), Registered({"railsim.driver.ato_margin": 4})
    assert margin(changed, 1990) == pytest.approx(2 * margin(bare, 1990))  # cab signals and ATO: no margin of its own
    for year in (None, 1950, 2010):  # CBTC, a manual driver, CBTC
        assert margin(changed, year) == margin(bare, year), year
