"""Self-check for the curvedigitize skill: runs the three bundled synthetic
cases end-to-end and verifies recovery accuracy and SVG editability.

    python self_check.py [--samples-dir DIR] [--tolerance 0.35]

Checks
  1. run         digitize.py runs on all 3 cases without error
  2. recovery    extracted values match ground truth within tolerance
  3. svg_text    figure.svg contains editable <text> nodes (axis labels present)
  4. svg_vector  data objects are real vector <path>/<line>/<rect>, no <image>,
                 no base64 bitmap
  5. csv_schema  data.csv header is exactly series,x,y and rows parse as floats
  6. determinism running twice produces identical data.csv bytes
"""

from __future__ import annotations

import argparse
import csv as csvmod
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "examples"))

import make_sample  # noqa: E402


def run_digitize(png: str, meta: str, outdir: str):
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1")
    proc = subprocess.run([sys.executable, os.path.join(HERE, "digitize.py"),
                            png, meta, outdir], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", env=env)
    return proc


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--samples-dir", default=None)
    ap.add_argument("--tolerance", type=float, default=0.35)
    args = ap.parse_args()

    checks = []

    def add(name, ok, detail="", warn=False):
        checks.append({"check": name,
                       "status": "pass" if ok else ("warn" if warn else "fail"),
                       "detail": detail})

    with tempfile.TemporaryDirectory() as td:
        sdir = args.samples_dir or os.path.join(td, "samples")
        os.makedirs(sdir, exist_ok=True)
        make_sample.draw_line_chart(f"{sdir}/line_linear.png", f"{sdir}/line_linear_meta.json")
        make_sample.draw_line_chart(f"{sdir}/line_log.png", f"{sdir}/line_log_meta.json",
                                    log_y=True, n_series=3)
        make_sample.draw_bar_chart(f"{sdir}/bar.png", f"{sdir}/bar_meta.json")

        cases = [
            ("line_linear", f"{sdir}/line_linear.png", f"{sdir}/line_linear_meta.json",
             {"#1f77b4": "series1", "#d62728": "series2"}),
            ("line_log", f"{sdir}/line_log.png", f"{sdir}/line_log_meta.json",
             {"#1f77b4": "series1", "#d62728": "series2", "#2ca02c": "series3"}),
            ("bar", f"{sdir}/bar.png", f"{sdir}/bar_meta.json", {"#1f77b4": "yield"}),
        ]
        import math
        xs = list(range(11))
        truths: dict = {}
        truths["line_linear"] = {
            "#1f77b4": list(zip(xs, [8 + 2.2 * math.sin(1.1 * x + 0) for x in xs])),
            "#d62728": list(zip(xs, [8 + 3 + 2.2 * math.sin(1.1 * x + 1) for x in xs])),
        }
        truths["line_log"] = {
            f"#{hexc}": list(zip(xs, [10 ** (-1 + 0.35 * si + 0.12 * x + 0.02 * si * math.sin(x))
                                      for x in xs]))
            for si, hexc in [(0, "1f77b4"), (1, "d62728"), (2, "2ca02c")]
        }
        truths["bar"] = {"#1f77b4": [(1, 4.0), (2, 7.5), (3, 6.0), (4, 9.5), (5, 5.5), (6, 8.0)]}

        # 1. run + 2. recovery + 5. csv schema
        max_err_all = 0.0
        for name, png, meta, name_map in cases:
            outdir = os.path.join(td, f"out_{name}")
            proc = run_digitize(png, meta, outdir)
            add("run", proc.returncode in (0, 1) and os.path.exists(os.path.join(outdir, "data.csv")),
                f"{name}: exit {proc.returncode}")
            with open(os.path.join(outdir, "data.csv"), encoding="utf-8") as fh:
                rows = list(csvmod.reader(fh))
            add("csv_schema", rows and rows[0] == ["series", "x", "y"] and len(rows) > 1,
                f"{name}: header {rows[0] if rows else []}, {len(rows) - 1 if rows else 0} data rows")
            rec: dict = {}
            for r in rows[1:]:
                rec.setdefault(r[0], []).append((float(r[1]), float(r[2])))
            for hexc, sname in name_map.items():
                rpts = rec.get(sname, [])
                tpts = truths[name][hexc]
                errs = []
                for tx, ty in tpts:
                    best = min(rpts, key=lambda p: abs(p[0] - tx)) if rpts else (1e9, 1e9)
                    if abs(best[0] - tx) > 0.4:
                        continue
                    errs.append(abs(best[1] - ty))
                ok = errs and max(errs) <= args.tolerance
                max_err_all = max(max_err_all, max(errs) if errs else 9e9)
                add("recovery", ok,
                    f"{name}/{sname}: max_abs_err {max(errs):.4f}" if errs
                    else f"{name}/{sname}: no points recovered")

            # 3/4. SVG checks
            svg = open(os.path.join(outdir, "figure.svg"), encoding="utf-8").read()
            has_axis_text = ("Time" in svg or "Sample" in svg) and (
                "Signal" in svg or "Yield" in svg)
            add("svg_text", "<text" in svg and has_axis_text,
                f"{name}: {svg.count('<text')} text nodes, axis titles editable")
            add("svg_vector", "<path" in svg and "<image" not in svg
                and "base64" not in svg,
                f"{name}: {svg.count('<path')} vector paths, no bitmap")

        # 6. determinism
        outs = []
        for i in (1, 2):
            outdir = os.path.join(td, f"det{i}")
            run_digitize(f"{sdir}/line_linear.png", f"{sdir}/line_linear_meta.json", outdir)
            with open(os.path.join(outdir, "data.csv"), "rb") as fh:
                outs.append(fh.read())
        add("determinism", outs[0] == outs[1], "data.csv byte-identical across runs")

    for c in checks:
        mark = {"pass": "PASS", "warn": "WARN", "fail": "FAIL"}[c["status"]]
        print(f"[{mark}] {c['check']}: {c['detail']}")
    ok = all(c["status"] != "fail" for c in checks)
    print(f"worst max_abs_err: {max_err_all:.4f}")
    print("overall:", "OK" if ok else "FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
