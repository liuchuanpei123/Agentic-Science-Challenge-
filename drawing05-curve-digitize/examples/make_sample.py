"""Build a synthetic test plot (PNG + meta.json) for curvedigitize validation.

Generates the exact kinds of charts the skill targets:
  1. two-series line chart, linear axes
  2. three-series line chart, log y axis
  3. bar chart, linear axes
Plus a "recovery check" that compares extracted points against ground truth.

Usage: python make_sample.py --out examples_out
"""

from __future__ import annotations

import argparse
import json
import math
import os

from PIL import Image, ImageDraw


def draw_line_chart(path_png: str, path_meta: str, log_y: bool = False,
                    n_series: int = 2) -> dict:
    W, H = 640, 480
    LEFT, RIGHT, TOP, BOTTOM = 90, 600, 60, 420
    img = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(img)
    d.rectangle([LEFT, TOP, RIGHT, BOTTOM], outline="black", width=2)

    colors = [("#1f77b4", (31, 119, 180)), ("#d62728", (214, 39, 40)),
              ("#2ca02c", (44, 160, 44))][:n_series]
    xs = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10]
    truths = {}
    for si, (hexc, rgb) in enumerate(colors):
        if log_y:
            ys = [10 ** (-1 + 0.35 * si + 0.12 * x + 0.02 * si * math.sin(x)) for x in xs]
        else:
            ys = [8 + 3 * si + 2.2 * math.sin(1.1 * x + si) for x in xs]
        truths[hexc] = list(zip(xs, ys))
        pts = []
        for x in xs:
            y = ys[xs.index(x)]
            f = x / 10.0
            px = LEFT + f * (RIGHT - LEFT)
            if log_y:
                f = (math.log10(y) - math.log10(0.1)) / (math.log10(100) - math.log10(0.1))
            else:
                f = (y - 0) / (30.0 - 0)
            py = BOTTOM - f * (BOTTOM - TOP)
            pts.append((px, py))
        d.line(pts, fill=rgb, width=3)
    # ticks
    for x in range(0, 11, 2):
        px = LEFT + x / 10 * (RIGHT - LEFT)
        d.line([px, BOTTOM, px, BOTTOM + 5], fill="black", width=1)
    if log_y:
        yticks = [0.1, 1, 10, 100]
        for v in yticks:
            f = (math.log10(v) + 1) / 3
            py = BOTTOM - f * (BOTTOM - TOP)
            d.line([LEFT - 5, py, LEFT, py], fill="black", width=1)
        ticks = yticks
    else:
        for v in range(0, 31, 10):
            py = BOTTOM - v / 30 * (BOTTOM - TOP)
            d.line([LEFT - 5, py, LEFT, py], fill="black", width=1)
        ticks = [0, 10, 20, 30]
    img.save(path_png)
    meta = {
        "chart_type": "line",
        "axes": {"x": {"type": "linear", "label": "Time (min)", "ticks": xs[:1] + [10]},
                 "y": {"type": "log" if log_y else "linear", "label": "Signal",
                       "ticks": ticks}},
        "series": [{"name": f"series{idx+1}", "color": hexc}
                   for idx, (hexc, _rgb) in enumerate(colors)],
    }
    with open(path_meta, "w", encoding="utf-8") as fh:
        json.dump(meta, fh, indent=1)
    return {"png": path_png, "meta": path_meta, "truth": {c: truths[c] for c, _ in colors}}


def draw_bar_chart(path_png: str, path_meta: str) -> dict:
    W, H = 640, 480
    LEFT, RIGHT, TOP, BOTTOM = 90, 600, 60, 420
    img = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(img)
    d.rectangle([LEFT, TOP, RIGHT, BOTTOM], outline="black", width=2)
    cats = [1, 2, 3, 4, 5, 6]
    vals = [4.0, 7.5, 6.0, 9.5, 5.5, 8.0]
    color = "#1f77b4"
    truth = []
    for c, v in zip(cats, vals):
        xc = LEFT + c / 7.5 * (RIGHT - LEFT)
        bw = 24
        ytop = BOTTOM - v / 10 * (BOTTOM - TOP)
        d.rectangle([xc - bw / 2, ytop, xc + bw / 2, BOTTOM], fill=(31, 119, 180))
        truth.append((c, v))
    for c in range(0, 8, 1):
        px = LEFT + c / 7.5 * (RIGHT - LEFT)
        d.line([px, BOTTOM, px, BOTTOM + 5], fill="black", width=1)
    for v in range(0, 11, 5):
        py = BOTTOM - v / 10 * (BOTTOM - TOP)
        d.line([LEFT - 5, py, LEFT, py], fill="black", width=1)
    img.save(path_png)
    meta = {
        "chart_type": "bar",
        "axes": {"x": {"type": "linear", "label": "Sample", "ticks": [0, 7.5]},
                 "y": {"type": "linear", "label": "Yield (%)", "ticks": [0, 5, 10]}},
        "series": [{"name": "yield", "color": color}],
    }
    with open(path_meta, "w", encoding="utf-8") as fh:
        json.dump(meta, fh, indent=1)
    return {"png": path_png, "meta": path_meta, "truth": {"#1f77b4": truth}}


def check_recovery(csv_path: str, truth: dict, tol_abs: float = 0.35,
                   tol_rel: float = 0.05) -> dict:
    import csv as csvmod
    recovered: dict = {}
    with open(csv_path, encoding="utf-8") as fh:
        for row in csvmod.DictReader(fh):
            s = row["series"]
            recovered.setdefault(s, []).append((float(row["x"]), float(row["y"])))
    report = {}
    for hexc, pts in truth.items():
        name = None
        # map series name by color order in meta: series names are series1..N
        all_ok = None
    # simpler: compare by nearest x
    for name, rpts in recovered.items():
        tpts = list(truth.values())[0] if len(truth) == 1 else None
        if tpts is None:
            continue
        errs = []
        for tx, ty in tpts:
            best = min(rpts, key=lambda p: abs(p[0] - tx))
            if abs(best[0] - tx) > 0.35:
                continue
            errs.append(abs(best[1] - ty))
        if errs:
            report[name] = {"n": len(errs),
                            "max_abs_err": round(max(errs), 4),
                            "mean_abs_err": round(sum(errs) / len(errs), 4),
                            "pass": max(errs) <= max(tol_abs, tol_rel * 10)}
    return report


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="examples_out")
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)
    o = args.out

    case1 = draw_line_chart(f"{o}/line_linear.png", f"{o}/line_linear_meta.json")
    case2 = draw_line_chart(f"{o}/line_log.png", f"{o}/line_log_meta.json", log_y=True, n_series=3)
    case3 = draw_bar_chart(f"{o}/bar.png", f"{o}/bar_meta.json")

    # ground truth for recovery checks
    gt = {"line_linear": case1["truth"], "line_log": case2["truth"], "bar": case3["truth"]}
    with open(f"{o}/ground_truth.json", "w", encoding="utf-8") as fh:
        json.dump(gt, fh, indent=1)
    for name in ("line_linear", "line_log", "bar"):
        print(os.path.join(o, name))
    print("generated 3 sample cases + ground truth")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
