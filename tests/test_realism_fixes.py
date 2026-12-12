"""Tests for the optional realism switches: the downgrade brake cap, ETCS braking curves, tunnel drag by
bore, the headwind allowance, vertical curves sized by speed and the cant cap on track shared with freight.

Every switch is off unless a config asks for it, so each group also checks that leaving it off gives the
run it gave before. Published figures the tests compare against are quoted with their source.
"""

import dataclasses
import math
import warnings

import numpy as np
import pytest

from railsim import app
from railsim.dynamics import (DEFAULT_TRAIN_CROSS_SECTION, Driver, EtcsCurves, Simulator, Stop, TrackData,
                              tunnel_factor)
from railsim.geo import INCH, KMH, LocalProjection
from railsim.horizontal import CurveDesign, fit_horizontal
from railsim.line import Route
from railsim.operations import SIGNALLING, apply_driver_config, etcs_from
from railsim.profile import Profile, ProfileDesign, design_profile, limit_grade_rate, vertical_radius
from railsim.rollingstock import G, train_from_dict
from railsim.speed import build_from_zones


def ideal_train(**kw):
    """No resistance, unlimited power and jerk: the run is pure kinematics."""
    d = dict(name="ideal", category="metro", length_m=100, cars=1, mass_empty_t=200, mass_load_t=0,
             rotating_mass_factor=0.0, adhesion=0.5, brake_adhesion=0.5, max_te_kn=1e6, power_kw=1e9,
             max_accel=1.0, service_brake=1.0, max_service_brake=1.2, jerk=1e6, max_speed_kmh=360,
             davis=dict(A_n=0, B_n_per_ms=0, C_n_per_ms2=0))
    d.update(kw)
    return train_from_dict("ideal", d)


def high_speed_train(**kw):
    """A plain 200 m high-speed set with brake fade, in the style of the library's entries."""
    d = dict(name="hst", category="hsr", length_m=200, cars=8, mass_empty_t=450, mass_load_t=40,
             rotating_mass_factor=0.05, adhesion=0.25, power_kw=8000, max_te_kn=300, max_accel=0.5,
             service_brake=0.6, max_service_brake=0.9, emergency_brake=1.2, brake_delay_s=1.0, jerk=0.5,
             max_speed_kmh=320, davis=dict(A_n=5000, B_n_per_ms=70, C_n_per_ms2=6.0),
             brake_curve_kmh_ms2=[[0, 0.6], [160, 0.6], [161, 0.45], [230, 0.45], [231, 0.35], [330, 0.35]])
    d.update(kw)
    return train_from_dict("hst", d)


def straight_track(L, limit, grade=0.0, ds=1.0):
    s = np.arange(0, L + ds, ds)
    n = len(s)
    return TrackData(ds, s, np.full(n, limit), grade * s, np.zeros(n), np.zeros(n, bool))


# ----------------------------------------------------------------------------- downgrade brake cap

@pytest.mark.parametrize("jerk, grade", [(1e6, -0.03), (1.0, -0.03), (0.6, -0.04)])
def test_downgrade_brake_command_stays_within_what_the_brakes_can_hold(jerk, grade):
    # full service brake 1.0 m/s^2 on the level leaves 1.0 - g * |grade| on the downgrade
    tr = ideal_train(service_brake=1.0, max_service_brake=1.0, jerk=jerk)
    tk = straight_track(4000, 30.0, grade)
    able = 1.0 + G * grade

    def run(cap):
        return Simulator(tr, tk, Driver(speed_margin=0.0, dt=0.05, downgrade_brake_cap=cap)).run(
            [Stop(0.0), Stop(3500.0)])

    before, after = run(False), run(True)
    assert before.a.min() < -able - 0.03  # the slip: more braking than the train has
    assert after.a.min() >= -able - 1e-6
    assert after.arrival_speeds[0] < 0.1  # and it still stops at the stopping point
    assert after.arrivals[1] >= before.arrivals[1]


