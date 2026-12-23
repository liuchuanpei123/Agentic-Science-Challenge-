"""Build synthetic test plots (PNG/JPG + meta.json) for curvedigitize validation.

Covers the input variations the skill claims to handle:
  1. line chart, full box frame, hex colors, linear axes
  2. line chart, log y axis, 3 series
  3. bar chart
  4. matplotlib-style partial spines (left+bottom only, gray), range-based meta
  5. transparent-background PNG (alpha channel)
  6. named colors + per-series chart types (one line + one bar)
  7. flat meta layout variant (x_axis / rgb arrays / label keys)
  8. thin anti-aliased lines (downscaled 2x)
  9. JPEG input (compression artifacts)

Usage: python make_sample.py --out examples_out
Writes ground_truth.json next to the cases.
"""

from __future__ import annotations

import argparse
import json
import math
import os

from PIL import Image, ImageDraw

BLUE = (31, 119, 180)
RED = (214, 39, 40)
GREEN = (44, 160, 44)
GRAY = (128, 128, 128)


def _frame(d, left, right, top, bottom, color="black", box=True, width=2):
    if box:
        d.rectangle([left, top, right, bottom], outline=color, width=width)
    else:
        d.line([left, top, left, bottom], fill=color, width=width)
        d.line([left, bottom, right, bottom], fill=color, width=width)


def _line_series(d, xs, ys, rgb, cal, width=3):
    pts = [(cal["x"](x), cal["y"](y)) for x, y in zip(xs, ys)]
    d.line(pts, fill=rgb, width=width)


def _ticks(d, left, bottom, right, top, xvals, yvals, cal, color="black"):
    for v in xvals:
        px = cal["x"](v)
        d.line([px, bottom, px, bottom + 5], fill=color, width=1)
    for v in yvals:
        py = cal["y"](v)
        d.line([left - 5, py, left, py], fill=color, width=1)


def make_cal(left, right, top, bottom, x0, x1, y0, y1, log_y=False):
    return {
        "x": lambda v: left + (v - x0) / (x1 - x0) * (right - left),
        "y": lambda v: bottom - ((math.log10(v) - math.log10(y0)) /
                                 (math.log10(y1) - math.log10(y0)) if log_y
                                 else (v - y0) / (y1 - y0)) * (bottom - top),
    }


# --------------------------------------------------------------------------- #
def case_line_linear(o):
    W, H = 640, 480
    L, R, T, B = 90, 600, 60, 420
    img = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(img)
    _frame(d, L, R, T, B)
    cal = make_cal(L, R, T, B, 0, 10, 0, 30)
    xs = list(range(11))
    truth = {}
    for name, rgb, off in (("series1", BLUE, 0.0), ("series2", RED, 3.0)):
        ys = [8 + off + 2.2 * math.sin(1.1 * x) for x in xs]
        truth[name] = list(zip(xs, ys))
        _line_series(d, xs, ys, rgb, cal)
    _ticks(d, L, B, R, T, [0, 2, 4, 6, 8, 10], [0, 10, 20, 30], cal)
    img.save(f"{o}/line_linear.png")
    meta = {"chart_type": "line",
            "axes": {"x": {"type": "linear", "label": "Time (min)", "ticks": [0, 10]},
                     "y": {"type": "linear", "label": "Signal", "ticks": [0, 10, 20, 30]}},
            "series": [{"name": "series1", "color": "#1f77b4"},
                       {"name": "series2", "color": "#d62728"}]}
    json.dump(meta, open(f"{o}/line_linear_meta.json", "w", encoding="utf-8"), indent=1)
    return {"image": f"{o}/line_linear.png", "meta": f"{o}/line_linear_meta.json",
            "truth": truth, "tol": ("lin", 0.4)}


