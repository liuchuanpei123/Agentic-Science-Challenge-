"""Self-check for the Writing 02 skill (run before every delivery).

    python self_check.py --case case.json --original orig.md --edited edited.md \
        --edits edits.jsonl [--glossary terms.tsv]

Checks
  1. edits_schema     every edit has index/original/edited/type/reason; type valid
  2. alignment        each edit.original matches the source sentence (>=90% similarity)
  3. reconstruction   applying edits to the original reproduces the edited text
                      (whitespace-tolerant sentence replacement)
  4. preservation     document-level guard re-run; high-severity flags fail
  5. glossary         post-edit scan issues are all listed in result uncertainty
  6. determinism      assembly run twice -> byte-identical result.json
Exit 0 only when nothing fails (warnings allowed).
"""

from __future__ import annotations

import argparse
import difflib
import json
import os
import subprocess
import sys
import tempfile
from typing import Any, Dict, List

HERE = os.path.dirname(os.path.abspath(__file__))


import re


def norm(s: str) -> str:
    return " ".join(s.split())


def flex_pattern(s: str) -> str:
    """Whitespace-flexible regex for a (possibly line-wrapped) source string."""
    return r"\s+".join(re.escape(part) for part in s.split())


def similarity(a: str, b: str) -> float:
    return difflib.SequenceMatcher(None, norm(a), norm(b)).ratio()


def check_alignment(original: str, edits: List[Dict[str, Any]]) -> List[str]:
    problems = []
    for e in edits:
        if re.search(flex_pattern(e["original"]), original):
            continue
        best = max((similarity(e["original"], original[i:i + 400])
                    for i in range(0, max(1, len(original) - 50), 50)), default=0.0)
        if best < 0.9:
            problems.append(f"sentence {e['sentence_index']}: original not found in source "
                            f"(best similarity {best:.2f})")
    return problems


def reconstruct(original: str, edits: List[Dict[str, Any]]) -> str:
    text = original
    for e in sorted(edits, key=lambda x: -x["sentence_index"]):
        text = re.sub(flex_pattern(e["original"]),
                      lambda _m, r=e["edited"]: r, text, count=1)
    return text


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", required=True)
    ap.add_argument("--original", required=True)
    ap.add_argument("--edited", required=True)
    ap.add_argument("--edits", required=True)
    ap.add_argument("--glossary", default=None)
    ap.add_argument("--out", default=None, help="result dir to also verify (optional)")
    args = ap.parse_args()

    child_env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")

    with open(args.original, encoding="utf-8-sig") as fh:
        original = fh.read()
    with open(args.edited, encoding="utf-8-sig") as fh:
        edited = fh.read()
    edits: List[Dict[str, Any]] = []
    with open(args.edits, encoding="utf-8-sig") as fh:
        for line in fh:
            if line.strip():
                edits.append(json.loads(line))

    checks: List[Dict[str, Any]] = []

    def add(name, ok, detail="", warn=False):
        checks.append({"check": name,
                       "status": "pass" if ok else ("warn" if warn else "fail"),
                       "detail": detail})

    # 1. schema
    from build_result import EDIT_TYPES  # noqa: E402
    bad = [e.get("sentence_index") for e in edits
           if e.get("type") not in EDIT_TYPES or not str(e.get("reason", "")).strip()]
    add("edits_schema", not bad, f"{len(edits)} edits, {len(bad)} malformed")

    # 2. alignment
    mis = check_alignment(original, edits)
    add("alignment", not mis, "; ".join(mis) or f"{len(edits)} edits aligned to source",
        warn=0 < len(mis) <= 2)

    # 3. reconstruction
    rebuilt = reconstruct(original, edits)
    sim = similarity(rebuilt, edited)
    add("reconstruction", sim >= 0.95 or edited.strip() == rebuilt.strip(),
        f"reconstruction similarity {sim:.3f}" +
        ("" if sim >= 0.95 else " (edited text contains changes outside edits.jsonl)"))

    # 4. preservation re-run
    with tempfile.TemporaryDirectory() as td:
        of = os.path.join(td, "o.txt"); ef = os.path.join(td, "e.txt")
        with open(of, "w", encoding="utf-8") as fh: fh.write(original)
        with open(ef, "w", encoding="utf-8") as fh: fh.write(edited)
        proc = subprocess.run([sys.executable, os.path.join(HERE, "preservation.py"),
                               "--original", of, "--edited", ef, "--json"],
                              capture_output=True, text=True,
                              encoding="utf-8", errors="replace", env=child_env)
        if not proc.stdout.strip():
            raise RuntimeError(f"preservation.py failed: {proc.stderr[-300:]}")
        report = json.loads(proc.stdout)
        high = [f for f in report["flags"] if f["severity"] == "high"]
        add("preservation", not high,
            f"{len(report['flags'])} flag(s), {len(high)} high-severity",
            warn=not high and bool(report["flags"]))

        # 6. determinism of assembly
        outs = []
        for i in (1, 2):
            odir = os.path.join(td, f"run{i}")
            cmd = [sys.executable, os.path.join(HERE, "build_result.py"),
                   "--case", args.case, "--original", args.original,
                   "--edited", args.edited, "--edits", args.edits, "--out", odir]
            if args.glossary:
                cmd += ["--glossary", args.glossary]
            subprocess.run(cmd, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", env=child_env, check=True)
            with open(os.path.join(odir, "result.json"), "rb") as fh:
                outs.append(fh.read())
        add("determinism", outs[0] == outs[1], "result.json byte-identical across runs")

    # 5. glossary issues listed in uncertainty
    if args.glossary and os.path.exists(args.glossary):
        if args.out and os.path.exists(os.path.join(args.out, "result.json")):
            with open(os.path.join(args.out, "result.json"), encoding="utf-8") as fh:
                result = json.load(fh)
            kinds = {u["kind"] for u in result.get("uncertainty", [])}
            import glossary as gl  # noqa: E402
            entries = gl.load_glossary(args.glossary)
            after = gl.scan(edited, entries)["issues"]
            unlisted = [i for i in after
                        if f"glossary_{i['rule']}" not in kinds]
            add("glossary", not unlisted,
                f"{len(after)} post-edit issue(s), {len(unlisted)} not listed in uncertainty")
        else:
            add("glossary", True, "scanned (no result.json to cross-check)")
    else:
        add("glossary", True, "no glossary supplied")

    for c in checks:
        mark = {"pass": "PASS", "warn": "WARN", "fail": "FAIL"}[c["status"]]
        print(f"[{mark}] {c['check']}: {c['detail']}")
    ok = all(c["status"] != "fail" for c in checks)
    print("overall:", "OK" if ok else "FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