def test_downgrade_cap_leaves_level_and_uphill_runs_alone():
    tr = ideal_train(jerk=0.8, brake_delay_s=1.0)  # 1.0 planned, 1.2 full service: braking in hand
    for grade in (0.0, 0.02):
        tk = straight_track(4000, 30.0, grade)
        runs = [Simulator(tr, tk, Driver(dt=0.1, downgrade_brake_cap=cap)).run([Stop(0.0), Stop(3500.0)])
                for cap in (False, True)]
        assert runs[0].arrivals == runs[1].arrivals
        assert np.array_equal(runs[0].v, runs[1].v)


def test_arrival_speed_is_reported():
    r = Simulator(ideal_train(), straight_track(3000, 20.0), Driver(speed_margin=0.0, dt=0.05)).run(
        [Stop(0.0), Stop(1000.0), Stop(2000.0)])
    assert len(r.arrival_speeds) == 2
    assert max(r.arrival_speeds) < 0.3


# ----------------------------------------------------------------------------- ETCS braking curves

# ERA, "Introduction to ETCS braking curves", worked examples on a 10 per mille downgrade: distance from
# the indication to the target. Each row: speed, T_be, speed inaccuracy, metres of plain emergency braking,
# metres after the dry and wet rail factors, published total.
ERA_EXAMPLES = [
    pytest.param(300.0, 2.5, 0.0258, 3212.0, 5021.0, 7513.0, id="5.2 high-speed train"),
    pytest.param(160.0, 3.5, 0.0298, 760.0, 1147.0, 2107.0, id="5.3 conventional trainset"),
]


@pytest.mark.parametrize("kmh, t_be, eps, d_plain, d_factored, d_total", ERA_EXAMPLES)
def test_etcs_indication_distance_matches_era_worked_examples(kmh, t_be, eps, d_plain, d_factored, d_total):
    v = kmh * KMH
    # one emergency rate for the whole stop, chosen to give the example's plain braking distance (the
    # examples' rate falls with speed, which is why the high-speed case comes out a little short)
    tr = ideal_train(emergency_brake=v * v / (2 * d_plain))
    L = 30000.0
    tk = straight_track(L, v, -0.010, ds=5.0)
    etcs = EtcsCurves(t_be=t_be, speed_error=eps, k_safe=d_plain / d_factored, follow="indication")
    # release_speed 0: the examples have no release speed in them
    r = Simulator(tr, tk, Driver(speed_margin=0.0, dt=0.05, etcs=etcs, release_speed=0.0)).run(
        [Stop(0.0), Stop(L - 1000.0)])
    cruising = int(np.argmax(r.v >= v - 0.05))
    onset = cruising + int(np.argmax(r.a[cruising:] < -0.01))
    assert (L - 1000.0) - r.s[onset] == pytest.approx(d_total, rel=0.015)
    assert r.arrival_speeds[0] < 0.3


def permitted_speed(sim, etcs, s_stop, s, v):
    """Permitted speed at s for a train running at v, rebuilt from the simulator's own EBD (the lead
    fades out below the driver's release speed, as the fixed lag does)."""
    i_stop = sim._idx(s_stop)
    ebd = sim._ebd_curve(0, i_stop, s_stop, etcs)
    x = np.minimum(s + np.maximum(v - sim.driver.release_speed, 0.0) * etcs.shift_s, s_stop)
    return np.sqrt(np.interp(x, sim.track.s[:i_stop + 1], ebd ** 2)) / (1 + etcs.speed_error)


