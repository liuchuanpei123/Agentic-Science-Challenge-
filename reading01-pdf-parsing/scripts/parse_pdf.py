"""Reading 01 skill: layout-aware scientific PDF parser.

Deterministic, dependency-light parser that turns a scientific PDF into a
structured, citable JSON/Markdown document:

  * text layer detection (scanned pages are reported, never guessed)
  * running header/footer removal
  * multi-column gutter detection + column-aware reading order
  * full-width (spanning) elements kept at their true position
  * paragraph assembly, de-hyphenation, superscript/subscript preservation
  * section hierarchy (numbering depth + typography)
  * tables (PyMuPDF find_tables, pdfplumber fallback) with caption linking
  * figures (images + vector clusters) with caption linking
  * references segmentation
  * evidence anchors (page, bbox, block id) for every output unit

Engine preference: PyMuPDF -> pdfplumber. Missing engines degrade the result and
are reported in `uncertainty` / `status`, never silently replaced by guesses.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import statistics
import sys
import unicodedata
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

VERSION = "1.0.0"

LIGATURES = {
    "\ufb00": "ff", "\ufb01": "fi", "\ufb02": "fl", "\ufb03": "ffi",
    "\ufb04": "ffl", "\ufb05": "st", "\ufb06": "st", "\u00ad": "",
}
UNREADABLE = {"\ufffd", "\u25a1", "\u25af"}

MATH_CHARS = set("∑∫∏√≈≤≥≠∂∇∞αβγδεζηθικλμνξοπρστυφχψωΓΔΘΛΞΠΣΦΨΩ±×÷·⋅⟨⟩→←↔")

SECTION_ALIASES = {
    "abstract": ("abstract", "摘要"),
    "introduction": ("introduction", "引言", "前言"),
    "methods": ("methods", "method", "materials and methods", "methodology",
                "experimental section", "材料与方法", "方法"),
    "results": ("results", "result", "结果"),
    "discussion": ("discussion", "讨论"),
    "conclusion": ("conclusion", "conclusions", "结论"),
    "references": ("references", "reference", "bibliography", "works cited", "参考文献"),
    "acknowledgements": ("acknowledgements", "acknowledgments", "致谢"),
}


@dataclass
class Line:
    text: str
    bbox: Tuple[float, float, float, float]
    size: float
    bold: bool
    page: int
    block: int
    order: int
    rotated: bool = False
    zone: int = -3   # -3 unset, -2 orphan/crossing, -1 span zone, 0..n column

    @property
    def x0(self) -> float: return self.bbox[0]

    @property
    def y0(self) -> float: return self.bbox[1]

    @property
    def x1(self) -> float: return self.bbox[2]

    @property
    def y1(self) -> float: return self.bbox[3]

    @property
    def width(self) -> float: return self.bbox[2] - self.bbox[0]

    @property
    def height(self) -> float: return self.bbox[3] - self.bbox[1]


@dataclass
class Page:
    number: int
    width: float
    height: float
    engine: str
    lines: List[Line] = field(default_factory=list)
    tables: List[Dict[str, Any]] = field(default_factory=list)
    figures: List[Dict[str, Any]] = field(default_factory=list)
    text_layer: bool = True
    notes: List[str] = field(default_factory=list)


def clean_text(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    for bad, good in LIGATURES.items():
        text = text.replace(bad, good)
    return text.replace("\u00a0", " ").replace("\t", " ")


def readable_ratio(text: str) -> float:
    if not text:
        return 1.0
    bad = sum(1 for ch in text if ch in UNREADABLE or unicodedata.category(ch) == "Co")
    return 1.0 - bad / len(text)


# --------------------------------------------------------------------------- #
# extraction backends
# --------------------------------------------------------------------------- #
def extract_pymupdf(path: str, password: Optional[str]) -> Tuple[List[Page], Dict[str, Any]]:
    try:
        import pymupdf as fitz  # type: ignore
    except Exception:  # pragma: no cover
        import fitz  # type: ignore

    doc = fitz.open(path)
    meta: Dict[str, Any] = {"engine": "pymupdf", "pages": doc.page_count,
                            "pdf_metadata": {}, "encrypted": bool(doc.is_encrypted)}
    if doc.is_encrypted:
        if not doc.authenticate(password or ""):
            raise RuntimeError("encrypted PDF: password required and not provided/invalid")
        meta["password_used"] = True
    try:
        meta["pdf_metadata"] = {k: v for k, v in (doc.metadata or {}).items() if v}
    except Exception:
        pass

    pages: List[Page] = []
    for pno in range(doc.page_count):
        page = doc.load_page(pno)
        pw, ph = page.rect.width, page.rect.height
        pl = Page(number=pno + 1, width=pw, height=ph, engine="pymupdf")
        raw = page.get_text("dict")
        idx = 0
        for bno, block in enumerate(raw.get("blocks", [])):
            if block.get("type") != 0:
                continue
            for line in block.get("lines", []):
                spans = line.get("spans", [])
                if not spans:
                    continue
                text = clean_text("".join(s.get("text", "") for s in spans)).strip()
                if not text:
                    continue
                sizes = [s.get("size", 0.0) for s in spans]
                main_size = max(sizes) if sizes else 0.0
                flags = 0
                for s in spans:
                    flags |= int(s.get("flags", 0))
                bold = bool(flags & 16) or any("bold" in str(s.get("font", "")).lower() for s in spans)
                dirn = line.get("dir", (1, 0))
                rotated = abs(dirn[0] - 1.0) > 1e-3 or abs(dirn[1]) > 1e-3
                if len(spans) > 1 and main_size > 0:
                    main_baseline = max(
                        (s.get("origin", (0, 0))[1] for s in spans if s.get("size", 0) == main_size),
                        default=0.0,
                    )
                    rebuilt = []
                    for s in spans:
                        st = clean_text(s.get("text", ""))
                        ssize = s.get("size", main_size)
                        base = s.get("origin", (0, 0))[1]
                        if ssize < main_size * 0.85 and 0 < len(st.strip()) <= 8:
                            if base < main_baseline - 1.0:
                                rebuilt.append("^{" + st + "}")
                                continue
                            if base > main_baseline + 1.0:
                                rebuilt.append("_{" + st + "}")
                                continue
                        rebuilt.append(st)
                    text = "".join(rebuilt)
                pl.lines.append(Line(text=text,
                                     bbox=tuple(float(v) for v in line.get("bbox", (0, 0, 0, 0))),
                                     size=float(main_size), bold=bold, page=pno + 1,
                                     block=bno, order=idx, rotated=rotated))
                idx += 1
        try:
            pl.tables = extract_tables_pymupdf(page)
        except Exception as exc:  # pragma: no cover - engine optional
            pl.notes.append(f"table_finder_failed: {type(exc).__name__}")
        try:
            pl.figures = extract_figures_pymupdf(page)
        except Exception as exc:  # pragma: no cover
            pl.notes.append(f"figure_finder_failed: {type(exc).__name__}")
        pl.text_layer = len(pl.lines) >= 3
        if not pl.text_layer:
            pl.notes.append("no_text_layer: page looks scanned or image-only")
        pages.append(pl)
    doc.close()
    return pages, meta


def extract_tables_pymupdf(page) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    if not hasattr(page, "find_tables"):
        return out
    finder = page.find_tables()
    for tind, table in enumerate(getattr(finder, "tables", []) or []):
        rows = table.extract() or []
        if not rows:
            continue
        bbox = tuple(float(v) for v in table.bbox)
        out.append({
            "table_index": tind,
            "bbox": bbox,
            "rows": [[clean_text(c or "").strip() for c in row] for row in rows],
            "cells": [[{"text": clean_text((cell or "")).strip(), "bbox": None} for cell in row]
                      for row in rows],
            "method": "pymupdf.find_tables",
        })
    return out


def extract_figures_pymupdf(page) -> List[Dict[str, Any]]:
    figs: List[Dict[str, Any]] = []
    try:
        for info in page.get_image_info():
            bbox = tuple(float(v) for v in info.get("bbox", (0, 0, 0, 0)))
            if (bbox[2] - bbox[0]) * (bbox[3] - bbox[1]) < 4000:
                continue
            figs.append({"kind": "image", "bbox": bbox, "method": "page.get_image_info"})
    except Exception:
        pass
    try:
        rects = []
        for d in page.get_drawings():
            r = d.get("rect")
            if r is None:
                continue
            if r.width * r.height >= 2500 and r.width >= 40 and r.height >= 40:
                rects.append((r.x0, r.y0, r.x1, r.y1))
        merged: List[List[float]] = []
        for r in sorted(rects):
            placed = False
            for m in merged:
                if not (r[2] < m[0] - 4 or r[0] > m[2] + 4 or r[3] < m[1] - 4 or r[1] > m[3] + 4):
                    m[0], m[1] = min(m[0], r[0]), min(m[1], r[1])
                    m[2], m[3] = max(m[2], r[2]), max(m[3], r[3])
                    placed = True
                    break
            if not placed:
                merged.append([r[0], r[1], r[2], r[3]])
        for m in merged:
            if (m[2] - m[0]) * (m[3] - m[1]) >= 2500:
                figs.append({"kind": "vector", "bbox": tuple(m), "method": "page.get_drawings"})
    except Exception:
        pass
    return figs


def extract_pdfplumber(path: str, password: Optional[str]) -> Tuple[List[Page], Dict[str, Any]]:
    import pdfplumber  # type: ignore

    pages: List[Page] = []
    meta: Dict[str, Any] = {"engine": "pdfplumber", "pages": 0, "pdf_metadata": {},
                            "encrypted": bool(password)}
    with pdfplumber.open(path, password=password or "") as pdf:
        meta["pages"] = len(pdf.pages)
        meta["pdf_metadata"] = {k: v for k, v in (pdf.metadata or {}).items() if v and isinstance(v, str)}
        for pno, page in enumerate(pdf.pages):
            pl = Page(number=pno + 1, width=float(page.width), height=float(page.height),
                      engine="pdfplumber")
            words = page.extract_words(extra_attrs=["size", "fontname"], keep_blank_chars=False) or []
            buckets: Dict[int, List[Dict[str, Any]]] = {}
            for w in words:
                buckets.setdefault(int(round(w["top"] / 3.0)), []).append(w)
            idx = 0
            for key in sorted(buckets):
                ws = sorted(buckets[key], key=lambda w: w["x0"])
                text = clean_text(" ".join(w["text"] for w in ws)).strip()
                if not text:
                    continue
                size = max(float(w.get("size") or 0.0) for w in ws)
                bold = any("bold" in str(w.get("fontname", "")).lower() for w in ws)
                pl.lines.append(Line(text=text,
                                     bbox=(min(w["x0"] for w in ws), min(w["top"] for w in ws),
                                           max(w["x1"] for w in ws), max(w["bottom"] for w in ws)),
                                     size=size, bold=bold, page=pno + 1, block=key, order=idx))
                idx += 1
            try:
                for t in page.find_tables():
                    data = t.extract() or []
                    if not data:
                        continue
                    pl.tables.append({"table_index": len(pl.tables), "bbox": tuple(t.bbox),
                                      "rows": [[clean_text(c or "").strip() for c in row] for row in data],
                                      "cells": [[{"text": clean_text((c or "")).strip(), "bbox": None}
                                                 for c in row] for row in data],
                                      "method": "pdfplumber.find_tables"})
            except Exception:
                pass
            try:
                for im in page.images:
                    bb = (float(im["x0"]), float(im["top"]), float(im["x1"]), float(im["bottom"]))
                    if (bb[2] - bb[0]) * (bb[3] - bb[1]) >= 4000:
                        pl.figures.append({"kind": "image", "bbox": bb, "method": "page.images"})
            except Exception:
                pass
            pl.text_layer = len(pl.lines) >= 3
            if not pl.text_layer:
                pl.notes.append("no_text_layer: page looks scanned or image-only")
            pages.append(pl)
    return pages, meta


# --------------------------------------------------------------------------- #
# layout analysis
# --------------------------------------------------------------------------- #
def page_body_band(page: Page) -> Tuple[float, float]:
    return page.height * 0.06, page.height * 0.94


def detect_margins(pages: List[Page]) -> Dict[int, set]:
    """Mark running headers/footers: cross-page frequency + pattern rules.

    Single-page papers have no repetition to learn from, so margin-band lines that
    look like running heads (journal/preprint/DOI patterns) or page numbers are
    marked as well. Only lines inside the 6% top/bottom bands are ever considered.
    """
    freq: Dict[str, int] = {}
    cands: Dict[int, Dict[int, str]] = {}
    for p in pages:
        cands[p.number] = {}
        top, bottom = page_body_band(p)
        for ln in p.lines:
            if ln.y1 <= top or ln.y0 >= bottom:
                norm = re.sub(r"\d+", "#", ln.text.strip().lower())
                norm = re.sub(r"\s+", " ", norm)
                if not norm:
                    continue
                cands[p.number][ln.order] = norm
                freq[norm] = freq.get(norm, 0) + 1
    threshold = 2 if len(pages) <= 3 else max(2, int(0.35 * len(pages)))
    running_pat = re.compile(
        r"(journal|proceedings|preprint|conference|symposium|arxiv|doi:|issn|"
        r"copyright|\u00a9|\(c\)\s*#|vol\.?\s*#|#\s*\(#\)\s*#-#|page # of #)", re.I)
    out: Dict[int, set] = {}
    for pno, mapping in cands.items():
        marked = set()
        for order, norm in mapping.items():
            if freq.get(norm, 0) >= threshold:
                marked.add(order)
                continue
            if re.fullmatch(r"(page\s*)?[-\u2013\u2014]?\s*#{1,4}\s*[-\u2013\u2014]?", norm):
                marked.add(order)
                continue
            if running_pat.search(norm):
                marked.add(order)
        out[pno] = marked
    return out


def detect_gutters(pages: List[Page], margins: Dict[int, set]) -> Dict[int, List[Tuple[float, float]]]:
    out: Dict[int, List[Tuple[float, float]]] = {}
    for p in pages:
        body = [ln for ln in p.lines if ln.order not in margins.get(p.number, set()) and not ln.rotated]
        if not body:
            out[p.number] = [(0.0, p.width)]
            continue
        # coverage histogram over x, built ONLY from narrow (columnar) lines so
        # that full-width elements (title, spanning abstract) cannot close the
        # gutter between columns
        cov_lines = [ln for ln in body if ln.width < p.width * 0.6] or body
        cov = [0] * int(p.width + 2)
        for ln in cov_lines:
            a = max(0, int(ln.x0))
            b = min(int(p.width) + 1, int(ln.x1) + 1)
            for x in range(a, b):
                cov[x] += 1
        # a few centered elements (author lines, page numbers) may cross the
        # gutter; treat x as covered only when coverage is clearly column-like
        nonzero = [c for c in cov if c > 0]
        median_cov = statistics.median(nonzero) if nonzero else 0
        thr = max(2, int(median_cov * 0.25))
        min_gap_px = max(12, int(p.width * 0.015))
        gaps: List[Tuple[int, int]] = []
        run_start = None
        for x, c in enumerate(cov):
            if c < thr:
                if run_start is None:
                    run_start = x
            else:
                if run_start is not None:
                    if x - run_start >= min_gap_px:
                        gaps.append((run_start, x))
                    run_start = None
        mid_gaps = [(a, b) for a, b in gaps if b > p.width * 0.18 and a < p.width * 0.82]
        merged: List[Tuple[float, float]] = []
        for a, b in mid_gaps:
            if merged and a <= merged[-1][1] + 2:
                merged[-1] = (merged[-1][0], float(b))
            else:
                merged.append((float(a), float(b)))

        def n_lines(iv: Tuple[float, float]) -> int:
            return sum(1 for ln in cov_lines if iv[0] <= (ln.x0 + ln.x1) / 2.0 < iv[1])

        min_share = max(1, int(0.1 * len(cov_lines)))
        kept_cuts: List[float] = []
        for a, b in merged:
            trial = sorted(kept_cuts + [(a + b) / 2.0])
            edges_t = [0.0] + trial + [p.width]
            ivs = [(edges_t[i], edges_t[i + 1]) for i in range(len(edges_t) - 1)]
            if all(n_lines(iv) >= min_share for iv in ivs):
                kept_cuts = trial
        edges = [0.0] + sorted(kept_cuts) + [p.width]
        intervals = [(edges[i], edges[i + 1]) for i in range(len(edges) - 1)]
        if len(intervals) > 4:
            intervals = [(0.0, p.width)]
        out[p.number] = intervals
    return out


def column_of(line: Line, intervals: Sequence[Tuple[float, float]]) -> Optional[int]:
    span_cols = [i for i, (a, b) in enumerate(intervals)
                 if line.x1 > a + 2 and line.x0 < b - 2]
    if not span_cols:
        return None
    return span_cols[0] if len(span_cols) == 1 else None


def reading_order(page: Page, intervals: Sequence[Tuple[float, float]],
                  margins: set) -> List[Tuple[str, Any]]:
    """Column-aware reading order with zone tagging.

    Zones (stored on each Line.zone, used later by paragraph assembly):
      0..n-1  a column interval
      -1      spanning block zone (wide lines + narrow lines inside their y-range)
      -2      narrow lines crossing the gutter that belong to no column (rare)
    Wide spanning elements split the page into vertical bands; column content is
    ordered top-to-bottom inside each band, columns left-to-right, and spanning
    elements stay at their true position.
    """
    body = [ln for ln in page.lines if ln.order not in margins and not ln.rotated]
    rotated = [ln for ln in page.lines if ln.rotated]

    crossing: List[Line] = []
    for ln in body:
        c = column_of(ln, intervals)
        if c is None:
            crossing.append(ln)
        else:
            ln.zone = c
    spans = [ln for ln in crossing if ln.width > page.width * 0.55] or crossing
    for ln in spans:
        ln.zone = -1

    # narrow crossing lines and short column lines inside a spanning block's
    # y-range (e.g. the last line of a spanning abstract) join the span zone
    span_ids = set(id(ln) for ln in spans)
    span_sorted = sorted(spans, key=lambda l: (l.y0, l.x0))
    span_index = {id(ln): i for i, ln in enumerate(span_sorted)}
    for ln in body:
        if id(ln) in span_ids:
            continue
        yc = (ln.y0 + ln.y1) / 2.0
        if any(y0 - 8 <= yc <= y1 + 8 for y0, y1 in ((s.y0, s.y1) for s in span_sorted)):
            ln.zone = -1
        elif ln.zone == -3:
            ln.zone = -2

    def band_above(y0: float) -> int:
        """Number of spanning lines that end clearly above y0."""
        return sum(1 for s in span_sorted if s.y1 < y0 - 2)

    def col_of_bbox(bbox: Sequence[float]) -> int:
        cx = (bbox[0] + bbox[2]) / 2.0
        for i, (a, b) in enumerate(intervals):
            if a <= cx < b:
                return i
        return -2

    items: List[Tuple[Any, ...]] = []
    for ln in body:
        if id(ln) in span_index:
            items.append((span_index[id(ln)], 0, 0, ln.y0, ln.x0, ln))
        elif ln.zone == -1:
            yc = (ln.y0 + ln.y1) / 2.0
            idx = next((i for i, s in enumerate(span_sorted)
                        if s.y0 - 8 <= yc <= s.y1 + 8), None)
            items.append((idx if idx is not None else band_above(ln.y0), 1, 0, ln.y0, ln.x0, ln))
        else:
            items.append((band_above(ln.y0), 2, ln.zone, ln.y0, ln.x0, ln))
    tables = [dict(t, kind="table") for t in page.tables]
    for t in tables:
        items.append((band_above(t["bbox"][1]), 2, col_of_bbox(t["bbox"]),
                      t["bbox"][1], t["bbox"][0], t))
    for f in page.figures:
        items.append((band_above(f["bbox"][1]), 2, col_of_bbox(f["bbox"]),
                      f["bbox"][1], f["bbox"][0], dict(f, kind="figure")))
    items.sort(key=lambda x: (x[0], x[1], x[2], x[3], x[4]))
    ordered: List[Tuple[str, Any]] = []
    for it in items:
        obj = it[5]
        ordered.append(("line" if isinstance(obj, Line) else obj.get("kind", "obj"), obj))
    for ln in rotated:
        ln.zone = -2
        ordered.append(("margin_line", ln))
    return ordered


def is_heading(text: str, size: float, bold: bool, body_size: float) -> Optional[Tuple[int, str]]:
    t = text.strip()
    if not t or len(t) > 160:
        return None
    low = t.lower().rstrip(":. ")
    for canonical, aliases in SECTION_ALIASES.items():
        if low in aliases:
            return (1, canonical)
    m = re.match(r"^(\d+(?:\.\d+){0,3})\.?\s+([A-Z\u4e00-\u9fff].{0,120})$", t)
    if m and size >= body_size * 0.95:
        depth = m.group(1).count(".") + 1
        return (min(depth, 4), "numbered")
    if re.match(r"^(figure|fig\.?|table|scheme|algorithm)\s*\d+", low):
        return None
    if size >= body_size * 1.15 and len(t) <= 120:
        return (1 if size >= body_size * 1.35 else 2, "sized")
    if bold and size >= body_size * 0.95 and len(t) <= 90 and not t.endswith((".", "。", ",", "，")):
        if t[0].isupper() or re.match(r"^[\u4e00-\u9fff]", t):
            return (2, "bold")
    return None


def assemble(text_items: List[Dict[str, Any]], body_size: float) -> List[Dict[str, Any]]:
    paragraphs: List[Dict[str, Any]] = []
    buf: List[Dict[str, Any]] = []

    def flush():
        if not buf:
            return
        text = ""
        for k, item in enumerate(buf):
            t = item["text"]
            if k and buf[k - 1]["text"].endswith("-") and t[:1].islower():
                text = text[:-1] + t
            else:
                text = (text + " " + t) if text else t
        paragraphs.append({
            "text": re.sub(r"\s+", " ", text).strip(),
            "page": buf[0]["page"],
            "bbox": [round(min(i["bbox"][0] for i in buf), 2), round(min(i["bbox"][1] for i in buf), 2),
                     round(max(i["bbox"][2] for i in buf), 2), round(max(i["bbox"][3] for i in buf), 2)],
            "x0_first": round(buf[0]["bbox"][0], 2),
            "column": buf[0]["column"],
            "lines": len(buf),
            "confidence": round(min(i["confidence"] for i in buf), 3),
            "is_caption": any(i.get("is_caption") for i in buf),
            "is_equation": any(i.get("is_equation") for i in buf),
        })
        buf.clear()

    for item in text_items:
        kind = item["kind"]
        if kind != "line":
            flush()
            continue
        if item.get("heading_level"):
            flush()
            paragraphs.append({
                "text": item["text"], "page": item["page"], "bbox": item["bbox"],
                "column": item["column"], "lines": 1, "heading": True,
                "level": item["heading_level"], "confidence": item["confidence"],
            })
            continue
        if item.get("is_caption") or item.get("is_equation"):
            flush()
            item = dict(item)
            item["is_caption"] = bool(item.get("is_caption"))
            buf.append(item)
            flush()
            continue
        if buf:
            prev = buf[-1]
            same_page = prev["page"] == item["page"]
            same_col = prev["column"] == item["column"]
            gap = item["bbox"][1] - prev["bbox"][3]
            height = max(1.0, prev["bbox"][3] - prev["bbox"][1])
            big_gap = gap > max(6.0, height * 1.35)
            dx = item["bbox"][0] - prev["bbox"][0]
            indent_break = dx > 7 and len(prev["text"]) > 30
            if (not same_page) or (not same_col) or big_gap or indent_break:
                flush()
        buf.append(item)
    flush()
    return paragraphs


# --------------------------------------------------------------------------- #
# document assembly
# --------------------------------------------------------------------------- #
def merge_caption_continuations(paragraphs: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Re-attach continuation lines that were flushed after a caption line."""
    out: List[Dict[str, Any]] = []
    for par in paragraphs:
        if out:
            prev = out[-1]
            if (prev.get("is_caption") and not prev.get("heading")
                    and not par.get("heading") and not par.get("is_caption")
                    and par["page"] == prev["page"] and par["column"] == prev["column"]
                    and -6 <= par["bbox"][1] - prev["bbox"][3] <= 14
                    and abs(par.get("x0_first", par["bbox"][0]) - prev.get("x0_first", prev["bbox"][0])) <= 6
                    and len(par["text"]) <= 250):
                prev["text"] = (prev["text"] + " " + par["text"]).strip()
                prev["bbox"][3] = par["bbox"][3]
                prev["lines"] += par.get("lines", 1)
                continue
        out.append(par)
    return out