def case_line_log(o):
    W, H = 640, 480
    L, R, T, B = 90, 600, 60, 420
    img = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(img)
    _frame(d, L, R, T, B)
    cal = make_cal(L, R, T, B, 0, 10, 0.1, 100, log_y=True)
    xs = list(range(11))
    truth = {}
    for i, (name, rgb) in enumerate((("alpha", BLUE), ("beta", RED), ("gamma", GREEN))):
        ys = [10 ** (-1 + 0.35 * i + 0.12 * x + 0.02 * i * math.sin(x)) for x in xs]
        truth[name] = list(zip(xs, ys))
        _line_series(d, xs, ys, rgb, cal)
    _ticks(d, L, B, R, T, [0, 5, 10], [0.1, 1, 10, 100], cal)
    img.save(f"{o}/line_log.png")
    meta = {"chart_type": "line",
            "axes": {"x": {"type": "linear", "label": "Time (min)", "ticks": [0, 5, 10]},
                     "y": {"type": "log", "label": "Signal", "ticks": [0.1, 1, 10, 100]}},
            "series": [{"name": "alpha", "color": "#1f77b4"},
                       {"name": "beta", "color": "#d62728"},
                       {"name": "gamma", "color": "#2ca02c"}]}
    json.dump(meta, open(f"{o}/line_log_meta.json", "w", encoding="utf-8"), indent=1)
    return {"image": f"{o}/line_log.png", "meta": f"{o}/line_log_meta.json",
            "truth": truth, "tol": ("rel", 8.0)}


def case_bars(o):
    W, H = 640, 480
    L, R, T, B = 90, 600, 60, 420
    img = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(img)
    _frame(d, L, R, T, B)
    cal = make_cal(L, R, T, B, 0, 7.5, 0, 10)
    cats = [1, 2, 3, 4, 5, 6]
    vals = [4.0, 7.5, 6.0, 9.5, 5.5, 8.0]
    for c, v in zip(cats, vals):
        xc = cal["x"](c)
        ytop = cal["y"](v)
        d.rectangle([xc - 12, ytop, xc + 12, B], fill=BLUE)
    _ticks(d, L, B, R, T, [0, 2, 4, 6], [0, 5, 10], cal)
    img.save(f"{o}/bar.png")
    meta = {"chart_type": "bar",
            "axes": {"x": {"type": "linear", "label": "Sample", "ticks": [0, 7.5]},
                     "y": {"type": "linear", "label": "Yield (%)", "ticks": [0, 5, 10]}},
            "series": [{"name": "yield", "color": "#1f77b4"}]}
    json.dump(meta, open(f"{o}/bar_meta.json", "w", encoding="utf-8"), indent=1)
    return {"image": f"{o}/bar.png", "meta": f"{o}/bar_meta.json",
            "truth": {"yield": list(zip(cats, vals))}, "tol": ("lin", 0.45)}


def case_partial_spines(o):
    W, H = 640, 480
    L, R, T, B = 100, 580, 70, 410
    img = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(img)
    _frame(d, L, R, T, B, color=GRAY, box=False)   # gray, left+bottom only
    cal = make_cal(L, R, T, B, 0, 10, 0, 40)
    xs = [i * 0.5 for i in range(21)]
    truth = {}
    for name, rgb, off in (("A", BLUE, 0), ("B", RED, 10)):
        ys = [10 + off + 8 * math.exp(-((x - 5) ** 2) / 4) for x in xs]
        truth[name] = list(zip(xs, ys))
        _line_series(d, xs, ys, rgb, cal, width=2)
    _ticks(d, L, B, R, T, [0, 5, 10], [0, 10, 20, 30, 40], cal)
    img.save(f"{o}/partial_spines.png")
    meta = {"chart_type": "line",
            "axes": {"x": {"type": "linear", "label": "x", "range": [0, 10],
                           "ticks": [0, 5, 10]},
                     "y": {"type": "linear", "label": "y", "range": [0, 40],
                           "ticks": [0, 10, 20, 30, 40]}},
            "series": [{"name": "A", "color": "#1f77b4"},
                       {"name": "B", "color": "#d62728"}]}
    json.dump(meta, open(f"{o}/partial_spines_meta.json", "w", encoding="utf-8"), indent=1)
    return {"image": f"{o}/partial_spines.png", "meta": f"{o}/partial_spines_meta.json",
            "truth": truth, "tol": ("lin", 1.2)}


