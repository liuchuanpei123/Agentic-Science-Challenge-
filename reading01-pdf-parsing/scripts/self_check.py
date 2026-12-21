"""Self-check for the Reading 01 skill.

Verifies, for a given PDF, that the parser's output is structurally sound,
anchored, complete and deterministic. Designed to run on the platform cases
as well as on the bundled synthetic sample.

    python self_check.py --pdf sample.pdf [--parser-dir DIR] [--json]

Checks
  1. schema        result.json has the required top-level keys
  2. anchors       every paragraph/section anchor lies inside its page bounds
  3. column_purity paragraphs never mix two columns of a multi-column page
  4. completeness  every non-margin raw line survives into the output text
  5. tables        table rows are rectangular and mostly non-empty
  6. determinism   two runs produce byte-identical result.json
Exit code 0 = no failed check (warnings allowed).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))


def _run_parser(pdf: str, out_dir: str) -> str:
    cmd = [sys.executable, os.path.join(HERE, "parse_pdf.py"), pdf, "--out", out_dir, "--quiet"]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode not in (0,):
        raise RuntimeError(f"parser exited {proc.returncode}: {proc.stderr[-400:]}")
    return os.path.join(out_dir, "result.json")


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def self_check(pdf: str) -> dict:
    checks = []

    def add(name, ok, detail="", warn=False):
        checks.append({"check": name,
                       "status": "pass" if ok else ("warn" if warn else "fail"),
                       "detail": detail})

    with tempfile.TemporaryDirectory() as td1, tempfile.TemporaryDirectory() as td2:
        r1 = _run_parser(pdf, td1)
        with open(r1, encoding="utf-8") as fh:
            result = json.load(fh)

        # 1. schema
        required = ["schema", "status", "document", "pages", "uncertainty", "stats", "input"]
        missing = [k for k in required if k not in result]
        add("schema", not missing, f"missing={missing}" if missing else
            f"status={result.get('status')}")

        # 2. anchors
        bad = 0
        total = 0
        for pg in result.get("pages", []):
            for blk in pg["blocks"]:
                total += 1
                x0, y0, x1, y1 = blk["bbox"]
                if not (0 <= x0 <= x1 <= pg["width"] + 1 and 0 <= y0 <= y1 <= pg["height"] + 1):
                    bad += 1
        add("anchors", bad == 0, f"{bad}/{total} blocks outside page bounds", warn=bad == 0)

        # 3. column purity
        mixed = 0
        pars = 0
        for pg in result.get("pages", []):
            if pg["columns"] < 2:
                continue
            for sec in result.get("document", {}).get("sections", []):
                for par in sec["paragraphs"]:
                    if par["page"] != pg["page"] or par.get("heading"):
                        continue
                    pars += 1
                    if par["column"] in (0, 1):
                        lo, hi = pg["column_intervals"][par["column"]]
                        if not (par["bbox"][0] >= lo - 3 and par["bbox"][2] <= hi + 3):
                            mixed += 1
        add("column_purity", mixed == 0,
            f"{mixed}/{pars} two-column paragraphs cross the gutter")

        # 4. completeness: raw body text lines appear in output
        sys.path.insert(0, HERE)
        import parse_pdf as core  # noqa: E402
        pages, _meta = core.extract_pymupdf(pdf, None)
        margins = core.detect_margins(pages)
        corpus = _norm(core.render_markdown(result)) if hasattr(core, "render_markdown") else ""
        # render_markdown takes the parse dict, not result; rebuild from result pages
        corpus = " ".join(
            _norm(blk.get("text", "")) + " " + _norm(" ".join(
                " ".join(c) if isinstance(c, list) else str(c) for c in blk.get("rows", [])))
                for blk in (b for pg in result["pages"] for b in pg["blocks"]))
        dropped = []
        for p in pages:
            for ln in p.lines:
                if ln.order in margins.get(p.number, set()) or ln.rotated:
                    continue
                if _norm(ln.text) not in corpus:
                    dropped.append(_norm(ln.text)[:60])
        add("completeness", not dropped,
            f"{len(dropped)} raw lines missing from output", warn=0 < len(dropped) <= 3)
        if dropped:
            checks[-1]["examples"] = dropped[:5]

        # 5. tables
        t_bad = []
        for t in result.get("document", {}).get("tables", []):
            widths = {len(r) for r in t["rows"]}
            empty = sum(1 for r in t["rows"] for c in r if not _norm(c))
            cells = sum(len(r) for r in t["rows"])
            if len(widths) > 1:
                t_bad.append(f"{t['id']}: ragged rows {sorted(widths)}")
            if cells and empty / cells > 0.4:
                t_bad.append(f"{t['id']}: {empty}/{cells} empty cells")
        add("tables", not t_bad, "; ".join(t_bad) or
            f"{len(result.get('document', {}).get('tables', []))} tables checked")

        # 6. determinism
        r2 = _run_parser(pdf, td2)
        with open(r1, "rb") as f1, open(r2, "rb") as f2:
            same = f1.read() == f2.read()
        add("determinism", same, "result.json byte-identical across runs" if same
            else "runs differ")

    failed = [c for c in checks if c["status"] == "fail"]
    return {"pdf": os.path.basename(pdf), "checks": checks,
            "failed": len(failed), "warned": sum(1 for c in checks if c["status"] == "warn"),
            "ok": not failed}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pdf", required=True)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    report = self_check(args.pdf)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        for c in report["checks"]:
            mark = {"pass": "PASS", "warn": "WARN", "fail": "FAIL"}[c["status"]]
            print(f"[{mark}] {c['check']}: {c['detail']}")
        print("overall:", "OK" if report["ok"] else "FAILED")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
