"""Ben's current design against its recorded run times: the newest ``reference_<date>.json`` here (I2.1, ruling of
22 December 2026). Each of the 16 Metro lines from the records on main, both directions, within ``TOL_S`` (one step of
the simulation, 0.2 s) on the running, dwell, trip and scheduled time and on every station's arrival, and within 0.1 m
on the distance.

A failure names the files that changed since the reference was made. Where the change is meant (Ben's new design, a
ruled value), refresh the reference on purpose and commit the new file with the reason:

    .venv/bin/python -m tests.railsim.reference
"""

from __future__ import annotations

import copy

import pytest

from tests.importers.helpers import read_only
from tests.railsim import reference as R
from tests.railsim.parity import STEMS, route_key_of

HOW = "If the change is meant, refresh the reference: python -m tests.railsim.reference (see its module doc)."


@pytest.fixture(scope="module")
def now(pool):
    with read_only() as store:
        yield R.compute(store, pool)


def test_the_reference_holds_the_16_lines_and_what_it_was_made_from():
    ref = R.read()
    assert ref["contract"] == R.CONTRACT and R.newest().name == f"reference_{ref['date']}.json"
    assert tuple(ref["lines"]) == STEMS and len(STEMS) == 16
    assert all([d["dir"] for d in line["directions"]] == [1, -1] for line in ref["lines"].values())
    assert ref["tolerance"] == {"seconds": R.TOL_S, "metres": R.TOL_M}
    assert ref["made_from"]["params"]["railsim.driver.dt_s"] == R.TOL_S
    assert ref["lines"]["cin_line_6"]["removed"] == ["Greenlee", "Lytle Park"]  # Ben's design, not the baseline's


@pytest.mark.parametrize("stem", STEMS)
def test_every_metro_line_runs_as_recorded(now, stem):
    ref = R.read()
    diff = R.differences(ref["lines"][stem], now[stem])
    if diff:
        files = R.changed_sources(ref, stem)
        why = f"changed since {ref['date']}: {', '.join(files)}" if files else "no source file changed, so the code did"
        pytest.fail(f"{route_key_of(stem)} no longer runs as recorded ({why}).\n" + "\n".join(diff) + f"\n{HOW}")


def test_a_difference_past_the_tolerance_is_found():
    """The comparison itself: a step's worth passes, more does not, nor a stop gone or another train."""
    want = R.read()["lines"]["cin_line_6"]
    got = copy.deepcopy(want)
    got["directions"][0]["stations"][5][1] += 0.19
    assert R.differences(want, got) == []
    got["directions"][0]["stations"][5][1] += 0.1
    assert len(R.differences(want, got)) == 1
    got = copy.deepcopy(want)
    got["directions"][1]["trip_s"] -= 0.3
    assert len(R.differences(want, got)) == 1
    got = copy.deepcopy(want)
    got["directions"][0]["stations"].pop(3)
    got["train"] = "another"
    assert len(R.differences(want, got)) == 2