def case_transparent(o):
    W, H = 640, 480
    L, R, T, B = 90, 600, 60, 420
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))  # fully transparent bg
    d = ImageDraw.Draw(img)
    _frame(d, L, R, T, B)
    cal = make_cal(L, R, T, B, 0, 10, 0, 50)
    xs = list(range(11))
    truth = {}
    for name, rgb, off in (("s1", BLUE, 5), ("s2", GREEN, 20)):
        ys = [12 + off + 3 * math.sin(0.9 * x) for x in xs]
        truth[name] = list(zip(xs, ys))
        _line_series(d, xs, ys, rgb, cal)
    _ticks(d, L, B, R, T, [0, 5, 10], [0, 25, 50], cal)
    img.save(f"{o}/transparent.png")
    meta = {"chart_type": "line",
            "axes": {"x": {"type": "linear", "label": "t", "ticks": [0, 10]},
                     "y": {"type": "linear", "label": "v", "ticks": [0, 25, 50]}},
            "series": [{"name": "s1", "color": "#1f77b4"},
                       {"name": "s2", "color": "#2ca02c"}]}
    json.dump(meta, open(f"{o}/transparent_meta.json", "w", encoding="utf-8"), indent=1)
    return {"image": f"{o}/transparent.png", "meta": f"{o}/transparent_meta.json",
            "truth": truth, "tol": ("lin", 0.6)}


def case_named_mixed(o):
    W, H = 640, 480
    L, R, T, B = 90, 600, 60, 420
    img = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(img)
    _frame(d, L, R, T, B)
    cal = make_cal(L, R, T, B, 0, 8, 0, 12)
    xs = list(range(9))
    ys = [4 + 2.5 * math.sin(0.8 * x) for x in xs]
    truth = {"curve": list(zip(xs, ys))}
    _line_series(d, xs, ys, (70, 130, 180), cal)  # steelblue
    vals = [3.0, 6.0, 4.5, 8.0, 5.0, 7.0]
    cats = [1.5, 3.0, 4.5, 6.0]
    for c, v in zip(cats, [3.0, 8.0, 4.5, 7.0]):
        xc = cal["x"](c)
        d.rectangle([xc - 10, cal["y"](v), xc + 10, B], fill=(255, 99, 71))  # tomato
    truth["bars"] = list(zip(cats, [3.0, 8.0, 4.5, 7.0]))
    _ticks(d, L, B, R, T, [0, 4, 8], [0, 6, 12], cal)
    img.save(f"{o}/named_mixed.png")
    meta = {"axes": {"x": {"type": "linear", "label": "x", "ticks": [0, 8]},
                     "y": {"type": "linear", "label": "y", "ticks": [0, 6, 12]}},
            "series": [{"name": "curve", "color": "steelblue", "type": "line"},
                       {"name": "bars", "color": "tomato", "type": "bar"}]}
    json.dump(meta, open(f"{o}/named_mixed_meta.json", "w", encoding="utf-8"), indent=1)
    return {"image": f"{o}/named_mixed.png", "meta": f"{o}/named_mixed_meta.json",
            "truth": truth, "tol": ("lin", 0.55)}


def case_flat_meta(o):
    W, H = 640, 480
    L, R, T, B = 90, 600, 60, 420
    img = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(img)
    _frame(d, L, R, T, B)
    cal = make_cal(L, R, T, B, 0, 10, 0, 1)
    xs = [i for i in range(11)]
    truth = {}
    for name, rgb, off in (("probe1", BLUE, 0.15), ("probe2", (255, 140, 0), -0.15)):
        ys = [0.5 + off + 0.15 * math.sin(1.0 * x) for x in xs]
        truth[name] = list(zip(xs, ys))
        _line_series(d, xs, ys, rgb, cal)
    _ticks(d, L, B, R, T, [0, 5, 10], [0, 0.5, 1], cal)
    img.save(f"{o}/flat_meta.png")
    meta = {"x_axis": {"type": "linear", "ticks": [0, 5, 10], "label": "distance"},
            "y_axis": {"axis_type": "linear", "ticks": [0, 0.5, 1], "label": "ratio"},
            "series": [{"label": "probe1", "rgb": [31, 119, 180], "type": "line"},
                       {"label": "probe2", "rgb": [255, 140, 0], "type": "line"}]}
    json.dump(meta, open(f"{o}/flat_meta_meta.json", "w", encoding="utf-8"), indent=1)
    return {"image": f"{o}/flat_meta.png", "meta": f"{o}/flat_meta_meta.json",
            "truth": truth, "tol": ("lin", 0.05)}


