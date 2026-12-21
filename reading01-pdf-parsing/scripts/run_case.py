"""Case driver for Reading 01.

Reads the platform case file (default /input/case.json), locates the PDF, runs the
parser, optionally answers the case questions extractively (with page/bbox
citations), and writes the contract result to <out>/result.json.

Usage:
    python run_case.py --input /input/case.json --out /app/output
    python run_case.py --pdf paper.pdf --question "..." --out ./out --case-id demo
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from typing import Any, Dict, List, Optional

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import parse_pdf as core  # noqa: E402

PDF_KEYS = ("pdf", "pdf_path", "file", "files", "material", "materials", "input",
            "inputs", "document", "attachment", "paper")
Q_KEYS = ("question", "questions", "query", "queries", "task", "asks", "prompt")
TEXT_KEYS = ("case_id", "id", "case", "name")


def _iter_strings(obj: Any):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for v in obj.values():
            yield from _iter_strings(v)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            yield from _iter_strings(v)


def find_pdf(case: Dict[str, Any], input_dir: str) -> Optional[str]:
    def from_keys(d: Dict[str, Any]) -> Optional[str]:
        for key in PDF_KEYS:
            v = d.get(key)
            if isinstance(v, str) and v.lower().endswith(".pdf"):
                return v
            if isinstance(v, list):
                for item in v:
                    if isinstance(item, str) and item.lower().endswith(".pdf"):
                        return item
        return None

    cand = from_keys(case) if isinstance(case, dict) else None
    if not cand:
        cand = next((s for s in _iter_strings(case) if s.lower().endswith(".pdf")), None)
    if cand:
        if os.path.isabs(cand) and os.path.exists(cand):
            return cand
        for base in (input_dir, os.getcwd(), os.path.dirname(input_dir) or "."):
            p = os.path.join(base, cand)
            if os.path.exists(p):
                return p
        # basename fallback anywhere under input_dir
        base_name = os.path.basename(cand)
        for root, _dirs, files in os.walk(input_dir):
            if base_name in files:
                return os.path.join(root, base_name)
    for root, _dirs, files in os.walk(input_dir or "."):
        for f in sorted(files):
            if f.lower().endswith(".pdf"):
                return os.path.join(root, f)
    return None


def _collect_questions(case: Any) -> List[str]:
    out: List[str] = []

    def walk(obj: Any):
        if isinstance(obj, dict):
            for k, v in obj.items():
                if k.lower() in Q_KEYS:
                    if isinstance(v, str):
                        out.append(v.strip())
                    elif isinstance(v, list):
                        out.extend(str(x).strip() for x in v if str(x).strip())
                walk(v)
        elif isinstance(obj, list):
            for v in obj:
                walk(v)

    walk(case)
    seen, uniq = set(), []
    for q in out:
        if q and q not in seen:
            seen.add(q)
            uniq.append(q)
    return uniq


STOP = set("""a an the of in on at to for from by with and or is are was were be been being
as that this these those it its which what how why when where who whom whether does do did
not no than then so such we our they their he she his her you your i me my can could may might
should would will shall about into over under between among during before after above below
more most less least also both each other some any all both per via using used use""".split())


def _tokens(text: str) -> List[str]:
    return [t for t in re.findall(r"[a-z0-9\u4e00-\u9fff]+", text.lower()) if t not in STOP]


def answer_question(parsed: Dict[str, Any], question: str, top_k: int = 3) -> Dict[str, Any]:
    q_tokens = _tokens(question)
    units: List[Dict[str, Any]] = []
    doc = parsed.get("document", {})
    for sec in doc.get("sections", []):
        for par in sec.get("paragraphs", []):
            units.append({"text": par["text"], "page": par["page"], "bbox": par["bbox"],
                          "section": sec["title"], "kind": "paragraph"})
    for t in doc.get("tables", []):
        flat = " ".join(" ".join(r) for r in t["rows"])
        units.append({"text": f"{t.get('caption') or ''} {flat}".strip(), "page": t["page"],
                      "bbox": t["bbox"], "section": "table", "kind": "table_caption",
                      "table_id": t["id"]})
    for f in doc.get("figures", []):
        if f.get("caption"):
            units.append({"text": f["caption"], "page": f["page"], "bbox": f["bbox"],
                          "section": "figure", "kind": "figure_caption", "figure_id": f["id"]})
    if not units:
        return {"question": question, "status": "无法判断",
                "reason": "no_text_recovered_from_document", "evidence": []}

    def score(u: Dict[str, Any]) -> float:
        toks = _tokens(u["text"])
        if not toks or not q_tokens:
            return 0.0
        hit = sum(toks.count(q) for q in q_tokens)
        coverage = len({q for q in q_tokens if q in toks}) / len(set(q_tokens))
        return hit + 2.0 * coverage

    ranked = sorted(units, key=lambda u: (-score(u), u["page"], u["bbox"][1]))[:top_k]
    ranked = [u for u in ranked if score(u) > 0] or ranked[:1]
    sentences: List[str] = []
    for u in ranked:
        sents = re.split(r"(?<=[.!?。！？])\s+", u["text"])
        best = max(sents, key=lambda s: (sum(s.lower().count(q) for q in q_tokens), len(s))) \
            if sents else u["text"]
        if best and best not in sentences:
            sentences.append(best.strip())
    return {
        "question": question,
        "status": "partial" if ranked else "无法判断",
        "answer": " ".join(sentences) if sentences else None,
        "answer_type": "extractive（原文摘录，不做改写或推断）",
        "evidence": [{"page": u["page"], "bbox": u["bbox"], "section": u["section"],
                      "kind": u["kind"], "quote": u["text"][:280],
                      "quote_truncated": len(u["text"]) > 280} for u in ranked],
        "caveat": None if ranked else "问题关键词未在已解析文本中命中，拒绝作答",
    }


def build_result(parsed: Dict[str, Any], pdf_path: str, case_id: str,
                 case: Any, questions: List[str]) -> Dict[str, Any]:
    doc = parsed.get("document", {})
    qa = [answer_question(parsed, q) for q in questions]
    uncertainty = list(parsed.get("uncertainty", []))
    contract: Dict[str, Any] = {}
    if isinstance(case, dict):
        oc = case.get("output_contract") or case.get("outputContract")
        if isinstance(oc, dict):
            for field_name, spec in oc.items():
                desc = spec.get("description") if isinstance(spec, dict) else str(spec)
                contract[field_name] = {"description": desc, "value": _contract_value(field_name, parsed, qa)}
        elif isinstance(oc, list):
            for spec in oc:
                name = spec.get("name") if isinstance(spec, dict) else str(spec)
                if name:
                    contract[name] = {"description": (spec or {}).get("description") if isinstance(spec, dict) else None,
                                      "value": _contract_value(name, parsed, qa)}

    return {
        "case_id": case_id,
        "schema": "reading01.case/v1",
        "skill": {"name": "sci-pdf-layout-parser", "version": core.VERSION},
        "input": {"pdf": os.path.basename(pdf_path), "questions": questions,
                  "case_fields": sorted(case.keys()) if isinstance(case, dict) else []},
        "status": parsed.get("status", "failed"),
        "result": {
            "document": doc,
            "qa": qa,
            "reading_order": [{"page": p["page"], "columns": p["columns"],
                               "order": [{"kind": b["kind"], "text": (b.get("text") or "")[:80],
                                          "bbox": b["bbox"]} for b in p["blocks"]]}
                              for p in parsed.get("pages", [])],
        },
        "evidence": {
            "anchors": _anchor_summary(parsed),
            "locator_format": "page(1-based) + bbox[x0,y0,x1,y1] in PDF points + block index",
            "rule": "每条结论均可回到原文页码与区块；未报告内容不补写",
        },
        "output_contract": contract,
        "uncertainty": uncertainty,
        "run": {"parser": parsed.get("meta", {}), "stats": parsed.get("stats", {}),
                "deterministic": True, "skill_files": "submission/"},
        "changes": [],
    }


def _contract_value(field_name: str, parsed: Dict[str, Any], qa: List[Dict[str, Any]]) -> Any:
    key = field_name.lower().replace("-", "_")
    doc = parsed.get("document", {})
    if "answer" in key or key in ("qa", "answers"):
        return [{"question": q["question"], "answer": q.get("answer"), "evidence": q["evidence"]} for q in qa]
    if "table" in key:
        return doc.get("tables", [])
    if "section" in key or "outline" in key or "structure" in key:
        return [{"title": s["title"], "level": s["level"], "page": s["page"]} for s in doc.get("sections", [])]
    if "reference" in key or "bibliograph" in key:
        return doc.get("references", [])
    if "figure" in key:
        return doc.get("figures", [])
    if "formula" in key or "equation" in key:
        return doc.get("formulas", [])
    if "text" in key or "markdown" in key or "content" in key:
        return core.render_markdown(parsed)
    if "evidence" in key or "source" in key or "location" in key:
        return _anchor_summary(parsed)
    return doc


def _anchor_summary(parsed: Dict[str, Any]) -> List[Dict[str, Any]]:
    anchors = []
    for p in parsed.get("pages", []):
        anchors.append({"page": p["page"], "blocks": p["block_count"],
                        "columns": p["columns"], "text_layer": p["text_layer"]})
    return anchors


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Run the Reading 01 skill on a platform case")
    ap.add_argument("--input", default="/input/case.json")
    ap.add_argument("--input-dir", default=None)
    ap.add_argument("--pdf", default=None)
    ap.add_argument("--case-id", default=None)
    ap.add_argument("--question", action="append", default=None)
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--password", default=os.environ.get("PDF_PASSWORD"))
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)

    case: Any = {}
    if args.input and os.path.exists(args.input):
        try:
            with open(args.input, "r", encoding="utf-8-sig") as fh:
                case = json.load(fh)
        except Exception as exc:
            case = {"_read_error": f"{type(exc).__name__}: {exc}"}
    input_dir = args.input_dir or (os.path.dirname(os.path.abspath(args.input)) if args.input else "/input")

    pdf_path = args.pdf or find_pdf(case, input_dir)
    case_id = args.case_id
    if not case_id and isinstance(case, dict):
        for k in ("case_id", "caseId", "id", "name"):
            if isinstance(case.get(k), str):
                case_id = case[k]
                break
    case_id = case_id or os.path.splitext(os.path.basename(pdf_path or "case"))[0]

    os.makedirs(args.out, exist_ok=True)
    if not pdf_path:
        result = {"case_id": case_id, "status": "failed",
                  "reason": "no_pdf_found_in_case_input", "input_dir": input_dir,
                  "case_fields": sorted(case.keys()) if isinstance(case, dict) else [],
                  "uncertainty": ["input_pdf_missing"], "result": {}, "evidence": {}}
        with open(os.path.join(args.out, "result.json"), "w", encoding="utf-8") as fh:
            json.dump(result, fh, ensure_ascii=False, indent=2)
        print(json.dumps({"status": "failed", "reason": "no_pdf_found"}, ensure_ascii=False))
        return 2

    parsed = core.parse_pdf(pdf_path, args.password)
    questions = args.question or _collect_questions(case)
    result = build_result(parsed, pdf_path, case_id, case, questions)

    with open(os.path.join(args.out, "result.json"), "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)
    with open(os.path.join(args.out, "document.md"), "w", encoding="utf-8") as fh:
        fh.write(core.render_markdown(parsed))
    with open(os.path.join(args.out, "blocks.jsonl"), "w", encoding="utf-8") as fh:
        for pg in parsed.get("pages", []):
            for blk in pg["blocks"]:
                fh.write(json.dumps({"page": pg["page"], **blk}, ensure_ascii=False) + "\n")
    if not args.quiet:
        print(json.dumps({"status": result["status"], "case_id": case_id,
                          "questions": len(questions), "out": args.out,
                          "stats": parsed.get("stats", {}),
                          "uncertainty": result["uncertainty"]}, ensure_ascii=False, indent=2))
    return 0 if result["status"] in ("success", "partial") else 2


if __name__ == "__main__":
    sys.exit(main())
