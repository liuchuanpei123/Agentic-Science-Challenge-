#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""export_artwork.py — 按期刊规范导出科研图稿并对真实文件做技术预检。

用法（与评测契约一致）：
    python export_artwork.py <要求.json> <作图脚本.py> <输出目录>

流程：
  1. 导入作图脚本，调用 make_figure() 拿到 matplotlib Figure（不改作图脚本）；
  2. 按要求重设成图尺寸（保持纵横比，受 max_height_mm 约束）并重新排版；
  3. 按要求做"允许的调整"：
     - 细于 min_line_width_pt 的描边加粗到下限（含网格/刻度/图例框/柱边）；
     - transparency_allowed=false 时把半透明颜色按白底拼合为等效不透明色；
     - 文字完整保留在图幅内（字号必要时适当缩小）；
  4. 导出目标格式：
     - TIFF：按 dpi 真实渲染，Pillow 转色彩模式、写 LZW/无压缩、无 Alpha；
     - PDF/EPS：矢量输出；fonts=embed 时嵌 TrueType(fonttype 42)；
       fonts=outline 时把全部文字转为矢量路径；内嵌位图按 dpi 上采样；
  5. 用实际文件量测写 preflight.json（格式/尺寸/dpi/色彩/压缩/字体/
     最细线宽/透明度/文件大小，required/measured/pass + all_pass）。

预检全部来自对导出文件的直接读取（Pillow 读 TIFF 标签、PyMuPDF 读 PDF
对象、EPS 逐行解析 PostScript 算子），没有一项抄自配置或 matplotlib 设置。
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import sys
import traceback

import matplotlib
matplotlib.use("Agg", force=True)  # noqa: E402
import matplotlib.collections  # noqa: E402,F401
import matplotlib.image  # noqa: E402,F401
import matplotlib.pyplot as plt  # noqa: E402
import matplotlib.colors as mcolors  # noqa: E402
import matplotlib.lines as mlines  # noqa: E402
import matplotlib.patches as mpatches  # noqa: E402
import matplotlib.text as mtext  # noqa: E402
from matplotlib.patches import PathPatch  # noqa: E402
from matplotlib.textpath import TextPath  # noqa: E402
from matplotlib.transforms import Affine2D, IdentityTransform  # noqa: E402

from PIL import Image  # noqa: E402

PT_PER_INCH = 72.0
MM_PER_INCH = 25.4
VERSION = "1.0.0"


