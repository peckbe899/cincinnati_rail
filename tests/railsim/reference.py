"""The run times of Ben's current design, recorded: ``reference_<date>.json`` beside this file (I2.1, Ben's ruling of
22 December 2026: the 1 % check stays on the older design ``tests/baseline/runtimes.json`` was recorded on, and his
current design is recorded as well, as the reference from here on).

The file holds the 16 Metro lines from the records on main, both directions, at the present, run through the hub's
own job chain (``railsim.run``): running, dwell, trip and scheduled time, distance and every station's arrival.
``test_reference.py`` runs them again and compares with the newest file here.

**To refresh it on purpose** (Ben changed a design and exported it, or a rule or setting changed on purpose):

    .venv/bin/python -m tests.railsim.reference          (Windows: .venv\\Scripts\\python -m tests.railsim.reference)

It prints each line's change of trip time against the newest file and writes ``reference_<today>.json``. Commit the new
file with the reason; keep the old one, as the record of the design before. Never edit a file by hand, and never
refresh one to make a test pass whose change nobody can name.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import sys
import tempfile
from pathlib import Path
from typing import Any

from tests.railsim.parity import REPO, STEMS, route_key_of

HERE = Path(__file__).resolve().parent
CONTRACT = "run_reference/1"
TOL_S = 0.2
"""Seconds a time may differ by: one step of the simulation (the param ``railsim.driver.dt_s``). The run itself is
exact on one machine; another machine's floating point may move a step."""
TOL_M = 0.1
RAILSIM_PARAMS = ("railsim.", "ground.source")
SHARED = ("rules/registry.yaml", "data/operations/cincinnati_metro.yaml", "data/rollingstock/metro.yaml")


def newest() -> Path:
    found = sorted(HERE.glob("reference_????-??-??.json"))
    assert found, "no reference file; make one with: python -m tests.railsim.reference"
    return found[-1]


def read(path: Path | None = None) -> dict[str, Any]:
    return json.loads((path or newest()).read_text(encoding="utf-8"))


def source_files(stem: str) -> list[str]:
    """The files one line's records and settings come from (those that exist), repo-relative."""
    key = route_key_of(stem)
    names = [
        f"data/profile/lines/{key}.json",
        f"hub/seed/alignments/{key}.json",
        f"configs/metro/{stem}.yaml",
        *(["data/operations/cvg_express.yaml"] if stem == "cvg_express" else []),
    ]
    return [n for n in names if (REPO / n).is_file()]


