"""curvedigitize — recover curve/bar data from a plot image and redraw it as
an editable true-vector SVG.

Pipeline (fully deterministic, no model calls):

  1. load image + meta.json calibration (linear/log/proportional axes)
  2. locate the plot frame (axis box) by line detection
  3. map pixel coordinates to data coordinates through the calibration
  4. separate series by their declared colors (nearest-neighbor in RGB)
  5. for line charts: walk each x column, find the colored pixel run center
     (upper envelope for anti-aliased strokes); for bar charts: per bar column
     record the bar top height
  6. write data.csv (series,x,y), figure.svg (real vector paths + editable
     <text>), and result.json per the platform convention

Usage:  python digitize.py <image> <meta.json> <outdir>
Fallback: when the frame or a series cannot be detected reliably, the script
degrades gracefully and reports exactly what failed in result.json instead of
fabricating data.
"""

from __future__ import annotations

import base64
import json
import math
import os
import sys
from typing import Any, Dict, List, Optional, Sequence, Tuple

try:
    from PIL import Image
except ImportError:  # pragma: no cover
    Image = None  # type: ignore

VERSION = "1.0.0"
SVG_NS = "http://www.w3.org/2000/svg"


# --------------------------------------------------------------------------- #
# small helpers
# --------------------------------------------------------------------------- #
def load_meta(path: str) -> Dict[str, Any]:
    with open(path, encoding="utf-8-sig") as fh:
        return json.load(fh)


def color_distance(a: Sequence[int], b: Sequence[int]) -> float:
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a[:3], b[:3])))


def parse_hex_color(spec: str) -> Tuple[int, int, int]:
    spec = spec.strip().lstrip("#")
    if len(spec) == 3:
        return tuple(int(c * 2, 16) for c in spec)  # type: ignore[return-value]
    return int(spec[0:2], 16), int(spec[2:4], 16), int(spec[4:6], 16)


def is_dark(rgb: Tuple[int, int, int]) -> bool:
    return sum(rgb) < 3 * 100


def fmt(v: float) -> str:
    if v == 0:
        return "0"
    if abs(v) >= 1e5 or abs(v) < 1e-4:
        return f"{v:.6g}"
    return f"{v:.6g}"


# --------------------------------------------------------------------------- #
# axis calibration
# --------------------------------------------------------------------------- #
class Calibration:
    """Pixel <-> data mapping for one axis."""

    def __init__(self, kind: str, p0: float, p1: float, v0: float, v1: float):
        self.kind = kind  # "linear" | "log" | "proportional"
        self.p0, self.p1 = p0, p1
        self.v0, self.v1 = v0, v1

    def to_value(self, px: float) -> float:
        if self.p1 == self.p0:
            return self.v0
        f = (px - self.p0) / (self.p1 - self.p0)
        if self.kind == "log":
            lo, hi = math.log10(self.v0), math.log10(self.v1)
            return 10 ** (lo + f * (hi - lo))
        return self.v0 + f * (self.v1 - self.v0)

    def to_pixel(self, val: float) -> float:
        if self.kind == "log":
            lo, hi = math.log10(self.v0), math.log10(self.v1)
            f = (math.log10(val) - lo) / (hi - lo)
        else:
            f = (val - self.v0) / (self.v1 - self.v0)
        return self.p0 + f * (self.p1 - self.p0)


def build_calibration(meta: Dict[str, Any], axis: str, frame: Dict[str, float],
                      img_w: int, img_h: int) -> Calibration:
    am = meta.get("axes", {}) or {}
    kind = (am.get(axis, {}) or {}).get("type", "linear")
    ticks = (am.get(axis, {}) or {}).get("ticks") or []
    # pixel anchors from the detected frame
    if axis == "x":
        p0, p1 = frame["left"], frame["right"]
    else:
        p0, p1 = frame["bottom"], frame["top"]   # note: pixel y grows downward
    if axis == "y" and kind == "proportional":
        return Calibration("linear", p0, p1, 0.0, 1.0)
    if len(ticks) >= 2:
        v0, v1 = float(ticks[0]), float(ticks[-1])
    else:
        rng = (am.get(axis, {}) or {}).get("range") or ([0, 1] if axis == "y" else [0, 10])
        v0, v1 = float(rng[0]), float(rng[1])
    if kind == "log" and (v0 <= 0 or v1 <= 0):
        kind = "linear"
    return Calibration(kind, p0, p1, v0, v1)