@pytest.mark.parametrize("grade", [0.0, -0.015, 0.015])
def test_etcs_curves_are_held_and_never_speed_a_run_up(grade):
    tr = high_speed_train()
    L = 60000.0
    tk = straight_track(L, 300 * KMH, grade, ds=5.0)
    tk.limit[(tk.s > 30000) & (tk.s < 36000)] = 160 * KMH
    stops = [Stop(0.0), Stop(L - 500.0)]
    plain = Simulator(tr, tk, Driver(speed_margin=3 * KMH)).run(stops)
    etcs = EtcsCurves()
    sim = Simulator(tr, tk, Driver(speed_margin=3 * KMH, etcs=etcs))
    r = sim.run(stops)
    assert r.arrivals[1] >= plain.arrivals[1] - 1e-6
    assert r.arrivals[1] - plain.arrivals[1] < 60.0  # a supervision margin, not a different railway
    moving = r.v > 0.5
    over = r.v[moving] - permitted_speed(sim, etcs, L - 500.0, r.s[moving], r.v[moving])
    assert over.max() < 0.5
    assert r.arrival_speeds[0] < 0.3
    # one braking, no pulling away again, on the way down to the stop
    tail = r.a[r.s > L - 6000]
    assert not np.any((tail[1:] > 0.05) & (tail[:-1] <= 0.05))


def test_etcs_curve_asks_for_more_room_downhill_and_at_the_indication():
    tr = high_speed_train()
    L = 60000.0

    def arrive(grade, **kw):
        tk = straight_track(L, 300 * KMH, grade, ds=5.0)
        return Simulator(tr, tk, Driver(speed_margin=3 * KMH, etcs=EtcsCurves(**kw))).run(
            [Stop(0.0), Stop(L - 500.0)]).arrivals[1]

    def plain(grade):
        tk = straight_track(L, 300 * KMH, grade, ds=5.0)
        return Simulator(tr, tk, Driver(speed_margin=3 * KMH)).run([Stop(0.0), Stop(L - 500.0)]).arrivals[1]

    cost_level = arrive(0.0) - plain(0.0)
    cost_down = arrive(-0.015) - plain(-0.015)
    assert cost_down > cost_level > 0
    assert arrive(0.0, follow="indication") > arrive(0.0)
    assert arrive(0.0, margin_s=4.0) > arrive(0.0)
    assert arrive(0.0, stops=False) == pytest.approx(plain(0.0), abs=0.5)  # no lower limit ahead: nothing to supervise


def test_etcs_settings_from_config():
    base = Driver()
    assert apply_driver_config(base, {}).etcs is None
    old = apply_driver_config(base, {"signalling": {"system": "etcs2"}})
    assert old.etcs is None and old.brake_anticipation_s == 6.0  # the fixed lag is still there, untouched
    d = apply_driver_config(base, {"signalling": {"system": "etcs2_curves"}})
    assert d.etcs == EtcsCurves() and d.brake_anticipation_s == 0.0
    d = apply_driver_config(base, {"signalling": {"system": "etcs2_curves"},
                                   "driver": {"etcs": {"t_be": 3.5, "speed_error": 0.0298, "k_safe": 0.66,
                                                       "follow": "indication"}}})
    assert (d.etcs.t_be, d.etcs.k_safe, d.etcs.follow) == (3.5, 0.66, "indication")
    assert d.etcs.shift_s == pytest.approx(1.0298 * 3.5 + 4.0 + 9.0)
    assert etcs_from(True) == EtcsCurves()
    with pytest.raises(ValueError):
        etcs_from({"t_brake": 3.0})
    with pytest.raises(ValueError):
        etcs_from({"follow": "warning"})
    assert apply_driver_config(base, {"driver": {"downgrade_brake_cap": True}}).downgrade_brake_cap is True
    assert "etcs" not in SIGNALLING["etcs2"]


def test_etcs_warns_when_the_emergency_brake_is_only_a_placeholder():
    d = Driver(etcs=EtcsCurves())
    tk = straight_track(2000, 30.0)
    with pytest.warns(UserWarning, match="placeholder emergency brake"):
        Simulator(ideal_train(), tk, d)
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        Simulator(ideal_train(emergency_brake=1.3), tk, d)
        Simulator(ideal_train(), tk, Driver(etcs=EtcsCurves(emergency_brake=1.3)))
        Simulator(ideal_train(), tk, Driver())


# ----------------------------------------------------------------------------- tunnel drag by bore

