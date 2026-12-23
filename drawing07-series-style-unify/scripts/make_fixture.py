"""Build a synthetic case mirroring the challenge's public input manifests
(cases 01-01: style only; 01-03: style + assets_map + asset SVGs), for
self-testing the series-style-unifier skill.

Usage: python make_fixture.py --out <dir>
"""

from __future__ import annotations

import argparse
import json
import os

TUBE = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">
  <g id="tube_body" fill="#e2eef7" stroke="#24618d" stroke-width="3">
    <rect x="35" y="15" width="30" height="65" rx="8"/>
    <rect x="32" y="8" width="36" height="10" rx="3" fill="#24618d" stroke="none"/>
    <rect x="38" y="50" width="24" height="28" rx="6" fill="#8fc3e8" stroke="none"/>
  </g>
</svg>
"""

INCUBATOR = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">
  <g id="incubator_body" fill="#fdece2" stroke="#c1552a" stroke-width="3">
    <rect x="15" y="25" width="70" height="60" rx="6"/>
    <rect x="25" y="35" width="28" height="40" rx="3" fill="#f6b98f" stroke="none"/>
    <circle cx="72" cy="40" r="6" fill="#f6b98f" stroke="none"/>
    <rect x="60" y="70" width="24" height="8" rx="4" fill="#c1552a" stroke="none"/>
  </g>
</svg>
"""

PLATE = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">
  <g id="plate_body" fill="#eef7ea" stroke="#3f7d33" stroke-width="3">
    <rect x="10" y="45" width="80" height="35" rx="6"/>
    <rect x="20" y="18" width="60" height="24" rx="8"/>
    <g fill="#8fce7f" stroke="none">
      <circle cx="30" cy="30" r="4"/><circle cx="44" cy="30" r="4"/>
      <circle cx="58" cy="30" r="4"/><circle cx="72" cy="30" r="4"/>
    </g>
    <rect x="20" y="55" width="60" height="16" rx="4" fill="#c8e6bd" stroke="none"/>
  </g>
</svg>
"""


def figure_a() -> str:
    return """<svg xmlns="http://www.w3.org/2000/svg" width="760" height="320" viewBox="0 0 760 320">
  <rect x="0" y="0" width="760" height="320" fill="#faf5ff"/>
  <text x="380" y="34" font-family="Comic Sans MS" font-size="21" fill="#5a189a" text-anchor="middle">实验流程 A</text>
  <g id="stage1" transform="translate(50,80)">
    <rect x="0" y="0" width="180" height="150" rx="10" fill="#ffadad" stroke="#d00000" stroke-width="4"/>
    <text x="90" y="30" font-family="serif" font-size="15" fill="#7a0000" text-anchor="middle">样本制备</text>
    <g id="obj_sample_tube_a" transform="translate(40,45)">
      <rect x="0" y="0" width="100" height="90" fill="#ffd6a5" stroke="#e85d04" stroke-width="3"/>
      <text x="50" y="105" font-family="serif" font-size="13" fill="#7a0000" text-anchor="middle">试管</text>
    </g>
  </g>
  <g id="stage2" transform="translate(290,80)">
    <rect x="0" y="0" width="180" height="150" rx="10" fill="#bdb2ff" stroke="#5a189a" stroke-width="4"/>
    <text x="90" y="30" font-family="Comic Sans MS" font-size="15" fill="#3c096c" text-anchor="middle">恒温培养</text>
    <g id="obj_incubator_a" transform="translate(40,45)">
      <circle cx="50" cy="45" r="44" fill="#caffbf" stroke="#2d6a4f" stroke-width="3"/>
      <text x="50" y="105" font-family="Comic Sans MS" font-size="13" fill="#3c096c" text-anchor="middle">培养箱</text>
    </g>
  </g>
  <g id="stage3" transform="translate(530,80)">
    <rect x="0" y="0" width="180" height="150" rx="10" fill="#ffd6ff" stroke="#aa00aa" stroke-width="4"/>
    <text x="90" y="30" font-family="serif" font-size="15" fill="#5c005c" text-anchor="middle">信号读出</text>
    <g id="obj_plate_reader_a" transform="translate(40,45)">
      <polygon points="10,85 50,5 90,85" fill="#a0c4ff" stroke="#184e86" stroke-width="3"/>
      <text x="50" y="105" font-family="serif" font-size="13" fill="#5c005c" text-anchor="middle">酶标仪</text>
    </g>
  </g>
  <line x1="230" y1="155" x2="290" y2="155" stroke="#5a189a" stroke-width="3"/>
  <line x1="470" y1="155" x2="530" y2="155" stroke="#5a189a" stroke-width="3"/>
