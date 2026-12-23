#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""series-style-unifier — deterministic SVG style/asset unification for a
series of scientific figures.

Invocation:
    python unify.py <case_dir> <out_dir>

<case_dir> (Harbor layout: /input holds case.json + task.md; series figures
may live under the case dir or inputs/series/):
    case.json            (optional; case_id, output_contract, hints)
    *.svg                series figures and asset SVGs
    style.json           target style rules (palette / fonts / strokes)
    assets_map.json      asset-to-object mapping (optional)

Outputs in <out_dir>:
    <figure>_unified.svg      style-unified, asset-canonical, editable SVG
    previews/<figure>.png     raster preview (PyMuPDF render, best effort)
    style_unified.json        the confirmed, reusable style configuration
    assets_map_unified.json   asset -> figure application map (reusable)
    applied_log.json          every transformation + unmatched keys (honest log)
    result.json               scaffold filled from case.json output_contract

Unification rules (all deterministic, no model calls):
  * colors: every fill/stroke/stop-color mapped to the nearest palette entry
  * fonts: font-family unified on every text node and the SVG root; font-size
    snapped to the declared size ladder when provided
  * strokes: stroke-width unified to style.stroke_width where a stroke exists
  * assets: declared objects re-drawn with the canonical asset SVG
    (inline <symbol> + <use>), keeping position, size and text labels verbatim
  * content preservation: text labels never altered, element ids kept,
    node counts reported before/after in applied_log.json

