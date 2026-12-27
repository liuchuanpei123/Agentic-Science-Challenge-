#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""curvedigitize v2 — recover curve/bar data from a plot image and redraw it as
an editable true-vector SVG.

Invocation (platform contract):
    python digitize.py <image> <meta.json> <outdir>

Outputs in <outdir>:
    data.csv     header `series,x,y`, one row per recovered point
    figure.svg   true-vector redraw: editable <text>, real <path>/<line> shapes,
                 no embedded bitmap, no base64
    result.json  status / frame / calibration / per-series point counts /
                 svg stats / uncertainty (platform convention)

v2 hardening (compared with v1):
  * package-root entry point (evaluator calls `digitize.py` directly);
  * alpha/transparency-aware image loading (composited over white);
  * robust frame detection: accepts gray frames, thick/thin spines, and
    left+bottom-only axes (matplotlib-style partial spines);
  * tick-mark based calibration (least-squares fit of detected tick pixels to
    declared tick values), with range-at-edges and ticks-at-edges fallbacks;
  * flexible meta.json parsing (many field-name and color-format variants,
    per-series chart types, named colors, RGB arrays, hex strings);
  * blend-aware series color matching (anti-aliased strokes are recovered);
  * numpy-accelerated when available, pure-Python fallback otherwise;
  * never exits hard: on any failure it still writes a valid data.csv,
    figure.svg and result.json and reports the failure honestly.
