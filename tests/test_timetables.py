"""Published-timetable checks: the model's end-to-end time against a real service's public timetable.

The cases live in tests/timetable_cases.yaml (one per direction of a real service, with the published time, its
source and a tolerance). This is a check against the outside world; tests/test_calibration.py is the regression
gate against the repo's own earlier results. The runs use --no-plots, so they need no plotting library.

A service class (metro, commuter, intercity, hsr) with no case is reported as a skipped test, so the gap stays
visible in every run.
"""
import json
import subprocess
import sys
from functools import lru_cache
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = ROOT / "tests" / "timetable_cases.yaml"
SERVICE_CLASSES = ("metro", "commuter", "intercity", "hsr")
PROGRAMS = {"metro": "railsim.metro", "commuter": "railsim.commuter"}
COMPARE = ("trip_time_min", "scheduled_time_min", "running_time_min")
REQUIRED = ("id", "service_class", "program", "config", "direction", "compare", "published_min", "tolerance_pct",
            "source", "source_read")


def load_cases(path=REGISTRY):
    return (yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}).get("cases") or []


def problems(case, root=ROOT):
    """What is wrong with one registry entry (an empty list when it is sound)."""
    out = ["missing '%s'" % k for k in REQUIRED if case.get(k) in (None, "")]
    if out:
        return out
    if case["service_class"] not in SERVICE_CLASSES:
        out.append("service_class '%s' is not one of %s" % (case["service_class"], ", ".join(SERVICE_CLASSES)))
    if case["program"] not in PROGRAMS:
        out.append("program '%s' is not one of %s" % (case["program"], ", ".join(PROGRAMS)))
    if case["compare"] not in COMPARE:
        out.append("compare '%s' is not one of %s" % (case["compare"], ", ".join(COMPARE)))
    if not (float(case["published_min"]) > 0 and float(case["tolerance_pct"]) > 0):
        out.append("published_min and tolerance_pct must be positive")
    cfg = Path(root) / case["config"]
    if not cfg.is_file():
        out.append("config %s does not exist" % case["config"])
    elif not out:
        preset = (yaml.safe_load(cfg.read_text(encoding="utf-8")) or {}).get("preset")
        runs_as = "metro" if case["program"] == "metro" else (preset or "commuter")
        if runs_as != case["service_class"]:
            out.append("the config runs as '%s', the case says '%s'" % (runs_as, case["service_class"]))
    return out


def compare(case, summary):
    """Relative error of the model against the published time, and the report lines.

    Returns (worst error over its tolerance, lines): the case holds when the first value is at most 1."""
    names = [d["direction"] for d in summary["directions"]]
    assert case["direction"] in names, "no direction '%s' (have: %s)" % (case["direction"], "; ".join(names))
    d = summary["directions"][names.index(case["direction"])]
    key, tol = case["compare"], float(case["tolerance_pct"]) / 100.0
    model, pub = float(d[key]), float(case["published_min"])
    rel = (model - pub) / pub
    lines = ["%s: model %.2f min (%s), published %.2f min, %+.1f %% (allowed %.1f %%); source: %s" % (
        case["id"], model, key, pub, 100 * rel, 100 * tol, case["source"])]
    worst = abs(rel) / tol
    stations = case.get("stations") or {}
    if stations:
        stol = float(case.get("station_tolerance_pct", case["tolerance_pct"])) / 100.0
        at = {s["name"]: s for s in d["stations"]}
        # the padded timetable stretches every arrival by the same share as the whole trip
        scale = {"trip_time_min": 1.0, "scheduled_time_min": float(d.get("scheduled_time_min") or d["trip_time_min"]) / d["trip_time_min"],
                 "running_time_min": None}[key]
        assert scale is not None, "station checks need trip_time_min or scheduled_time_min"
        for name, pub_min in stations.items():
            assert name in at, "no station '%s' in %s" % (name, case["direction"])
            m = at[name]["arrive_s"] * scale / 60.0
            r = (m - float(pub_min)) / float(pub_min)
            lines.append("   %s: model %.1f min, published %.1f min (%+.1f %%)" % (name, m, float(pub_min), 100 * r))
            worst = max(worst, abs(r) / stol)
    return worst, lines


