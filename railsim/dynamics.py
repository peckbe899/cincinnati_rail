"""Force-based, time-stepped train movement simulation.

Each step integrates  m_eff * a = F_traction - F_brake - R_davis(v) - R_curve - m g sin(theta)
with:
  * tractive effort from a tabulated F(v) curve or min(adhesion, max effort, P/v), with
    speed-dependent adhesion (Curtius-Kniffler) and rail condition, supply-voltage power
    factor, auxiliary load, diesel power ramp-up after starting, and neutral sections,
  * grade and curve resistance averaged over the train's length (mass is distributed),
  * a commanded acceleration limit (load-weighed) and a jerk limit on every change,
  * braking on a pre-computed braking curve whose rate may depend on speed (HSR brake
    fade, LZB tables), is limited by adhesion in poor rail conditions and by brake
    capability on downgrades, and starts early enough for brake build-up delay, jerk-
    limited onset and any signalling-supervision lag,
  * posted limits enforced from when the front reaches a restriction until the rear
    clears it, with optional driver anticipation/postponement offsets (OSRD practice),
  * optional energy-saving driving: a cruising-speed cap and coasting before braking,
  * optional ETCS braking-curve supervision (`Driver.etcs`): braking for a lower limit or a stop
    starts where the permitted-speed curve, built back from the emergency brake curve, says so,
    in place of a fixed number of seconds of lag,
  * optional tunnel drag by bore (`TrackData.tunnel_area`): the factor on the air term follows
    the blockage ratio and the share of the train that is inside the tunnel.

Everything is in SI units.
"""

from __future__ import annotations

import math
import warnings
from collections import deque
from dataclasses import dataclass, field
from typing import List, Optional, Sequence, Tuple

import numpy as np

from .rollingstock import G, Train

# Train cross-section used for the blockage ratio when the stock gives none: the reference
# aerodynamic cross-section of the larger European gauges is 11 m^2 (GB) and 12 m^2 (GC), as quoted
# from the Infrastructure TSI in FRA report DOT/FRA/ORD-22/28, section 2.3.1.
DEFAULT_TRAIN_CROSS_SECTION = 11.0

# drivers brake more defensively than the adhesion limit alone in poor conditions
WEATHER_BRAKE_FACTOR = {"dry": 1.0, "wet": 0.9, "leaf": 0.7}


@dataclass
class TrackData:
    """Route data on a uniform grid for one direction of travel."""

    ds: float
    s: np.ndarray
    limit: np.ndarray  # posted limit (m/s) at each point
    elevation: np.ndarray  # track elevation (m)
    curvature: np.ndarray  # |1/R| (1/m)
    tunnel: np.ndarray  # bool
    power_factor: Optional[np.ndarray] = None  # supply: available power / rated (1.0 nominal)
    no_traction: Optional[np.ndarray] = None  # bool: neutral sections (traction cut)
    zone: Optional[np.ndarray] = None  # int: operating zone (index into the zone drivers)
    tunnel_area: Optional[np.ndarray] = None  # free cross-section of the bore (m^2); 0 in the open.
    # None (the default) keeps the stock's one tunnel_factor wherever `tunnel` is set.

    def __post_init__(self):
        n = len(self.s)
        if self.power_factor is None:
            self.power_factor = np.ones(n)
        if self.no_traction is None:
            self.no_traction = np.zeros(n, dtype=bool)
        if self.zone is None:
            self.zone = np.zeros(n, dtype=int)

    @property
    def length(self) -> float:
        return float(self.s[-1])

    def reversed(self) -> "TrackData":
        return TrackData(self.ds, self.s.copy(), self.limit[::-1].copy(), self.elevation[::-1].copy(),
                         self.curvature[::-1].copy(), self.tunnel[::-1].copy(),
                         self.power_factor[::-1].copy(), self.no_traction[::-1].copy(),
                         self.zone[::-1].copy(),
                         None if self.tunnel_area is None else self.tunnel_area[::-1].copy())