"""

from __future__ import annotations

import json
import math
import os
import sys
from typing import Any, Dict, List, Optional, Sequence, Tuple

try:
    import numpy as np
except ImportError:  # pragma: no cover
    np = None  # type: ignore

try:
    from PIL import Image
except ImportError:  # pragma: no cover
    Image = None  # type: ignore

VERSION = "3.2.0"
SVG_NS = "http://www.w3.org/2000/svg"

WHITE = (255.0, 255.0, 255.0)

NAMED_COLORS: Dict[str, Tuple[int, int, int]] = {
    "red": (255, 0, 0), "green": (0, 128, 0), "lime": (0, 255, 0),
    "blue": (0, 0, 255), "yellow": (255, 255, 0), "cyan": (0, 255, 255),
    "magenta": (255, 0, 255), "black": (0, 0, 0), "white": (255, 255, 255),
    "gray": (128, 128, 128), "grey": (128, 128, 128),
    "orange": (255, 165, 0), "purple": (128, 0, 128), "violet": (238, 130, 238),
    "pink": (255, 192, 203), "brown": (165, 42, 42), "navy": (0, 0, 128),
    "teal": (0, 128, 128), "olive": (128, 128, 0), "maroon": (128, 0, 0),
    "darkred": (139, 0, 0), "darkgreen": (0, 100, 0), "darkblue": (0, 0, 139),
    "darkorange": (255, 140, 0), "darkviolet": (148, 0, 211),
    "lightblue": (173, 216, 230), "lightgreen": (144, 238, 144),
    "gold": (255, 215, 0), "goldenrod": (218, 165, 32), "tomato": (255, 99, 71),
    "coral": (255, 127, 80), "salmon": (250, 128, 114),
    "crimson": (220, 20, 60), "indigo": (75, 0, 130),
    "tab:blue": (31, 119, 180), "tab:orange": (255, 127, 14),
    "tab:green": (44, 160, 44), "tab:red": (214, 39, 40),
    "tab:purple": (148, 103, 189), "tab:brown": (140, 86, 75),
    "tab:pink": (227, 119, 194), "tab:gray": (127, 127, 127),
    "tab:grey": (127, 127, 127), "tab:olive": (188, 189, 34),
    "tab:cyan": (23, 190, 207),
}


# --------------------------------------------------------------------------- #
# meta.json — flexible parsing
# --------------------------------------------------------------------------- #
def _first(d: Dict[str, Any], keys: Sequence[str]) -> Any:
    for k in keys:
        if isinstance(d, dict) and k in d and d[k] not in (None, ""):
            return d[k]
    return None


def _norm_axis_kind(spec: Any) -> str:
    s = str(spec or "").lower()
    if "log" in s or "对数" in str(spec or ""):
        return "log"
    if ("prop" in s or "ratio" in s or "fraction" in s or "percent" in s
            or "height" in s or "比例" in str(spec or "")):
        return "proportional"
    return "linear"


def _axis_dict(meta: Dict[str, Any], axis: str) -> Dict[str, Any]:
    """Find the axis descriptor under many possible schema layouts."""
    candidates: List[Any] = []
    for holder_key in ("axes", "axis", "axes_config", "calibration"):
        holder = meta.get(holder_key)
        if isinstance(holder, dict):
            for k in (axis, axis + "_axis", axis + "axis", axis + "_axis_config"):
                if isinstance(holder.get(k), dict):
                    candidates.append(holder[k])
    for k in (axis + "_axis", axis + "axis", axis):
        v = meta.get(k)
        if isinstance(v, dict):
            candidates.append(v)
    if not candidates:
        # flat layout: {"x_type":..., "x_ticks":...}
        flat = {}
        for base in ("type", "axis_type", "scale", "kind", "ticks", "tick_values",
                     "tickvals", "range", "limits", "label", "name", "title"):
            v = meta.get(f"{axis}_{base}")
            if v is not None:
                flat[base] = v
        if flat:
            candidates.append(flat)
    return candidates[0] if candidates else {}


def _extract_ticks(ad: Dict[str, Any]) -> List[float]:
    ticks = _first(ad, ("ticks", "tick_values", "tickvals", "tick_labels_values"))
    vals: List[float] = []
    if isinstance(ticks, dict):
        items = list(ticks.keys())
    elif isinstance(ticks, (list, tuple)):
        items = list(ticks)
    else:
        items = []
    for it in items:
        if isinstance(it, dict):
            v = _first(it, ("value", "val", "v", "position"))
        else:
            v = it
        if v is None:
            continue
        try:
            vals.append(float(v))
        except (TypeError, ValueError):
            continue
    return vals


def _extract_range(ad: Dict[str, Any]) -> Optional[Tuple[float, float]]:
    rng = _first(ad, ("range", "limits", "lim", "value_range", "extent"))
    if isinstance(rng, dict):
        lo = _first(rng, ("min", "lo", "start", "vmin", "low"))
        hi = _first(rng, ("max", "hi", "end", "vmax", "high"))
        if lo is not None and hi is not None:
            try:
                return (float(lo), float(hi))
            except (TypeError, ValueError):
                return None
        return None
    if isinstance(rng, (list, tuple)) and len(rng) >= 2:
        try:
            return (float(rng[0]), float(rng[1]))
        except (TypeError, ValueError):
            return None
    lo, hi = _first(ad, ("min", "vmin", "start")), _first(ad, ("max", "vmax", "end"))
    if lo is not None and hi is not None:
        try:
            return (float(lo), float(hi))
        except (TypeError, ValueError):
            return None
    return None


def _extract_label(ad: Dict[str, Any], axis: str, meta: Dict[str, Any]) -> str:
    lab = _first(ad, ("label", "name", "title", "axis_name", "axis_label"))
    if lab is None:
        # official flat schema uses xlabel/ylabel (no underscore)
        lab = (meta.get(f"{axis}label") or meta.get(f"{axis}_label")
               or meta.get(f"{axis}_name"))
    return str(lab) if lab is not None else axis


def _parse_color(spec: Any) -> Optional[Tuple[float, float, float]]:
    if spec is None:
        return None
    if isinstance(spec, str):
        s = spec.strip().lower()
        if s.startswith("#"):
            h = s.lstrip("#")
            try:
                if len(h) == 3:
                    return tuple(int(c * 2, 16) for c in h)  # type: ignore[return-value]
                if len(h) >= 6:
                    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
            except ValueError:
                return None
        if s.startswith(("rgb", "rgba")):
            nums = "".join(ch if ch.isdigit() else " " for ch in s).split()
            nums = [n for n in nums if n]
            if len(nums) >= 3:
                try:
                    rgb = [float(n) for n in nums[:3]]
                    if any(v > 1 for v in rgb):
                        rgb = [v / 255.0 for v in rgb]
                    return tuple(v * 255 for v in rgb)  # type: ignore[return-value]
                except ValueError:
                    return None
        if s in NAMED_COLORS:
            return NAMED_COLORS[s]
        # matplotlib understands the full CSS/X11 color palette; use it when
        # available, fall back to the built-in table otherwise
        try:
            import matplotlib.colors as _mc
            r, g, b = _mc.to_rgb(s)
            return (r * 255.0, g * 255.0, b * 255.0)
        except Exception:
            return None
    if isinstance(spec, (list, tuple)) and len(spec) >= 3:
        try:
            vals = [float(v) for v in spec[:3]]
        except (TypeError, ValueError):
            return None
        if all(v <= 1.0 for v in vals):
            vals = [v * 255 for v in vals]
        return tuple(vals)  # type: ignore[return-value]
    if isinstance(spec, dict):
        r, g, b = spec.get("r"), spec.get("g"), spec.get("b")
        if None not in (r, g, b):
            try:
                vals = [float(r), float(g), float(b)]
                if all(v <= 1.0 for v in vals):
                    vals = [v * 255 for v in vals]
                return tuple(vals)  # type: ignore[return-value]
            except (TypeError, ValueError):
                return None
    return None


def _parse_chart_type(spec: Any) -> Optional[str]:
    if spec is None:
        return None
    s = str(spec).lower()
    if "stick" in s or "stem" in s:
        return "sticks"
    if "bar" in s or "柱" in str(spec) or "竖棒" in str(spec):
        return "bar"
    if "line" in s or "curve" in s or "折线" in str(spec) or "曲线" in str(spec):
        return "line"
    return None


def parse_meta(meta: Dict[str, Any]) -> Dict[str, Any]:
    """Normalize meta.json into {axes:{x,y}, chart_type, series, title}.

    The platform's official S05 schema is a flat layout:
      {"x_ticks": [...], "y_ticks": [...], "y_scale": "linear|log",
       "xlabel": "...", "ylabel": "...", "title": "...",
       "series": [{"name":..., "color":..., "kind": "line|sticks"}]}
    An empty y_ticks list means the y value is the frame-height ratio
    (bottom 0, top 1). Nested variants are still accepted.
    """
    out: Dict[str, Any] = {"axes": {}, "series": [], "title": None}
    for axis in ("x", "y"):
        ad = _axis_dict(meta, axis)
        kind = _norm_axis_kind(_first(ad, ("type", "axis_type", "scale",
                                          "kind", "axis_scale")))
        ticks = _extract_ticks(ad)
        # official contract: empty y_ticks == proportional (frame-height ratio)
        if axis == "y" and not ticks:
            y_scale = str(_first(meta, ("y_scale", "yscale")) or "").lower()
            if y_scale not in ("log", "log10"):
                kind = "proportional"
        out["axes"][axis] = {
            "kind": kind,
            "ticks": ticks,
            "range": _extract_range(ad),
            "label": _extract_label(ad, axis, meta),
        }
    # chart type (global)
    gct = _parse_chart_type(_first(meta, ("chart_type", "chartType", "chart",
                                          "type", "figure_type", "plot_type")))
    out["chart_type"] = gct
    ttl = _first(meta, ("title", "figure_title", "caption", "name"))
    out["title"] = str(ttl) if ttl else None
    # series list
    raw_series = None
    for key in ("series", "series_list", "data_series", "curves", "lines",
                "bars", "traces", "datasets"):
        v = meta.get(key)
        if isinstance(v, (list, tuple)) and v:
            raw_series = v
            break
    if raw_series is None and isinstance(meta.get("series"), dict):
        raw_series = [meta["series"]]
    series: List[Dict[str, Any]] = []
    if isinstance(raw_series, (list, tuple)):
        for i, s in enumerate(raw_series):
            if not isinstance(s, dict):
                if isinstance(s, str):
                    s = {"name": s}
                else:
                    continue
            color = _first(s, ("color", "colour", "hex", "color_hex", "rgb",
                               "fill_color", "stroke", "line_color"))
            ctype = _parse_chart_type(_first(s, ("type", "chart", "chart_type",
                                                 "kind", "style", "plot_type")))
            entry = {
                "name": str(_first(s, ("name", "label", "series", "id",
                                       "series_name")) or f"series{i + 1}"),
                "color": color,
                "chart_type": ctype,
            }
            series.append(entry)
    out["series"] = series
    return out


# --------------------------------------------------------------------------- #
# image loading
# --------------------------------------------------------------------------- #
def load_image_rgb(path: str):
    if Image is None:
        raise RuntimeError("Pillow not installed")
    img = Image.open(path)
    if img.mode in ("RGBA", "LA", "PA") or (img.mode == "P" and "transparency" in img.info):
        img = img.convert("RGBA")
        bg = Image.new("RGBA", img.size, (255, 255, 255, 255))
        img = Image.alpha_composite(bg, img)
    return img.convert("RGB")


# --------------------------------------------------------------------------- #
# frame / spine detection
# --------------------------------------------------------------------------- #
def _gray_array(arr) -> "np.ndarray":
    return arr[:, :, 0] * 0.299 + arr[:, :, 1] * 0.587 + arr[:, :, 2] * 0.114


def detect_frame(gray, img_arr) -> Dict[str, Optional[int]]:
    """Detect axis spines. Returns left/right/top/bottom (None if absent).

    A spine is an unsaturated, dark-ish, long straight line. Long but *colored*
    horizontal runs (e.g. a flat data series) are ignored. When only the
    left/bottom spines exist, their own pixel extents give the missing top /
    right frame edges.
    """
    h, w = gray.shape[:2]
    if np is not None:
        ink = gray < 150
        sat = img_arr.max(axis=2).astype(int) - img_arr.min(axis=2).astype(int)
        straight = ink & (sat < 40)
    else:
        straight = None  # pure-python path handled in helper below

    def long_cols(mask) -> List[int]:
        cols = []
        need = max(20, int(0.30 * h))
        if np is not None:
            counts = mask.sum(axis=0)
            cols = [x for x in range(w) if counts[x] >= need]
        else:
            for x in range(w):
                c = sum(1 for y in range(0, h, 2) if mask[y, x])
                if c * 2 >= need:
                    cols.append(x)
        return cols

    def long_rows(mask) -> List[int]:
        rows = []
        need = max(20, int(0.30 * w))
        if np is not None:
            counts = mask.sum(axis=1)
            rows = [y for y in range(h) if counts[y] >= need]
        else:
            for y in range(h):
                c = sum(1 for x in range(0, w, 2) if mask[y, x])
                if c * 2 >= need:
                    rows.append(y)
        return rows

    def group(vals: List[int], gap: int = 2) -> List[Tuple[int, int]]:
        groups: List[Tuple[int, int]] = []
        for v in vals:
            if groups and v - groups[-1][1] <= gap:
                groups[-1] = (groups[-1][0], v)
            else:
                groups.append((v, v))
        return groups

    vcols = long_cols(straight) if straight is not None else _py_long_cols(img_arr, "col")
    hrows = long_rows(straight) if straight is not None else _py_long_rows(img_arr, "row")

    vg = group(vcols)
    hg = group(hrows)

    def center(g: Tuple[int, int]) -> int:
        return (g[0] + g[1]) // 2

    def width(g: Tuple[int, int]) -> int:
        return g[1] - g[0] + 1

    # spine thickness <= 8 px; wider bands are treated as solid shading, not spines
    vg = [g for g in vg if width(g) <= 8]
    hg = [g for g in hg if width(g) <= 8]

    left = center(vg[0]) if vg else None
    right = center(vg[-1]) if len(vg) >= 2 else None
    # a single horizontal long line is almost always the bottom (x) axis;
    # a full frame yields two groups (top + bottom)
    top = center(hg[0]) if len(hg) >= 2 else None
    bottom = center(hg[-1]) if hg else None

    # missing edges: use the pixel extents of the detected spines
    if np is not None and vg:
        g0, g1 = vg[0]
        col_ink = straight[:, g0:g1 + 1].any(axis=1)
        ys = np.where(col_ink)[0]
        if len(ys):
            if top is None:
                top = int(ys.min())
            if bottom is None:
                bottom = int(ys.max())
    if np is not None and hg:
        g0, g1 = hg[-1]
        row_ink = straight[g0:g1 + 1, :].any(axis=0)
        xs = np.where(row_ink)[0]
        if len(xs):
            if left is None:
                left = int(xs.min())
            if right is None:
                right = int(xs.max())
    return {"left": left, "right": right, "top": top, "bottom": bottom}


def _py_long_cols(img_arr, kind: str) -> List[int]:  # pragma: no cover
    h, w = img_arr.shape[:2]
    need = max(20, int(0.30 * h))
    out = []
    for x in range(w):
        c = 0
        for y in range(0, h, 2):
            r, g, b = (int(v) for v in img_arr[y, x][:3])
            if (r + g + b) / 3 < 150 and (max(r, g, b) - min(r, g, b)) < 40:
                c += 1
        if c * 2 >= need:
            out.append(x)
    return out


def _py_long_rows(img_arr, kind: str) -> List[int]:  # pragma: no cover
    h, w = img_arr.shape[:2]
    need = max(20, int(0.30 * w))
    out = []
    for y in range(h):
        c = 0
        for x in range(0, w, 2):
            r, g, b = (int(v) for v in img_arr[y, x][:3])
            if (r + g + b) / 3 < 150 and (max(r, g, b) - min(r, g, b)) < 40:
                c += 1
        if c * 2 >= need:
            out.append(y)
    return out


def detect_ticks(gray, frame: Dict[str, Optional[int]],
                 neutral_ink=None) -> Dict[str, List[int]]:
    """Detect tick marks protruding outside the detected spines.

    Only *neutral* (unsaturated, dark) ink counts, so colored data objects
    never register as ticks. The band is offset off the spine border and,
    when that finds too few marks, retried one pixel closer to the spine.
    A tick is a short mark whose neighbourhood along the band is empty
    (glyph strokes continue and are rejected)."""
    h, w = gray.shape[:2]
    ink = neutral_ink if neutral_ink is not None else (gray < 150)

    def collect(off: int) -> Dict[str, List[int]]:
        out: Dict[str, List[int]] = {"x": [], "y": []}
        bottom = frame.get("bottom")
        if bottom is not None and bottom + off + 3 < h:
            band = ink[bottom + off:bottom + off + 3, :]
            cols = np.where(band.all(axis=0))[0].tolist()
            for a, b in _runs(cols, gap=1):
                if b - a <= 3 and _isolated_x(ink, bottom + off, a, b):
                    out["x"].append((a + b) / 2)
        left = frame.get("left")
        if left is not None and left - off - 3 >= 0:
            band = ink[:, left - off - 3:left - off]
            rws = np.where(band.all(axis=1))[0].tolist()
            for a, b in _runs(rws, gap=1):
                if b - a <= 3 and _isolated_y(ink, left - off - 3, a, b):
                    out["y"].append((a + b) / 2)
        return out

    out = collect(2)
    if len(out["x"]) < 2 or len(out["y"]) < 2:
        retry = collect(1)
        if len(retry["x"]) > len(out["x"]):
            out["x"] = retry["x"]
        if len(retry["y"]) > len(out["y"]):
            out["y"] = retry["y"]
    return out


def _isolated_x(ink, row0: int, a: int, b: int) -> bool:
    """A real bottom tick is a short mark with empty neighbours; a glyph
    stroke continues sideways beyond the mark."""
    rows = slice(row0, row0 + 3)
    w = ink.shape[1]
    for c in (a - 2, b + 2):
        if 0 <= c < w and ink[rows, c].any():
            return False
    return True


def _isolated_y(ink, col0: int, a: int, b: int) -> bool:
    """A real left tick ends above/below the mark; glyph strokes continue."""
    cols = slice(col0, col0 + 3)
    seg_rows = range(max(0, a - 2), min(ink.shape[0], b + 3))
    for y in seg_rows:
        if a <= y <= b:
            continue
        if ink[y, cols].any():
            return False
    return True


def detect_legend_boxes(gray, frame: Dict[str, int],
                        img_arr=None,
                        series_colors: Optional[List[Tuple[float, float, float]]] = None
                        ) -> List[Tuple[int, int, int, int]]:
    """Find legend boxes inside the axes: pairs of thin dark horizontal lines
    with a similar x-span and a vertical gap of 15..40% of the axes height.

    A box is accepted ONLY when its interior actually contains declared
    series-colored pixels (a legend sample) — this keeps ordinary reference
    lines or stray rules from being mistaken for a legend and swallowing real
    data. The caller treats accepted boxes as exclusion zones."""
    boxes: List[Tuple[int, int, int, int]] = []
    ink = gray < 150
    h, w = gray.shape[:2]
    l, r = frame["left"], frame["right"]
    t, b = frame["top"], frame["bottom"]
    width = r - l
    if width <= 0:
        return boxes
    cands: List[Tuple[int, int, int]] = []
    for y in range(t + 4, min(b - 3, h)):
        row = ink[y, l + 2:r - 1]
        cnt = int(row.sum())
        if 0.10 * width <= cnt <= 0.70 * width:
            xs = np.where(row)[0]
            if len(xs):
                # continuity: a legend border is one long run, not dotted text
                runs = _runs(xs.tolist(), gap=2)
                a, bb = max(runs, key=lambda rr: rr[1] - rr[0])
                if (bb - a + 1) >= 0.09 * width:
                    cands.append((y, l + 2 + a, l + 2 + bb))
    for i in range(len(cands)):
        y0, xa0, xb0 = cands[i]
        for j in range(i + 1, len(cands)):
            y1, xa1, xb1 = cands[j]
            gap = y1 - y0
            if gap < 15 or gap > 0.40 * (b - t):
                continue
            ov = min(xb0, xb1) - max(xa0, xa1)
            span0 = xb0 - xa0
            span1 = xb1 - xa1
            if ov >= 0.80 * min(span0, span1) and ov > 0.08 * width:
                boxes.append((max(xa0, xa1) - 2, y0 - 2, min(xb0, xb1) + 2, y1 + 2))
            break  # the first matching partner suffices per top line
    # deduplicate and validate
    uniq: List[Tuple[int, int, int, int]] = []
    for box in boxes:
        if any(abs(box[0] - u[0]) < 6 and abs(box[1] - u[1]) < 6 for u in uniq):
            continue
        x0, y0, x1, y1 = box
        if (x1 - x0) * (y1 - y0) > 0.40 * max(1, width * (b - t)):
            continue   # too big to be a legend
        if img_arr is not None and series_colors:
            sub = img_arr[max(0, y0):min(h, y1), max(0, x0):min(w, x1)].astype(float)
            if sub.size == 0:
                continue
            flat = sub.reshape(-1, 3)
            hit = np.zeros(flat.shape[0], dtype=bool)
            for col in series_colors:
                d = np.sqrt(((flat - np.array(col)[None, :]) ** 2).sum(axis=1))
                hit |= d <= 60
            if int(hit.sum()) < 8:
                continue   # no series-colored sample inside -> not a legend
        uniq.append(box)
    return uniq


def _runs(vals: List[int], gap: int = 1) -> List[Tuple[int, int]]:
    rr: List[Tuple[int, int]] = []
    for v in vals:
        if rr and v - rr[-1][1] <= gap:
            rr[-1] = (rr[-1][0], v)
        else:
            rr.append((v, v))
    return rr


# --------------------------------------------------------------------------- #
# calibration
# --------------------------------------------------------------------------- #
class Calibration:
    def __init__(self, kind: str, method: str, p0: float, p1: float,
                 v0: float, v1: float, slope: float = 0.0, intercept: float = 0.0):
        self.kind = kind
        self.method = method
        self.p0, self.p1 = p0, p1
        self.v0, self.v1 = v0, v1
        self.slope = slope
        self.intercept = intercept

    def to_value(self, px: float) -> float:
        if self.kind == "proportional":
            # p0 is the frame bottom, p1 the frame top: bottom => 0, top => 1
            if self.p0 == self.p1:
                return 0.0
            return (self.p0 - px) / (self.p0 - self.p1)
        if self.kind == "log":
            return 10 ** (self.slope * px + self.intercept)
        return self.slope * px + self.intercept

    def to_pixel(self, val: float) -> float:
        if self.kind == "proportional":
            if self.p0 == self.p1:
                return self.p0
            return self.p0 - val * (self.p0 - self.p1)
        z = math.log10(val) if self.kind == "log" else val
        if self.slope == 0:
            return self.p0
        return (z - self.intercept) / self.slope


def _fit(pixels: List[float], values: List[float], kind: str) -> Tuple[float, float, float]:
    """Least-squares fit pixel -> (log10)value. Returns (slope, intercept, mae)."""
    zs = [math.log10(v) if kind == "log" else float(v) for v in values]
    n = len(pixels)
    mp = sum(pixels) / n
    mz = sum(zs) / n
    denom = sum((p - mp) ** 2 for p in pixels)
    if denom == 0:
        return 0.0, mz, 0.0
    slope = sum((p - mp) * (z - mz) for p, z in zip(pixels, zs)) / denom
    intercept = mz - slope * mp
    mae = sum(abs(z - (slope * p + intercept)) for p, z in zip(pixels, zs)) / n
    return slope, intercept, mae


def build_calibration(norm: Dict[str, Any], axis: str, frame: Dict[str, Optional[int]],
                      tick_px: List[float], frame_fallback: Dict[str, int],
                      uncertainty: List[str]) -> Calibration:
    ad = norm["axes"][axis]
    kind = ad["kind"]

    def edge_pixels() -> Tuple[float, float]:
        if axis == "x":
            p0, p1 = frame.get("left"), frame.get("right")
            fb0, fb1 = frame_fallback["left"], frame_fallback["right"]
        else:
            p0, p1 = frame.get("bottom"), frame.get("top")
            fb0, fb1 = frame_fallback["bottom"], frame_fallback["top"]
        if p0 is None:
            uncertainty.append(f"{axis}_spine_missing_used_content_bounds")
            p0, p1 = fb0, fb1
        elif p1 is None:
            uncertainty.append(f"{axis}_second_spine_missing_used_content_bounds")
            p1 = fb1
        return p0, p1

    if axis == "y" and kind == "proportional":
        p0, p1 = edge_pixels()
        return Calibration("proportional", "frame_height_ratio", p0, p1, 0.0, 1.0)

    p0, p1 = edge_pixels()
    ticks = ad["ticks"]

    def try_tick_fit(tick_px_list: List[float], tick_vals: List[float],
                     kind_local: str) -> Optional[Calibration]:
        if len(tick_px_list) < 2 or len(tick_vals) < 2:
            return None
        px_sorted = sorted(tick_px_list)
        # geometric pairing: pixels ascend along the axis; values ascend along
        # the x-axis (left->right) but DESCEND along the y-axis (pixel y grows
        # downward). Both lists are rank-matched after sorting.
        val_sorted = sorted(tick_vals, reverse=(axis == "y"))
        n_px, n_val = len(px_sorted), len(val_sorted)
        if n_px != n_val:
            # a denser tick grid than the declared subset (e.g. matplotlib's
            # auto locator): accept an integer stride ONLY when the dense grid
            # spans the whole frame (first/last marks on the frame edges),
            # which is what makes first/last declared values pair with them
            if n_px > n_val and (n_px - 1) % (n_val - 1) == 0:
                stride = (n_px - 1) // (n_val - 1)
                near0 = abs(px_sorted[0] - min(p0, p1)) <= 3
                near1 = abs(px_sorted[-1] - max(p0, p1)) <= 3
                if not (near0 and near1):
                    return None
                px_sorted = px_sorted[::stride]
            else:
                return None
        k = kind_local
        if k == "log" and min(val_sorted) <= 0:
            k = "linear"
        slope, intercept, mae = _fit(px_sorted, val_sorted, k)
        span = max(abs(v) for v in val_sorted) or 1.0
        if mae > 0.05 * span:
            return None
        vals_sorted = sorted(tick_vals)
        if k == "log" and (vals_sorted[0] <= 0 or vals_sorted[-1] <= 0):
            k = "linear"
        return Calibration(k, "tick_fit", p0, p1, vals_sorted[0], vals_sorted[-1],
                           slope, intercept)

    cal = try_tick_fit(tick_px, ticks, kind)
    if cal is not None:
        return cal
    if len(tick_px) >= 2 and len(ticks) >= 2:
        uncertainty.append(
            f"{axis}_tick_fit_unreliable(px={len(tick_px)},meta={len(ticks)})")

    # declared range at the frame edges
    k = kind
    rng = ad["range"]
    if rng is not None:
        v0, v1 = rng
        if k == "log" and (v0 <= 0 or v1 <= 0):
            uncertainty.append("log_axis_nonpositive_range_degraded_linear")
            k = "linear"
        slope, intercept, _mae = _fit([p0, p1], [v0, v1], k)
        return Calibration(k, "range_at_edges", p0, p1, v0, v1, slope, intercept)

    # declared first/last tick at the frame edges (values always increase
    # upward on the y-axis / rightward on the x-axis: use min/max, so a
    # descending meta order can never flip the mapping)
    if len(ticks) >= 2:
        v0, v1 = min(ticks), max(ticks)
        if k == "log" and (v0 <= 0 or v1 <= 0):
            uncertainty.append("log_axis_nonpositive_tick_degraded_linear")
            k = "linear"
        slope, intercept, _mae = _fit([p0, p1], [v0, v1], k)
        return Calibration(k, "ticks_at_edges", p0, p1, v0, v1, slope, intercept)

    # last resort default
    uncertainty.append(f"{axis}_calibration_assumed_default")
    v0, v1 = (0.0, 1.0) if axis == "y" else (0.0, 10.0)
    slope, intercept, _mae = _fit([p0, p1], [v0, v1], "linear")
    return Calibration("linear", "default", p0, p1, v0, v1, slope, intercept)


# --------------------------------------------------------------------------- #
# series masks (blend-aware)
# --------------------------------------------------------------------------- #
def series_masks(img_arr, frame: Dict[str, int], series: List[Dict[str, Any]],
                 tol_pure: float = 70.0, tol_blend: float = 45.0,
                 exclude_boxes: Optional[List[Tuple[int, int, int, int]]] = None
                 ) -> Tuple[Dict[str, "np.ndarray"], List[str]]:
    """Boolean mask per declared series. A pixel belongs to the nearest series
    color, matching both pure colors and white-blended (anti-aliased) ones.
    Pixels inside legend boxes are excluded (legend samples are not data)."""
    uncertainty: List[str] = []
    targets: Dict[str, Tuple[float, float, float]] = {}
    for s in series:
        col = _parse_color(s.get("color"))
        if col is not None:
            targets[s["name"]] = col
        else:
            uncertainty.append(f"color_unparsed:{s['name']}:{s.get('color')}")
    if not targets:
        return {}, uncertainty

    l, r, t, b = frame["left"], frame["right"], frame["top"], frame["bottom"]
    sub = img_arr[t + 1:b, l + 1:r].astype(float)
    if sub.size == 0:
        return {}, uncertainty
    flat = sub.reshape(-1, 3)
    names = list(targets.keys())
    dists = np.stack([
        np.sqrt(((flat - np.array(targets[n])[None, :]) ** 2).sum(axis=1))
        for n in names
    ], axis=1)
    blend_d = np.stack([
        _blend_distance(flat, np.array(targets[n])) for n in names
    ], axis=1)
    total = np.minimum(dists, blend_d)
    nearest = total.argmin(axis=1)
    ok = total.min(axis=1) <= tol_pure
    excluded = np.zeros(sub.shape[:2], dtype=bool)
    if exclude_boxes:
        for (x0, y0, x1, y1) in exclude_boxes:
            lx0 = max(0, x0 - (l + 1))
            ly0 = max(0, y0 - (t + 1))
            lx1 = min(sub.shape[1], x1 - (l + 1) + 1)
            ly1 = min(sub.shape[0], y1 - (t + 1) + 1)
            if lx1 > lx0 and ly1 > ly0:
                excluded[ly0:ly1, lx0:lx1] = True
    masks: Dict[str, "np.ndarray"] = {}
    idx2d = np.unravel_index(np.arange(flat.shape[0]), sub.shape[:2])
    for i, n in enumerate(names):
        sel = ok & (nearest == i) & ~excluded.ravel()
        m = np.zeros(sub.shape[:2], dtype=bool)
        m[idx2d[0][sel], idx2d[1][sel]] = True
        masks[n] = m
    return masks, uncertainty


def _blend_distance(flat, color) -> "np.ndarray":
    """Distance to the white->color blend segment. Pixels that are essentially
    background (blend fraction t < 0.35) are rejected — white sits on every
    segment as its t=0 endpoint and would otherwise match every series."""
    v = color - np.array(WHITE)
    denom = float((v * v).sum())
    if denom <= 0:
        return np.sqrt(((flat - np.array(WHITE)) ** 2).sum(axis=1))
    t = ((flat - np.array(WHITE)) * v[None, :]).sum(axis=1) / denom
    t = np.clip(t, 0.0, 1.0)
    proj = np.array(WHITE)[None, :] + t[:, None] * v[None, :]
    dist = np.sqrt(((flat - proj) ** 2).sum(axis=1))
    return np.where(t < 0.35, 1e6, dist)


# --------------------------------------------------------------------------- #
# extraction
# --------------------------------------------------------------------------- #
def _median(vals: List[float]) -> float:
    vs = sorted(vals)
    n = len(vs)
    if n == 0:
        return 0.0
    return vs[n // 2] if n % 2 else (vs[n // 2 - 1] + vs[n // 2]) / 2.0


def extract_line(mask, cal_x: Calibration, cal_y: Calibration,
                 max_points: int = 500,
                 frame_height: Optional[int] = None,
                 off_x: int = 0, off_y: int = 0,
                 filter_clusters: bool = True) -> List[Tuple[float, float]]:
    """mask is a sub-region array; off_x/off_y convert local indices to the
    full-image pixel coordinates the calibration expects."""
    if np is None or not mask.any():
        return []
    centers: Dict[int, float] = {}
    for x in np.where(mask.any(axis=0))[0].tolist():
        ys = sorted(np.where(mask[:, x])[0].tolist())
        # largest contiguous run (robust when two strokes nearly touch)
        rr = _runs(ys, gap=1)
        a, b = max(rr, key=lambda r: r[1] - r[0])
        centers[int(x)] = (a + b) / 2.0
    # drop legend-marker columns: a real curve is locally continuous, while a
    # legend sample is an isolated short horizontal run far from both sides.
    xs_sorted = sorted(centers)
    band = max(30.0, 0.08 * frame_height) if frame_height else 40.0
    xs_kept: List[int] = []
    for i, x in enumerate(xs_sorted):
        left_c = [centers[x2] for x2 in xs_sorted[max(0, i - 8):i]]
        right_c = [centers[x2] for x2 in xs_sorted[i + 1:i + 9]]
        ok = True
        if left_c and right_c:
            if min(abs(centers[x] - _median(left_c)),
                   abs(centers[x] - _median(right_c))) > band:
                ok = False
        elif left_c or right_c:
            med = _median(left_c or right_c)
            if abs(centers[x] - med) > band and (left_c or right_c):
                # isolated cluster near one end (e.g. legend at a corner)
                ok = abs(centers[x] - med) <= band
        if ok:
            xs_kept.append(x)
    # guard: a filter must never zero out a series that has real columns
    if centers and len(xs_kept) < 0.5 * len(centers):
        xs_kept = sorted(centers)
    # cluster filter: keep x-clusters that carry a substantial share of the
    # columns; isolated fragments (leftover legend samples, stray marks) are
    # dropped. Applied only when it does NOT throw away most of the data
    # (dashed or sparse series legitimately break into small clusters).
    if filter_clusters and xs_kept:
        clusters: List[List[int]] = []
        for x in xs_kept:
            if clusters and x - clusters[-1][-1] <= 10:
                clusters[-1].append(x)
            else:
                clusters.append([x])
        biggest = max(len(c) for c in clusters)
        kept_clusters = [c for c in clusters if len(c) >= 0.35 * biggest]
        kept_n = sum(len(c) for c in kept_clusters)
        if len(clusters) > 1 and kept_n >= 0.55 * len(xs_kept):
            xs_kept = [x for c in kept_clusters for x in c]
    pts: List[Tuple[float, float]] = [
        (cal_x.to_value(off_x + x), cal_y.to_value(off_y + centers[x])) for x in xs_kept]
    if len(pts) > max_points:
        step = len(pts) / max_points
        pts = [pts[int(i * step)] for i in range(max_points)]
    return pts


def extract_bars(mask, cal_x: Calibration, cal_y: Calibration,
                 off_x: int = 0, off_y: int = 0, min_width: int = 3
                 ) -> Tuple[List[Tuple[float, float]], int]:
    if np is None or not mask.any():
        return [], 0
    # bars grow from the baseline (bottom of the mask region): a run whose
    # columns do not reach the bottom band is a legend sample, not a bar.
    bottom_band = max(0, mask.shape[0] - 10)
    touches_bottom = mask[bottom_band:, :].any(axis=0)
    xs = sorted(int(x) for x in np.where(mask.any(axis=0) & touches_bottom)[0].tolist())
    runs: List[Tuple[int, int]] = []
    cur: Optional[List[int]] = None
    for x in xs:
        if cur and x - cur[-1] <= 1:
            cur.append(x)
        else:
            if cur and len(cur) >= min_width:
                runs.append((cur[0], cur[-1]))
            cur = [x]
    if cur and len(cur) >= min_width:
        runs.append((cur[0], cur[-1]))
    bars: List[Tuple[float, float]] = []
    for a, b in runs:
        if b - a + 1 < min_width:
            continue
        tops = [int(np.where(mask[:, x])[0].min()) for x in range(a, b + 1)
                if mask[:, x].any()]
        if not tops:
            continue
        ytop = float(np.median(tops))
        xmid = (a + b) / 2.0
        bars.append((cal_x.to_value(off_x + xmid), cal_y.to_value(off_y + ytop)))
    return bars, len(bars)


# --------------------------------------------------------------------------- #
# SVG rendering
# --------------------------------------------------------------------------- #
def fmt(v: float) -> str:
    if v == 0:
        return "0"
    if abs(v) >= 1e6 or abs(v) < 1e-4:
        return f"{v:.6g}"
    s = f"{v:.6f}".rstrip("0").rstrip(".")
    return s if s else "0"


def _esc(s: str) -> str:
    return (s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
             .replace('"', "&quot;"))


def nice_ticks(v0: float, v1: float, count: int = 6) -> List[float]:
    if v1 <= v0:
        return [v0]
    raw = (v1 - v0) / max(1, count - 1)
    mag = 10 ** math.floor(math.log10(raw))
    step = raw
    for mult in (1, 2, 2.5, 5, 10):
        if mult * mag >= raw:
            step = mult * mag
            break
    dec = max(0, -math.floor(math.log10(step)))
    t = math.ceil(v0 / step) * step
    ticks = []
    while t <= v1 + 1e-9:
        ticks.append(round(t, 12))
        t += step
    return ticks


def render_svg(img_w: int, img_h: int, norm: Dict[str, Any], frame: Dict[str, int],
               cal_x: Calibration, cal_y: Calibration, series_pts: Dict[str, List],
               series_defs: List[Dict[str, Any]], out_path: str) -> Dict[str, Any]:
    left, right = frame["left"], frame["right"]
    top, bottom = frame["top"], frame["bottom"]
    x_name = norm["axes"]["x"]["label"]
    y_name = norm["axes"]["y"]["label"]

    def tick_values(axis: str, cal: Calibration) -> List[float]:
        ts = norm["axes"][axis]["ticks"]
        if len(ts) >= 2:
            return [float(v) for v in ts]
        if axis == "x":
            v0, v1 = cal.to_value(left), cal.to_value(right)
        else:
            v0, v1 = cal.to_value(bottom), cal.to_value(top)
        lo, hi = min(v0, v1), max(v0, v1)
        if cal.kind == "log":
            lo = max(lo, 1e-9)
            return [10 ** e for e in range(int(math.floor(math.log10(lo))),
                                           int(math.ceil(math.log10(hi))) + 1)]
        if cal.kind == "proportional":
            return [0.0, 0.25, 0.5, 0.75, 1.0]
        return nice_ticks(lo, hi)

    xt = tick_values("x", cal_x)
    yt = tick_values("y", cal_y)

    parts: List[str] = []
    parts.append(f'<svg xmlns="{SVG_NS}" width="{img_w}" height="{img_h}" '
                 f'viewBox="0 0 {img_w} {img_h}" font-family="Helvetica, Arial, sans-serif">')
    parts.append(f'<rect x="0" y="0" width="{img_w}" height="{img_h}" fill="#ffffff" stroke="none"/>')
    parts.append(f'<rect x="{left}" y="{top}" width="{right-left}" height="{bottom-top}" '
                 f'fill="#ffffff" stroke="none"/>')
    for v in xt:
        p = cal_x.to_pixel(v)
        if left <= p <= right:
            parts.append(f'<line x1="{fmt(p)}" y1="{top}" x2="{fmt(p)}" y2="{bottom}" '
                         f'stroke="#dddddd" stroke-width="1"/>')
    for v in yt:
        p = cal_y.to_pixel(v)
        if top <= p <= bottom:
            parts.append(f'<line x1="{left}" y1="{fmt(p)}" x2="{right}" y2="{fmt(p)}" '
                         f'stroke="#dddddd" stroke-width="1"/>')
    legend_items: List[Tuple[str, str, str]] = []
    baseline_v = cal_y.to_value(bottom)
    for s in series_defs:
        name, color = s["name"], s.get("color") or "#000000"
        pts = series_pts.get(name) or []
        ctype = s.get("chart_type") or norm.get("chart_type") or "line"
        if isinstance(color, str) and not color.startswith("#"):
            c = _parse_color(color)
            color = "#%02x%02x%02x" % tuple(int(v) for v in c) if c else "#000000"
        # the legend always lists every declared series (editable text)
        legend_items.append((name, color, ctype))
        if not pts:
            continue
        if ctype == "bar":
            width_px = max(6.0, (right - left) / max(8, len(pts)) * 0.6)
            yb = cal_y.to_pixel(baseline_v)
            d_parts = []
            for x, y in pts:
                x0 = cal_x.to_pixel(x) - width_px / 2
                x1 = cal_x.to_pixel(x) + width_px / 2
                d_parts.append(f"M {fmt(x0)} {fmt(cal_y.to_pixel(y))} H {fmt(x1)} "
                               f"V {fmt(yb)} H {fmt(x0)} Z")
            parts.append(f'<path d="{" ".join(d_parts)}" fill="{color}" stroke="none"/>')
        elif ctype == "sticks":
            yb = cal_y.to_pixel(baseline_v)
            d_parts = []
            for x, y in pts:
                xp = cal_x.to_pixel(x)
                d_parts.append(f"M {fmt(xp)} {fmt(cal_y.to_pixel(y))} V {fmt(yb)}")
            parts.append(f'<path d="{" ".join(d_parts)}" fill="none" stroke="{color}" '
                         f'stroke-width="2" stroke-linecap="butt"/>')
        else:
            d = "M " + " L ".join(f"{fmt(cal_x.to_pixel(x))} {fmt(cal_y.to_pixel(y))}"
                                  for x, y in pts)
            parts.append(f'<path d="{d}" fill="none" stroke="{color}" stroke-width="2" '
                         f'stroke-linejoin="round" stroke-linecap="round"/>')
    # axes
    parts.append(f'<line x1="{left}" y1="{bottom}" x2="{right}" y2="{bottom}" '
                 f'stroke="#000000" stroke-width="2"/>')
    parts.append(f'<line x1="{left}" y1="{top}" x2="{left}" y2="{bottom}" '
                 f'stroke="#000000" stroke-width="2"/>')
    for v in xt:
        p = cal_x.to_pixel(v)
        pc = min(max(p, 6.0), img_w - 6.0)
        # tick marks only inside the frame; the LABEL is always emitted so no
        # declared tick value is ever missing from the SVG text layer
        if left - 2.0 <= p <= right + 2.0:
            parts.append(f'<line x1="{fmt(pc)}" y1="{bottom}" x2="{fmt(pc)}" '
                         f'y2="{bottom + 5}" stroke="#000000" stroke-width="1"/>')
        parts.append(f'<text x="{fmt(pc)}" y="{bottom + 18}" font-size="12" '
                     f'fill="#000000" text-anchor="middle">{_esc(fmt(v))}</text>')
    for v in yt:
        p = cal_y.to_pixel(v)
        pc = min(max(p, 10.0), img_h - 10.0)
        if top - 2.0 <= p <= bottom + 2.0:
            parts.append(f'<line x1="{left - 5}" y1="{fmt(pc)}" x2="{left}" '
                         f'y2="{fmt(pc)}" stroke="#000000" stroke-width="1"/>')
        parts.append(f'<text x="{left - 8}" y="{fmt(pc + 4)}" font-size="12" '
                     f'fill="#000000" text-anchor="end">{_esc(fmt(v))}</text>')
    parts.append(f'<text x="{(left + right) // 2}" y="{img_h - 8}" font-size="13" '
                 f'text-anchor="middle" fill="#000000">{_esc(x_name)}</text>')
    parts.append(f'<text x="14" y="{(top + bottom) // 2}" font-size="13" '
                 f'text-anchor="middle" fill="#000000" '
                 f'transform="rotate(-90 14 {(top + bottom) // 2})">{_esc(y_name)}</text>')
    if norm.get("title"):
        parts.append(f'<text x="{(left + right) // 2}" y="{max(14, top - 8)}" font-size="14" '
                     f'text-anchor="middle" fill="#000000">{_esc(norm["title"])}</text>')
    if legend_items:
        ly = top + 18
        for name, color, _ct in legend_items:
            parts.append(f'<line x1="{right - 110}" y1="{ly - 4}" x2="{right - 90}" y2="{ly - 4}" '
                         f'stroke="{color}" stroke-width="3"/>')
            parts.append(f'<text x="{right - 85}" y="{ly}" font-size="12" fill="#000000">'
                         f'{_esc(name)}</text>')
            ly += 18
    parts.append("</svg>")
    svg = "\n".join(parts) + "\n"
    with open(out_path, "w", encoding="utf-8") as fh:
        fh.write(svg)
    return {"svg_bytes": len(svg.encode("utf-8")),
            "text_elements": svg.count("<text"),
            "vector_paths": svg.count("<path") + svg.count("<line"),
            "has_raster_image": "<image" in svg or "base64" in svg}


# --------------------------------------------------------------------------- #
# main driver
# --------------------------------------------------------------------------- #
def digitize(image_path: str, meta_path: str, outdir: str) -> Dict[str, Any]:
    os.makedirs(outdir, exist_ok=True)
    uncertainty: List[str] = []

    def fail_outputs(reason: str, extra: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        # Always leave valid files in the outdir so downstream evaluation can
        # see exactly what was (not) recovered.
        with open(os.path.join(outdir, "data.csv"), "w", encoding="utf-8", newline="") as fh:
            fh.write("series,x,y\n")
        with open(os.path.join(outdir, "figure.svg"), "w", encoding="utf-8") as fh:
            fh.write(f'<svg xmlns="{SVG_NS}" width="400" height="300" viewBox="0 0 400 300">'
                     f'<text x="20" y="40" font-size="14" fill="#000000">'
                     f'digitize failed: {_esc(reason)}</text></svg>\n')
        rep = {"status": "failed", "reason": reason, "uncertainty": uncertainty}
        if extra:
            rep.update(extra)
        return rep

    if Image is None:
        return fail_outputs("Pillow not installed")

    try:
        with open(meta_path, encoding="utf-8-sig") as fh:
            raw_meta = json.load(fh)
    except Exception as exc:
        return fail_outputs(f"meta.json unreadable: {exc}")

    norm = parse_meta(raw_meta if isinstance(raw_meta, dict) else {})
    if not norm["series"]:
        uncertainty.append("no_series_declared")

    try:
        img = load_image_rgb(image_path)
    except Exception as exc:
        return fail_outputs(f"image unreadable: {exc}")

    if np is None:
        return fail_outputs("numpy not installed")

    img_arr = np.asarray(img)
    gray = _gray_array(img_arr)
    frame_raw = detect_frame(gray, img_arr)

    # content bounds as fallback frame
    ink = gray < 200
    ys, xs = np.where(ink)
    if len(xs):
        fb = {"left": int(xs.min()), "right": int(xs.max()),
              "top": int(ys.min()), "bottom": int(ys.max())}
    else:
        fb = {"left": 0, "right": img_arr.shape[1] - 1,
              "top": 0, "bottom": img_arr.shape[0] - 1}

    have_frame = all(frame_raw.get(k) is not None for k in ("left", "right", "top", "bottom"))
    if not have_frame:
        uncertainty.append("partial_frame_detected:" +
                           ",".join(k for k in ("left", "right", "top", "bottom")
                                    if frame_raw.get(k) is None))
    if frame_raw.get("left") is None or frame_raw.get("bottom") is None:
        return fail_outputs("plot frame not detected (no left/bottom spine)",
                            {"frame": frame_raw})

    neutral_ink = (gray < 150) & (img_arr.max(axis=2).astype(int) -
                                  img_arr.min(axis=2).astype(int) < 40)
    tick_px = detect_ticks(gray, frame_raw, neutral_ink)

    cal_x = build_calibration(norm, "x", frame_raw, tick_px["x"], fb, uncertainty)
    cal_y = build_calibration(norm, "y", frame_raw, tick_px["y"], fb, uncertainty)

    frame = {"left": frame_raw["left"], "bottom": frame_raw["bottom"],
             "right": frame_raw["right"] if frame_raw["right"] is not None else fb["right"],
             "top": frame_raw["top"] if frame_raw["top"] is not None else fb["top"]}

    series_colors = []
    for s in norm["series"]:
        c = _parse_color(s.get("color"))
        if c is not None:
            series_colors.append(c)
    legend_boxes = detect_legend_boxes(gray, frame, img_arr, series_colors)
    if legend_boxes:
        uncertainty.append(f"legend_boxes_excluded={len(legend_boxes)}")
    masks, unc = series_masks(img_arr, frame, norm["series"],
                              exclude_boxes=legend_boxes)
    uncertainty.extend(unc)
    masks_loose: Optional[Dict[str, "np.ndarray"]] = None
    if legend_boxes:
        masks_loose, _ = series_masks(img_arr, frame, norm["series"],
                                      exclude_boxes=None)

    rows: List[str] = ["series,x,y"]
    series_pts: Dict[str, List] = {}
    counts: Dict[str, int] = {}
    n_types = {"line": 0, "bar": 0}
    for s in norm["series"]:
        name = s["name"]
        m = masks.get(name)
        if m is None or not m.any():
            series_pts[name] = []
            counts[name] = 0
            continue
        ctype = s.get("chart_type") or norm.get("chart_type") or "line"
        n_types[ctype if ctype in n_types else "line"] += 1

        # guard: an exclusion zone must never eat most of a series' pixels
        # (a false-positive legend box over the data would do exactly that)
        if masks_loose is not None:
            lm0 = masks_loose.get(name)
            if lm0 is not None and lm0.any() and m.sum() < 0.5 * lm0.sum():
                m = lm0
                uncertainty.append(f"legend_exclusion_ignored:{name}")

        def _extract(mask, filtered: bool):
            if ctype in ("bar", "sticks"):
                pts = extract_bars(mask, cal_x, cal_y,
                                   off_x=frame["left"] + 1, off_y=frame["top"] + 1,
                                   min_width=1 if ctype == "sticks" else 3)[0]
                if not pts:
                    # sticks/bars that never touch the visible baseline (e.g.
                    # y-limits above zero): degrade to the top envelope
                    pts = extract_line(mask, cal_x, cal_y,
                                       frame_height=frame["bottom"] - frame["top"],
                                       off_x=frame["left"] + 1,
                                       off_y=frame["top"] + 1,
                                       filter_clusters=filtered)
                return pts
            return extract_line(mask, cal_x, cal_y,
                                frame_height=frame["bottom"] - frame["top"],
                                off_x=frame["left"] + 1, off_y=frame["top"] + 1,
                                filter_clusters=filtered)

        pts = _extract(m, True)
        if not pts:
            # guard: exclusion zones / cluster filtering must never zero out a
            # series that actually has pixels — retry unfiltered
            if masks_loose is None:
                masks_loose, _ = series_masks(img_arr, frame, norm["series"],
                                              exclude_boxes=None)
            lm = masks_loose.get(name)
            if lm is not None and lm.any():
                pts = _extract(lm, False)
                if pts:
                    uncertainty.append(f"unfiltered_fallback:{name}")
        uncertainty.append(f"points_extracted:{name}={len(pts)}")
        series_pts[name] = pts
        counts[name] = len(pts)
        for x, y in pts:
            rows.append(f'{_csv_cell(name)},{fmt(x)},{fmt(y)}')

    csv_path = os.path.join(outdir, "data.csv")
    with open(csv_path, "w", encoding="utf-8", newline="") as fh:
        fh.write("\n".join(rows) + "\n")

    svg_info = render_svg(img_arr.shape[1], img_arr.shape[0], norm, frame,
                          cal_x, cal_y, series_pts, norm["series"],
                          os.path.join(outdir, "figure.svg"))

    status = "success"
    empty = [n for n, p in series_pts.items() if not p]
    if empty and len(empty) < len(series_pts):
        status = "partial"
        uncertainty.append(f"series_without_points:{empty}")
    elif empty and series_pts:
        status = "failed"
        uncertainty.append("all_series_empty")

    return {
        "status": status,
        "frame": frame,
        "frame_detected": frame_raw,
        "calibration": {
            "x": {"kind": cal_x.kind, "method": cal_x.method,
                  "pixel": [cal_x.p0, cal_x.p1], "value": [cal_x.v0, cal_x.v1]},
            "y": {"kind": cal_y.kind, "method": cal_y.method,
                  "pixel": [cal_y.p0, cal_y.p1], "value": [cal_y.v0, cal_y.v1]},
        },
        "series": counts,
        "svg_info": svg_info,
        "uncertainty": uncertainty,
        "outputs": {"data.csv": csv_path, "figure.svg": os.path.join(outdir, "figure.svg")},
    }


def _csv_cell(v: str) -> str:
    if any(ch in v for ch in (",", '"', "\n")):
        return '"' + v.replace('"', '""') + '"'
    return v


def main(argv: Optional[List[str]] = None) -> int:
    argv = argv if argv is not None else sys.argv[1:]
    if len(argv) != 3:
        print("usage: digitize.py <image> <meta.json> <outdir>", file=sys.stderr)
        return 2
    try:
        report = digitize(argv[0], argv[1], argv[2])
    except Exception as exc:  # absolute last resort — still leave artifacts
        outdir = argv[2]
        os.makedirs(outdir, exist_ok=True)
        with open(os.path.join(outdir, "data.csv"), "w", encoding="utf-8", newline="") as fh:
            fh.write("series,x,y\n")
        report = {"status": "failed", "reason": f"unhandled: {exc}"}
    result = {
        "schema": "drawing05.digitize/v3",        "skill": {"name": "curvedigitize-svg", "version": VERSION},
        "input": {"image": os.path.basename(argv[0]), "meta": os.path.basename(argv[1])},
        **report,
    }
    try:
        with open(os.path.join(argv[2], "result.json"), "w", encoding="utf-8") as fh:
            json.dump(result, fh, ensure_ascii=False, indent=2)
    except Exception:
        pass
    print(json.dumps({"status": result.get("status"),
                      "series": result.get("series"),
                      "uncertainty": result.get("uncertainty", [])[:8]},
                     ensure_ascii=False))
    # exit 0 whenever artifacts were written; the report carries the verdict
    return 0


if __name__ == "__main__":
    sys.exit(main())