def test_tunnel_factor_passes_through_the_published_points():
    # Sockel (1996) as reported in Scheuch, "Tunnelwiderstand von Hochgeschwindigkeitszuegen" (TU Wien
    # 2023), p. 45: about 1.5 at a blockage ratio of 0.12 and about 2 at 0.22
    assert tunnel_factor(0.0) == pytest.approx(1.0)
    assert tunnel_factor(0.12) == pytest.approx(1.5)
    assert tunnel_factor(0.22) == pytest.approx(2.0)
    b = np.linspace(0, 0.95, 60)
    f = tunnel_factor(b)
    assert np.all(np.diff(f) >= 0) and f.max() == pytest.approx(4.0)


def tunnel_track(area, L=6000.0, limit=80.0, ds=1.0):
    tk = straight_track(L, limit, ds=ds)
    inside = (tk.s >= 2000) & (tk.s <= 4000)
    tk.tunnel = inside
    tk.tunnel_area = None if area is None else np.where(inside, float(area), 0.0)
    return tk


def test_tunnel_drag_builds_up_as_the_train_enters():
    tr = ideal_train(cross_section_m2=10.4, davis=dict(A_n=0, B_n_per_ms=0, C_n_per_ms2=5.0))
    sim = Simulator(tr, tunnel_track(72.0), Driver())
    deep = tunnel_factor(10.4 / 72.0)
    assert deep == pytest.approx(1.6, abs=0.03)  # the thesis' own reference pair, between its two points
    tau = sim.tunnel_tau
    assert tau[1990] == pytest.approx(1.0)
    assert tau[2050] == pytest.approx(1.0 + 0.5 * (deep - 1.0), abs=0.01)  # half of a 100 m train inside
    assert tau[2200] == pytest.approx(deep) and tau[3990] == pytest.approx(deep)
    assert tau[4050] == pytest.approx(1.0 + 0.5 * (deep - 1.0), abs=0.01)  # rear half still inside
    assert tau[4200] == pytest.approx(1.0)
    v = 60.0
    assert sim._ext_force(3000, v) == pytest.approx(5.0 * deep * v * v)
    assert sim._ext_force(1000, v) == pytest.approx(5.0 * v * v)


def test_small_bore_slows_a_power_limited_train_and_no_bore_keeps_the_stock_factor():
    kw = dict(power_kw=3000, davis=dict(A_n=2000, B_n_per_ms=40, C_n_per_ms2=6.0), tunnel_factor=1.8)
    stops = [Stop(0.0), Stop(5500.0)]

    def arrive(area, **more):
        return Simulator(ideal_train(**kw, **more), tunnel_track(area), Driver()).run(stops).arrivals[1]

    stock = arrive(None)
    assert arrive(45.0) > arrive(72.0) > arrive(150.0)
    # with no cross-section given the default one is used
    assert arrive(72.0) == arrive(72.0, cross_section_m2=DEFAULT_TRAIN_CROSS_SECTION)
    # a tunnel the config gives no bore for keeps the stock's own factor, front of the train only as before
    tk = tunnel_track(72.0)
    tk.tunnel_area[:] = 0.0
    sim = Simulator(ideal_train(**kw), tk, Driver())
    assert sim.tunnel_tau[3000] == pytest.approx(1.8)
    assert sim.run(stops).arrivals[1] == pytest.approx(stock, abs=0.5)


def tiny_route(structure, bore):
    L = 3000.0
    h = fit_horizontal(np.array([[0.0, 0.0], [L, 0.0]]),
                       CurveDesign(line_speed=30.0, max_cant=0.15, max_cant_deficiency=0.075))
    s = np.linspace(0.0, h.length, len(structure))
    z = np.zeros_like(s)
    prof = Profile(s, z, z.copy(), z.copy(), list(structure), False)
    route = Route("tiny", LocalProjection(39.1, -84.5), h, prof, build_from_zones(h.length, [], default=30.0), [])
    route.tunnel_bore = bore
    return route