def case_thin_aa(o):
    # draw at 2x then downscale -> anti-aliased thin strokes
    W, H = 1280, 960
    L, R, T, B = 180, 1200, 120, 840
    img = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(img)
    _frame(d, L, R, T, B, width=4)
    cal = make_cal(L, R, T, B, 0, 10, 0, 20)
    xs = list(range(11))
    truth = {}
    for name, rgb, off in (("thin1", BLUE, 0), ("thin2", RED, 6)):
        ys = [8 + off + 2.0 * math.sin(1.0 * x) for x in xs]
        truth[name] = list(zip(xs, ys))
        _line_series(d, xs, ys, rgb, cal, width=2)
    for v in (0, 5, 10):
        px = cal["x"](v)
        d.line([px, B, px, B + 10], fill="black", width=2)
    for v in (0, 10, 20):
        py = cal["y"](v)
        d.line([L - 10, py, L, py], fill="black", width=2)
    img = img.resize((640, 480), Image.LANCZOS)
    img.save(f"{o}/thin_aa.png")
    meta = {"chart_type": "line",
            "axes": {"x": {"type": "linear", "label": "x", "ticks": [0, 10]},
                     "y": {"type": "linear", "label": "y", "ticks": [0, 10, 20]}},
            "series": [{"name": "thin1", "color": "#1f77b4"},
                       {"name": "thin2", "color": "#d62728"}]}
    json.dump(meta, open(f"{o}/thin_aa_meta.json", "w", encoding="utf-8"), indent=1)
    return {"image": f"{o}/thin_aa.png", "meta": f"{o}/thin_aa_meta.json",
            "truth": truth, "tol": ("lin", 0.7)}


def case_jpeg(o):
    W, H = 640, 480
    L, R, T, B = 90, 600, 60, 420
    img = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(img)
    _frame(d, L, R, T, B)
    cal = make_cal(L, R, T, B, 0, 10, 0, 100)
    xs = list(range(11))
    truth = {}
    for name, rgb, off in (("j1", BLUE, 0), ("j2", GREEN, 25)):
        ys = [40 + off + 12 * math.sin(0.7 * x) for x in xs]
        truth[name] = list(zip(xs, ys))
        _line_series(d, xs, ys, rgb, cal)
    _ticks(d, L, B, R, T, [0, 5, 10], [0, 50, 100], cal)
    img.save(f"{o}/jpeg_case.jpg", quality=88)
    meta = {"chart_type": "line",
            "axes": {"x": {"type": "linear", "label": "x", "ticks": [0, 5, 10]},
                     "y": {"type": "linear", "label": "y", "ticks": [0, 50, 100]}},
            "series": [{"name": "j1", "color": "#1f77b4"},
                       {"name": "j2", "color": "#2ca02c"}]}
    json.dump(meta, open(f"{o}/jpeg_case_meta.json", "w", encoding="utf-8"), indent=1)
    return {"image": f"{o}/jpeg_case.jpg", "meta": f"{o}/jpeg_case_meta.json",
            "truth": truth, "tol": ("lin", 2.5)}


def case_no_axes(o):
    """Negative case: a colored curve with no axes at all — must fail honestly."""
    W, H = 640, 480
    img = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(img)
    pts = [(60 + i * 52, 240 + 60 * math.sin(i * 0.9)) for i in range(11)]
    d.line(pts, fill=BLUE, width=3)
    img.save(f"{o}/no_axes.png")
    meta = {"chart_type": "line",
            "axes": {"x": {"type": "linear", "ticks": [0, 1]},
                     "y": {"type": "linear", "ticks": [0, 1]}},
            "series": [{"name": "loose", "color": "#1f77b4"}]}
    json.dump(meta, open(f"{o}/no_axes_meta.json", "w", encoding="utf-8"), indent=1)
    return {"image": f"{o}/no_axes.png", "meta": f"{o}/no_axes_meta.json",
            "truth": None, "expect": "failed"}