def sec_key(name: str) -> str:
    low = name.lower().strip().rstrip(":. ")
    for canonical, aliases in SECTION_ALIASES.items():
        if low in aliases:
            return canonical
    return low


def pick_caption(captions: List[Dict[str, Any]], bbox: Sequence[float], page: int,
                 kind: str) -> Optional[Dict[str, Any]]:
    best, best_d = None, 1e9
    for cap in captions:
        if cap["page"] != page:
            continue
        if kind == "table" and not re.match(r"^table", cap["text"], re.I):
            continue
        if kind == "figure" and not re.match(r"^(figure|fig)", cap["text"], re.I):
            continue
        dy = min(abs(cap["bbox"][1] - bbox[3]), abs(bbox[1] - cap["bbox"][3]))
        dx = abs(cap["bbox"][0] - bbox[0])
        if dy < 90 and dx < 220 and dy < best_d:
            best, best_d = cap, dy
    return best


def guess_front_matter(ordered_pages: List[Dict[str, Any]],
                       body_size: float) -> Tuple[Optional[str], List[str]]:
    if not ordered_pages:
        return None, []
    first = ordered_pages[0]
    lines = [b for b in first["blocks"] if b["kind"] == "line" and "heading_level" not in b]
    title_lines: List[str] = []
    for b in lines[:6]:
        if b["size"] >= body_size * 1.6 and len(b["text"]) <= 200:
            title_lines.append(b["text"])
        elif title_lines and b["size"] >= body_size * 1.3 and len(b["text"]) <= 200:
            title_lines.append(b["text"])
        elif title_lines:
            break
    authors: List[str] = []
    if title_lines:
        rest = lines[len(title_lines):len(title_lines) + 3]
        for b in rest:
            if b["size"] >= body_size * 1.55:
                break
            if re.search(r"[A-Z][a-z]+,|@|University|Institute|Department|大学|学院|研究所", b["text"]) \
                    or re.search(r"^[A-Z][a-z]+ [A-Z][a-z]+", b["text"]):
                authors.append(b["text"])
    return (" ".join(title_lines) if title_lines else None), authors