def test_route_passes_the_bore_to_the_track_by_structure_kind():
    structure = ["at-grade"] * 10 + ["tunnel"] * 10 + ["deep-tube"] * 10 + ["at-grade"] * 10 + ["cut-and-cover"] * 5
    one = tiny_route(structure, 60.0).track_data()
    assert set(np.unique(one.tunnel_area)) == {0.0, 60.0}
    assert np.array_equal(one.tunnel_area > 0, one.tunnel)
    by_kind = tiny_route(structure, {"tunnel": 76.0, "deep-tube": 22.0}).track_data()
    assert set(np.unique(by_kind.tunnel_area)) == {0.0, 22.0, 76.0}
    assert np.all(by_kind.tunnel_area[by_kind.tunnel_area > 0][:5] == 76.0)
    # the kind left out has no bore (the stock's factor applies there), unless a default is given
    assert np.any(by_kind.tunnel & (by_kind.tunnel_area == 0))
    filled = tiny_route(structure, {"tunnel": 76.0, "default": 40.0}).track_data()
    assert np.array_equal(filled.tunnel_area > 0, filled.tunnel) and 40.0 in filled.tunnel_area
    assert tiny_route(structure, None).track_data().tunnel_area is None
    rev = by_kind.reversed()
    assert np.array_equal(rev.tunnel_area, by_kind.tunnel_area[::-1])


# ----------------------------------------------------------------------------- headwind allowance

def test_headwind_adds_to_the_speed_in_the_air_term_only():
    tr = high_speed_train()
    windy = dataclasses.replace(tr, headwind=15 * KMH)
    v = 250 * KMH
    assert windy.resistance(v) - tr.resistance(v) == pytest.approx(tr.davis_C * ((v + 15 * KMH) ** 2 - v ** 2))
    assert dataclasses.replace(tr, headwind=0.0).resistance(v) == tr.resistance(v)
    tk = straight_track(40000, 300 * KMH)
    calm, wind = (Simulator(x, tk, Driver(dt=0.2)).run([Stop(0.0), Stop(39000.0)]) for x in (tr, windy))
    assert wind.arrivals[1] > calm.arrivals[1]
    assert wind.energy_traction_kwh > calm.energy_traction_kwh


# ----------------------------------------------------------------------------- vertical curves by speed

def rolling_ground(s):
    s = np.asarray(s, dtype=float)
    return 40 * np.sin(s / 2500.0) + 0.01 * s + 25 * np.exp(-((s - 30000) / 1500.0) ** 2)


def tightest_vertical_radius(p):
    g = np.diff(p.track) / np.diff(p.s)
    return (p.s[1] - p.s[0]) / np.abs(np.diff(g)).max()


def test_vertical_radius_setting():
    assert vertical_radius(ProfileDesign()) == 0.0
    assert vertical_radius(ProfileDesign(vertical_radius_factor=0.35)) == 0.0  # no design speed, no rule
    d = ProfileDesign(vertical_radius_factor=0.35, design_speed_kmh=300.0)
    assert vertical_radius(d) == pytest.approx(31500.0)  # 0.35 V^2: Rail Baltica RBDG-MAN-013 minimum
    slow = ProfileDesign(vertical_radius_factor=0.35, design_speed_kmh=120.0, min_vertical_radius=10000.0)
    assert vertical_radius(slow) == 10000.0  # that manual's floor for main tracks


@pytest.mark.parametrize("factor", [0.25, 0.35, 0.6])
def test_vertical_curves_sized_by_speed(factor):
    L = 60000.0
    base = ProfileDesign(max_grade=0.035, platform_grade=0.0025, platform_length=400.0,
                         vertical_curve_length=800.0)
    stations = [0.0, 30000.0, L]
    before = design_profile(L, rolling_ground, base, stations=stations)
    d = dataclasses.replace(base, vertical_radius_factor=factor, design_speed_kmh=300.0)
    p = design_profile(L, rolling_ground, d, stations=stations)
    rv = factor * 300.0 ** 2
    assert tightest_vertical_radius(before) < 0.5 * rv  # the fixed 800 m smoothing was not enough
    assert tightest_vertical_radius(p) >= rv * (1 - 1e-6)
    g = np.diff(p.track) / np.diff(p.s)
    mid = (p.s[:-1] + p.s[1:]) / 2
    assert np.abs(g).max() <= 0.035 + 1e-9
    assert np.abs(g[np.abs(mid - 30000.0) <= 200.0]).max() <= 0.0025 + 1e-9
    # still a profile of the same ground: no worse a fit than twice the old one, same height at the far end
    def rms(q):
        return float(np.sqrt(np.mean((q.track - q.ground) ** 2)))
    assert rms(p) < 2.0 * rms(before)
    assert abs(p.track[-1] - before.track[-1]) < 10.0