def case_contract_flat(o):
    """Official flat meta schema: x_ticks/y_ticks/y_scale/xlabel/ylabel/title,
    series[].kind — exactly as the platform contract documents it."""
    W, H = 640, 480
    L, R, T, B = 90, 600, 60, 420
    img = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(img)
    _frame(d, L, R, T, B)
    cal = make_cal(L, R, T, B, 0, 160, 2.4, 4.1)
    xs = [i * 8 for i in range(21)]
    truth = {}
    for name, rgb, base in (("0.1 C", BLUE, 2.6), ("1 C", (255, 127, 14), 3.6)):
        ys = [base + 0.4 * math.cos(i / 5.0 + (0 if base > 3 else 0.5)) for i in range(21)]
        truth[name] = list(zip(xs, ys))
        _line_series(d, xs, ys, rgb, cal, width=3)
    _ticks(d, L, B, R, T, [0, 40, 80, 120, 160], [2.5, 3.0, 3.5, 4.0], cal)
    img.save(f"{o}/contract_flat.png")
    meta = {"x_ticks": [0, 40, 80, 120, 160],
            "y_ticks": [2.5, 3.0, 3.5, 4.0],
            "y_scale": "linear",
            "xlabel": "Specific capacity (mAh g\u207b\u00b9)",
            "ylabel": "Voltage (V)",
            "title": "Contract sample",
            "series": [{"name": "0.1 C", "color": "#1f77b4", "kind": "line"},
                       {"name": "1 C", "color": "#ff7f0e", "kind": "line"}]}
    json.dump(meta, open(f"{o}/contract_flat_meta.json", "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    return {"image": f"{o}/contract_flat.png", "meta": f"{o}/contract_flat_meta.json",
            "truth": truth, "tol": ("lin", 0.12)}


def case_contract_sticks(o):
    W, H = 640, 480
    L, R, T, B = 90, 600, 60, 420
    img = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(img)
    _frame(d, L, R, T, B)
    cal = make_cal(L, R, T, B, 0, 80, 0, 4.5)
    sx = [0, 8, 16, 24, 32, 40, 48, 56, 64, 72, 80]
    sv = [1.0, 2.0, 1.5, 3.0, 2.5, 4.0, 3.2, 2.2, 1.8, 2.8, 3.6]
    for x, v in zip(sx, sv):
        px = cal["x"](x)
        d.line([px, cal["y"](v), px, B], fill=GREEN, width=3)
    _ticks(d, L, B, R, T, [0, 20, 40, 60, 80], [0, 1, 2, 3, 4], cal)
    img.save(f"{o}/contract_sticks.png")
    meta = {"x_ticks": [0, 20, 40, 60, 80],
            "y_ticks": [0, 1, 2, 3, 4],
            "y_scale": "linear",
            "xlabel": "dose", "ylabel": "signal",
            "series": [{"name": "response", "color": "#2ca02c", "kind": "sticks"}]}
    json.dump(meta, open(f"{o}/contract_sticks_meta.json", "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    return {"image": f"{o}/contract_sticks.png", "meta": f"{o}/contract_sticks_meta.json",
            "truth": {"response": list(zip(sx, sv))}, "tol": ("lin", 0.12)}


def case_contract_proportional(o):
    """y_ticks: [] — value is the frame-height ratio (bottom 0, top 1)."""
    W, H = 640, 480
    L, R, T, B = 90, 600, 60, 420
    img = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(img)
    _frame(d, L, R, T, B)
    cal = make_cal(L, R, T, B, 0, 160, 0, 1)
    xs = [i * 8 for i in range(21)]
    ys = [0.2 + 0.05 * math.cos(i / 5.0) for i in range(21)]
    _line_series(d, xs, ys, BLUE, cal, width=3)
    _ticks(d, L, B, R, T, [0, 40, 80, 120, 160], [], cal)
    img.save(f"{o}/contract_proportional.png")
    meta = {"x_ticks": [0, 40, 80, 120, 160],
            "y_ticks": [],
            "y_scale": "linear",
            "xlabel": "x", "ylabel": "height ratio",
            "series": [{"name": "norm", "color": "#1f77b4", "kind": "line"}]}
    json.dump(meta, open(f"{o}/contract_proportional_meta.json", "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    return {"image": f"{o}/contract_proportional.png",
            "meta": f"{o}/contract_proportional_meta.json",
            "truth": {"norm": list(zip(xs, ys))}, "tol": ("lin", 0.02)}


CASES = [case_line_linear, case_line_log, case_bars, case_partial_spines,
         case_transparent, case_named_mixed, case_flat_meta, case_thin_aa,
         case_jpeg, case_contract_flat, case_contract_sticks,
         case_contract_proportional, case_no_axes]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="examples_out")
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)
    manifest = []
    for fn in CASES:
        info = fn(args.out)
        info["case"] = fn.__name__
        manifest.append(info)
        print(f"{fn.__name__}: {info['image']}")
    with open(os.path.join(args.out, "ground_truth.json"), "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, indent=1)
    print(f"generated {len(manifest)} cases + ground truth")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