def parse_pdf(path: str, password: Optional[str] = None) -> Dict[str, Any]:
    errors: List[str] = []
    pages: List[Page] = []
    meta: Dict[str, Any] = {}
    try:
        pages, meta = extract_pymupdf(path, password)
    except Exception as exc:
        errors.append(f"pymupdf_failed: {type(exc).__name__}: {exc}")
    if not pages or sum(len(p.lines) for p in pages) < 3 * len(pages or [1]):
        try:
            alt_pages, alt_meta = extract_pdfplumber(path, password)
            if sum(len(p.lines) for p in alt_pages) > sum(len(p.lines) for p in pages):
                pages, meta = alt_pages, alt_meta
                errors.append("fell_back_to_pdfplumber")
        except Exception as exc:
            errors.append(f"pdfplumber_failed: {type(exc).__name__}: {exc}")

    uncertainty: List[str] = list(errors)
    if not pages:
        return {"status": "failed", "reason": "no_extractable_content", "errors": errors,
                "uncertainty": uncertainty, "pages": [], "document": {}, "meta": meta}

    margins = detect_margins(pages)
    gutters = detect_gutters(pages, margins)

    weights: List[float] = []
    for p in pages:
        for ln in p.lines:
            if ln.order in margins.get(p.number, set()) or ln.rotated:
                continue
            weights.extend([ln.size] * max(1, len(ln.text)))
    body_size = statistics.median(weights) if weights else 10.0

    ordered_pages: List[Dict[str, Any]] = []
    all_text_items: List[Dict[str, Any]] = []
    real_lines = 0.0
    good_lines = 0.0

    for p in pages:
        items = reading_order(p, gutters[p.number], margins.get(p.number, set()))
        page_items: List[Dict[str, Any]] = []
        for kind, obj in items:
            if kind in ("line", "margin_line"):
                ln: Line = obj
                ratio = readable_ratio(ln.text)
                real_lines += 1
                good_lines += ratio
                heading = is_heading(ln.text, ln.size, ln.bold, body_size)
                conf = round(min(1.0, 0.55 + 0.45 * ratio), 3)
                line_in_table = any(
                    tb["bbox"][0] - 2 <= ln.x0 and ln.x1 <= tb["bbox"][2] + 2
                    and tb["bbox"][1] - 2 <= ln.y0 and ln.y1 <= tb["bbox"][3] + 2
                    for tb in p.tables)
                is_eq = bool(re.search(r"=.*\(\d{1,3}\)\s*$", ln.text)) and len(ln.text) <= 200
                cap_m = re.match(r"^\s*(figure|fig\.?|table|scheme|algorithm)\s*\d+\s*[.:)\u3011\uff09]", ln.text, re.I)
                rec = {
                    "kind": "table_text" if line_in_table else ("margin_text" if kind == "margin_line" else "line"),
                    "text": ln.text, "page": p.number, "bbox": list(ln.bbox),
                    "size": round(ln.size, 2), "bold": ln.bold,
                    "column": ln.zone, "confidence": conf,
                    "is_caption": bool(cap_m),
                    "is_equation": is_eq,
                }
                if kind == "line" and heading:
                    rec["heading_level"] = heading[0]
                    rec["heading_type"] = heading[1]
                page_items.append(rec)
                if kind == "line" and not line_in_table:
                    all_text_items.append(rec)
            else:
                bbox = [round(v, 2) for v in obj["bbox"]]
                rec = {"kind": kind, "page": p.number, "bbox": bbox}
                if kind == "table":
                    rec.update({"rows": obj["rows"], "method": obj["method"],
                                "table_index": obj.get("table_index")})
                else:
                    rec.update({"method": obj["method"], "figure_kind": obj.get("kind")})
                page_items.append(rec)
        ordered_pages.append({
            "page": p.number, "width": round(p.width, 2), "height": round(p.height, 2),
            "engine": p.engine, "columns": len(gutters[p.number]),
            "column_intervals": [[round(a, 1), round(b, 1)] for a, b in gutters[p.number]],
            "text_layer": p.text_layer, "notes": p.notes,
            "block_count": len(page_items), "blocks": page_items,
        })

    paragraphs = assemble(all_text_items, body_size)
    paragraphs = merge_caption_continuations(paragraphs)

    sections: List[Dict[str, Any]] = []
    current: Dict[str, Any] = {"title": "_preamble", "level": 0, "paragraphs": [], "page": 1}
    for par in paragraphs:
        if par.get("heading"):
            if current["paragraphs"] or current["title"] != "_preamble":
                sections.append(current)
            current = {"title": par["text"], "level": par["level"],
                       "page": par["page"], "bbox": par["bbox"], "paragraphs": []}
        else:
            current["paragraphs"].append(par)
    sections.append(current)

    tables: List[Dict[str, Any]] = []
    figures: List[Dict[str, Any]] = []
    caption_pars = [p for p in paragraphs if re.match(
        r"^(figure|fig\.?|table|scheme|algorithm)\s*\d+\s*[.:)\u3011\uff09]", p["text"], re.I)]
    ti = fi = 0
    for pg in ordered_pages:
        for blk in pg["blocks"]:
            if blk["kind"] == "table":
                ti += 1
                cap = pick_caption(caption_pars, blk["bbox"], pg["page"], "table")
                tables.append({
                    "id": f"T{ti}", "page": blk["page"], "bbox": blk["bbox"],
                    "n_rows": len(blk["rows"]), "n_cols": max((len(r) for r in blk["rows"]), default=0),
                    "rows": blk["rows"], "method": blk["method"],
                    "caption": cap["text"] if cap else None,
                    "caption_page": cap["page"] if cap else None,
                })
            elif blk["kind"] == "figure":
                fi += 1
                cap = pick_caption(caption_pars, blk["bbox"], pg["page"], "figure")
                figures.append({
                    "id": f"F{fi}", "page": blk["page"], "bbox": blk["bbox"],
                    "detector": blk["method"], "figure_kind": blk.get("figure_kind"),
                    "caption": cap["text"] if cap else None,
                    "caption_page": cap["page"] if cap else None,
                })

    refs: List[Dict[str, Any]] = []
    ref_section = next((s for s in sections if sec_key(s["title"]) == "references"), None)
    if ref_section:
        for par in ref_section["paragraphs"]:
            parts = re.split(r"(?=\[\d{1,3}\]\s)", par["text"])
            parts = [p.strip() for p in parts if p.strip()]
            for part in parts:
                refs.append({"page": par["page"], "bbox": par["bbox"], "text": part})
        if not refs:
            uncertainty.append("references_section_present_but_no_entries_recovered")

    title, authors = guess_front_matter(ordered_pages, body_size)

    formulas = []
    for pg in ordered_pages:
        for blk in pg["blocks"]:
            if blk["kind"] != "line":
                continue
            t = blk["text"].strip()
            m = re.search(r"\((\d{1,3})\)$", t)
            if m and (MATH_CHARS & set(t) or "=" in t) and len(t) <= 200:
                formulas.append({"label": m.group(1), "text": t,
                                 "page": pg["page"], "bbox": blk["bbox"]})

    scanned_pages = [p["page"] for p in ordered_pages if not p["text_layer"]]
    if scanned_pages:
        uncertainty.append(f"pages_without_text_layer:{scanned_pages}")

    coverage = (good_lines / real_lines) if real_lines else 0.0
    status = "success"
    if not paragraphs:
        status = "partial"
        uncertainty.append("no_paragraphs_recovered")
    elif scanned_pages:
        status = "partial"
    if coverage < 0.95:
        uncertainty.append(f"unreadable_characters_ratio:{round(1 - coverage, 3)}")
    if any(len(g) > 3 for g in gutters.values()):
        uncertainty.append("multi_column_gt3_detected_order_heuristic")

    document = {
        "title": title,
        "authors": authors,
        "abstract": next((p["text"] for s in sections if sec_key(s["title"]) == "abstract"
                          for p in s["paragraphs"]), None),
        "sections": [{"title": s["title"], "level": s["level"], "page": s["page"],
                      "paragraphs": s["paragraphs"]} for s in sections],
        "tables": tables, "figures": figures, "formulas": formulas, "references": refs,
    }
    return {
        "status": status,
        "meta": meta,
        "pages": ordered_pages,
        "document": document,
        "uncertainty": uncertainty,
        "stats": {
            "pages": len(ordered_pages),
            "paragraphs": len(paragraphs),
            "tables": len(tables),
            "figures": len(figures),
            "formulas": len(formulas),
            "references": len(refs),
            "text_coverage": round(coverage, 3),
            "body_font_size": round(body_size, 2),
            "scanned_pages": scanned_pages,
        },
    }