# Tunnel factor (in-tunnel air drag / open-air air drag) against the blockage ratio (train cross-section /
# free tunnel cross-section). The two published points are Sockel (1996) as reported with Peters' and Maeda's
# measurements in A. Scheuch, "Tunnelwiderstand von Hochgeschwindigkeitszuegen", TU Wien 2023, p. 45:
# about 1.5 at 0.12 (double-track bore) and about 2 at 0.22 (single-track bore). 1.0 at zero blockage is the
# definition. Between the points it is a straight line; past 0.22 the last slope is carried on, which is an
# extrapolation (metro bores sit there), so it is capped at TUNNEL_FACTOR_CAP.
TUNNEL_FACTOR_POINTS = ((0.0, 1.0), (0.12, 1.5), (0.22, 2.0))
TUNNEL_FACTOR_CAP = 4.0


def tunnel_factor(blockage):
    """Factor on the Davis C term for a blockage ratio (scalar or array)."""
    xs = [p[0] for p in TUNNEL_FACTOR_POINTS]
    ys = [p[1] for p in TUNNEL_FACTOR_POINTS]
    b = np.clip(np.asarray(blockage, dtype=float), 0.0, 0.95)
    slope = (ys[-1] - ys[-2]) / (xs[-1] - xs[-2])
    f = np.where(b <= xs[-1], np.interp(b, xs, ys), ys[-1] + slope * (b - xs[-1]))
    return np.minimum(f, TUNNEL_FACTOR_CAP)


@dataclass
class EtcsCurves:
    """ETCS braking-curve supervision, reduced to the parts that move a run time.

    Towards every target (a lower limit, or a stop taken as the end of authority) the on-board holds an
    emergency brake deceleration curve (EBD): a parabola run back from the target at
        A_safe(v) = k_safe * A_emergency(v) + g * grade          (ERA 3.3.1, 3.3.2)
    The permitted speed sits ahead of it by the time the on-board allows before it would intervene, taken
    at the speed the train might really have:
        d_P(v) = d_EBD(v') + v' * t_be + v * t_driver,   v' = v * (1 + speed_error)
    and the indication another t_indication ahead. The driver here holds the permitted curve (or the
    indication, `follow`), less `margin_s`, wherever it asks for more room than the driver's own service
    braking would. Left out: the service-brake branch (SBD, SBI), traction still pulling while it is cut
    off, the guidance curve, and the allowance above the ceiling speed.

    Defaults are the high-speed example in ERA, "Introduction to ETCS braking curves" (section 5.2); its
    conventional trainset (5.3) has t_be 3.5 s, speed_error 0.0298 and k_safe 0.66. The 4 s and 9 s are
    ETCS fixed values in every example there. k_safe is Kdry_rst * Kwet_rst with wet rail fully weighted,
    read off the examples' own distances (3212 m of plain emergency braking inside 5021 m after both
    factors, and 760 m inside 1147 m), so it carries the national values of those examples.
    """

    t_driver: float = 4.0  # s, permitted speed to intervention (no SBI)
    t_indication: float = 9.0  # s, indication to permitted speed
    t_be: float = 2.5  # s, equivalent emergency brake build-up time
    speed_error: float = 0.0258  # speed measurement inaccuracy, fraction of speed
    k_safe: float = 0.64  # A_safe / A_emergency on level track
    follow: str = "permitted"  # the curve the driver holds: "permitted" | "indication"
    margin_s: float = 0.0  # time the driver keeps in hand under that curve
    stops: bool = True  # a station stop is supervised as an end of authority (False: only lower limits)
    emergency_brake: Optional[float] = None  # m/s^2; None = the train's emergency_brake

    @property
    def shift_s(self) -> float:
        """Seconds of running, at the present speed, between the held curve and the EBD."""
        t = (1.0 + self.speed_error) * self.t_be + self.t_driver + self.margin_s
        return t + (self.t_indication if self.follow == "indication" else 0.0)


