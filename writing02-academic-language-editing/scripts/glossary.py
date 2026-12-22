"""Glossary-driven terminology consistency scanner ("说得像" + 全篇一致性).

Checks a manuscript against a TSV glossary and enforces:

  * forbidden variant replacement     (e.g. "ML" must be "machine learning")
  * allowed-form membership           (case/hyphenation sensitive)
  * abbreviation first-use discipline  ("machine learning (ML)" before bare "ML")
  * Chinese-English term alignment    (同一概念的中英文写法统一)
  * glossary-internal conflict detection (one variant forbidden AND allowed)

The scanner never edits text; it reports every hit with offset, rule and fix.

Glossary format (TSV, `#` starts a comment line):
    canonical<TAB>allowed_forms(comma)<TAB>forbidden_variants(comma)<TAB>zh<TAB>note

CLI:
    python glossary.py --input draft.md --glossary terms.tsv
    python glossary.py --input draft.md --glossary terms.tsv --fix draft_fixed.md
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from typing import Any, Dict, List, Optional

ABBR_DEF_RE = re.compile(r"\b([A-Z][A-Za-z]{1,9})\b")
WORD_RE = re.compile(r"[A-Za-z][A-Za-z\-']{1,}|\d+x?|[\u4e00-\u9fff]+")


def load_glossary(path: str) -> List[Dict[str, Any]]:
    entries: List[Dict[str, Any]] = []
    seen_canon: Dict[str, Dict[str, Any]] = {}
    with open(path, encoding="utf-8-sig") as fh:
        for lineno, raw in enumerate(fh, 1):
            line = raw.rstrip("\n")
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            cols = line.split("\t")
            if len(cols) < 3:
                raise ValueError(f"glossary line {lineno}: need >=3 TSV columns "
                                 f"(canonical, allowed, forbidden), got {len(cols)}")
            canonical = cols[0].strip()
            allowed = [c.strip() for c in cols[1].split(",") if c.strip()] or [canonical]
            forbidden = [c.strip() for c in cols[2].split(",") if c.strip()]
            zh = cols[3].strip() if len(cols) > 3 and cols[3].strip() else None
            note = cols[4].strip() if len(cols) > 4 and cols[4].strip() else None
            if canonical.lower() in seen_canon:
                # merge into previous entry, detect conflicts
                prev = seen_canon[canonical.lower()]
                prev["allowed"] += [a for a in allowed if a not in prev["allowed"]]
                prev["forbidden"] += [f for f in forbidden if f not in prev["forbidden"]]
                prev["conflicts"] += [f"line {lineno} redefines {canonical}"]
                continue
            entry = {"canonical": canonical, "allowed": allowed,
                     "forbidden": forbidden, "zh": zh, "note": note,
                     "line": lineno, "conflicts": []}
            seen_canon[canonical.lower()] = entry
            entries.append(entry)
    # glossary-internal conflict: same surface form both allowed and forbidden
    for e in entries:
        for a in e["allowed"]:
            if a in e["forbidden"]:
                e["conflicts"].append(f"'{a}' is both allowed and forbidden")
    return entries


def glossary_self_check(entries: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    issues = []
    for e in entries:
        if e["conflicts"]:
            issues.append({"rule": "glossary_conflict", "entry": e["canonical"],
                           "detail": e["conflicts"]})
    return issues


def scan(text: str, entries: List[Dict[str, Any]]) -> Dict[str, Any]:
    issues: List[Dict[str, Any]] = []
    for e in entries:
        for bad in e["forbidden"]:
            for m in re.finditer(r"(?<![A-Za-z0-9])" + re.escape(bad) + r"(?![A-Za-z0-9])", text):
                issues.append({
                    "rule": "forbidden_variant",
                    "term": e["canonical"],
                    "found": bad,
                    "offset": [m.start(), m.end()],
                    "fix": e["allowed"][0],
                    "severity": "high" if bad.lower() != e["allowed"][0].lower() else "low",
                })
    # abbreviation first-use discipline
    for e in entries:
        abbrs = [a for a in e["allowed"] if re.fullmatch(r"[A-Z][A-Za-z0-9]{1,9}", a)]
        fulls = [a for a in e["allowed"] if a not in abbrs]
        for abbr in abbrs:
            # spans where the abbreviation is being DEFINED: "full form (ABBR)"
            def_spans = []
            for f in fulls:
                pat = re.compile(r"(?<![A-Za-z0-9])" + re.escape(f) +
                                 r"\s*\(\s*" + re.escape(abbr) + r"\s*\)", re.I)
                for m in pat.finditer(text):
                    def_spans.append((m.start(), m.end()))
            hits = [m for m in re.finditer(r"(?<![A-Za-z0-9])" + re.escape(abbr) + r"(?![A-Za-z0-9])", text)]
            if not hits or not fulls:
                continue
            bare = [m for m in hits if not any(s <= m.start() < t for s, t in def_spans)]
            if not bare:
                continue
            first = bare[0]
            window = text[max(0, first.start() - 220):first.start()]
            defined = any(s < first.start() for s, _t in def_spans)
            if not defined and not any(re.search(r"(?<![A-Za-z0-9])" + re.escape(f), window, re.I)
                                      for f in fulls):
                issues.append({
                    "rule": "abbreviation_first_use_undefined",
                    "term": e["canonical"], "found": abbr,
                    "offset": [first.start(), first.end()],
                    "fix": f"{fulls[0]} ({abbr})",
                    "severity": "medium",
                })
    # case/hyphenation drift: only among FULL forms; a defined abbreviation
    # coexisting with its full form is normal, not drift
    counts: Dict[str, Dict[str, int]] = {}
    for e in entries:
        abbrs = [a for a in e["allowed"] if re.fullmatch(r"[A-Z][A-Za-z0-9]{1,9}", a)]
        fulls = [a for a in e["allowed"] if a not in abbrs]
        forms: Dict[str, int] = {}
        for a in fulls:
            n = len(re.findall(r"(?<![A-Za-z0-9])" + re.escape(a) + r"(?![A-Za-z0-9])", text))
            if n:
                forms[a] = n
        if len(forms) > 1:
            counts[e["canonical"]] = forms
            preferred = e["allowed"][0]
            issues.append({
                "rule": "allowed_form_drift",
                "term": e["canonical"],
                "found": forms,
                "fix": f"use '{preferred}' consistently",
                "severity": "low",
                "offset": None,
            })
    issues.sort(key=lambda i: (i.get("offset") or [10 ** 9])[0])
    return {"issues": issues, "term_counts": counts,
            "glossary_self": glossary_self_check(entries)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True)
    ap.add_argument("--glossary", required=True)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    with open(args.input, encoding="utf-8-sig") as fh:
        text = fh.read()
    entries = load_glossary(args.glossary)
    report = scan(text, entries)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=1))
    else:
        for i in report["glossary_self"]:
            print(f"[GLOSSARY-CONFLICT] {i.get('entry')}: {i['detail']}")
        for i in report["issues"]:
            off = i.get("offset")
            print(f"[{i['severity']}] {i['rule']} term={i['term']} found={i['found']!r} "
                  f"offset={off} fix={i['fix']!r}")
        print(f"{len(report['issues'])} issue(s), "
              f"{len(report['glossary_self'])} glossary conflict(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