# --------------------------------------------------------------------------- #
# frame detection
# --------------------------------------------------------------------------- #
def detect_frame(img, dark_gap: int = 20, bg: Tuple[int, int, int] = (255, 255, 255)) -> Optional[Dict[str, int]]:
    """Find the axis box: long dark horizontal + vertical runs near image edges."""
    w, h = img.size
    px = img.load()

    def row_dark_count(y: int, tol: int = 60) -> int:
        n = 0
        for x in range(0, w, 2):
            r, g, b = px[x, y][:3]
            if r + g + b < 3 * tol:
                n += 1
        return n * 2

    def col_dark_count(x: int, tol: int = 60) -> int:
        n = 0
        for y in range(0, h, 2):
            r, g, b = px[x, y][:3]
            if r + g + b < 3 * tol:
                n += 1
        return n * 2

    left = right = top = bottom = None
    for x in range(0, w):
        if col_dark_count(x) >= dark_gap:
            if left is None:
                left = x
            right = x
    for y in range(0, h):
        if row_dark_count(y) >= dark_gap:
            if top is None:
                top = y
            bottom = y
    if None in (left, right, top, bottom) or right - left < 20 or bottom - top < 20:
        return None
    return {"left": left, "right": right, "top": top, "bottom": bottom}


# --------------------------------------------------------------------------- #
# series separation
# --------------------------------------------------------------------------- #
def series_masks(img, frame: Dict[str, int], series_defs: List[Dict[str, Any]],
                 tolerance: float = 60.0) -> Dict[str, List[Tuple[int, int]]]:
    """Group pixels inside the frame by nearest declared series color."""
    w, h = img.size
    px = img.load()
    targets = {}
    for s in series_defs:
        col = s.get("color")
        if isinstance(col, str) and col.startswith("#"):
            try:
                targets[s.get("name", f"series{len(targets)}")] = parse_hex_color(col)
            except Exception:
                pass
    if not targets:
        return {}
    masks: Dict[str, List[Tuple[int, int]]] = {name: [] for name in targets}
    left, right, top, bottom = frame["left"], frame["right"], frame["top"], frame["bottom"]
    for y in range(top + 1, bottom):
        for x in range(left + 1, right):
            rgb = px[x, y][:3]
            best_name, best_d = None, tolerance
            for name, tcol in targets.items():
                d = color_distance(rgb, tcol)
                if d < best_d:
                    best_name, best_d = name, d
            if best_name is not None:
                masks[best_name].append((x, y))
    return masks


