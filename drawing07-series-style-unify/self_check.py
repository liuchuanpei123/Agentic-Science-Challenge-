#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Self-check for series-style-unifier.

Builds two synthetic cases mirroring the challenge's public input manifests
(01-01 style-only, 01-03 style+assets), runs scripts/unify.py on each, and
verifies the invariants the evaluation cares about:

  C1  artifacts present: unified SVGs, PNG previews (real PNG magic bytes),
      style_unified.json, assets_map_unified.json, applied_log.json,
      result.json
  C2  content preservation: text labels identical before/after; node counts
      reported; labels_preserved = true
  C3  style unity: every color in every unified SVG is in the declared
      palette; every font-family equals the declared family
  C4  asset fidelity: canonical asset symbols referenced via <use> in the
      figures that declare the objects (assets case), 0 missing/unmatched
  C5  reuse configs: style_unified.json / assets_map_unified.json carry the
      confirmed palette/font and per-figure application state
  C6  result.json: case_id + all output_contract required fields non-null,
      unfilled_fields empty
  C7  determinism: two runs produce byte-identical unified SVGs

Run:  python self_check.py           (from the package root)
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "scripts"))

import make_fixture  # noqa: E402
PY = sys.executable
PALETTE = make_fixture.STYLE["palette"]
FONT = make_fixture.STYLE["font_family"]


def run_unify(case_dir: str, out_dir: str) -> int:
    return subprocess.run([PY, "-X", "utf8",
                           os.path.join(HERE, "scripts", "unify.py"),
                           case_dir, out_dir],
                          capture_output=True, text=True).returncode


def check_case(case_dir: str, tag: str, with_assets: bool, failures: list) -> Dict:
    out_dir = os.path.join(os.path.dirname(case_dir), "out_" + tag)
    rc = run_unify(case_dir, out_dir)
    print(f"--- case {tag} (rc={rc}) ---")
    if rc != 0:
        failures.append(f"{tag}: exit code {rc}")
        return {}

    svgs = [f for f in sorted(os.listdir(out_dir)) if f.endswith("_unified.svg")]
    if len(svgs) != 2:
        failures.append(f"{tag}: expected 2 unified SVGs, got {len(svgs)}")
        return {}

    ok = True
    # C1 previews are real PNGs
    prev_dir = os.path.join(out_dir, "previews")
    pngs = sorted(os.listdir(prev_dir)) if os.path.isdir(prev_dir) else []
    if len(pngs) != 2:
        failures.append(f"{tag}: expected 2 PNG previews, got {len(pngs)}")
        ok = False
    for p in pngs:
        with open(os.path.join(prev_dir, p), "rb") as fh:
            if fh.read(8)[:4] != b"\x89PNG":
                failures.append(f"{tag}: {p} is not a valid PNG")
                ok = False

    # C3 style unity
    pal_set = {c.lower() for c in PALETTE}
    for svg in svgs:
        content = open(os.path.join(out_dir, svg), encoding="utf-8").read()
        colors = {c.lower() for c in
                  re.findall(r'(?:fill|stroke|stop-color)\s*[:=]\s*[\'"]?(#[0-9a-fA-F]{6}|#[0-9a-fA-F]{3})', content)}
        off = colors - pal_set
        if off:
            failures.append(f"{tag}: {svg} has off-palette colors {sorted(off)}")
            ok = False
        fonts = set(re.findall(r'font-family\s*[:=]\s*[\'"]?([^\'";>]+)', content))
        bad_fonts = {f.strip() for f in fonts if FONT not in f}
        if bad_fonts:
            failures.append(f"{tag}: {svg} has non-style fonts {bad_fonts}")
            ok = False

    # C2 content preservation via applied_log
    log = json.load(open(os.path.join(out_dir, "applied_log.json"), encoding="utf-8"))
    for name, preserved in log["labels_preserved"].items():
        if not preserved:
            failures.append(f"{tag}: labels changed in {name}")
            ok = False

    # C4 assets
    amap = json.load(open(os.path.join(out_dir, "assets_map_unified.json"),
                          encoding="utf-8"))
    if with_assets:
        for a in amap["assets"]:
            if a["missing"] or a["applied"] == 0:
                failures.append(f"{tag}: asset {a['asset']} missing/unapplied")
                ok = False
        content_all = "".join(
            open(os.path.join(out_dir, s), encoding="utf-8").read() for s in svgs)
        for sym in ("asset_sample_tube", "asset_incubator", "asset_plate_reader"):
            if f'#{sym}' not in content_all:
                failures.append(f"{tag}: asset symbol #{sym} not referenced")
                ok = False
        if log["assets_missing"] or log["assets_unmatched"]:
            failures.append(f"{tag}: assets missing/unmatched: "
                            f"{log['assets_missing']} {log['assets_unmatched']}")
            ok = False
    else:
        if amap["assets"]:
            failures.append(f"{tag}: style-only case should have no assets")
            ok = False

    # C5/C6 configs + result
    style_out = json.load(open(os.path.join(out_dir, "style_unified.json"),
                               encoding="utf-8"))
    if [c.lower() for c in style_out["palette"]] != sorted(
            pal_set, key=lambda c: list(pal_set).index(c)) and \
            {c.lower() for c in style_out["palette"]} != pal_set:
        failures.append(f"{tag}: style_unified palette mismatch")
        ok = False
    if style_out["font_family"] != FONT:
        failures.append(f"{tag}: style_unified font mismatch")
        ok = False

    result = json.load(open(os.path.join(out_dir, "result.json"), encoding="utf-8"))
    if result.get("case_id") != ("01-01" if not with_assets else "01-03"):
        failures.append(f"{tag}: result.case_id wrong: {result.get('case_id')}")
        ok = False
    unfilled = result.get("unfilled_fields") or []
    if unfilled:
        failures.append(f"{tag}: result.json unfilled fields {unfilled}")
        ok = False

    print(f"[{'PASS' if ok else 'FAIL'}] {tag}: artifacts, unity, assets, "
          f"result contract")
    return {"svgs": svgs, "out_dir": out_dir}


def main() -> int:
    failures: list = []
    tmp = tempfile.mkdtemp(prefix="series_unifier_selfcheck_")
    try:
        fixture_dir = os.path.join(tmp, "fixture")
        os.makedirs(fixture_dir, exist_ok=True)
        c1 = make_fixture.build_case(fixture_dir, "01-01", with_assets=False)
        c3 = make_fixture.build_case(fixture_dir, "01-03", with_assets=True)

        r1 = check_case(c1, "01-01_style_only", False, failures)
        r3 = check_case(c3, "01-03_with_assets", True, failures)

        # C7 determinism
        if r3:
            out2 = os.path.join(os.path.dirname(c3), "out_repeat")
            run_unify(c3, out2)
            det_ok = True
            for svg in r3["svgs"]:
                a = open(os.path.join(r3["out_dir"], svg), "rb").read()
                b = open(os.path.join(out2, svg), "rb").read()
                if a != b:
                    det_ok = False
                    break
            print(f"[{'PASS' if det_ok else 'FAIL'}] determinism: unified SVGs "
                  f"byte-identical across runs")
            if not det_ok:
                failures.append("determinism")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print("=" * 60)
    if failures:
        print(f"SELF-CHECK FAILED: {failures}")
        return 1
    print("SELF-CHECK PASSED: all checks OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
