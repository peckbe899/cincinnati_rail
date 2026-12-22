"""A train that cannot keep moving on a grade is said at once, in a sentence (I2.1; railsim is not changed).

railsim's ``Simulator.run`` brings a train that loses its last speed on too steep a grade to rest and then steps it at
rest: with less tractive effort than the grade, the curve and the running resistance hold it with, no step moves it or
the clock, until a million steps have passed (some 8 s here for one direction). It then sets the train down at the
next stop, the rest of the leg travelled in no time, and the run ends with a time that is too short.

``GuardedSimulator`` is that simulator with one look added: at a step that begins at rest, short of the stop, it
compares the full tractive effort at rest with the forces on the train there. When the effort is no more than the
forces, no later step can move the train (each step from rest is commanded at most that difference), so it raises
``Stalled`` at the first such step. It changes no number: every method answers what railsim's answers, so a run that
finishes is the run railsim gives, bit for bit (``tests/railsim/test_standstill.py``).
"""

from __future__ import annotations

from typing import Any

import numpy as np

from railsim.dynamics import Simulator
from railsim.rollingstock import G
from region.core.errors import Invalid

ARRIVED_M = 1.0
"""railsim counts a train at rest this close to its stopping point as arrived."""


class Stalled(Invalid):
    """The train comes to rest on a grade it cannot climb (422 ``stalled``). ``front_m`` is where its front stands
    along the direction of travel, ``grade_permille`` the mean grade under the train there, ``limit_permille`` the
    steepest mean grade it could start on there."""

    code = "stalled"
    title = "The train stalls"

    def __init__(self, detail: str = "", **extra: Any) -> None:
        super().__init__(detail, **extra)
        self.front_m = float(extra.get("front_m") or 0.0)
        self.grade_permille = float(extra.get("grade_permille") or 0.0)
        self.limit_permille = float(extra.get("limit_permille") or 0.0)


class GuardedSimulator(Simulator):
    """railsim's ``Simulator`` that raises ``Stalled`` where its train can never move again (see the module doc)."""

    _front = 0.0
    _stop = float("inf")

    def _leg_target(self, i0: int, i_stop: int, s_stop: float) -> np.ndarray:
        self._stop = float(s_stop)
        return super()._leg_target(i0, i_stop, s_stop)

    def _idx(self, s: float) -> int:
        self._front = s
        return super()._idx(s)

    def _ext_force(self, i: int, v: float) -> float:
        f = super()._ext_force(i, v)
        if v == 0.0 and self._stop - self._front >= ARRIVED_M:
            te = 0.0
            if not self.track.no_traction[i]:
                te = self.train.tractive_effort(0.0, self.track.power_factor[i]) * self.drv(i).power_fraction
            if te <= f:
                weight = self.train.mass * G
                grade = float(self.grade[i])
                raise Stalled(
                    f"the train stalls {self._front:.0f} m along its run on {grade * 1000:.0f} per mille",
                    front_m=float(self._front),
                    grade_permille=grade * 1000,
                    limit_permille=float((te - (f - weight * grade)) / weight) * 1000,
                )
        return f


def chainage(c_m: float) -> str:
    """``26215.4`` as ``26+215``: kilometres and metres of section chainage."""
    m = int(round(c_m))
    return f"{m // 1000}+{m % 1000:03d}"


def sentence(stalls: list[dict[str, Any]]) -> str:
    """The plain sentence for one or both directions: ``the train stalls at 26+215 on 312 per mille toward
    Beechgrove (it can start on at most 155 there)``."""
    parts = []
    for k, x in enumerate(stalls):
        head = "the train stalls at" if k == 0 else "and at"
        parts.append(
            f"{head} {chainage(x['c_m'])} on {x['grade_permille']:.0f} per mille toward {x['toward']} "
            f"(it can start on at most {max(x['limit_permille'], 0.0):.0f} there)"
        )
    return " ".join(parts)


__all__ = ["ARRIVED_M", "GuardedSimulator", "Stalled", "chainage", "sentence"]
