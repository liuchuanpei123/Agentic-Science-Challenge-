r"""Semantic-preservation guard for academic editing ("没改坏" checker).

Compares an ORIGINAL sentence/document with its EDITED counterpart and verifies,
with deterministic, auditable rules, that the edit did not change any factual
carrier:

  * numbers, units, percentages, ranges            (must be identical)
  * citations (\cite{...}, [n], (Author, Year))     (must be identical)
  * figure / table / equation / section references  (must be identical)
  * URLs, DOIs                                      (must be identical)
  * hedging strength                                (must not change level)
  * negation scope                                  (count must not change)
  * universal quantifiers                           (all/none/most/some...)

The tool NEVER rewrites anything. It only reports violations; every violation
carries the offending span so a human (or the agent) can fix or accept it.

CLI:
    python preservation.py --original orig.md --edited edited.md
    python preservation.py --sentence-pair orig.json --edited-pair edited.json
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from typing import Any, Dict, List, Optional, Tuple

# --------------------------------------------------------------------------- #
# protected-token extraction
# --------------------------------------------------------------------------- #
NUM_RE = re.compile(
    r"(?<![\w.])(?:\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)\s*"
    r"(?:%|‰|°[CF]?|nm|µm|um|mm|cm|dm|km|m|kg|mg|µg|ug|g|mol|mM|µM|uM|nM|pM|"
    r"ms|µs|us|ns|ps|min|hrs?|s|d|L|mL|µL|uL|Hz|kHz|MHz|GHz|V|mV|kV|A|mA|W|kW|"
    r"J|kJ|cal|kcal|eV|keV|MeV|Pa|kPa|MPa|bar|atm|K|°|fold|×)?",
    re.I,
)
RANGE_RE = re.compile(r"(?<![\w])\d+(?:\.\d+)?\s*(?:-|–|—|to)\s*\d+(?:\.\d+)?", re.I)

CITE_PATTERNS = [
    re.compile(r"\\(?:cite|citep|citet|autocite|parencite|textcite|footcite|ref|eqref)\{[^}]{1,300}\}"),
    re.compile(r"\[(?:\d{1,4})(?:\s*[,\-–;]\s*\d{0,4})*\]"),
    re.compile(r"\([A-Z][A-Za-z'&\-]+(?:\s+(?:et al\.?|and|&)\s+[A-Z][A-Za-z'&\-]+)?,?\s*\d{4}[a-z]?(?:;\s[^()]{0,60})*\)"),
]
FLOAT_RE = re.compile(
    r"\b(?:figure|figures|fig\.?|figs\.?|table|tables|tab\.?|scheme|schemes|"
    r"section|sections?|sec\.?|appendix|equation|eq\.?|eqs\.?|图|表|式|附录)\s*\d+(?:[.\-]?\d+)?[a-zA-Z]?\b",
    re.I,
)
URL_RE = re.compile(r"https?://\S+|10\.\d{4,9}/\S+|doi\.org/\S+")

# --------------------------------------------------------------------------- #
# hedging / negation / quantifier lexicons
# --------------------------------------------------------------------------- #
HEDGES: Dict[str, int] = {
    # strength 4 - strongest claims (stems only; inflections matched by suffix rule)
    "prove": 4, "demonstrate": 4, "establish": 4, "definitively": 4,
    "unambiguous": 4, "conclusively": 4, "证明": 4, "确证": 4,
    # strength 3 - confident
    "show": 3, "confirm": 3, "validate": 3, "verify": 3, "clearly": 3,
    "strongly": 3, "substantially": 3, "significant": 3, "显著": 3,
    "明显": 3, "表明": 3,
    # strength 2 - moderate
    "suggest": 2, "indicate": 2, "imply": 2, "support": 2, "promote": 2,
    "propose": 2, "likely": 2, "提示": 2, "支持": 2, "提出": 2,
    # strength 1 - weak / tentative
    "may": 1, "might": 1, "could": 1, "possibly": 1, "possible": 1, "perhaps": 1,
    "putative": 1, "speculate": 1, "appear": 1, "seem": 1, "somewhat": 1,
    "tend": 1, "potential": 1, "presumably": 1, "可能": 1, "或许": 1, "似乎": 1,
}
NEGATIONS = ["not", "no", "never", "neither", "none", "nor", "without",
             "cannot", "n't", "未", "不", "没有", "无", "非"]
UNIVERSALS = ["all", "none", "every", "each", "none of", "most", "some",
              "majority", "minority", "全部", "所有", "均", "多数", "少数"]


def extract_protected(text: str) -> Dict[str, List[str]]:
    """Multiset-style lists of factual carriers found in text."""
    units = NUM_RE.findall(text)
    units = [re.sub(r"\s+", " ", u).strip().lower() for u in units]
    ranges = [re.sub(r"\s+", "", r) for r in RANGE_RE.findall(text)]
    cites: List[str] = []
    for pat in CITE_PATTERNS:
        cites.extend(re.sub(r"\s+", "", c) for c in pat.findall(text))
    floats = [re.sub(r"\s+", " ", f).strip().rstrip(".,") for f in FLOAT_RE.findall(text)]
    urls = URL_RE.findall(text)
    return {"numbers_with_units": sorted(units),
            "ranges": sorted(ranges),
            "citations": sorted(cites),
            "float_references": sorted(floats),
            "urls_dois": sorted(urls)}


def hedge_level(text: str) -> Tuple[int, List[str]]:
    found = []
    low = text.lower()
    for word, level in HEDGES.items():
        # allow inflectional suffixes so grammar fixes (suggest -> suggests)
        # do not count as hedging changes
        if re.search(r"(?<![a-z])" + re.escape(word) +
                     r"(?:s|es|ed|d|ing|n)?(?![a-z])", low):
            found.append(word)
    level = max((HEDGES[w] for w in found), default=0)
    return level, found


def negation_count(text: str) -> int:
    low = text.lower()
    return sum(len(re.findall(r"(?<![a-z])" + re.escape(n) + r"(?![a-z])", low))
               for n in NEGATIONS)


def universals(text: str) -> List[str]:
    low = text.lower()
    return [u for u in UNIVERSALS if u in low]


# --------------------------------------------------------------------------- #
# comparison
# --------------------------------------------------------------------------- #
def compare_pair(original: str, edited: str) -> Dict[str, Any]:
    """Compare one original sentence with its edited version."""
    flags: List[Dict[str, Any]] = []
    po, pe = extract_protected(original), extract_protected(edited)
    for key in po:
        removed = list((Counter(po[key]) - Counter(pe[key])).elements())
        added = list((Counter(pe[key]) - Counter(po[key])).elements())
        if removed or added:
            flags.append({"rule": f"protected_{key}_changed",
                          "severity": "high",
                          "detail": {"removed": removed, "added": added}})
    lo, wo = hedge_level(original)
    le, we = hedge_level(edited)
    if lo != le:
        direction = "strengthened" if le > lo else "weakened"
        flags.append({"rule": "hedging_strength_changed", "severity": "high"
                      if abs(le - lo) >= 2 else "medium",
                      "detail": {"original_level": lo, "original_hedges": wo,
                                 "edited_level": le, "edited_hedges": we,
                                 "direction": direction}})
    no, ne = negation_count(original), negation_count(edited)
    if no != ne:
        flags.append({"rule": "negation_scope_changed", "severity": "high",
                      "detail": {"original_negations": no, "edited_negations": ne}})
    uo, ue = universals(original), universals(edited)
    if Counter(uo) != Counter(ue):
        flags.append({"rule": "universal_quantifier_changed", "severity": "medium",
                      "detail": {"original": uo, "edited": ue}})
    return {"ok": not flags, "flags": flags}


def compare_documents(original: str, edited: str) -> Dict[str, Any]:
    """Whole-document comparison (does not require sentence alignment).

    Beyond protected tokens, it aggregates hedging words and negations so that
    a hedge swapped for a stronger claim, or a dropped negation, can never pass
    a whole-document rewrite.
    """
    po, pe = extract_protected(original), extract_protected(edited)
    doc_flags: List[Dict[str, Any]] = []
    for key in po:
        removed = sorted((Counter(po[key]) - Counter(pe[key])).elements())
        added = sorted((Counter(pe[key]) - Counter(po[key])).elements())
        if removed or added:
            doc_flags.append({"rule": f"protected_{key}_changed",
                              "severity": "high",
                              "detail": {"removed": removed, "added": added}})
    _, h_o = hedge_level(original)
    _, h_e = hedge_level(edited)
    h_removed = sorted((Counter(h_o) - Counter(h_e)).elements())
    h_added = sorted((Counter(h_e) - Counter(h_o)).elements())
    if h_removed or h_added:
        doc_flags.append({"rule": "hedging_words_changed", "severity": "high",
                          "detail": {"removed": h_removed, "added": h_added,
                                     "note": "限定词被增删，需人工确认是否改变主张强度"}})
    n_o, n_e = negation_count(original), negation_count(edited)
    if n_o != n_e:
        doc_flags.append({"rule": "negation_count_changed", "severity": "high",
                          "detail": {"original_negations": n_o, "edited_negations": n_e}})
    return {"ok": not doc_flags, "flags": doc_flags}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--original", required=True)
    ap.add_argument("--edited", required=True)
    ap.add_argument("--sentence-pair", action="store_true",
                    help="treat inputs as ONE sentence pair (adds hedge/negation checks)")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    with open(args.original, encoding="utf-8-sig") as fh:
        original = fh.read()
    with open(args.edited, encoding="utf-8-sig") as fh:
        edited = fh.read()
    report = compare_pair(original, edited) if args.sentence_pair else compare_documents(original, edited)
    report["original_chars"] = len(original)
    report["edited_chars"] = len(edited)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=1))
    else:
        print("OK" if report["ok"] else "VIOLATIONS FOUND")
        for f in report["flags"]:
            print(f"  [{f['severity']}] {f['rule']}: {json.dumps(f['detail'], ensure_ascii=False)}")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