Honesty: unmatched asset keys and un-rasterizable figures are reported, not
hidden. No fabricated rendering checks.
"""

from __future__ import annotations

import json
import os
import re
import sys
import xml.etree.ElementTree as ET
from typing import Any, Dict, List, Optional, Tuple

VERSION = "1.0.0"
SVG_NS = "http://www.w3.org/2000/svg"
XLINK_NS = "http://www.w3.org/1999/xlink"
ET.register_namespace("svg", SVG_NS)
ET.register_namespace("xlink", XLINK_NS)

COLOR_ATTRS = ("fill", "stroke", "stop-color", "flood-color", "lighting-color")


# --------------------------------------------------------------------------- #
# style loading
# --------------------------------------------------------------------------- #
def parse_color(spec: str) -> Optional[Tuple[int, int, int]]:
    if not isinstance(spec, str):
        return None
    s = spec.strip().lower()
    named = {
        "black": (0, 0, 0), "white": (255, 255, 255), "red": (255, 0, 0),
        "green": (0, 128, 0), "lime": (0, 255, 0), "blue": (0, 0, 255),
        "yellow": (255, 255, 0), "cyan": (0, 255, 255), "magenta": (255, 0, 255),
        "gray": (128, 128, 128), "grey": (128, 128, 128), "orange": (255, 165, 0),
        "purple": (128, 0, 128), "pink": (255, 192, 203), "brown": (165, 42, 42),
        "navy": (0, 0, 128), "teal": (0, 128, 128), "maroon": (128, 0, 0),
    }
    if s in named:
        return named[s]
    m = re.fullmatch(r"#([0-9a-f]{6})", s)
    if m:
        h = m.group(1)
        return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
    m = re.fullmatch(r"#([0-9a-f]{3})", s)
    if m:
        return tuple(int(c * 2, 16) for c in m.group(1))  # type: ignore[return-value]
    m = re.fullmatch(r"rgba?\(([^)]+)\)", s)
    if m:
        nums = [p for p in re.split(r"[,\s]+", m.group(1).strip()) if p]
        try:
            vals = [float(v) for v in nums[:3]]
        except ValueError:
            return None
        if any(v > 1 for v in vals):
            vals = [v / 255.0 for v in vals]
        return tuple(int(round(v * 255)) for v in vals)  # type: ignore[return-value]
    return None


def hexc(rgb: Tuple[int, int, int]) -> str:
    return "#%02x%02x%02x" % rgb


def load_style(path: Optional[str]) -> Dict[str, Any]:
    style: Dict[str, Any] = {
        "palette": [],
        "font_family": "Helvetica, Arial, sans-serif",
        "font_sizes": [],
        "stroke_width": None,
        "preview_dpi": 150,
        "background": "#ffffff",
    }
    if path and os.path.exists(path):
        with open(path, encoding="utf-8-sig") as fh:
            raw = json.load(fh)
        pal = raw.get("palette") or raw.get("colors") or raw.get("color_palette") or []
        if isinstance(pal, dict):
            pal = list(pal.values())
        for c in pal:
            rgb = parse_color(c) if isinstance(c, str) else None
            if rgb:
                style["palette"].append(hexc(rgb))
        fam = (raw.get("font_family") or raw.get("fontFamily") or raw.get("font")
               or raw.get("fonts") or style["font_family"])
        if isinstance(fam, dict):
            fam = fam.get("family") or style["font_family"]
        style["font_family"] = str(fam)
        sizes = raw.get("font_sizes") or raw.get("fontSizes") or raw.get("sizes") or []
        style["font_sizes"] = ([float(s) for s in sizes if isinstance(s, (int, float))]
                               if isinstance(sizes, list) else [])
        sw = raw.get("stroke_width", raw.get("strokeWidth", raw.get("line_width")))
        if isinstance(sw, (int, float)):
            style["stroke_width"] = float(sw)
        dpi = raw.get("preview_dpi", raw.get("dpi"))
        if isinstance(dpi, (int, float)) and 36 <= dpi <= 1200:
            style["preview_dpi"] = float(dpi)
        bg = raw.get("background") or raw.get("bg")
        if isinstance(bg, str) and parse_color(bg):
            style["background"] = hexc(parse_color(bg))
    if not style["palette"]:
        style["palette"] = ["#2c7fb8", "#f03b20", "#fd8d3c", "#31a354", "#756bb1",
                            "#000000", "#ffffff"]
    return style


# --------------------------------------------------------------------------- #
# assets map loading (schema-flexible)
# --------------------------------------------------------------------------- #
def load_assets_map(path: Optional[str]) -> List[Dict[str, Any]]:
    if not path or not os.path.exists(path):
        return []
    with open(path, encoding="utf-8-sig") as fh:
        raw = json.load(fh)
    entries: List[Dict[str, Any]] = []

    def add(asset: Any, keys: Any):
        if not isinstance(asset, str):
            return
        ks: List[str] = []
        if isinstance(keys, str):
            ks = [keys]
        elif isinstance(keys, (list, tuple)):
            ks = [str(k) for k in keys if k]
        elif isinstance(keys, dict):
            ks = [str(k) for k in keys.keys()]
        if not ks:
            base = os.path.splitext(os.path.basename(asset))[0]
            ks = [base, base.replace("_", " ")]
        entries.append({"asset": asset, "keys": ks})

    if isinstance(raw, dict):
        for k, v in raw.items():
            if k in ("objects", "assets", "mappings", "entries", "items") and \
                    isinstance(v, list):
                for it in v:
                    if isinstance(it, dict):
                        asset = (it.get("asset") or it.get("file") or it.get("svg")
                                 or it.get("icon"))
                        keys = (it.get("keys") or it.get("match") or it.get("objects")
                                or it.get("targets") or it.get("labels")
                                or it.get("keywords") or it.get("name") or it.get("id"))
                        add(asset, keys)
            elif isinstance(v, (list, tuple)):
                add(k, v)
            elif isinstance(v, str):
                add(v, k)
    elif isinstance(raw, list):
        for it in raw:
            if isinstance(it, dict):
                asset = (it.get("asset") or it.get("file") or it.get("svg")
                         or it.get("icon"))
                keys = (it.get("keys") or it.get("match") or it.get("objects")
                        or it.get("targets") or it.get("labels")
                        or it.get("keywords") or it.get("name") or it.get("id"))
                add(asset, keys)
            elif isinstance(it, str):
                base = os.path.splitext(os.path.basename(it))[0]
                add(it, [base, base.replace("_", " ")])
    return entries


def resolve_asset_path(case_dir: str, asset: str, extra_dirs: List[str]) -> Optional[str]:
    cands = [asset,
             os.path.join(case_dir, asset),
             os.path.join(case_dir, "inputs", "series", asset),
             os.path.join(case_dir, "assets", asset)]
    for d in extra_dirs:
        cands.append(os.path.join(d, os.path.basename(asset)))
    for c in cands:
        if os.path.exists(c):
            return c
    return None


# --------------------------------------------------------------------------- #
# SVG helpers
# --------------------------------------------------------------------------- #
def q(tag: str) -> str:
    return f"{{{SVG_NS}}}{tag}"


def parse_style_attr(el) -> Dict[str, str]:
    out: Dict[str, str] = {}
    st = el.get("style")
    if st:
        for pair in st.split(";"):
            if ":" in pair:
                k, v = pair.split(":", 1)
                out[k.strip().lower()] = v.strip()
    return out


def set_style_prop(el, prop: str, value: str):
    st = el.get("style") or ""
    parts = [p for p in st.split(";") if p.strip()]
    kept, replaced = [], False
    for p in parts:
        if ":" in p and p.split(":", 1)[0].strip().lower() == prop:
            kept.append(f"{prop}: {value}")
            replaced = True
        else:
            kept.append(p.strip())
    if not replaced:
        kept.append(f"{prop}: {value}")
    el.set("style", "; ".join(kept))


def get_color(el, attr: str) -> Optional[str]:
    inline = parse_style_attr(el)
    v = inline.get(attr) or el.get(attr)
    if v:
        vs = v.strip().lower()
        if vs in ("none", "transparent", "inherit", "currentcolor", "") or \
                v.strip().startswith("url"):
            return None
        return v.strip()
    return None


def set_color(el, attr: str, value: str):
    inline = parse_style_attr(el)
    if attr in inline:
        set_style_prop(el, attr, value)
    else:
        el.set(attr, value)


def iter_texts(root):
    for el in root.iter():
        if isinstance(el.tag, str) and el.tag.split("}")[-1] == "text":
            yield el


def text_content(el) -> str:
    return "".join(el.itertext()).strip()


def colorize_tree(root, palette: List[str], log: Dict[str, int]) -> None:
    pal_rgb = [parse_color(p) for p in palette]
    cache: Dict[str, str] = {}

    def nearest(rgb: Tuple[int, int, int]) -> str:
        best_i, best_d = 0, 10 ** 9
        for i, p in enumerate(pal_rgb):
            d = sum((a - b) ** 2 for a, b in zip(rgb, p))
            if d < best_d:
                best_i, best_d = i, d
        return palette[best_i]

    for el in root.iter():
        if not isinstance(el.tag, str):
            continue
        for attr in COLOR_ATTRS:
            cur = get_color(el, attr)
            if cur is None:
                continue
            rgb = parse_color(cur)
            if rgb is None:
                continue
            mapped = cache.get(cur.lower())
            if mapped is None:
                mapped = nearest(rgb)
                cache[cur.lower()] = mapped
                if mapped.lower() != cur.lower():
                    log["colors_mapped"] = log.get("colors_mapped", 0) + 1
            set_color(el, attr, mapped)


def unify_fonts(root, family: str, ladder: List[float], log: Dict[str, int]) -> None:
    if root.get("font-family") != family:
        root.set("font-family", family)
        log["root_font_set"] = 1
    for t in iter_texts(root):
        inline = parse_style_attr(t)
        if inline.get("font-family") != family and t.get("font-family") != family:
            if "font-family" in inline:
                set_style_prop(t, "font-family", family)
            else:
                t.set("font-family", family)
            log["fonts_set"] = log.get("fonts_set", 0) + 1
        raw = inline.get("font-size") or t.get("font-size")
        try:
            size = float(re.sub(r"[a-z%]+$", "", raw)) if raw else None
        except ValueError:
            size = None
        if size is not None and ladder:
            best = min(ladder, key=lambda s: abs(s - size))
            if abs(best - size) > 0.01:
                if inline.get("font-size") is not None:
                    set_style_prop(t, "font-size", f"{best:g}px")
                else:
                    t.set("font-size", f"{best:g}")
                log["font_sizes_snapped"] = log.get("font_sizes_snapped", 0) + 1


def unify_strokes(root, width: Optional[float], log: Dict[str, int]) -> None:
    if width is None:
        return
    for el in root.iter():
        if not isinstance(el.tag, str):
            continue
        has_stroke = get_color(el, "stroke")
        if not has_stroke:
            continue
        inline = parse_style_attr(el)
        raw = inline.get("stroke-width") or el.get("stroke-width")
        try:
            cur = float(raw) if raw else None
        except ValueError:
            cur = None
        if cur is None or abs(cur - width) > 0.01:
            if "stroke-width" in inline:
                set_style_prop(el, "stroke-width", f"{width:g}")
            else:
                el.set("stroke-width", f"{width:g}")
            log["strokes_set"] = log.get("strokes_set", 0) + 1


# --------------------------------------------------------------------------- #
# asset embedding
# --------------------------------------------------------------------------- #
def load_asset_symbol(asset_path: str, sym_id: str) -> Optional[str]:
    """Return a self-contained <symbol> xml string with the asset content."""
    try:
        tree = ET.parse(asset_path)
    except ET.ParseError:
        return None
    root = tree.getroot()
    inner = "".join(ET.tostring(c, encoding="unicode") for c in root
                    if isinstance(c.tag, str))
    vb = root.get("viewBox")
    box = None
    if vb:
        parts = re.split(r"[,\s]+", vb.strip())
        try:
            x0, y0, vw, vh = (float(p) for p in parts[:4])
        except ValueError:
            return None
        if x0 or y0:
            inner = f'<g transform="translate({-x0:g},{-y0:g})">{inner}</g>'
        box = (vw, vh)
    else:
        def fnum(v):
            try:
                return float(re.sub(r"[a-z%]+$", "", str(v)))
            except (ValueError, TypeError):
                return None
        w, h = fnum(root.get("width")), fnum(root.get("height"))
        if w and h:
            box = (w, h)
    if box is None:
        return None
    return (f'<symbol xmlns="{SVG_NS}" id="{sym_id}" '
            f'viewBox="0 0 {box[0]:g} {box[1]:g}">{inner}</symbol>')


def find_anchor(el) -> Optional[Tuple[float, float, Optional[float], Optional[float]]]:
    def fnum(v):
        try:
            return float(re.sub(r"[a-z%]+$", "", str(v)))
        except (ValueError, TypeError):
            return None
    tag = el.tag.split("}")[-1]
    if tag == "rect":
        return (fnum(el.get("x")) or 0.0, fnum(el.get("y")) or 0.0,
                fnum(el.get("width")), fnum(el.get("height")))
    if tag in ("circle", "ellipse"):
        cx, cy = fnum(el.get("cx")) or 0.0, fnum(el.get("cy")) or 0.0
        r = fnum(el.get("r")) or fnum(el.get("rx"))
        ry = fnum(el.get("ry")) or r
        if r is not None and ry is not None:
            return (cx - r, cy - ry, 2 * r, 2 * ry)
        return (cx, cy, None, None)
    m = re.search(r"translate\(\s*([-\d.]+)(?:[,\s]+([-\d.]+))?",
                  el.get("transform") or "")
    ox = float(m.group(1)) if m else (fnum(el.get("x")) or 0.0)
    oy = float(m.group(2) or 0.0) if m else (fnum(el.get("y")) or 0.0)
    w, h = fnum(el.get("width")), fnum(el.get("height"))
    if w is None or h is None:
        # estimate the drawn extent from descendant primitive coordinates
        max_x = max_y = None
        for d in el.iter():
            if not isinstance(d.tag, str) or d is el:
                continue
            dt = d.tag.split("}")[-1]
            dx = fnum(d.get("x")) or fnum(d.get("cx"))
            dy = fnum(d.get("y")) or fnum(d.get("cy"))
            rx = fnum(d.get("r"))
            rxx = fnum(d.get("rx"))
            ryy = fnum(d.get("ry"))
            dw = fnum(d.get("width"))
            dh = fnum(d.get("height"))
            if dw is None:
                dw = 2 * rx if rx is not None else (2 * rxx if rxx is not None else 0)
            if dh is None:
                dh = 2 * rx if rx is not None else (2 * ryy if ryy is not None else 0)
            if dx is None or dy is None or not (dw or dh):
                continue
            x1 = dx + (dw or 0)
            y1 = dy + (dh or 0)
            max_x = x1 if max_x is None else max(max_x, x1)
            max_y = y1 if max_y is None else max(max_y, y1)
        if max_x and max_y:
            w = w or max_x
            h = h or max_y
    return (ox, oy, w, h)


def match_key(el, keys: List[str]) -> bool:
    cls = el.get("class") or ""
    haystack = " ".join(filter(None, [
        el.get("id"), cls, text_content(el)])).lower()
    if not haystack:
        return False
    for k in keys:
        kk = k.lower().replace("_", " ").strip()
        if kk and kk in haystack:
            return True
    return False


def _walk_figures(root):
    """Yield elements in document order, skipping defs/symbol/style/script
    subtrees entirely (asset symbols must never be re-matched)."""
    skip = {"defs", "symbol", "script", "style"}
    stack = [c for c in root]
    while stack:
        el = stack.pop(0)
        if not isinstance(el.tag, str):
            continue
        tag = el.tag.split("}")[-1]
        if tag in skip:
            continue
        yield el
        stack.extend(c for c in el)


def embed_assets(tree: ET.ElementTree, entries: List[Dict[str, Any]],
                 asset_resolver, log: Dict[str, Any]) -> None:
    root = tree.getroot()
    defs = root.find(q("defs"))
    if defs is None:
        defs = ET.SubElement(root, q("defs"))
        root.remove(defs)
        root.insert(0, defs)
    symbols: Dict[str, str] = {}

    for entry in entries:
        asset_path = asset_resolver(entry["asset"])
        if not asset_path:
            log["assets_missing"].append(entry["asset"])
            continue
        applied = 0
        sym_id = "asset_" + re.sub(r"[^a-z0-9]+", "_", os.path.splitext(
            os.path.basename(asset_path))[0].lower())
        if sym_id not in symbols:
            sym_xml = load_asset_symbol(asset_path, sym_id)
            if not sym_xml:
                log["assets_unparsable"].append(asset_path)
                continue
            symbols[sym_id] = sym_xml
            defs.append(ET.fromstring(sym_xml))
        native = float(re.search(r'viewBox="0 0 ([\d.]+) ([\d.]+)"',
                                 symbols[sym_id]).group(1))  # asset box width

        # candidates: graphical containers only (never bare text nodes or
        # use references); innermost match wins — a candidate that contains
        # another candidate is skipped, so the tightest object gets the asset
        candidates = [el for el in _walk_figures(root)
                      if el.tag.split("}")[-1] not in ("text", "use", "tspan")
                      and match_key(el, entry["keys"])]
        targets = [el for el in candidates
                   if not any(other is not el and other in list(el.iter())
                              for other in candidates)]
        for el in targets:
            anchor = find_anchor(el)
            if anchor is None:
                continue
            x, y, w, h = anchor
            if w and h:
                scale = min(w, h) / native if native else 1.0
            elif w or h:
                scale = (w or h) / native if native else 1.0
            else:
                scale = 1.0
            use = ET.Element(q("use"))
            use.set(f"{{{XLINK_NS}}}href", f"#{sym_id}")
            use.set("x", f"{x:g}")
            use.set("y", f"{y:g}")
            use.set("width", f"{native * scale:g}")
            use.set("height", f"{native * scale:g}")
            # keep every descendant text label verbatim (flattened onto the
            # matched element), drop the old drawing
            labels = [ET.tostring(c, encoding="unicode") for c in el.iter()
                      if isinstance(c.tag, str) and c.tag.split("}")[-1] == "text"]
            for child in list(el):
                if isinstance(child.tag, str):
                    el.remove(child)
            el.append(use)
            for lx in labels:
                el.append(ET.fromstring(lx))
            applied += 1
        if applied:
            log["assets_applied"][entry["asset"]] = applied
        else:
            log["assets_unmatched"].append(entry["asset"])


# --------------------------------------------------------------------------- #
# rendering preview (best effort, honest)
# --------------------------------------------------------------------------- #
def render_png(svg_path: str, png_path: str, dpi: float) -> Dict[str, Any]:
    try:
        import pymupdf  # type: ignore
        doc = pymupdf.open(svg_path)
        page = doc[0]
        zoom = dpi / 72.0
        pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
        pix.save(png_path)
        size = [pix.width, pix.height]
        doc.close()
        return {"ok": True, "renderer": "pymupdf", "dpi": dpi, "size_px": size}
    except Exception as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


# --------------------------------------------------------------------------- #
# discovery
# --------------------------------------------------------------------------- #
ASSET_HINTS = ("tube", "incubator", "plate", "beaker", "flask", "mouse", "chip",
               "sensor", "pump", "oven", "asset", "icon", "centrifuge",
               "microscope", "robot", "pipette", "spectrometer")


def discover_inputs(case_dir: str) -> Dict[str, Any]:
    found: Dict[str, Any] = {"case": None, "figures": [], "asset_svgs": [],
                             "style": None, "assets_map": None, "task_md": None}
    for base, _dirs, files in os.walk(case_dir):
        for fn in sorted(files):
            p = os.path.join(base, fn)
            low = fn.lower()
            if low == "case.json" and not found["case"]:
                found["case"] = p
            elif low == "task.md" and not found["task_md"]:
                found["task_md"] = p
            elif low in ("style.json", "style_config.json") and not found["style"]:
                found["style"] = p
            elif ("assets_map" in low or "asset_map" in low) and not found["assets_map"]:
                found["assets_map"] = p
            elif low.endswith(".svg"):
                if any(k in low for k in ASSET_HINTS):
                    found["asset_svgs"].append(p)
                else:
                    found["figures"].append(p)
    found["figures"].sort()
    return found


def load_case(case_path: Optional[str]) -> Dict[str, Any]:
    if case_path and os.path.exists(case_path):
        with open(case_path, encoding="utf-8-sig") as fh:
            return json.load(fh)
    return {}


# --------------------------------------------------------------------------- #
# main driver
# --------------------------------------------------------------------------- #
def unify(case_dir: str, out_dir: str) -> Dict[str, Any]:
    os.makedirs(os.path.join(out_dir, "previews"), exist_ok=True)
    disc = discover_inputs(case_dir)
    case = load_case(disc["case"])
    style = load_style(disc["style"])
    entries = load_assets_map(disc["assets_map"])

    log: Dict[str, Any] = {
        "palette": style["palette"],
        "font_family": style["font_family"],
        "colors_mapped": 0, "fonts_set": 0, "font_sizes_snapped": 0,
        "strokes_set": 0,
        "assets_applied": {}, "assets_missing": [], "assets_unmatched": [],
        "assets_unparsable": [], "nodes_before_after": {}, "labels_preserved": {},
        "previews": {},
    }
    extra_dirs = [os.path.dirname(p) for p in disc["asset_svgs"]]
    asset_cache: Dict[str, Optional[str]] = {}

    def resolver(asset: str) -> Optional[str]:
        if asset not in asset_cache:
            asset_cache[asset] = resolve_asset_path(case_dir, asset, extra_dirs)
        return asset_cache[asset]

    outputs: List[Dict[str, Any]] = []
    for fig_path in disc["figures"]:
        name = os.path.splitext(os.path.basename(fig_path))[0]
        try:
            tree = ET.parse(fig_path)
        except ET.ParseError as exc:
            log["previews"][name] = {"ok": False, "error": f"svg parse: {exc}"}
            continue
        root = tree.getroot()

        labels_before = sorted(t for t in (text_content(x) for x in iter_texts(root)) if t)
        nodes_before = sum(1 for _ in root.iter())

        embed_assets(tree, entries, resolver, log)
        colorize_tree(root, style["palette"], log)
        unify_fonts(root, style["font_family"], style["font_sizes"], log)
        unify_strokes(root, style["stroke_width"], log)

        if style.get("background"):
            has_bg = any(
                isinstance(el.tag, str) and el.tag.split("}")[-1] == "rect" and
                get_color(el, "fill") and el.get("width") and el.get("height")
                for el in root.iter())
            if not has_bg:
                bg = ET.Element(q("rect"), {
                    "x": "0", "y": "0",
                    "width": root.get("width") or "800",
                    "height": root.get("height") or "600",
                    "fill": style["background"]})
                defs = root.find(q("defs"))
                idx = list(root).index(defs) + 1 if defs in list(root) else 0
                root.insert(idx, bg)

        labels_after = sorted(t for t in (text_content(x) for x in iter_texts(root)) if t)
        nodes_after = sum(1 for _ in root.iter())
        preserved = labels_before == labels_after
        log["labels_preserved"][name] = preserved
        log["nodes_before_after"][name] = [nodes_before, nodes_after]

        out_svg = os.path.join(out_dir, f"{name}_unified.svg")
        xml_body = ET.tostring(root, encoding="unicode")
        with open(out_svg, "w", encoding="utf-8") as fh:
            fh.write('<?xml version="1.0" encoding="UTF-8"?>\n')
            fh.write(xml_body)

        prev = render_png(out_svg, os.path.join(out_dir, "previews", f"{name}.png"),
                          style["preview_dpi"])
        log["previews"][name] = prev
        outputs.append({"figure": os.path.basename(fig_path),
                        "unified_svg": f"{name}_unified.svg",
                        "preview": f"previews/{name}.png" if prev.get("ok") else None,
                        "labels_preserved": preserved,
                        "nodes": [nodes_before, nodes_after]})

    style_out = dict(style)
    style_out["applied_to"] = [o["figure"] for o in outputs]
    style_out["_provenance"] = {"tool": "series-style-unifier", "version": VERSION}
    with open(os.path.join(out_dir, "style_unified.json"), "w", encoding="utf-8") as fh:
        json.dump(style_out, fh, ensure_ascii=False, indent=2)

    amap = {
        "assets": [{"asset": e["asset"], "keys": e["keys"],
                    "applied": log["assets_applied"].get(e["asset"], 0),
                    "missing": e["asset"] in log["assets_missing"]} for e in entries],
        "figures": [o["unified_svg"] for o in outputs],
        "_provenance": {"tool": "series-style-unifier", "version": VERSION},
    }
    with open(os.path.join(out_dir, "assets_map_unified.json"), "w",
              encoding="utf-8") as fh:
        json.dump(amap, fh, ensure_ascii=False, indent=2)

    with open(os.path.join(out_dir, "applied_log.json"), "w", encoding="utf-8") as fh:
        json.dump(log, fh, ensure_ascii=False, indent=2)

    contract = (case.get("output_contract") or case.get("contract")
                or case.get("outputs") or {})
    result: Dict[str, Any] = {}
    case_id = case.get("case_id") or case.get("id")
    if case_id:
        result["case_id"] = case_id
    field_map = {
        "figures": [o["unified_svg"] for o in outputs],
        "figure_files": [o["unified_svg"] for o in outputs],
        "unified_figures": [o["unified_svg"] for o in outputs],
        "svg_figures": [o["unified_svg"] for o in outputs],
        "previews": [o["preview"] for o in outputs if o["preview"]],
        "png_previews": [o["preview"] for o in outputs if o["preview"]],
        "style_config": "style_unified.json",
        "assets_map": "assets_map_unified.json",
        "asset_map": "assets_map_unified.json",
        "asset_mapping": "assets_map_unified.json",
    }
    if isinstance(contract, dict):
        required = contract.get("required_fields") or contract.get("fields") or \
            contract.get("required") or []
        if isinstance(required, list):
            for f in required:
                key = f if isinstance(f, str) else \
                    (f.get("name") if isinstance(f, dict) else None)
                if key and key not in result:
                    result[key] = field_map.get(key)
    for k, v in field_map.items():
        result.setdefault(k, v)
    result["applied_log"] = "applied_log.json"
    result["status"] = "success" if outputs else "failed"
    result["skill"] = {"name": "series-style-unifier", "version": VERSION}
    result["unfilled_fields"] = [k for k, v in result.items() if v is None]
    with open(os.path.join(out_dir, "result.json"), "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)

    return {"outputs": outputs, "result": result, "log": log, "out_dir": out_dir}


def main(argv: Optional[List[str]] = None) -> int:
    argv = argv if argv is not None else sys.argv[1:]
    if len(argv) != 2:
        print("usage: unify.py <case_dir> <out_dir>", file=sys.stderr)
        return 2
    rep = unify(argv[0], argv[1])
    print(json.dumps({"status": rep["result"].get("status"),
                      "figures": len(rep["outputs"]),
                      "colors_mapped": rep["log"]["colors_mapped"],
                      "assets_applied": rep["log"]["assets_applied"],
                      "unfilled_fields": rep["result"].get("unfilled_fields", [])},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