# --------------------------------------------------------------------------- #
# rendering
# --------------------------------------------------------------------------- #
def render_markdown(parsed: Dict[str, Any]) -> str:
    doc = parsed.get("document", {})
    out: List[str] = []
    if doc.get("title"):
        out.append(f"# {doc['title']}\n")
    if doc.get("authors"):
        out.append("*" + " · ".join(doc["authors"]) + "*\n")
    for sec in doc.get("sections", []):
        if sec["title"] != "_preamble":
            out.append(f"\n{'#' * min(6, max(2, sec['level'] + 1))} {sec['title']}  "
                       f"<!-- page {sec['page']} -->\n")
        for par in sec["paragraphs"]:
            txt = par["text"]
            if par.get("heading"):
                out.append(f"**{txt}**")
                continue
            out.append(f"{txt}  <sup>p.{par['page']} {par['bbox'][0]},{par['bbox'][1]}</sup>\n")
    if doc.get("tables"):
        out.append("\n## Tables\n")
        for t in doc["tables"]:
            out.append(f"\n**{t['id']} (page {t['page']})** {t['caption'] or ''}\n")
            rows = t["rows"]
            if rows:
                width = max(len(r) for r in rows)
                out.append("| " + " | ".join((rows[0] + [""] * width)[:width]) + " |")
                out.append("|" + "---|" * width)
                for r in rows[1:]:
                    out.append("| " + " | ".join((r + [""] * width)[:width]) + " |")
    if doc.get("figures"):
        out.append("\n## Figures\n")
        for f in doc["figures"]:
            out.append(f"- {f['id']} page {f['page']} bbox={f['bbox']} {f['caption'] or '(no caption)'}")
    if doc.get("formulas"):
        out.append("\n## Formulas\n")
        for f in doc["formulas"]:
            out.append(f"- ({f['label']}) p.{f['page']}: {f['text']}")
    if doc.get("references"):
        out.append("\n## References\n")
        for r in doc["references"]:
            out.append(f"- [p.{r['page']}] {r['text']}")
    return "\n".join(out) + "\n"


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Layout-aware scientific PDF parser")
    ap.add_argument("pdf")
    ap.add_argument("--out", default=None, help="output directory (default: alongside pdf)")
    ap.add_argument("--password", default=os.environ.get("PDF_PASSWORD"))
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)

    parsed = parse_pdf(args.pdf, args.password)
    outdir = args.out or os.path.dirname(os.path.abspath(args.pdf))
    os.makedirs(outdir, exist_ok=True)
    with open(args.pdf, "rb") as fh:
        digest = hashlib.sha256(fh.read()).hexdigest()

    result = {
        "schema": "reading01.parse/v1",
        "skill": {"name": "sci-pdf-layout-parser", "version": VERSION},
        "input": {"pdf": os.path.basename(args.pdf), "sha256": digest,
                  "size_bytes": os.path.getsize(args.pdf)},
        "status": parsed["status"],
        "document": parsed.get("document", {}),
        "pages": parsed.get("pages", []),
        "uncertainty": parsed.get("uncertainty", []),
        "stats": parsed.get("stats", {}),
        "engine": parsed.get("meta", {}),
    }
    rp = os.path.join(outdir, "result.json")
    with open(rp, "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)
    with open(os.path.join(outdir, "document.md"), "w", encoding="utf-8") as fh:
        fh.write(render_markdown(parsed))
    with open(os.path.join(outdir, "blocks.jsonl"), "w", encoding="utf-8") as fh:
        for pg in parsed.get("pages", []):
            for blk in pg["blocks"]:
                fh.write(json.dumps({"page": pg["page"], **blk}, ensure_ascii=False) + "\n")
    if not args.quiet:
        print(json.dumps({"status": result["status"], "out": rp,
                          "stats": result["stats"], "uncertainty": result["uncertainty"]},
                         ensure_ascii=False, indent=2))
    return 0 if result["status"] in ("success", "partial") else 2


if __name__ == "__main__":
    sys.exit(main())