</svg>
"""


def figure_b() -> str:
    return """<svg xmlns="http://www.w3.org/2000/svg" width="760" height="320" viewBox="0 0 760 320">
  <rect x="0" y="0" width="760" height="320" fill="#fff2cc"/>
  <text x="380" y="34" font-family="Georgia" font-size="23" fill="#bf9000" text-anchor="middle">实验流程 B（重复组）</text>
  <g id="stage1" transform="translate(50,80)">
    <rect x="0" y="0" width="180" height="150" rx="10" fill="#d0f0c0" stroke="#2d6a4f" stroke-width="5"/>
    <text x="90" y="30" font-family="Georgia" font-size="16" fill="#1b4332" text-anchor="middle">样本制备</text>
    <g id="obj_sample_tube_b" transform="translate(40,45)">
      <ellipse cx="50" cy="45" rx="45" ry="42" fill="#ffadad" stroke="#d00000" stroke-width="3"/>
      <text x="50" y="105" font-family="Georgia" font-size="13" fill="#1b4332" text-anchor="middle">试管</text>
    </g>
  </g>
  <g id="stage2" transform="translate(290,80)">
    <rect x="0" y="0" width="180" height="150" rx="10" fill="#ffcad4" stroke="#800f2f" stroke-width="5"/>
    <text x="90" y="30" font-family="Georgia" font-size="16" fill="#590d22" text-anchor="middle">恒温培养</text>
    <g id="obj_incubator_b" transform="translate(40,45)">
      <rect x="0" y="0" width="100" height="90" fill="#bdb2ff" stroke="#5a189a" stroke-width="3"/>
      <text x="50" y="105" font-family="Georgia" font-size="13" fill="#590d22" text-anchor="middle">培养箱</text>
    </g>
  </g>
  <g id="stage3" transform="translate(530,80)">
    <rect x="0" y="0" width="180" height="150" rx="10" fill="#c8e6ff" stroke="#184e86" stroke-width="5"/>
    <text x="90" y="30" font-family="Georgia" font-size="16" fill="#0d2b45" text-anchor="middle">信号读出</text>
    <g id="obj_plate_reader_b" transform="translate(40,45)">
      <rect x="5" y="10" width="90" height="70" rx="6" fill="#fdffb6" stroke="#6a6a04" stroke-width="3"/>
      <text x="50" y="105" font-family="Georgia" font-size="13" fill="#0d2b45" text-anchor="middle">酶标仪</text>
    </g>
  </g>
  <line x1="230" y1="155" x2="290" y2="155" stroke="#bf9000" stroke-width="4"/>
  <line x1="470" y1="155" x2="530" y2="155" stroke="#bf9000" stroke-width="4"/>
</svg>
"""


STYLE = {
    "palette": ["#2c7fb8", "#f03b20", "#fd8d3c", "#31a354", "#756bb1",
                "#000000", "#ffffff"],
    "font_family": "Arial",
    "font_sizes": [12, 16, 20],
    "stroke_width": 2,
    "preview_dpi": 150,
    "background": "#ffffff",
}

ASSETS_MAP = {
    "objects": [
        {"asset": "sample_tube.svg", "keys": ["试管", "sample tube"]},
        {"asset": "incubator.svg", "keys": ["培养箱", "incubator"]},
        {"asset": "plate_reader.svg", "keys": ["酶标仪", "plate reader"]},
    ]
}


def write(path: str, content: str):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(content)


def build_case(out: str, case_id: str, with_assets: bool) -> str:
    """Return the case directory."""
    case_dir = os.path.join(out, f"case_{case_id.replace('-', '')}")
    s = os.path.join(case_dir, "inputs", "series")
    write(os.path.join(s, "series_a.svg"), figure_a())
    write(os.path.join(s, "series_b.svg"), figure_b())
    write(os.path.join(s, "style.json"), json.dumps(STYLE, ensure_ascii=False, indent=2))
    if with_assets:
        write(os.path.join(s, "assets_map.json"),
              json.dumps(ASSETS_MAP, ensure_ascii=False, indent=2))
        for name, svg in (("sample_tube.svg", TUBE), ("incubator.svg", INCUBATOR),
                          ("plate_reader.svg", PLATE)):
            write(os.path.join(s, name), svg)
    case = {
        "case_id": case_id,
        "files": ["inputs/series/series_a.svg", "inputs/series/series_b.svg",
                  "inputs/series/style.json"] +
                 (["inputs/series/assets_map.json", "inputs/series/sample_tube.svg",
                   "inputs/series/incubator.svg", "inputs/series/plate_reader.svg"]
                  if with_assets else []),
        "output_contract": {
            "required_fields": ["case_id", "figures", "previews", "style_config",
                                "assets_map", "status"],
        },
    }
    write(os.path.join(case_dir, "case.json"),
          json.dumps(case, ensure_ascii=False, indent=2))
    return case_dir


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="fixture_out")
    args = ap.parse_args()
    c1 = build_case(args.out, "01-01", with_assets=False)
    c3 = build_case(args.out, "01-03", with_assets=True)
    print(c1)
    print(c3)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