# --------------------------------------------------------------------------- #
# extraction
# --------------------------------------------------------------------------- #
def extract_line_series(mask: List[Tuple[int, int]], frame: Dict[str, int],
                        cal_x: Calibration, cal_y: Calibration,
                        max_points: int = 400) -> List[Tuple[float, float]]:
    """Column-walk a line series: center of the colored run per x."""
    by_x: Dict[int, List[int]] = {}
    for x, y in mask:
        by_x.setdefault(x, []).append(y)
    pts: List[Tuple[float, float]] = []
    for x in sorted(by_x):
        ys = sorted(by_x[x])
        # take the run around the median to skip anti-alias fringes
        mid = ys[len(ys) // 2]
        run = [y for y in ys if abs(y - mid) <= 2]
        ycen = sum(run) / len(run) if run else mid
        pts.append((cal_x.to_value(x), cal_y.to_value(ycen)))
    if len(pts) <= max_points:
        return pts
    step = len(pts) / max_points
    return [pts[int(i * step)] for i in range(max_points)]


def extract_bar_series(mask: List[Tuple[int, int]], frame: Dict[str, int],
                       cal_x: Calibration, cal_y: Calibration,
                       ) -> Tuple[List[Tuple[float, float]], int]:
    """Bars: one value per contiguous bar-column run (bar top)."""
    by_x: Dict[int, List[int]] = {}
    for x, y in mask:
        by_x.setdefault(x, []).append(y)
    bars: List[Tuple[float, float]] = []
    runs: List[Tuple[int, int]] = []
    cur: Optional[List[int]] = None
    for x in sorted(by_x):
        if cur and x - cur[-1] <= 1:
            cur.append(x)
        else:
            if cur and len(cur) >= 3:
                runs.append((cur[0], cur[-1]))
            cur = [x]
    if cur and len(cur) >= 3:
        runs.append((cur[0], cur[-1]))
    for a, b in runs:
        xmid = (a + b) / 2
        tops = [min(by_x[x]) for x in range(a, b + 1)]
        ytop = min(tops)
        bars.append((cal_x.to_value(xmid), cal_y.to_value(ytop)))
    return bars, len(runs)


# --------------------------------------------------------------------------- #
# SVG rendering
# --------------------------------------------------------------------------- #
def polyline_path(pts: List[Tuple[float, float]], cal_x, cal_y) -> str:
    if not pts:
        return ""
    d = []
    for x, y in pts:
        d.append(f"{fmt(cal_x.to_pixel(x))} {fmt(cal_y.to_pixel(y))}")
    return "M " + " L ".join(d)


def bar_rect(pairs: List[Tuple[float, float]], width_px: float, cal_x, cal_y,
             baseline_v: float) -> str:
    if not pairs:
        return ""
    yb = cal_y.to_pixel(baseline_v)
    rects = []
    for x, y in pairs:
        x0 = cal_x.to_pixel(x) - width_px / 2
        x1 = cal_x.to_pixel(x) + width_px / 2
        yt = cal_y.to_pixel(y)
        rects.append(f'M {fmt(x0)} {fmt(yt)} H {fmt(x1)} V {fmt(yb)} H {fmt(x0)} Z')
    return " ".join(rects)


def nice_ticks(v0: float, v1: float, count: int = 6) -> List[float]:
    import decimal
    if v1 == v0:
        return [v0]
    span = v1 - v0
    raw = span / max(1, count - 1)
    mag = 10 ** math.floor(math.log10(raw))
    for mult in (1, 2, 2.5, 5, 10):
        step = mult * mag
        if step >= raw:
            break
    dec = max(0, -math.floor(math.log10(step)))
    t0 = math.ceil(v0 / step) * step
    ticks = []
    t = t0
    while t <= v1 + 1e-9:
        ticks.append(round(t, 12))
        t += step
    return ticks


def render_svg(img, meta: Dict[str, Any], frame: Dict[str, int],
               cal_x: Calibration, cal_y: Calibration,
               chart_type: str, series_pts: Dict[str, Any],
               out_path: str) -> Dict[str, Any]:
    w, h = img.size
    left, right, top, bottom = frame["left"], frame["right"], frame["top"], frame["bottom"]
    am = meta.get("axes", {}) or {}
    x_name = (am.get("x", {}) or {}).get("label", "x")
    y_name = (am.get("y", {}) or {}).get("label", "y")

    # ticks: prefer meta ticks, else nice ticks over the calibrated range
    def tick_values(axis: str, cal: Calibration) -> List[float]:
        ts = (am.get(axis, {}) or {}).get("ticks") or []
        if len(ts) >= 2:
            return [float(t) for t in ts]
        v0 = cal.to_value(left if axis == "x" else bottom)
        v1 = cal.to_value(right if axis == "x" else top)
        lo, hi = min(v0, v1), max(v0, v1)
        if cal.kind == "log":
            return [10 ** e for e in range(int(math.floor(math.log10(lo))),
                                           int(math.ceil(math.log10(hi))) + 1)]
        return nice_ticks(lo, hi)

    xt = tick_values("x", cal_x)
    yt = tick_values("y", cal_y)

    parts: List[str] = []
    parts.append(f'<svg xmlns="{SVG_NS}" width="{w}" height="{h}" '
                 f'viewBox="0 0 {w} {h}" font-family="Helvetica, Arial, sans-serif">')
    # plot area (white background + frame as real vector lines)
    parts.append(f'<rect x="{left}" y="{top}" width="{right-left}" height="{bottom-top}" '
                 f'fill="#ffffff" stroke="none"/>')
    # gridlines
    for v in xt:
        p = cal_x.to_pixel(v)
        parts.append(f'<line x1="{fmt(p)}" y1="{top}" x2="{fmt(p)}" y2="{bottom}" '
                     f'stroke="#dddddd" stroke-width="1"/>')
    for v in yt:
        p = cal_y.to_pixel(v)
        parts.append(f'<line x1="{left}" y1="{fmt(p)}" x2="{right}" y2="{fmt(p)}" '
                     f'stroke="#dddddd" stroke-width="1"/>')
    # data series (real vector paths)
    legend_items: List[Tuple[str, str]] = []
    baseline_v = cal_y.to_value(bottom)
    for s in meta.get("series", []) or []:
        name = s.get("name") or "series"
        color = s.get("color") or "#000000"
        pts = series_pts.get(name)
        if not pts:
            continue
        if chart_type == "bar":
            width_px = max(6.0, (right - left) / max(8, len(pts)) * 0.6)
            d = bar_rect(pts, width_px, cal_x, cal_y, baseline_v)
            parts.append(f'<path d="{d}" fill="{color}" stroke="none" opacity="0.85"/>')
        else:
            d = polyline_path(pts, cal_x, cal_y)
            parts.append(f'<path d="{d}" fill="none" stroke="{color}" '
                         f'stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>')
        legend_items.append((name, color))
    # axes (on top of data)
    parts.append(f'<line x1="{left}" y1="{bottom}" x2="{right}" y2="{bottom}" '
                 f'stroke="#000000" stroke-width="2"/>')
    parts.append(f'<line x1="{left}" y1="{top}" x2="{left}" y2="{bottom}" '
                 f'stroke="#000000" stroke-width="2"/>')
    # ticks + labels as editable <text>
    for v in xt:
        p = cal_x.to_pixel(v)
        parts.append(f'<line x1="{fmt(p)}" y1="{bottom}" x2="{fmt(p)}" y2="{bottom+5}" '
                     f'stroke="#000000" stroke-width="1"/>')
        parts.append(f'<text x="{fmt(p)}" y="{bottom+18}" font-size="12" fill="#000000" '
                     f'text-anchor="middle">{fmt(v)}</text>')
    for v in yt:
        p = cal_y.to_pixel(v)
        parts.append(f'<line x1="{left-5}" y1="{fmt(p)}" x2="{left}" y2="{fmt(p)}" '
                     f'stroke="#000000" stroke-width="1"/>')
        parts.append(f'<text x="{left-8}" y="{fmt(p + 4)}" font-size="12" fill="#000000" '
                     f'text-anchor="end">{fmt(v)}</text>')
    # axis titles
    parts.append(f'<text x="{(left+right)//2}" y="{h-8}" font-size="13" '
                 f'text-anchor="middle" fill="#000000">{x_name}</text>')
    parts.append(f'<text x="14" y="{(top+bottom)//2}" font-size="13" '
                 f'text-anchor="middle" fill="#000000" transform="rotate(-90 14 {(top+bottom)//2})">{y_name}</text>')
    # legend
    if legend_items:
        ly = top + 18
        for name, color in legend_items:
            parts.append(f'<line x1="{right-110}" y1="{ly-4}" x2="{right-90}" y2="{ly-4}" '
                         f'stroke="{color}" stroke-width="3"/>')
            parts.append(f'<text x="{right-85}" y="{ly}" font-size="12" fill="#000000">{name}</text>')
            ly += 18
    parts.append("</svg>")
    svg = "\n".join(parts)
    with open(out_path, "w", encoding="utf-8") as fh:
        fh.write(svg)
    return {"svg_bytes": len(svg.encode("utf-8")), "text_elements": svg.count("<text"),
            "vector_paths": svg.count("<path") + svg.count("<line")}


# --------------------------------------------------------------------------- #
# main driver
# --------------------------------------------------------------------------- #
def digitize(image_path: str, meta_path: str, outdir: str) -> Dict[str, Any]:
    if Image is None:
        return {"status": "failed", "reason": "Pillow not installed"}
    meta = load_meta(meta_path)
    img = Image.open(image_path).convert("RGB")
    frame = detect_frame(img)
    uncertainty: List[str] = []
    if frame is None:
        return {"status": "failed", "reason": "plot frame not detected",
                "meta": meta, "uncertainty": ["frame_detection_failed"]}

    cal_x = build_calibration(meta, "x", frame, img.size[0], img.size[1])
    cal_y = build_calibration(meta, "y", frame, img.size[0], img.size[1])

    chart_type = (meta.get("chart_type") or meta.get("chartType") or "line").lower()
    series_defs = meta.get("series") or []
    masks = series_masks(img, frame, series_defs)
    if not masks:
        return {"status": "failed", "reason": "no declared series colors matched in image",
                "uncertainty": ["series_color_match_failed"]}

    rows: List[str] = ["series,x,y"]
    series_pts: Dict[str, Any] = {}
    for name in masks:
        if chart_type == "bar":
            pts, n_bars = extract_bar_series(masks[name], frame, cal_x, cal_y)
            series_pts[name] = pts
            uncertainty.append(f"bars_detected:{name}={n_bars}")
        else:
            pts = extract_line_series(masks[name], frame, cal_x, cal_y)
            series_pts[name] = pts
            uncertainty.append(f"points_extracted:{name}={len(pts)}")
        for x, y in pts:
            rows.append(f"{name},{fmt(x)},{fmt(y)}")

    os.makedirs(outdir, exist_ok=True)
    csv_path = os.path.join(outdir, "data.csv")
    with open(csv_path, "w", encoding="utf-8", newline="") as fh:
        fh.write("\n".join(rows) + "\n")

    svg_info = render_svg(img, meta, frame, cal_x, cal_y, chart_type, series_pts,
                          os.path.join(outdir, "figure.svg"))

    status = "success"
    empty = [n for n, p in series_pts.items() if not p]
    if empty:
        status = "partial"
        uncertainty.append(f"series_without_points:{empty}")

    return {
        "status": status,
        "frame": frame,
        "calibration": {"x": {"kind": cal_x.kind, "pixel": [cal_x.p0, cal_x.p1],
                               "value": [cal_x.v0, cal_x.v1]},
                        "y": {"kind": cal_y.kind, "pixel": [cal_y.p0, cal_y.p1],
                               "value": [cal_y.v0, cal_y.v1]}},
        "series": {n: len(p) for n, p in series_pts.items()},
        "svg_info": svg_info,
        "uncertainty": uncertainty,
        "outputs": {"data.csv": csv_path, "figure.svg": os.path.join(outdir, "figure.svg")},
    }


def main(argv: Optional[List[str]] = None) -> int:
    argv = argv if argv is not None else sys.argv[1:]
    if len(argv) != 3:
        print("usage: digitize.py <image> <meta.json> <outdir>", file=sys.stderr)
        return 2
    report = digitize(argv[0], argv[1], argv[2])
    outdir = argv[2]
    os.makedirs(outdir, exist_ok=True)
    result = {
        "schema": "drawing05.digitize/v1",
        "skill": {"name": "curvedigitize-svg", "version": VERSION},
        "input": {"image": os.path.basename(argv[0]), "meta": os.path.basename(argv[1])},
        **report,
    }
    with open(os.path.join(outdir, "result.json"), "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)
    print(json.dumps({"status": result["status"], "series": result.get("series"),
                      "uncertainty": result.get("uncertainty", [])},
                     ensure_ascii=False))
    return 0 if result["status"] in ("success", "partial") else 2


if __name__ == "__main__":
    sys.exit(main())
