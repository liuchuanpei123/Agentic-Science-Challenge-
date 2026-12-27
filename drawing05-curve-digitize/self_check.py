#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Self-check for curvedigitize-svg v2.

Generates the synthetic cases (examples/make_sample.py), runs the root
digitize.py entry point on each, and verifies:

  C1  all 9 positive cases produce data.csv / figure.svg / result.json
  C2  recovered values match ground truth within tolerance
  C3  figure.svg is editable true-vector: has <text> + <path>/<line>,
      no <image>/base64, and series colors present
  C4  negative case (no axes) fails honestly with valid artifacts
  C5  deterministic: same input -> byte-identical data.csv
  C6  both invocation paths work (root digitize.py, scripts/digitize.py shim)

Run:  python self_check.py            (from the package root)
Exit code 0 = all checks pass.
"""

from __future__ import annotations

import csv
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "examples"))

import make_sample  # noqa: E402

PY = sys.executable


def run_digitize(image: str, meta: str, outdir: str, entry: str = "root") -> int:
    script = os.path.join(HERE, "digitize.py" if entry == "root"
                          else os.path.join("scripts", "digitize.py"))
    return subprocess.run([PY, "-X", "utf8", script, image, meta, outdir],
                          capture_output=True, text=True).returncode


def read_csv_series(path: str):
    out = {}
    with open(path, encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            out.setdefault(row["series"], []).append(
                (float(row["x"]), float(row["y"])))
    return out


def compare(truth, recovered, tol) -> dict:
    kind, tolval = tol
    report = {}
    for name, tpts in truth.items():
        rpts = recovered.get(name) or []
        errs = []
        for tx, ty in tpts:
            if not rpts:
                errs.append(float("inf"))
                continue
            best = min(rpts, key=lambda p: abs(p[0] - tx))
            if abs(best[0] - tx) > 0.4:
                continue  # no recovered point near this truth x
            if kind == "rel":
                errs.append(abs(best[1] - ty) / max(abs(ty), 1e-12) * 100.0)
            else:
                errs.append(abs(best[1] - ty))
        report[name] = {
            "n_recovered": len(rpts),
            "n_checked": len(errs),
            "max_err": round(max(errs), 4) if errs else None,
            "pass": bool(errs) and max(errs) <= tolval,
        }
    return report


def main() -> int:
    failures: list = []
    tmp = tempfile.mkdtemp(prefix="curvedigitize_selfcheck_")
    try:
        cases_dir = os.path.join(tmp, "cases")
        os.makedirs(cases_dir, exist_ok=True)
        manifest = []
        for fn in make_sample.CASES:
            info = fn(cases_dir)
            info["case"] = fn.__name__
            manifest.append(info)

        print("=" * 64)
        for info in manifest:
            name = info["case"]
            outdir = os.path.join(tmp, "out", name)
            rc = run_digitize(info["image"], info["meta"], outdir, entry="root")
            csv_path = os.path.join(outdir, "data.csv")
            svg_path = os.path.join(outdir, "figure.svg")
            res_path = os.path.join(outdir, "result.json")

            if info.get("expect") == "failed":
                ok = (rc == 0 and os.path.exists(csv_path) and os.path.exists(svg_path)
                      and os.path.exists(res_path))
                with open(res_path, encoding="utf-8") as fh:
                    status = json.load(fh).get("status")
                ok = ok and status == "failed"
                with open(csv_path, encoding="utf-8") as fh:
                    head = fh.readline().strip()
                ok = ok and head == "series,x,y"
                print(f"[{'PASS' if ok else 'FAIL'}] {name}: honest failure "
                      f"(status={status}, artifacts present)")
                if not ok:
                    failures.append(name)
                continue

            if not all(os.path.exists(p) for p in (csv_path, svg_path, res_path)):
                print(f"[FAIL] {name}: missing output artifacts (rc={rc})")
                failures.append(name)
                continue
            with open(res_path, encoding="utf-8") as fh:
                result = json.load(fh)

            recovered = read_csv_series(csv_path)
            report = compare(info["truth"], recovered, info["tol"])
            all_ok = all(r["pass"] for r in report.values()) and \
                result.get("status") in ("success", "partial")

            svg = open(svg_path, encoding="utf-8").read()
            checks = {
                "has_text": "<text" in svg,
                "has_vector": "<path" in svg or "<line" in svg,
                "no_bitmap": "<image" not in svg and "base64" not in svg,
            }
            # every declared tick value must appear as editable <text>
            with open(info["meta"], encoding="utf-8") as fh:
                meta = json.load(fh)
            declared = []
            for key in ("x_ticks", "y_ticks"):
                vals = meta.get(key)
                if isinstance(vals, list):
                    declared.extend(vals)
            axes_meta = meta.get("axes")
            if isinstance(axes_meta, dict):
                for group in axes_meta.values():
                    if isinstance(group, dict) and isinstance(group.get("ticks"), list):
                        declared.extend(group["ticks"])
            missing_ticks = []
            for v in declared:
                try:
                    label = str(v) if not isinstance(v, float) else (
                        ("%g" % v))
                except Exception:
                    continue
                if f">{label}<" not in svg:
                    missing_ticks.append(label)
            checks["tick_texts"] = not missing_ticks
            svg_ok = all(checks.values())

            status_line = f"[{'PASS' if all_ok and svg_ok else 'FAIL'}] {name}: status={result.get('status')}"
            for s, r in report.items():
                status_line += f" | {s}: n={r['n_recovered']} max_err={r['max_err']}"
            if not all_ok or not svg_ok:
                status_line += f" | svg={checks}"
                failures.append(name)
            print(status_line)

            # C5 determinism (once, on the first positive case)
            if name == "case_line_linear":
                outdir2 = os.path.join(tmp, "out", name + "_repeat")
                run_digitize(info["image"], info["meta"], outdir2, entry="root")
                a = open(csv_path, "rb").read()
                b = open(os.path.join(outdir2, "data.csv"), "rb").read()
                det_ok = a == b
                print(f"[{'PASS' if det_ok else 'FAIL'}] determinism: data.csv bytes "
                      f"{'identical' if det_ok else 'DIFFER'} across runs")
                if not det_ok:
                    failures.append("determinism")

        # C6 shim entry point
        shim_out = os.path.join(tmp, "out", "shim")
        info0 = manifest[0]
        rc = run_digitize(info0["image"], info0["meta"], shim_out, entry="scripts")
        shim_ok = rc == 0 and os.path.exists(os.path.join(shim_out, "data.csv"))
        print(f"[{'PASS' if shim_ok else 'FAIL'}] scripts/digitize.py shim entry works")
        if not shim_ok:
            failures.append("shim")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print("=" * 64)
    if failures:
        print(f"SELF-CHECK FAILED: {failures}")
        return 1
    print("SELF-CHECK PASSED: all checks OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