def test_vertical_curves_off_by_default_change_nothing():
    d = ProfileDesign(max_grade=0.02)
    a = design_profile(12000, rolling_ground, d, stations=[3000, 9000])
    b = design_profile(12000, rolling_ground, dataclasses.replace(d, design_speed_kmh=300.0), stations=[3000, 9000])
    assert np.array_equal(a.track, b.track)


def test_grade_rate_limit_keeps_the_height_gained():
    n = 3000
    s = np.arange(n) * 20.0
    f = 0.02 * np.sin(s / 3000.0) + 0.012 * np.sign(np.sin(s / 7000.0)) + 0.003 * np.sin(s / 400.0)
    c = 20.0 / 31500.0
    x = limit_grade_rate(f, np.full(n, 0.035), c)
    assert np.abs(np.diff(x)).max() <= c * (1 + 1e-9)
    assert np.abs(x).max() <= 0.035
    assert abs((x.sum() - f.sum()) * 20.0) < 0.05  # metres of height over 60 km
    assert np.abs(np.cumsum(x - f) * 20.0).max() < 5.0  # the track moves by metres, locally
    gentle = 0.01 * np.sin(s / 30000.0)
    assert np.array_equal(limit_grade_rate(gentle, np.full(n, 0.035), c), gentle)


def test_profile_settings_from_config():
    cfg = {"geometry": {"line_speed_kmh": 300}, "profile": {"max_grade": 0.035}}
    assert vertical_radius(app.profile_design_from(cfg)) == 0.0
    cfg["profile"].update(vertical_radius_factor=0.35, min_vertical_radius_m=10000)
    d = app.profile_design_from(cfg)
    assert d.design_speed_kmh == pytest.approx(300.0) and vertical_radius(d) == pytest.approx(31500.0)
    cfg["profile"]["vertical_design_speed_kmh"] = 200
    assert vertical_radius(app.profile_design_from(cfg)) == pytest.approx(14000.0)


# ----------------------------------------------------------------------------- cant on shared track

def test_cant_is_capped_on_track_shared_with_freight():
    from railsim.commuter import PRESETS, SPEC

    def design(preset, **geometry):
        cfg = app.deep_merge(app.deep_merge(SPEC.defaults, PRESETS[preset]), {"geometry": geometry})
        return app.curve_design_from(cfg, None)

    # FRA DOT/FRA/ORD-19/42: the US freight railways all allow up to 5 in, 4 in is the preferred figure
    assert design("intercity").max_cant == pytest.approx(5.0 * INCH)
    assert design("intercity", shared_with_freight=False).max_cant == pytest.approx(6.0 * INCH)
    assert design("intercity", freight_max_cant_in=4.0).max_cant == pytest.approx(4.0 * INCH)
    assert design("intercity", max_cant_in=3.0).max_cant == pytest.approx(3.0 * INCH)  # a cap, not a target
    # nobody else is touched unless they ask
    assert design("commuter").max_cant == design("commuter", shared_with_freight=False).max_cant
    assert design("hsr").max_cant == pytest.approx(0.180)
    assert design("hsr", shared_with_freight=True).max_cant == pytest.approx(5.0 * INCH)
    slower = design("intercity").curve_speed(800.0)
    assert slower < design("intercity", shared_with_freight=False).curve_speed(800.0)
    assert slower == pytest.approx(math.sqrt(9.80665 * 800.0 * 9.0 * INCH / 1.5), rel=1e-3)