@dataclass
class Driver:
    """How the train is driven (driver or ATO profile).

    brake_rate        planned braking rate, m/s^2; None = train.service_brake
    brake_fraction    share of the planned rate actually used (cautious drivers < 1)
    brake_curve       optional [(v m/s, b m/s^2)] cap on planned rate by speed (signalling)
    brake_anticipation_s  start braking this much earlier (ATP supervision / indication lag)
    etcs              ETCS braking curves instead of that fixed lag (set brake_anticipation_s to 0 with it)
    downgrade_brake_cap  cap the brake command at the brakes' capability on a downgrade
    speed_margin      run this far below the posted limit (m/s)
    power_fraction    share of available tractive effort used (performance %)
    anticipation_m    reach a lower limit this far before its sign (lineside practice)
    postponement_m    re-accelerate this far after the rear clears a restriction
    cruise_cap        absolute cruising-speed cap (m/s) for energy-saving running
    coast_window_s    coast (no traction) when braking will be needed within this time
    block_length      fixed-block cab signalling: a lower code is received only at block
                      boundaries, so braking for a restriction starts at the last boundary
                      before the ideal braking point, and a higher code only at the next
                      boundary after the rear clears (0 = continuous, e.g. CBTC/ETCS L2)
    dt                integration step (s)
    """

    brake_rate: Optional[float] = None
    brake_fraction: float = 1.0
    brake_curve: Optional[List[Tuple[float, float]]] = None
    brake_anticipation_s: float = 0.0
    release_speed: float = 10 / 3.6  # supervision lag fades out below this (ETCS/CBTC release)
    speed_margin: float = 0.3
    power_fraction: float = 1.0
    anticipation_m: float = 0.0
    postponement_m: float = 0.0
    cruise_cap: float = math.inf
    coast_window_s: float = 0.0
    block_length: float = 0.0
    dt: float = 0.2
    stop_approach_speed: float = 0.0  # m/s: creep speed for the last metres (0 = none)
    stop_approach_dist: float = 0.0  # m over which stop_approach_speed applies
    # True: on a downgrade the brake command stops at what the brakes can hold there
    # (max_service_brake + g * grade, as the planned rate already does). False keeps the earlier
    # floor, which let the command exceed that by 2 g |grade|; it stays the default so the pinned
    # run times do not move until they are re-recorded.
    downgrade_brake_cap: bool = False
    etcs: Optional[EtcsCurves] = None  # ETCS braking curves (None = off; see EtcsCurves)


@dataclass
class Stop:
    s: float  # front-of-train stopping position (m)
    name: str = ""
    dwell: float = 0.0
    jump: float = 0.0  # m the front moves during the dwell: a reversal at a stub terminal
    # makes the old rear the new front (route chainage is unfolded through the reversal)


@dataclass
class RunResult:
    t: np.ndarray
    s: np.ndarray
    v: np.ndarray
    a: np.ndarray
    arrivals: List[float]  # time of arrival at each stop (first = 0)
    departures: List[float]
    energy_traction_kwh: float
    energy_regen_kwh: float
    front_limit: np.ndarray = field(default=None)  # gridded limit seen by the front
    # speed (m/s) the train still had on reaching each stopping point after the first: 0 for a clean
    # stop; more means the braking fell short and the run took the train as stopped there
    arrival_speeds: List[float] = field(default_factory=list)

    def leg_times(self) -> List[float]:
        return [self.arrivals[k + 1] - self.departures[k] for k in range(len(self.departures) - 1)]


def _window_min(x: np.ndarray, w: int) -> np.ndarray:
    """out[i] = min(x[max(0, i-w) .. i])  (monotone deque, O(n))."""
    out = np.empty_like(x)
    dq: deque = deque()
    for i, xi in enumerate(x):
        while dq and x[dq[-1]] >= xi:
            dq.pop()
        dq.append(i)
        while dq[0] < i - w:
            dq.popleft()
        out[i] = x[dq[0]]
    return out


def _curve_resistance_per_kn(curv: np.ndarray) -> np.ndarray:
    """Roeckl's formula for standard gauge, N per kN of train weight."""
    with np.errstate(divide="ignore"):
        R = np.where(curv > 1e-7, 1.0 / np.maximum(curv, 1e-12), np.inf)
    r = np.zeros_like(R)
    big = R >= 300
    r[big] = 650.0 / (R[big] - 55.0)
    small = (R < 300) & np.isfinite(R)
    r[small] = 500.0 / np.maximum(R[small] - 30.0, 10.0)
    r[~np.isfinite(R)] = 0.0
    return r


