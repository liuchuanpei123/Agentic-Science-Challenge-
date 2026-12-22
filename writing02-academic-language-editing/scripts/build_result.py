"""Assemble the Writing 02 case result (result.json + human-readable reports).

Inputs
  --case        /input/case.json (or a local demo case)
  --original    original manuscript file (text/md/tex)
  --edited      edited manuscript file produced by the agent
  --edits       edits.jsonl: one record per edited sentence
                {"sentence_index": int, "original": str, "edited": str,
                 "type": str, "reason": str, "style_rule": str?}
  --glossary    optional TSV glossary used for the consistency scan

Outputs (in --out, default /app/output)
  result.json   case_id, status, edited_text, edits table, preservation flags,
                glossary issues, fact/source map, uncertainty, output_contract
  edits.md      aligned original-vs-edited table with type and reason
  fact_map.json every protected token (numbers/units/citations/floats) with
                offsets in the edited text, so facts can be traced back
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any, Dict, List

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import preservation as pr  # noqa: E402
import glossary as gl      # noqa: E402

EDIT_TYPES = ("grammar", "terminology", "tone_register", "clarity", "structure",
              "punctuation", "translation", "other")


def load_case(path: str) -> Dict[str, Any]:
    with open(path, encoding="utf-8-sig") as fh:
        return json.load(fh)


def load_edits(path: str) -> List[Dict[str, Any]]:
    edits: List[Dict[str, Any]] = []
    with open(path, encoding="utf-8-sig") as fh:
        for lineno, line in enumerate(fh, 1):
            line = line.strip()
            if not line:
                continue
            rec = json.loads(line)
            for key in ("sentence_index", "original", "edited", "type", "reason"):
                if key not in rec:
                    raise ValueError(f"edits line {lineno}: missing field '{key}'")
            if rec["type"] not in EDIT_TYPES:
                raise ValueError(f"edits line {lineno}: unknown type {rec['type']!r}; "
                                 f"choose from {EDIT_TYPES}")
            if not str(rec["reason"]).strip():
                raise ValueError(f"edits line {lineno}: empty reason is not allowed")
            edits.append(rec)
    return edits


def render_edits_md(edits: List[Dict[str, Any]]) -> str:
    rows = ["| # | 类型 | 原文 | 改文 | 理由 |", "|---|---|---|---|---|"]
    for i, e in enumerate(edits, 1):
        o = e["original"].replace("|", "\\|")
        n = e["edited"].replace("|", "\\|")
        r = str(e["reason"]).replace("|", "\\|")
        rows.append(f"| {i} | {e['type']} | {o} | {n} | {r} |")
    return "\n".join(rows) + "\n"


def contract_value(field_name: str, result: Dict[str, Any]) -> Any:
    key = field_name.lower().replace("-", "_")
    if "edit" in key or "change" in key or "diff" in key:
        return result["edits"]
    if "polished" in key or "edited" in key or "final" in key or "text" in key:
        return result["edited_text"]
    if "fact" in key or "source" in key or "mapping" in key:
        return result["fact_source_map"]
    if "uncertain" in key or "confirm" in key or "boundary" in key:
        return result["uncertainty"]
    return result["edited_text"]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", required=True)
    ap.add_argument("--original", required=True)
    ap.add_argument("--edited", required=True)
    ap.add_argument("--edits", required=True)
    ap.add_argument("--glossary", default=None)
    ap.add_argument("--out", default="/app/output")
    args = ap.parse_args()

    case = load_case(args.case)
    with open(args.original, encoding="utf-8-sig") as fh:
        original = fh.read()
    with open(args.edited, encoding="utf-8-sig") as fh:
        edited = fh.read()
    edits = load_edits(args.edits)

    case_id = None
    if isinstance(case, dict):
        for k in ("case_id", "caseId", "id", "name"):
            if isinstance(case.get(k), str):
                case_id = case[k]
                break
    case_id = case_id or os.path.splitext(os.path.basename(args.original))[0]

    # per-edit preservation check (the "没改坏" guard, sentence level)
    per_edit_flags: List[Dict[str, Any]] = []
    for e in edits:
        rep = pr.compare_pair(e["original"], e["edited"])
        if not rep["ok"]:
            per_edit_flags.append({"sentence_index": e["sentence_index"],
                                   "flags": rep["flags"]})

    # whole-document guard
    doc_report = pr.compare_documents(original, edited)

    # glossary scan on both versions
    glossary_report: Dict[str, Any] = {"issues": [], "term_counts": {},
                                        "glossary_self": [], "note": "no glossary provided"}
    if args.glossary and os.path.exists(args.glossary):
        entries = gl.load_glossary(args.glossary)
        before = gl.scan(original, entries)
        after = gl.scan(edited, entries)
        resolved = [i for i in before["issues"]
                    if not any(j["rule"] == i["rule"] and j["found"] == i["found"]
                               and j.get("offset") != i.get("offset")
                               for j in after["issues"])]
        glossary_report = {
            "issues_before": before["issues"],
            "issues_after": after["issues"],
            "fixed_count": max(0, len(before["issues"]) - len(after["issues"])),
            "glossary_self": after["glossary_self"],
            "term_counts": after["term_counts"],
        }
    else:
        resolved = []

    fact_map = pr.extract_protected(edited)

    uncertainty: List[Dict[str, Any]] = []
    for f in doc_report["flags"]:
        uncertainty.append({"kind": f["rule"], "severity": f["severity"],
                            "needs_human_review": True, "detail": f["detail"]})
    for p in per_edit_flags:
        for f in p["flags"]:
            uncertainty.append({"kind": f["rule"], "severity": f["severity"],
                                "needs_human_review": True,
                                "sentence_index": p["sentence_index"],
                                "detail": f["detail"]})
    if args.glossary and os.path.exists(args.glossary):
        for i in glossary_report["issues_after"]:
            uncertainty.append({"kind": f"glossary_{i['rule']}", "severity": i["severity"],
                                "needs_human_review": True, "detail": {
                                    "term": i["term"], "found": i["found"],
                                    "fix": i["fix"], "offset": i.get("offset")}})
        for i in glossary_report["glossary_self"]:
            uncertainty.append({"kind": "glossary_internal_conflict",
                                "severity": "high", "needs_human_review": True,
                                "detail": i})
    if not edits:
        uncertainty.append({"kind": "no_edits_recorded", "severity": "high",
                            "needs_human_review": True,
                            "detail": "edited text equals original or edits missing"})

    status = "success"
    if any(u["severity"] == "high" for u in uncertainty):
        status = "partial"
    if edited.strip() == original.strip():
        status = "partial"

    contract: Dict[str, Any] = {}
    if isinstance(case, dict) and isinstance(case.get("output_contract"), dict):
        for name, spec in case["output_contract"].items():
            desc = spec.get("description") if isinstance(spec, dict) else str(spec)
            contract[name] = {"description": desc, "value": None}
    result: Dict[str, Any] = {
        "case_id": case_id,
        "schema": "writing02.edit/v1",
        "skill": {"name": "academic-minimal-editor", "version": "1.0.0"},
        "input": {"original_file": os.path.basename(args.original),
                  "case_fields": sorted(case.keys()) if isinstance(case, dict) else [],
                  "edit_count": len(edits)},
        "status": status,
        "edited_text": edited,
        "edits": edits,
        "edit_summary": {
            "total": len(edits),
            "by_type": {t: sum(1 for e in edits if e["type"] == t) for t in EDIT_TYPES
                        if any(e["type"] == t for e in edits)},
        },
        "fact_source_map": {
            "protected_tokens": fact_map,
            "rule": "数字/单位/引用/图表指向在改写中必须逐项保真；本映射给出改文中的全部事实载体及其位置",
            "per_edit_preservation_flags": per_edit_flags,
            "document_level_flags": doc_report["flags"],
        },
        "glossary_report": glossary_report,
        "uncertainty": uncertainty,
        "run": {"deterministic_scripts": True,
                "edit_types_allowed": list(EDIT_TYPES)},
        "changes": [{"kind": "initial_assembly"}],
    }
    for name, spec in contract.items():
        desc = spec["description"]
        contract[name] = {"description": desc, "value": contract_value(name, result)}
    result["output_contract"] = contract

    os.makedirs(args.out, exist_ok=True)
    with open(os.path.join(args.out, "result.json"), "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)
    with open(os.path.join(args.out, "edits.md"), "w", encoding="utf-8") as fh:
        fh.write(render_edits_md(edits))
    with open(os.path.join(args.out, "fact_map.json"), "w", encoding="utf-8") as fh:
        json.dump(fact_map, fh, ensure_ascii=False, indent=1)

    summary = {"case_id": case_id, "status": status, "edits": len(edits),
               "preservation_flags": len(per_edit_flags) + len(doc_report["flags"]),
               "glossary_issues_after": len(glossary_report.get("issues_after", [])),
               "uncertainty": len(uncertainty), "out": args.out}
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    return 0 if status in ("success", "partial") else 2


if __name__ == "__main__":
    sys.exit(main())