@lru_cache(maxsize=None)
def run_config(program, config):
    import tempfile

    out = Path(tempfile.mkdtemp(prefix="timetable_")) / Path(config).stem
    r = subprocess.run([sys.executable, "-m", PROGRAMS[program], config, "--no-plots", "--out", str(out)],
                       capture_output=True, text=True, cwd=ROOT)
    assert r.returncode == 0, r.stderr[-1500:]
    return json.loads((out / "summary.json").read_text(encoding="utf-8"))


CASES = load_cases()


def test_registry_entries_are_sound():
    ids = [c.get("id") for c in CASES]
    assert len(ids) == len(set(ids)), "duplicate case ids"
    bad = {c.get("id"): problems(c) for c in CASES if problems(c)}
    assert not bad, bad


@pytest.mark.parametrize("case", CASES, ids=[c.get("id", "?") for c in CASES])
def test_model_keeps_to_the_published_timetable(case):
    assert not problems(case), problems(case)
    worst, lines = compare(case, run_config(case["program"], case["config"]))
    print("\n".join(lines))
    assert worst <= 1.0, "\n".join(lines)


@pytest.mark.parametrize("service_class", SERVICE_CLASSES)
def test_service_class_has_a_timetable_case(service_class):
    have = [c["id"] for c in CASES if c.get("service_class") == service_class]
    if not have:
        pytest.skip("no published-timetable case for the %s class yet: it needs one real line of that kind "
                    "(KMZ, config, timetable) in tests/timetable_cases.yaml" % service_class)


# ---- the harness itself, on made-up entries -------------------------------------------------------------------

SUMMARY = {"directions": [{"direction": "A -> C", "running_time_min": 50.0, "trip_time_min": 60.0,
                           "scheduled_time_min": 66.0,
                           "stations": [{"name": "A", "arrive_s": 0.0}, {"name": "B", "arrive_s": 1500.0},
                                        {"name": "C", "arrive_s": 3600.0}]}]}
CASE = {"id": "made_up", "service_class": "commuter", "program": "commuter", "config": "configs/commuter/mbta_needham.yaml",
        "direction": "A -> C", "compare": "scheduled_time_min", "published_min": 68.0, "tolerance_pct": 5.0,
        "source": "made up", "source_read": "made up"}


def test_compare_passes_inside_the_tolerance_and_fails_outside():
    worst, lines = compare(CASE, SUMMARY)
    assert worst == pytest.approx((2.0 / 68.0) / 0.05) and worst < 1.0 and "-2.9 %" in lines[0]
    worst, _ = compare({**CASE, "published_min": 75.0}, SUMMARY)
    assert worst > 1.0
    worst, _ = compare({**CASE, "compare": "trip_time_min", "published_min": 60.0}, SUMMARY)
    assert worst == 0.0


def test_compare_checks_stations_on_the_padded_clock():
    # B at 25.0 min technical, 27.5 min on the padded timetable (66 / 60)
    worst, lines = compare({**CASE, "published_min": 66.0, "stations": {"B": 27.5}}, SUMMARY)
    assert worst == pytest.approx(0.0, abs=1e-9) and "B: model 27.5 min" in lines[1]
    worst, _ = compare({**CASE, "published_min": 66.0, "stations": {"B": 31.0}}, SUMMARY)
    assert worst > 1.0
    worst, _ = compare({**CASE, "published_min": 66.0, "stations": {"B": 31.0}, "station_tolerance_pct": 15.0}, SUMMARY)
    assert worst < 1.0


def test_compare_names_a_missing_direction():
    with pytest.raises(AssertionError, match="no direction"):
        compare({**CASE, "direction": "C -> A"}, SUMMARY)


def test_problems_catches_a_bad_entry():
    assert problems(CASE) == []
    assert problems({**CASE, "source": ""}) == ["missing 'source'"]
    assert any("does not exist" in p for p in problems({**CASE, "config": "configs/commuter/nope.yaml"}))
    assert any("runs as 'commuter'" in p for p in problems({**CASE, "service_class": "hsr"}))
    assert any("runs as 'hsr'" in p for p in problems(
        {**CASE, "config": "configs/train/example_hsr_needham_alignment.yaml"}))
    assert any("compare" in p for p in problems({**CASE, "compare": "fastest"}))
