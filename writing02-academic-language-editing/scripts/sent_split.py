"""Sentence segmentation for academic editing (English + Chinese + LaTeX-aware).

Splits a manuscript into sentences WITHOUT breaking citations, math, floats or
common abbreviations, and returns stable indices so that every edit can be
traced back to an exact source sentence.

CLI:
    python sent_split.py --input draft.md --jsonl sents.jsonl
    cat draft.md | python sent_split.py
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from typing import Any, Dict, List, Optional

# Do NOT split after these tokens when followed by lowercase / digit / comma.
ABBREVIATIONS = [
    "e.g", "i.e", "et al", "cf", "vs", "viz", "Fig", "Figs", "Eq", "Eqs",
    "Ref", "Refs", "No", "Nos", "approx", "ca", "Dr", "Prof", "Mr", "Ms",
    "St", "dept", "univ", "inc", "ltd", "Jan", "Feb", "Mar", "Apr", "Jun",
    "Jul", "Aug", "Sep", "Sept", "Oct", "Nov", "Dec", "Ph.D", "M.Sc", "B.Sc",
]

# Spans that must never contain a split boundary.
PROTECT_PATTERNS = [
    re.compile(r"\$[^$]{1,300}\$"),                 # inline math $...$
    re.compile(r"\\\(|\\\)"),                       # \( \)
    re.compile(r"\\\[[\s\S]{1,2000}?\\\]"),         # display math
    re.compile(r"\\(?:cite|ref|eqref|autocite|parencite|textcite)\{[^}]{1,300}\}"),
    re.compile(r"\[(?:[\dA-Za-z][,\-;\s\d]{0,80}|[^\[\]]{0,40})\]"),  # [1,2] / [short]
    re.compile(r"\([A-Z][A-Za-z'&\-]+(?:\s+(?:et al\.?|and|&)\s+[A-Z][A-Za-z'&\-]+)?,?\s*\d{4}[a-z]?\)"),  # (Smith, 2020)
    re.compile(r"https?://\S+|10\.\d{4,9}/\S+"),
]

END_PUNCT = set(".!?。！？")


def protect_map(text: str) -> List[bool]:
    """Mark characters inside protected spans (True = do not split here)."""
    marks = [False] * len(text)
    for pat in PROTECT_PATTERNS:
        for m in pat.finditer(text):
            for i in range(m.start(), m.end()):
                marks[i] = True
    return marks


def split_sentences(text: str) -> List[Dict[str, Any]]:
    marks = protect_map(text)
    sentences: List[Dict[str, Any]] = []
    start = 0
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if marks[i]:
            i += 1
            continue
        if ch in "。！？":
            sentences.append(_mk(text, start, i + 1))
            start = i + 1
            i += 1
            continue
        if ch in ".!?":
            nxt = _next_nonspace(text, i + 1)
            if nxt is None:                       # end of text
                sentences.append(_mk(text, start, n))
                start = n
                break
            nxt_ch = text[nxt]
            if nxt_ch.islower() or nxt_ch.isdigit() or nxt_ch in "\"'`]}":
                i += 1
                continue
            if _after_abbreviation(text, i):
                i += 1
                continue
            sentences.append(_mk(text, start, i + 1))
            start = i + 1
        i += 1
    if start < n and text[start:].strip():
        sentences.append(_mk(text, start, n))
    out: List[Dict[str, Any]] = []
    for s in sentences:
        if s["text"].strip():
            s["sentence_index"] = len(out)
            out.append(s)
    return out


def _mk(text: str, start: int, end: int) -> Dict[str, Any]:
    return {"text": text[start:end], "start": start, "end": end}


def _next_nonspace(text: str, i: int) -> Optional[int]:
    while i < len(text) and text[i] in " \t\r\n":
        i += 1
    return i if i < len(text) else None


def _after_abbreviation(text: str, dot_pos: int) -> bool:
    """True when the '.' at dot_pos belongs to a known abbreviation."""
    window = text[max(0, dot_pos - 12):dot_pos + 1].lower()
    tail = text[dot_pos + 1: dot_pos + 3].strip()
    soft = (tail == "" or tail[:1].islower() or tail[:1].isdigit())
    if not soft:
        return False
    for ab in ABBREVIATIONS:
        if window.endswith(ab.lower() + "."):
            return True
    if dot_pos >= 1 and text[dot_pos - 1].isupper() and text[dot_pos - 2] in " .":
        return True
    return False


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default=None, help="input text/markdown file (default: stdin)")
    ap.add_argument("--jsonl", default=None, help="write sentences as JSONL to this path")
    ap.add_argument("--json", action="store_true", help="print one JSON array")
    args = ap.parse_args()
    if args.input:
        with open(args.input, encoding="utf-8-sig") as fh:
            text = fh.read()
    else:
        text = sys.stdin.read()
    sents = split_sentences(text)
    payload = [{"sentence_index": s["sentence_index"], "text": s["text"].strip(),
                "start": s["start"], "end": s["end"]} for s in sents]
    if args.jsonl:
        with open(args.jsonl, "w", encoding="utf-8") as fh:
            for s in payload:
                fh.write(json.dumps(s, ensure_ascii=False) + "\n")
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=1))
    else:
        for s in payload:
            print(f"[{s['sentence_index']:03d}] {s['text']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
