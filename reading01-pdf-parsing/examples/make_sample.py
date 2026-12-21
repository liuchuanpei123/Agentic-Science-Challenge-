"""Generate a small synthetic two-column paper used as the skill's demo input.

The PDF is produced locally (never shipped in the submission package, which must
stay text-only). It contains the layout traps the skill targets:

  page 1-2 : running header + page number footer, two columns, spanning abstract,
             numbered sections (1, 2, 2.1), equation (1), Table 1 with caption,
             Figure 1 as a vector drawing with caption, references section
  page 3   : image-only page (no text layer) to exercise the scanned-page report

Usage:
    python make_sample.py --out sample_two_column.pdf
"""

from __future__ import annotations

import argparse
import os

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (BaseDocTemplate, Frame, NextPageTemplate,
                                PageTemplate, Paragraph, Spacer, Table, TableStyle)


def build(path: str) -> None:
    styles = {
        "title": ParagraphStyle("title", fontName="Helvetica-Bold", fontSize=17, leading=21,
                                spaceAfter=6),
        "authors": ParagraphStyle("authors", fontName="Helvetica", fontSize=9.5, leading=12,
                                  spaceAfter=4, alignment=1),
        "abstract": ParagraphStyle("abstract", fontName="Helvetica", fontSize=8.5, leading=11,
                                   leftIndent=14, rightIndent=14, spaceAfter=6),
        "h1": ParagraphStyle("h1", fontName="Helvetica-Bold", fontSize=11, leading=14,
                             spaceBefore=8, spaceAfter=4),
        "h2": ParagraphStyle("h2", fontName="Helvetica-Bold", fontSize=9.5, leading=12,
                             spaceBefore=6, spaceAfter=3),
        "body": ParagraphStyle("body", fontName="Helvetica", fontSize=8.6, leading=11.4,
                               spaceAfter=4, firstLineIndent=10),
        "caption": ParagraphStyle("caption", fontName="Helvetica", fontSize=7.6, leading=9.6,
                                  spaceBefore=3, spaceAfter=6),
    }

    doc = BaseDocTemplate(path, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm,
                          topMargin=20 * mm, bottomMargin=32 * mm,
                          title="Deterministic two-column test paper",
                          author="Skill self-test")

    width, height = A4
    top_h = 118                      # spanning band for title / abstract only
    body_top = height - 20 * mm - top_h
    body_bottom = 18 * mm
    col_gap = 7 * mm
    col_w = (width - 36 * mm - col_gap) / 2.0

    def deco(canv, _doc):
        canv.saveState()
        canv.setFont("Helvetica", 7)
        canv.drawString(18 * mm, height - 12 * mm,
                        "Journal of Synthetic Layout Tests 12 (2026) 1-6")
        canv.drawRightString(width - 18 * mm, height - 12 * mm, "Preprint - not for citation")
        canv.drawCentredString(width / 2.0, 10 * mm, str(canv.getPageNumber()))
        canv.restoreState()

    frames_p1 = [
        Frame(18 * mm, body_top, width - 36 * mm, top_h - 6 * mm, id="span", showBoundary=0),
        Frame(18 * mm, body_bottom, col_w, body_top - body_bottom, id="left", showBoundary=0),
        Frame(18 * mm + col_w + col_gap, body_bottom, col_w, body_top - body_bottom, id="right",
              showBoundary=0),
    ]
    frames_p2 = [
        Frame(18 * mm, body_bottom, col_w, height - 20 * mm - body_bottom, id="left", showBoundary=0),
        Frame(18 * mm + col_w + col_gap, body_bottom, col_w, height - 20 * mm - body_bottom,
              id="right", showBoundary=0),
    ]
    frames_img = [Frame(18 * mm, body_bottom, width - 36 * mm,
                        height - 20 * mm - body_bottom, id="full", showBoundary=0)]

    doc.addPageTemplates([
        PageTemplate(id="first", frames=frames_p1, onPage=deco),
        PageTemplate(id="two", frames=frames_p2, onPage=deco),
        PageTemplate(id="img", frames=frames_img, onPage=deco),
    ])

    story = []
    story.append(Paragraph("Deterministic Two-Column Parsing of Scientific PDFs", styles["title"]))
    story.append(Paragraph("A. Example<super>1</super>, B. Sample<super>2</super>, C. Tester<super>1</super>",
                           styles["authors"]))
    story.append(Paragraph(
        "<b>Abstract.</b> We describe a synthetic two-column paper whose layout exercises column "
        "detection, running header removal, table extraction, formula preservation and evidence "
        "anchoring. The paper contains no real scientific claim; every string is written for parser "
        "testing. Section 2 introduces the layout, Section 2.1 the equation, and Table 1 reports the "
        "control parameters.", styles["abstract"]))
    story.append(NextPageTemplate("two"))

    story.append(Paragraph("1 Introduction", styles["h1"]))
    story.append(Paragraph(
        "Two-column layouts are the default in life-science and physics publishing. A naive text "
        "extractor concatenates the right column of one paragraph onto the left column of the next, "
        "producing sentences that read fluently but are wrong. Column-aware reading order is therefore "
        "a prerequisite for any downstream question answering or knowledge extraction step.", styles["body"]))
    story.append(Paragraph(
        "Running headers and page numbers must be removed before paragraph assembly, otherwise they "
        "appear in the middle of the body text. This test paper repeats the same header on every page "
        "so that the removal rule can be verified by inspection.", styles["body"]))

    story.append(Paragraph("2 Methods", styles["h1"]))
    story.append(Paragraph(
        "The parser estimates a body font size from character-weighted medians, detects vertical "
        "gutters from an x-coverage histogram, assigns every line to a column interval, and keeps "
        "full-width elements at their true vertical position. Paragraph boundaries follow vertical "
        "gaps and indentation changes within a column.", styles["body"]))
    story.append(Paragraph("2.1 Signal model", styles["h2"]))
    story.append(Paragraph(
        "The response is modelled as a Gaussian with noise, giving Equation (1):", styles["body"]))
    story.append(Paragraph(
        "y = a<super>2</super> sin(t) + e,&#160;&#160;&#160;(1)", styles["body"]))
    story.append(Paragraph(
        "where t is the phase, a the amplitude and e Gaussian noise. The superscript and the "
        "equation number must survive extraction verbatim.", styles["body"]))

    story.append(Paragraph("3 Results", styles["h1"]))
    story.append(Paragraph(
        "Table 1 lists the synthetic control parameters used in every run. The table is a real "
        "Platypus table, so cell ownership and row order can be checked against the PDF.", styles["body"]))
    data = [["Run", "Amplitude a", "Phase (deg)", "Noise sd"],
            ["R1", "1.00", "0", "0.05"],
            ["R2", "1.25", "30", "0.05"],
            ["R3", "1.50", "60", "0.10"]]
    table = Table(data, colWidths=[16 * mm, 26 * mm, 24 * mm, 22 * mm])
    table.setStyle(TableStyle([
        ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 7.5),
        ("FONT", (0, 1), (-1, -1), "Helvetica", 7.5),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
        ("BACKGROUND", (0, 0), (-1, 0), colors.Color(0.93, 0.93, 0.93)),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
    ]))
    story.append(table)
    story.append(Paragraph(
        "<b>Table 1.</b> Synthetic control parameters. Amplitude and phase are unitless test values, "
        "not measurements.", styles["caption"]))
    story.append(Paragraph(
        "Figure 1 shows the vector drawing that the figure detector must pick up; it carries no "
        "scientific meaning.", styles["body"]))
    story.append(Spacer(1, 4))
    drawing = Table([[""]], colWidths=[28 * mm], rowHeights=[16 * mm])
    drawing.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.8, colors.black),
                                 ("BACKGROUND", (0, 0), (-1, -1), colors.Color(0.88, 0.92, 0.98))]))
    story.append(drawing)
    story.append(Paragraph(
        "<b>Figure 1.</b> Placeholder vector block standing in for a plotted figure.", styles["caption"]))
    story.append(Paragraph(
        "After extraction, the caption of Table 1 must stay attached to the table and the caption of "
        "Figure 1 attached to the drawing, even though both sit in the right column.", styles["body"]))
    story.append(Paragraph(
        "Cross-page continuation is exercised by this paper as well: the discussion and reference "
        "list intentionally overflow onto the second page, so a parser must keep the reading order "
        "stable when a paragraph continues on the next page instead of restarting the column walk "
        "mid-paragraph.", styles["body"]))
    story.append(Paragraph(
        "Reproducibility requires that the same input always yields the same block sequence. The "
        "self-check script therefore runs the parser twice and compares the JSON output byte for "
        "byte, failing loudly on any nondeterminism introduced by sorting or hashing.", styles["body"]))

    story.append(Paragraph("4 Discussion", styles["h1"]))
    story.append(Paragraph(
        "The main failure modes are: missing text layer, gutters narrower than the detection "
        "threshold, and tables whose rules are absent so that column boundaries must be inferred. "
        "Each failure is reported in the uncertainty list instead of being silently patched.", styles["body"]))
    story.append(Paragraph(
        "Because the pipeline is deterministic, repeated runs on the same file produce byte-identical "
        "result.json apart from timestamps, which makes auditing straightforward.", styles["body"]))

    story.append(Paragraph("5 Limitations", styles["h1"]))
    story.append(Paragraph(
        "The synthetic paper covers two text columns, a spanning abstract, one ruled table, one "
        "vector figure and one numbered equation. It does not cover marginal notes, rotated "
        "captions or colour-coded multi-part figures, so those paths stay untested here and must "
        "be exercised with real literature instead.", styles["body"]))
    story.append(Paragraph(
        "Font coverage is limited to the standard Latin fonts, which is why the equation uses "
        "ASCII letters rather than Greek symbols. Real papers embed Greek and math glyphs; the "
        "parser preserves whatever codepoints the extractor recovers and flags the rest as "
        "unreadable instead of guessing.", styles["body"]))
    story.append(Paragraph(
        "Finally, the third page of this file is intentionally an image-only page with no text "
        "layer, so a complete run must report a partial status with the page listed in the "
        "uncertainty field rather than inventing content for it.", styles["body"]))

    story.append(Paragraph("6 Outlook", styles["h1"]))
    for extra in [
        "The first extension target is cross-page table merging, where a table continues on the "
        "following page with a repeated header row that must be detected and dropped instead of "
        "being treated as new data rows.",
        "The second target is footnote handling: footnote markers appear as superscripts in the "
        "body text while the note itself sits above the footer band, so the parser must keep the "
        "marker and the note separately addressable for verification.",
        "The third target is caption-language independence. Scientific captions appear in English, "
        "Chinese and mixed form, so the caption rule must match both Figure 1. and Fig. 1: variants "
        "without hard-coding a single vocabulary.",
        "These extensions follow the same design rule as the current pipeline: every heuristic "
        "must either hold or report itself as uncertain, and no output unit may be reconstructed "
        "from a guess.",
    ]:
        story.append(Paragraph(extra, styles["body"]))

    story.append(Paragraph("References", styles["h1"]))
    for ref in [
        "[1] Example A. Column-aware text extraction for scholarly PDFs. J. Synth. Layout 3 (2024) 11-19.",
        "[2] Sample B, Tester C. Evidence anchors for machine reading. Preprint, 2025.",
        "[3] Placeholder D. Tables without rules: a failure catalogue. J. Synth. Layout 5 (2026) 1-9.",
    ]:
        story.append(Paragraph(ref, ParagraphStyle("ref", parent=styles["body"], firstLineIndent=0,
                                                   fontSize=7.8, leading=10)))

    story.append(NextPageTemplate("img"))
    story.append(Paragraph("", styles["body"]))
    doc.build(story)


def add_blank_image_page(path: str) -> None:
    """Append a text-free page to demonstrate the scanned-page report."""
    import fitz  # pymupdf

    doc = fitz.open(path)
    page = doc.new_page()
    r = page.rect
    page.draw_rect(fitz.Rect(r.width * 0.12, r.height * 0.15, r.width * 0.88, r.height * 0.55),
                   color=(0, 0, 0), width=1.2)
    page.draw_line(fitz.Point(r.width * 0.15, r.height * 0.45),
                   fitz.Point(r.width * 0.85, r.height * 0.28), width=1.0)
    doc.saveIncr()
    doc.close()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="sample_two_column.pdf")
    args = ap.parse_args()
    build(args.out)
    add_blank_image_page(args.out)
    print(os.path.abspath(args.out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