def digest(name: str) -> str:
    """sha256 of a text file with LF ends (a Windows checkout may have CRLF)."""
    return hashlib.sha256((REPO / name).read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def line_of(run: dict[str, Any], removed: list[str]) -> dict[str, Any]:
    """One line's entry from its RunResult."""
    return {
        "year": run["year"],
        "era": (run["era"] or {}).get("name"),
        "train": run["train"]["key"],
        "ground": run["sources"]["ground"],
        "curves": run["sources"]["curves"],
        "removed": sorted(removed),
        "directions": [
            {
                "dir": d["dir"],
                "label": d["label"],
                **{
                    k: None if d[k] is None else round(d[k], 3)
                    for k in ("distance_m", "running_s", "dwell_s", "trip_s", "scheduled_s")
                },
                "stations": [[s["name"], round(s["arrive_s"], 3)] for s in d["stations"]],
            }
            for d in run["directions"]
        ],
    }


def compute(store: Any, engine: Any, stems: tuple[str, ...] = STEMS) -> dict[str, dict[str, Any]]:
    """``{stem: entry}`` of the lines on main at the present, each through the whole job chain."""
    from tests.importers.helpers import MAIN
    from tests.railsim.conftest import Chain, route_of

    ch = Chain(store, engine)
    out = {}
    for stem in stems:
        rid = route_of(store, route_key_of(stem))["id"]
        _p, res = ch.compute("railsim.run", rid, MAIN)
        _q, ri = ch.compute("route.assemble", rid, MAIN)
        out[stem] = line_of(res.meta, [r["name"] for r in ri.meta["removed"]])
    return out


def differences(want: dict[str, Any], got: dict[str, Any]) -> list[str]:
    """What differs between two entries of one line by more than ``TOL_S`` or ``TOL_M``, a sentence each."""
    out = [f"{k}: {want[k]!r} is now {got[k]!r}" for k in ("year", "era", "train", "ground", "curves", "removed")
           if want[k] != got[k]]  # fmt: skip
    for w, g in zip(want["directions"], got["directions"], strict=True):
        name = w["label"]
        if [s[0] for s in w["stations"]] != [s[0] for s in g["stations"]]:
            out.append(f"{name}: the stops differ")
            continue
        for k, tol in (("distance_m", TOL_M), ("running_s", TOL_S), ("dwell_s", TOL_S), ("trip_s", TOL_S),
                       ("scheduled_s", TOL_S)):  # fmt: skip
            if (w[k] is None) != (g[k] is None) or (w[k] is not None and abs(w[k] - g[k]) > tol):
                out.append(f"{name}: {k} {w[k]} is now {g[k]}")
        far = [(s[0], g_[1] - s[1]) for s, g_ in zip(w["stations"], g["stations"], strict=True)
               if abs(g_[1] - s[1]) > TOL_S]  # fmt: skip
        if far:
            worst = max(far, key=lambda x: abs(x[1]))
            out.append(f"{name}: {len(far)} arrivals differ, most at {worst[0]} ({worst[1]:+.2f} s)")
    return out


def changed_sources(ref: dict[str, Any], stem: str) -> list[str]:
    """The files of ``ref`` for this line that are not what they were when it was made."""
    was = {**ref["made_from"]["shared"], **ref["lines"][stem]["sources"]}
    now = {n: digest(n) for n in (*SHARED, *source_files(stem))}
    return sorted(n for n in {*was, *now} if was.get(n) != now.get(n))


def build(date: str, lines: dict[str, dict[str, Any]], params: dict[str, Any]) -> dict[str, Any]:
    return {
        "contract": CONTRACT,
        "date": date,
        "made_by": "python -m tests.railsim.reference (tests/railsim/reference.py)",
        "made_from": {
            "what": "Ben's design: the records on main as this repository imports them (data/profile/lines, hub/seed), "
            "at the present, canon timeline, through railsim.run. Edits that are only in Ben's own hub databases, "
            "or in region/seed, are not in it.",
            "params": params,
            "shared": {n: digest(n) for n in SHARED},
        },
        "tolerance": {"seconds": TOL_S, "metres": TOL_M},
        "lines": {k: {**v, "sources": {n: digest(n) for n in source_files(k)}} for k, v in lines.items()},
    }


def text_of(doc: dict[str, Any]) -> str:
    """JSON with one line per station list, so a refresh reads in a diff."""
    s = json.dumps(doc, ensure_ascii=False, indent=1)
    import re

    return re.sub(r'\[\n\s+("(?:[^"\\]|\\.)*"),\n\s+([-\d.]+)\n\s+\]', r"[\1, \2]", s) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m tests.railsim.reference", description=__doc__.split("\n\n")[0])
    ap.add_argument("--date", default=dt.date.today().isoformat(), help="the date in the file name (default today)")
    a = ap.parse_args(argv)
    dt.date.fromisoformat(a.date)
    from region.core import fsio
    from region.enginehost import Pool
    from tests.importers.helpers import all_records, fresh_copy

    with tempfile.TemporaryDirectory(prefix="crhub-reference-") as tmp:
        root = Path(tmp)
        with fsio.allow_writes(root), Pool(size=2, timeout_s=60) as engine:
            engine.start()
            store = fresh_copy(root)
            try:
                lines = compute(store, engine)
                params = {
                    p["data"]["path"]: p["data"]["value"]
                    for p in all_records(store, "param")
                    if p["data"]["path"].startswith(RAILSIM_PARAMS)
                }
            finally:
                store.close()
    doc = build(a.date, lines, dict(sorted(params.items())))
    old = read() if any(HERE.glob("reference_*.json")) else None
    for stem, line in lines.items():
        now = [d["trip_s"] for d in line["directions"]]
        was = [d["trip_s"] for d in old["lines"][stem]["directions"]] if old and stem in old["lines"] else None
        by = "" if was is None else "  change " + " / ".join(f"{n - w:+.1f} s" for n, w in zip(now, was, strict=True))
        print(f"{route_key_of(stem):12} trip " + " / ".join(f"{n / 60:.2f} min" for n in now) + by)
    path = HERE / f"reference_{a.date}.json"
    path.write_text(text_of(doc), encoding="utf-8", newline="\n")
    print(f"wrote {path.relative_to(REPO)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