def _interp_table(table, v: float) -> float:
    xs, ys = table
    return float(np.interp(v, xs, ys))


def _block_quantize(s: np.ndarray, fl: np.ndarray, block: float, b: float,
                    react: float = 1.0) -> np.ndarray:
    """Fixed-block cab codes. A drop from v_hi to v_lo at s_j is coded into the block in
    which braking must begin, so the train starts braking at that block's entry and holds
    v_lo from where the braking ends until s_j. A rise is coded from the next block
    boundary at or after the point where the higher speed is allowed."""
    out = fl.copy()
    ds = s[1] - s[0] if len(s) > 1 else 1.0
    # rises: delay to the next boundary
    up = np.flatnonzero(np.diff(out) > 1e-9) + 1
    for k in up[::-1]:
        j = min(int(math.ceil(s[k] / block - 1e-9) * block / ds), len(out) - 1)
        if j > k:
            out[k:j] = np.minimum(out[k:j], out[k - 1])
    # drops: brake from the block boundary, processed from the far end so cascades stack
    down = np.flatnonzero(np.diff(out) < -1e-9) + 1
    for j in down[::-1]:
        v_hi, v_lo = out[j - 1], out[j]
        if not np.isfinite(v_hi):
            continue
        d = (v_hi ** 2 - v_lo ** 2) / (2 * b) + v_hi * react
        s_b = s[j] - d
        if s_b <= 0:
            continue
        s_hold = math.floor(s_b / block) * block + d  # where braking from the boundary ends
        i = int(max(s_hold, 0.0) / ds)
        if i < j:
            out[i:j] = np.minimum(out[i:j], v_lo)
    return out