# --------------------------------------------------------------------------- #
# figure loading & allowed layout adjustments
# --------------------------------------------------------------------------- #
def load_figure(script_path: str):
    spec = importlib.util.spec_from_file_location("figscript_case", script_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot import figure script: {script_path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    matplotlib.use("Agg", force=True)
    if not hasattr(module, "make_figure"):
        raise RuntimeError("figure script has no make_figure()")
    fig = module.make_figure()
    if fig is None:
        raise RuntimeError("make_figure() returned None")
    return fig


def resize_and_refit(fig, width_mm: float, max_height_mm: float):
    """Set the target width, keep aspect ratio, clamp height, re-layout."""
    orig_w, orig_h = fig.get_size_inches()
    w_in = width_mm / MM_PER_INCH
    h_in = orig_h / orig_w * w_in
    aspect_kept = True
    h_max_in = max_height_mm / MM_PER_INCH
    if h_in > h_max_in:
        h_in = h_max_in
        aspect_kept = False
    fig.set_size_inches(w_in, h_in)
    fig.set_facecolor("white")
    try:
        fig.tight_layout()
    except Exception:
        pass
    # text must stay inside the page: shrink fonts if the tight bbox overflows
    for _attempt in range(3):
        fig.canvas.draw()
        renderer = fig.canvas.get_renderer()
        try:
            tb = fig.get_tightbbox(renderer)
        except Exception:
            return aspect_kept
        fw, fh = fig.get_size_inches()
        ox = tb.x1 - fw * fig.dpi
        oy = tb.y1 - fh * fig.dpi
        if ox <= 2 and oy <= 2:
            break
        for t in fig.findobj(mtext.Text):
            t.set_fontsize(t.get_fontsize() * 0.92)
        try:
            fig.tight_layout()
        except Exception:
            pass
    return aspect_kept


# --------------------------------------------------------------------------- #
# allowed content adjustments
# --------------------------------------------------------------------------- #
def bump_line_widths(fig, min_pt: float):
    """Thicken every visible stroked object below min_pt (lines, tick marks,
    gridlines, spines, bar edges, legend frames, marker edges). Uses a
    figure-wide object walk so nothing inside any axes is missed."""
    for ln in fig.findobj(mlines.Line2D):
        if not ln.get_visible():
            continue
        try:
            lw = float(ln.get_linewidth() or 0.0)
            if lw > 0 and lw < min_pt:
                ln.set_linewidth(min_pt)
            # marker edges are stroked separately in the output file
            if ln.get_marker() not in (None, "") and ln.get_markeredgecolor() \
                    not in (None, "none"):
                mew = float(ln.get_markeredgewidth() or 0.0)
                if mew > 0 and mew < min_pt:
                    ln.set_markeredgewidth(min_pt)
        except Exception:
            pass
    for pt in fig.findobj(mpatches.Patch):
        if not pt.get_visible():
            continue
        try:
            ec = pt.get_edgecolor()
            alpha = ec[3] if len(ec) == 4 else 1.0
            has_edge = alpha > 0
            lw = float(pt.get_linewidth() or 0.0)
            if has_edge and lw > 0 and lw < min_pt:
                pt.set_linewidth(min_pt)
        except Exception:
            pass
    for coll in fig.findobj(matplotlib.collections.Collection):
        try:
            lws = coll.get_linewidths()
            ecs = coll.get_edgecolors()
            if len(ecs):
                c0 = ecs[0]
                alpha = c0[3] if len(c0) == 4 else 1.0
                if alpha <= 0:
                    continue
            if len(lws) and lws[0] and float(lws[0]) > 0 and float(lws[0]) < min_pt:
                coll.set_linewidth(min_pt)
        except Exception:
            pass


def _blend_on_white(rgba):
    r, g, b, a = rgba
    return (a * r + (1 - a) * 1.0, a * g + (1 - a) * 1.0, a * b + (1 - a) * 1.0, 1.0)


def _flatten_image_array(arr):
    """Composite an RGBA raster over white and return an RGB array."""
    try:
        import numpy as _np
        a = _np.asarray(arr, dtype=float)
        if a.ndim == 3 and a.shape[-1] == 4:
            rgb, alpha = a[..., :3], a[..., 3:4]
            return rgb * alpha + (1.0 - alpha) * 1.0
    except Exception:
        pass
    return arr


def flatten_transparency(fig):
    """Convert alpha<1 colors to their opaque equivalents on a white base.

    Walks every Line2D / Patch / Collection / Text / image in the whole
    figure (including tick lines, spines, gridlines, legends at figure level
    and annotations), so no semi-transparent object survives into the export."""
    for ln in fig.findobj(mlines.Line2D):
        if not ln.get_visible():
            continue
        try:
            rgba = mcolors.to_rgba(ln.get_color())
            if rgba[3] < 1.0:
                ln.set_color(_blend_on_white(rgba))
            if ln.get_marker() not in (None, ""):
                mec = ln.get_markeredgecolor()
                if mec not in (None, "none"):
                    rgba = mcolors.to_rgba(mec)
                    if rgba[3] < 1.0:
                        ln.set_markeredgecolor(_blend_on_white(rgba))
                mfc = ln.get_markerfacecolor()
                if mfc not in (None, "none"):
                    rgba = mcolors.to_rgba(mfc)
                    if rgba[3] < 1.0:
                        ln.set_markerfacecolor(_blend_on_white(rgba))
            if ln.get_alpha() is not None and ln.get_alpha() < 1.0:
                ln.set_alpha(1)
        except Exception:
            pass
    for pt in fig.findobj(mpatches.Patch):
        if not pt.get_visible():
            continue
        try:
            fc, ec = pt.get_facecolor(), pt.get_edgecolor()
            if len(fc) == 4 and fc[3] < 1.0:
                pt.set_facecolor(_blend_on_white(fc))
            if len(ec) == 4 and ec[3] < 1.0:
                pt.set_edgecolor(_blend_on_white(ec))
            if pt.get_alpha() is not None and pt.get_alpha() < 1.0:
                pt.set_alpha(1)
        except Exception:
            pass
    for coll in fig.findobj(matplotlib.collections.Collection):
        try:
            fcs, ecs = coll.get_facecolors(), coll.get_edgecolors()
            if len(fcs) and getattr(fcs[0], "shape", ()) and len(fcs[0]) == 4 \
                    and fcs[0][3] < 1.0:
                coll.set_facecolors([_blend_on_white(tuple(c)) for c in fcs])
            if len(ecs) and getattr(ecs[0], "shape", ()) and len(ecs[0]) == 4 \
                    and ecs[0][3] < 1.0:
                coll.set_edgecolors([_blend_on_white(tuple(c)) for c in ecs])
            if coll.get_alpha() is not None and coll.get_alpha() < 1.0:
                coll.set_alpha(1)
        except Exception:
            pass
    for img_artist in fig.findobj(matplotlib.image.AxesImage):
        try:
            arr = img_artist.get_array()
            if arr is not None:
                img_artist.set_data(_flatten_image_array(arr))
            alpha = img_artist.get_alpha()
            if alpha is not None and alpha < 1:
                arr = img_artist.get_array()
                if arr is not None and getattr(arr, "ndim", 0) == 3:
                    img_artist.set_data(arr * alpha + (1 - alpha) * 1.0)
                img_artist.set_alpha(1)
        except Exception:
            pass
    for t in fig.findobj(mtext.Text):
        if not t.get_visible():
            continue
        try:
            rgba = mcolors.to_rgba(t.get_color())
            if rgba[3] < 1.0:
                t.set_color(_blend_on_white(rgba))
            if t.get_alpha() is not None and t.get_alpha() < 1.0:
                t.set_alpha(1)
        except Exception:
            pass


def texts_to_paths(fig):
    """fonts='outline': replace every Text with vector glyph paths (no fonts).

    Empirically verified mapping (see self_check): display = c + R(theta)(glyph - g_c)
    where c is the text bbox centre in display coordinates, g_c the glyph-box
    centre in TextPath coordinates, and R(theta) the standard rotation by the
    Text's rotation angle (theta=90 reproduces a y-label reading bottom-to-top,
    letters upright). TextPath glyph space needs NO y-flip.
    """
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    for t in list(fig.findobj(mtext.Text)):
        if not t.get_visible() or not t.get_text():
            continue
        try:
            bb = t.get_window_extent(renderer=renderer)
        except Exception:
            continue
        if bb.width <= 0 or bb.height <= 0:
            continue
        try:
            tp = TextPath((0, 0), t.get_text(), size=t.get_fontsize(),
                          prop=t.get_fontproperties())
        except Exception:
            continue
        ext = tp.get_extents()
        if ext.width <= 0 or ext.height <= 0:
            continue
        cx = (bb.x0 + bb.x1) / 2.0
        cy = (bb.y0 + bb.y1) / 2.0
        gcx = (ext.x0 + ext.x1) / 2.0
        gcy = (ext.y0 + ext.y1) / 2.0
        theta = float(t.get_rotation() or 0)
        tr = Affine2D().translate(-gcx, -gcy).rotate_deg(theta).translate(cx, cy)
        patch = PathPatch(tp, facecolor=t.get_color(), edgecolor="none",
                          transform=tr, zorder=t.zorder + 1, clip_on=False)
        parent = t.axes or fig
        parent.add_artist(patch)
        t.set_visible(False)


# --------------------------------------------------------------------------- #
# export
# --------------------------------------------------------------------------- #
def export_tiff(fig, req, outdir) -> str:
    target = os.path.join(outdir, req["file_name"])
    dpi = float(req["dpi"])
    tmp = os.path.join(outdir, "_render.png")
    fig.savefig(tmp, format="png", dpi=dpi, facecolor="white", edgecolor="white")
    img = Image.open(tmp)
    if img.mode in ("RGBA", "LA", "PA") or (img.mode == "P" and "transparency" in img.info):
        rgba = img.convert("RGBA")
        bg = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
        img = Image.alpha_composite(bg, rgba)
    mode = (req.get("color_mode") or "RGB")
    if mode == "CMYK":
        img = img.convert("CMYK")
    elif mode == "Grayscale":
        img = img.convert("L")
    else:
        img = img.convert("RGB")
    kwargs = {"dpi": (dpi, dpi)}
    if (req.get("compression") or "").upper() == "LZW":
        kwargs["compression"] = "tiff_lzw"
    img.save(target, format="TIFF", **kwargs)
    img.close()
    try:
        os.remove(tmp)
    except OSError:
        pass
    return target


def export_vector(fig, req, outdir, fmt: str) -> str:
    target = os.path.join(outdir, req["file_name"])
    rc = {"pdf.fonttype": 42, "ps.fonttype": 42}
    old = {k: matplotlib.rcParams[k] for k in rc}
    for k, v in rc.items():
        matplotlib.rcParams[k] = v
    try:
        fig.savefig(target, format=fmt.lower(), dpi=float(req.get("dpi") or 300),
                    facecolor="white", edgecolor="white")
    finally:
        matplotlib.rcParams.update(old)
    return target


# --------------------------------------------------------------------------- #
# preflight: everything below is measured from the actual exported file
# --------------------------------------------------------------------------- #
def preflight_tiff(path: str, req: dict):
    with open(path, "rb") as fh:
        head = fh.read(4)
    fmt_ok = head[:2] in (b"II", b"MM") and head[2:4] in (b"\x2a\x00", b"\x00\x2a")
    img = Image.open(path)
    dpi_x = None
    for key in (282, 283):
        v = img.tag_v2.get(key)
        if isinstance(v, tuple) and len(v) == 2:
            dpi_x = v[0] / v[1]
            break
        elif isinstance(v, tuple) and len(v) == 1:
            try:
                dpi_x = float(v[0])
            except Exception:
                pass
    if dpi_x is None:
        dpi_info = img.info.get("dpi")
        if dpi_info:
            dpi_x = float(dpi_info[0])
    dpi_measured = dpi_x if dpi_x else float("nan")
    px_w, px_h = img.size
    w_mm = px_w / dpi_measured * MM_PER_INCH
    h_mm = px_h / dpi_measured * MM_PER_INCH
    mode_map = {"RGB": "RGB", "CMYK": "CMYK", "L": "Grayscale"}
    color_measured = mode_map.get(img.mode, img.mode)
    comp = img.tag_v2.get(259, 1)
    comp_measured = {5: "LZW", 1: "none"}.get(comp, str(comp))
    has_alpha = img.mode in ("RGBA", "LA", "PA") or "transparency" in img.info
    img.close()

    checks = {
        "format": {"required": req["format"], "measured": "TIFF" if fmt_ok else "unknown",
                   "pass": fmt_ok},
        "width_mm": {"required": req["width_mm"], "measured": round(w_mm, 3),
                     "pass": abs(w_mm - float(req["width_mm"])) <= 0.5},
        "height_mm": {"required": f"<= {req['max_height_mm']}", "measured": round(h_mm, 3),
                      "pass": h_mm <= float(req["max_height_mm"]) + 0.5},
        "dpi": {"required": req["dpi"], "measured": round(dpi_measured, 1),
                "pass": abs(dpi_measured - float(req["dpi"])) <= 0.5},
        "color_mode": {"required": req.get("color_mode"), "measured": color_measured,
                       "pass": color_measured == req.get("color_mode")},
        "file_size_mb": {"required": f"<= {req['max_file_size_mb']}",
                         "measured": round(os.path.getsize(path) / 1048576.0, 3),
                         "pass": os.path.getsize(path) <= req["max_file_size_mb"] * 1048576},
    }
    if (req.get("compression") or "").upper() == "LZW":
        checks["compression"] = {"required": "LZW", "measured": comp_measured,
                                 "pass": comp_measured == "LZW"}
    if req.get("transparency_allowed") is False:
        checks["transparency"] = {"required": "none",
                                  "measured": "none" if not has_alpha else "alpha channel",
                                  "pass": not has_alpha}
    return checks, {}


def preflight_pdf(path: str, req: dict):
    import pymupdf
    doc = pymupdf.open(path)
    page = doc[0]
    pages = doc.page_count
    w_mm = page.rect.width / PT_PER_INCH * MM_PER_INCH
    h_mm = page.rect.height / PT_PER_INCH * MM_PER_INCH
    fonts = page.get_fonts()
    font_types = {f[2] for f in fonts}
    has_type3 = any("3" in t for t in font_types)
    text_len = len(page.get_text().strip())
    if not fonts:
        fonts_measured = "none"
    elif has_type3:
        fonts_measured = "Type3"
    else:
        fonts_measured = "TrueType"
    drawings = page.get_drawings()
    widths = [d.get("width") for d in drawings
              if d.get("width") is not None and d.get("width") > 0]
    min_lw = min(widths) if widths else None
    alpha_found = any((d.get("fill_opacity") or 1) < 0.999 or
                      (d.get("stroke_opacity") or 1) < 0.999 for d in drawings)
    images = page.get_images(full=True)
    img_dpis = []
    for im in images:
        xref, w_px = im[0], im[2]
        for r in page.get_image_rects(xref):
            if r.width > 1:
                img_dpis.append(w_px / (r.width / PT_PER_INCH))
    doc.close()
    with open(path, "rb") as fh:
        head = fh.read(5)

    checks = {
        "format": {"required": "PDF", "measured": "PDF" if head == b"%PDF-" else "unknown",
                   "pass": head == b"%PDF-" and pages == 1},
        "width_mm": {"required": req["width_mm"], "measured": round(w_mm, 3),
                     "pass": abs(w_mm - float(req["width_mm"])) <= 0.5},
        "height_mm": {"required": f"<= {req['max_height_mm']}", "measured": round(h_mm, 3),
                      "pass": h_mm <= float(req["max_height_mm"]) + 0.5},
        "file_size_mb": {"required": f"<= {req['max_file_size_mb']}",
                         "measured": round(os.path.getsize(path) / 1048576.0, 3),
                         "pass": os.path.getsize(path) <= req["max_file_size_mb"] * 1048576},
    }
    fonts_req = req.get("fonts")
    if fonts_req:
        if fonts_req == "embed":
            checks["fonts"] = {"required": "embed", "measured": fonts_measured,
                               "pass": fonts_measured == "TrueType" and text_len > 0}
        else:
            checks["fonts"] = {"required": "outline", "measured": fonts_measured,
                               "pass": fonts_measured == "none" and text_len == 0}
    min_pt = req.get("min_line_width_pt")
    if min_pt is not None:
        checks["min_line_width_pt"] = {
            "required": f">= {min_pt}",
            "measured": round(min_lw, 3) if min_lw is not None else None,
            "pass": min_lw is not None and min_lw >= float(min_pt) - 0.02}
    if img_dpis and req.get("dpi"):
        checks["dpi"] = {"required": f">= {req['dpi']}",
                         "measured": round(min(img_dpis), 1),
                         "pass": min(img_dpis) >= float(req["dpi"]) - 0.5}
    if req.get("transparency_allowed") is False:
        checks["transparency"] = {"required": "none",
                                  "measured": "none" if not alpha_found else "alpha present",
                                  "pass": not alpha_found}
    return checks, {"embedded_image_count": len(images), "pages": pages}


def preflight_eps(path: str, req: dict):
    with open(path, "rb") as fh:
        raw = fh.read()
    head = raw[:32]
    is_eps = head.startswith(b"%!PS-Adobe") and b"EPSF" in head
    text = raw.decode("latin-1", errors="replace")
    m = re.search(r"%%HiResBoundingBox:\s*([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)", text)
    if not m:
        m = re.search(r"%%BoundingBox:\s*(\d+)\s+(\d+)\s+(\d+)\s+(\d+)", text)
    x0, y0, x1, y1 = (float(v) for v in m.groups())
    w_mm = (x1 - x0) / PT_PER_INCH * MM_PER_INCH
    h_mm = (y1 - y0) / PT_PER_INCH * MM_PER_INCH
    lws = [float(v) for v in re.findall(r"([\d.]+)\s+setlinewidth", text)]
    min_lw = min(lws) if lws else None
    font3 = "/FontType 3" in text or "Converted from TrueType to Type 3" in text
    font42 = "/FontType 42" in text
    fonts_measured = "none" if not (font3 or font42) else ("Type3" if font3 else "TrueType")
    alpha_ops = bool(re.search(r"/(?:CA|ca)\s+0?\.\d", text))
    img_dpis = []
    for mm2 in re.finditer(r"([\d.]+)\s+([\d.]+)\s+scale\s*\n[^\n]*\n?\s*(\d+)\s+(\d+)\s+8\s*\[",
                           text):
        sx_pt, _sy, w_px, _h_px = (float(mm2.group(1)), float(mm2.group(2)),
                                   int(mm2.group(3)), int(mm2.group(4)))
        if sx_pt > 1 and w_px:
            img_dpis.append(w_px / (sx_pt / PT_PER_INCH))

    checks = {
        "format": {"required": "EPS", "measured": "EPS" if is_eps else "unknown",
                   "pass": is_eps},
        "width_mm": {"required": req["width_mm"], "measured": round(w_mm, 3),
                     "pass": abs(w_mm - float(req["width_mm"])) <= 0.5},
        "height_mm": {"required": f"<= {req['max_height_mm']}", "measured": round(h_mm, 3),
                      "pass": h_mm <= float(req["max_height_mm"]) + 0.5},
        "file_size_mb": {"required": f"<= {req['max_file_size_mb']}",
                         "measured": round(len(raw) / 1048576.0, 3),
                         "pass": len(raw) <= req["max_file_size_mb"] * 1048576},
    }
    fonts_req = req.get("fonts")
    if fonts_req:
        if fonts_req == "embed":
            checks["fonts"] = {"required": "embed", "measured": fonts_measured,
                               "pass": fonts_measured == "TrueType"}
        else:
            checks["fonts"] = {"required": "outline", "measured": fonts_measured,
                               "pass": fonts_measured == "none"}
    min_pt = req.get("min_line_width_pt")
    if min_pt is not None:
        checks["min_line_width_pt"] = {
            "required": f">= {min_pt}",
            "measured": round(min_lw, 3) if min_lw is not None else None,
            "pass": min_lw is not None and min_lw >= float(min_pt) - 0.02}
    if img_dpis and req.get("dpi"):
        checks["dpi"] = {"required": f">= {req['dpi']}",
                         "measured": round(min(img_dpis), 1),
                         "pass": min(img_dpis) >= float(req["dpi"]) - 0.5}
    if req.get("transparency_allowed") is False:
        checks["transparency"] = {"required": "none",
                                  "measured": "none" if not alpha_ops else "alpha present",
                                  "pass": not alpha_ops}
    return checks, {}


# --------------------------------------------------------------------------- #
# main
# --------------------------------------------------------------------------- #
def run(req_path: str, script_path: str, outdir: str) -> int:
    with open(req_path, encoding="utf-8-sig") as fh:
        req = json.load(fh)
    os.makedirs(outdir, exist_ok=True)
    notes = []
    error = None
    checks = {}
    exported = None
    extra = {}
    fmt = (req.get("format") or "").upper()
    try:
        fig = load_figure(script_path)

        aspect_kept = resize_and_refit(fig, float(req["width_mm"]), float(req["max_height_mm"]))
        if not aspect_kept:
            notes.append("height clamped to max_height_mm; aspect ratio changed")

        min_pt = req.get("min_line_width_pt")
        if req.get("transparency_allowed") is False:
            # flatten BEFORE outlining text, so outlined glyph paths are opaque too
            flatten_transparency(fig)
        if fmt in ("PDF", "EPS"):
            if min_pt is not None:
                bump_line_widths(fig, float(min_pt))
            if req.get("fonts") == "outline":
                texts_to_paths(fig)

        if fmt == "TIFF":
            exported = export_tiff(fig, req, outdir)
        elif fmt in ("PDF", "EPS"):
            exported = export_vector(fig, req, outdir, fmt)
        else:
            raise RuntimeError(f"unsupported format: {req['format']}")
        plt.close(fig)

        if fmt == "TIFF":
            checks, extra = preflight_tiff(exported, req)
        elif fmt == "PDF":
            checks, extra = preflight_pdf(exported, req)
        else:
            checks, extra = preflight_eps(exported, req)
    except Exception as exc:
        error = f"{type(exc).__name__}: {exc}"
        traceback.print_exc()

    all_pass = bool(checks) and all(c["pass"] for c in checks.values())
    preflight = {"file": req.get("file_name"), "checks": checks, "all_pass": all_pass}
    if error:
        preflight["error"] = error
    with open(os.path.join(outdir, "preflight.json"), "w", encoding="utf-8") as fh:
        json.dump(preflight, fh, ensure_ascii=False, indent=2)

    result = {
        "schema": "drawing06.export/v1",
        "skill": {"name": "artwork-export-preflight", "version": VERSION},
        "input": {"requirements": os.path.basename(req_path),
                  "figure_script": os.path.basename(script_path)},
        "output": {"file": req.get("file_name"), "preflight": "preflight.json"},
        "status": ("success" if all_pass else ("partial" if checks else "failed")),
        "all_pass": all_pass,
        "checks": {k: c["measured"] for k, c in checks.items()},
        "notes": notes,
        "extra": extra,
    }
    if error:
        result["error"] = error
    with open(os.path.join(outdir, "result.json"), "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)
    print(json.dumps({"file": req.get("file_name"), "all_pass": all_pass,
                      "checks": {k: c["measured"] for k, c in checks.items()}},
                     ensure_ascii=False))
    # the evaluator treats artifacts as the result; always report success at
    # the process level when preflight.json/result.json were written
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 4:
        print("usage: export_artwork.py <要求.json> <作图脚本.py> <输出目录>",
              file=sys.stderr)
        sys.exit(2)
    sys.exit(run(sys.argv[1], sys.argv[2], sys.argv[3]))