class Simulator:
    """`driver` drives zone 0; `zone_drivers[k-1]` drives where track.zone == k (e.g. a
    CBTC/ATO trunk inside a line otherwise driven manually under cab signals)."""

    def __init__(self, train: Train, track: TrackData, driver: Driver,
                 zone_drivers: Optional[Sequence[Driver]] = None):
        self.train = train
        self.track = track
        self.driver = driver
        self.drivers = [driver] + list(zone_drivers or [])
        ds = track.ds
        n = len(track.s)
        self.n = n
        self.zone = np.clip(track.zone, 0, len(self.drivers) - 1)
        lim = np.minimum(track.limit, train.max_speed)
        targets, fls = [], []
        for d in self.drivers:
            w = max(int(math.ceil((train.length + d.postponement_m) / ds)), 1)
            fl = _window_min(lim, w)  # held until the rear clears (+ postponement)
            wa = int(round(d.anticipation_m / ds))
            if wa > 0:  # reached `anticipation_m` before the sign
                fl = _window_min(fl[::-1], wa)[::-1]
            if d.block_length > 0:
                b = (d.brake_rate or train.service_brake) * d.brake_fraction
                fl = _block_quantize(track.s, fl, d.block_length, b)
            fls.append(fl)
            targets.append(np.minimum(np.maximum(fl - d.speed_margin, 0.5), d.cruise_cap))
        idx = np.arange(n)
        self.front_limit = np.stack(fls)[self.zone, idx]
        self.target = np.stack(targets)[self.zone, idx]
        # mean grade over the train: (z_front - z_rear) / L, with the route extended at its ends
        wl = max(int(math.ceil(train.length / ds)), 1)
        z = track.elevation
        g0 = (z[min(wl, n - 1)] - z[0]) / (min(wl, n - 1) * ds) if n > 1 else 0.0
        z_pad = np.concatenate([z[0] - g0 * ds * np.arange(wl, 0, -1), z])
        self.grade = (z_pad[wl:] - z_pad[:-wl]) / (wl * ds)
        rc = _curve_resistance_per_kn(track.curvature)
        cs = np.concatenate([[0.0], np.cumsum(rc)])
        lo = np.maximum(idx - wl + 1, 0)
        self.curve_r = (cs[idx + 1] - cs[lo]) / (idx + 1 - lo)  # N/kN averaged over the train
        self.tunnel = track.tunnel
        # tunnel drag by bore: the factor for each point's blockage ratio, averaged over the train's
        # length (the part of the train still in the open sees none), as grade and curves are
        self.tunnel_tau = None
        if track.tunnel_area is not None:
            area = np.asarray(track.tunnel_area, dtype=float)
            a_tr = train.cross_section or DEFAULT_TRAIN_CROSS_SECTION
            tau = np.where(area > 0, tunnel_factor(a_tr / np.maximum(area, 1e-9)), 1.0)
            # a tunnel the config gives no bore for keeps the stock's own factor
            tau = np.where(np.asarray(track.tunnel, bool) & (area <= 0), train.tunnel_factor, tau)
            ct = np.concatenate([[0.0], np.cumsum(tau)])
            self.tunnel_tau = (ct[idx + 1] - ct[lo]) / (idx + 1 - lo)
        if (not train.emergency_brake_stated
                and any(d.etcs is not None and d.etcs.emergency_brake is None for d in self.drivers)):
            warnings.warn(
                f"ETCS braking curves for '{train.name}' are built from the placeholder emergency brake "
                f"({train.emergency_brake:.2f} m/s^2 = 1.3 x service_brake): give the stock's `emergency_brake` "
                "(its low-speed value) or `etcs: {emergency_brake: ...}`", stacklevel=2)
        self._b_base = [(d.brake_rate or train.service_brake) * d.brake_fraction for d in self.drivers]
        self._drv_bc = [(np.array([p[0] for p in d.brake_curve]), np.array([p[1] for p in d.brake_curve]))
                        if d.brake_curve else None for d in self.drivers]
        self.b_base = self._b_base[0]

    def drv(self, i: int) -> Driver:
        return self.drivers[self.zone[i]]

    # ------------------------------------------------------------------ helpers
    def _idx(self, s: float) -> int:
        return min(max(int(s / self.track.ds), 0), self.n - 1)

    def _ext_force(self, i: int, v: float) -> float:
        """Resistance + grade + curve forces opposing motion (N)."""
        tr = self.train
        weight = tr.mass * G
        if self.tunnel_tau is None:
            res = tr.resistance(v, bool(self.tunnel[i]))
        else:
            res = tr.resistance(v, factor=float(self.tunnel_tau[i]))
        return res + weight * self.grade[i] + weight * self.curve_r[i] / 1000.0

    def b_plan(self, v: float, i: int) -> float:
        """Planned braking rate at speed v at grid point i."""
        tr = self.train
        zk = self.zone[i]
        b = self._b_base[zk]
        if tr.brake_curve is not None:
            b = min(b, _interp_table(tr.brake_curve, v) * self.drivers[zk].brake_fraction)
        if self._drv_bc[zk] is not None:
            b = min(b, _interp_table(self._drv_bc[zk], v))
        b *= WEATHER_BRAKE_FACTOR.get(tr.rail_condition, 1.0)
        b = min(b, tr.adhesion_at(v) / max(tr.adhesion, 1e-6) * tr.brake_adhesion * G)
        b = min(b, tr.max_service_brake + G * self.grade[i])  # capability on downgrades
        return max(b, 0.05)

    def _leg_target(self, i0: int, i_stop: int, s_stop: float) -> np.ndarray:
        """Target speeds for one leg: posted limits (train-length aware) minus the driver's
        margin, capped at the creep speed over the final approach to the stop."""
        tgt = self.target[i0:i_stop + 1].copy()
        d = self.drv(i_stop)  # whoever drives where the train stops
        if d.stop_approach_speed > 0 and d.stop_approach_dist > 0:
            ss = self.track.s[i0:i_stop + 1]
            m = (s_stop - ss) <= d.stop_approach_dist
            tgt[m] = np.minimum(tgt[m], d.stop_approach_speed)
        return tgt

    def _braking_curve(self, i0: int, i_stop: int, s_stop: float, tgt: np.ndarray) -> np.ndarray:
        """Max speed at each grid point i0..i_stop allowing a stop at s_stop and compliance with
        every downstream target, braking at the planned (speed-dependent) rate."""
        ds = self.track.ds
        B = np.empty(i_stop - i0 + 1)
        d_last = max(s_stop - self.track.s[i_stop], 0.0)
        B[-1] = min(tgt[-1], math.sqrt(2 * self.b_plan(0.0, i_stop) * d_last))
        for k in range(len(B) - 2, -1, -1):
            i = i0 + k
            b = self.b_plan(B[k + 1], i)
            B[k] = min(tgt[k], math.sqrt(B[k + 1] ** 2 + 2 * b * ds))
        return B

    def a_safe(self, v: float, i: int, etc: EtcsCurves) -> float:
        """ETCS safe deceleration at speed v at grid point i: the emergency brake scaled by k_safe, plus
        the grade under the train. The emergency rate keeps the speed shape of the stock's service-brake
        table (high-speed brake fade) where it has one."""
        tr = self.train
        em = etc.emergency_brake if etc.emergency_brake is not None else tr.emergency_brake
        if tr.brake_curve is not None:
            em *= _interp_table(tr.brake_curve, v) / float(np.max(tr.brake_curve[1]))
        return max(etc.k_safe * em + G * self.grade[i], 0.05)

    def _ebd_curve(self, i0: int, i_stop: int, s_stop: float, etc: EtcsCurves) -> np.ndarray:
        """ETCS emergency brake deceleration curve for one leg, in terms of the speed the train might
        really have (measured speed * (1 + speed_error)): run back at A_safe from the stop (if stops are
        supervised) and from every drop in the limit the front sees. Above the ceiling it is left a
        little slack, so running at the limit never trips it."""
        ds = self.track.ds
        cap = self.front_limit[i0:i_stop + 1] * (1.0 + etc.speed_error) + 0.5
        E = np.empty(i_stop - i0 + 1)
        if etc.stops:
            d_last = max(s_stop - self.track.s[i_stop], 0.0)
            E[-1] = min(cap[-1], math.sqrt(2 * self.a_safe(0.0, i_stop, etc) * d_last))
        else:
            E[-1] = cap[-1]
        for k in range(len(E) - 2, -1, -1):
            a = self.a_safe(E[k + 1], i0 + k, etc)
            E[k] = min(cap[k], math.sqrt(E[k + 1] ** 2 + 2 * a * ds))
        return E

    # ------------------------------------------------------------------ main loop
    def run(self, stops: Sequence[Stop], record_every: int = 1) -> RunResult:
        tr = self.train
        dr = self.driver
        dt = dr.dt
        ds = self.track.ds
        m_eff = tr.mass_eff
        j = tr.jerk
        td = tr.brake_delay
        pf_arr = self.track.power_factor
        nt_arr = self.track.no_traction

        t = 0.0
        s = stops[0].s
        v = 0.0
        a = 0.0
        T, S, V, A = [0.0], [s], [0.0], [0.0]
        arrivals = [0.0]
        arrival_speeds = []
        departures = []
        e_trac = 0.0
        e_regen = 0.0

        for k in range(len(stops) - 1):
            # dwell at the stop we are standing at
            t += stops[k].dwell
            departures.append(t)
            t_dep = t
            T.append(t), S.append(s), V.append(0.0), A.append(0.0)
            if stops[k].jump > 0:
                s = min(s + stops[k].jump, stops[k + 1].s - 1.0)
                T.append(t), S.append(s), V.append(0.0), A.append(0.0)
            s_stop = stops[k + 1].s
            i0 = self._idx(s)
            i_stop = self._idx(s_stop)
            leg_tgt = self._leg_target(i0, i_stop, s_stop)
            B = self._braking_curve(i0, i_stop, s_stop, leg_tgt)
            B2 = B * B
            s_grid0 = self.track.s[i0]
            b_last = self.b_plan(0.0, i_stop)

            def Bat(x: float) -> float:
                if x >= s_stop:
                    return 0.0
                p = (x - s_grid0) / ds
                q = int(p)
                if q >= len(B) - 1:
                    # inside the last partial cell: exact parabola to the stop
                    return math.sqrt(max(2 * b_last * (s_stop - x), 0.0))
                f = p - q
                # v^2 is linear in distance under constant deceleration: interpolate squares
                return math.sqrt(B2[q] * (1 - f) + B2[q + 1] * f)

            etc_leg = next((d.etcs for d in self.drivers if d.etcs is not None), None)
            if etc_leg is not None:
                E = self._ebd_curve(i0, i_stop, s_stop, etc_leg)
                E2 = E * E
                e_end = 0.0 if etc_leg.stops else float(E[-1])
                a_last = self.a_safe(0.0, i_stop, etc_leg)

                def Eat(x: float) -> float:
                    if x >= s_stop:
                        return e_end
                    p = (x - s_grid0) / ds
                    q = int(p)
                    if q >= len(E) - 1:
                        if not etc_leg.stops:
                            return e_end
                        return math.sqrt(max(2 * a_last * (s_stop - x), 0.0))
                    f = p - q
                    return math.sqrt(E2[q] * (1 - f) + E2[q + 1] * f)

            def lim_at(x: float, vv: float, etc, rel: float) -> float:
                """Speed allowed at x for a train running at vv: the driver's own braking curve, and
                under ETCS the held curve (the EBD read `shift_s` of running ahead)."""
                b = Bat(x)
                if etc is None:
                    return b
                e = Eat(x + max(vv - rel, 0.0) * etc.shift_s) / (1.0 + etc.speed_error)
                return b if b <= e else e

            braking = False
            brake_clock = 0.0  # time since brake demand (for build-up delay)
            steps = 0
            while True:
                steps += 1
                i = self._idx(s)
                dr = self.drivers[self.zone[i]]
                ta = dr.brake_anticipation_s
                etc = dr.etcs
                rel = dr.release_speed
                f_ext = self._ext_force(i, v)
                a_coast = -f_ext / m_eff
                if nt_arr[i]:
                    f_trac_max = 0.0
                else:
                    ramp = 1.0
                    if tr.power_ramp_s > 0:
                        ramp = min(1.0, 0.15 + 0.85 * (t - t_dep) / tr.power_ramp_s)
                    f_trac_max = tr.tractive_effort(v, pf_arr[i] * ramp) * dr.power_fraction
                a_trac = (f_trac_max - f_ext) / m_eff
                tgt = leg_tgt[min(max(i - i0, 0), len(leg_tgt) - 1)]
                b_now = self.b_plan(v, i)

                # --- will a brake application started now (delay + jerk ramp) stay under B?
                a1 = min(a, a_coast) if td > 0 else a
                s_p = s + v * td + max(v - dr.release_speed, 0.0) * ta + 0.5 * a1 * td * td
                v_p = v + a1 * td
                tr_t = max((a1 + b_now) / j, 0.0)
                s_r = s_p + v_p * tr_t + 0.5 * a1 * tr_t ** 2 - j * tr_t ** 3 / 6
                v_r = v_p + a1 * tr_t - 0.5 * j * tr_t ** 2
                look = max(v - dr.release_speed, 0.0) * ta
                # With the brake command capped at capability, a start that is a fraction of a step late
                # can only be won back with braking held in hand above the planned rate. Where the grade
                # leaves less than that, the start is judged a step and the 0.02 m/s tolerance early.
                guard = 0.0
                if dr.downgrade_brake_cap:
                    in_hand = tr.max_service_brake + G * min(self.grade[i], 0.0) - b_now
                    wanted = b_now * (b_now * dt + 0.04) / max(v, 1.0)
                    if in_hand < wanted:
                        guard = (v * dt + 0.02 * v / b_now) * (1.0 - max(in_hand, 0.0) / wanted)
                need = (v_r > lim_at(s_r + guard, v_r, etc, rel) + 0.02
                        or v > lim_at(s + look + 0.5 * v * dt + guard, v, etc, rel) + 0.02)
                if braking:
                    braking = need or v > tgt + 0.1 or v > lim_at(s + look + v * dt, v, etc, rel) - 0.05
                else:
                    braking = need
                if braking:
                    brake_clock += dt
                    s_n = s + max(v * dt, 0.02)
                    vb = lim_at(s_n + look, v, etc, rel)
                    a_req = (vb * vb - v * v) / (2 * (s_n - s))
                    if need and a_req > -b_now:
                        # below the curve but must start the jerk-limited ramp now
                        a_req = -b_now
                    if dr.downgrade_brake_cap:
                        # what the brakes can hold here: less on a downgrade, as in b_plan
                        a_floor = -max(tr.max_service_brake + G * min(self.grade[i], 0.0), 0.05)
                    else:
                        a_floor = -tr.max_service_brake + G * min(self.grade[i], 0.0)
                    a_cmd = max(a_req, a_floor)
                    a_cmd = min(a_cmd, a_coast)  # no traction while braking
                    if brake_clock < td:
                        a_cmd = max(a_cmd, min(a, a_coast))  # brakes not yet effective
                else:
                    brake_clock = 0.0
                    coast = (dr.coast_window_s > 0 and
                             lim_at(s + v * dr.coast_window_s, v, etc, rel) < v - 0.3)
                    if coast:
                        # energy-saving: let resistance (and the gradient) slow the train
                        a_cmd = min(a_coast, max((tgt - v) / 2.0, -b_now))
                    elif v < tgt - 0.05:
                        a_cmd = min(tr.max_accel * dr.power_fraction, a_trac)
                        a_cmd = min(a_cmd, math.sqrt(2 * j * max(tgt - v, 0.0)))
                    else:
                        a_cmd = max(min((tgt - v) / 2.0, a_trac), -b_now)
                # jerk limit, then physical traction ceiling
                a_new = a + max(-j * dt, min(j * dt, a_cmd - a))
                if a_new > a_coast:
                    a_new = min(a_new, max(a_trac, a_coast))
                v_new = v + a_new * dt
                if v_new <= 0.0:
                    # stopped (short of the stopping point only if braking overshot slightly)
                    tt = v / max(-a_new, 1e-6) if a_new < 0 else dt
                    s_new = s + 0.5 * v * tt
                    v_new = 0.0
                    if s_stop - s_new < 1.0 or steps > 10 ** 6:
                        t += tt
                        s = s_stop
                        v = 0.0
                        a = 0.0
                        arrival_speeds.append(0.0)
                        break
                    # crept to a halt early: carry on from rest
                    t += tt
                    s = s_new
                    v = 0.0
                    a = 0.0
                    continue
                s_new = s + 0.5 * (v + v_new) * dt
                if s_new >= s_stop:
                    # arrive: time to cover the remaining distance at mean speed
                    rem = s_stop - s
                    tt = 2 * rem / max(v + v_new, 1e-6)
                    t += tt
                    s = s_stop
                    arrival_speeds.append(float(v_new))
                    v = 0.0
                    a = 0.0
                    break
                # energy (traction at the wheel; regen on braking for electric stock)
                f_net = m_eff * a_new + f_ext
                if f_net > 0:
                    e_trac += f_net * 0.5 * (v + v_new) * dt
                elif tr.regen_efficiency > 0:
                    e_regen += -f_net * 0.5 * (v + v_new) * dt * tr.regen_efficiency
                t += dt
                s, v, a = s_new, v_new, a_new
                if steps % record_every == 0:
                    T.append(t), S.append(s), V.append(v), A.append(a)
            T.append(t), S.append(s), V.append(0.0), A.append(0.0)
            arrivals.append(t)
        departures.append(t + stops[-1].dwell)
        eff = max(tr.traction_efficiency, 1e-3)
        aux_kwh = tr.aux_kw * (departures[-1]) / 3600.0
        return RunResult(np.array(T), np.array(S), np.array(V), np.array(A), arrivals, departures,
                         e_trac / eff / 3.6e6 + aux_kwh, e_regen / 3.6e6, self.front_limit,
                         arrival_speeds)
