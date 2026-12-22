"""Self-check for artwork-export-preflight: extra cases beyond the two bundled
examples. Generates its own requirement files and figure scripts (imshow
heatmap with low-res array, bars with thin borders, rotated ylabel, mathtext),
runs export_artwork.py, and asserts preflight.json all_pass for every case.

    python self_check.py [--keep DIR]
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))

HEATMAP_FIG = '''# heatmap with a low-resolution array + rotated ylabel + mathtext
import numpy as np
import matplotlib.pyplot as plt


def make_figure():
    rng = np.random.default_rng(3)
    fig, ax = plt.subplots(figsize=(6.0, 4.0))
    data = rng.random((12, 18))
    im = ax.imshow(data, cmap="viridis", extent=[0, 3.6, 0, 2.4], alpha=0.9)
    ax.set_xlabel("Position ($\\\\mu$m)")
    ax.set_ylabel("Energy (eV)")
    fig.colorbar(im, ax=ax, label="Intensity")
    return fig
'''

BARS_FIG = '''# bar chart with thin borders + error bars + grid
import numpy as np
import matplotlib.pyplot as plt


def make_figure():
    fig, ax = plt.subplots(figsize=(6.2, 4.0))
    cats = ["A", "B", "C", "D"]
    vals = [3.2, 5.1, 4.4, 6.2]
    err = [0.3, 0.5, 0.4, 0.6]
    ax.bar(cats, vals, yerr=err, capsize=3, color="tab:blue",
           edgecolor="navy", linewidth=0.3)
    ax.set_ylabel("Yield (%)")
    ax.grid(True, axis="y", lw=0.25, ls=":", color="0.7")
    return fig
'''


def write_case(td, name, req, fig_src):
    fig_path = os.path.join(td, f"{name}_fig.py")
    with open(fig_path, "w", encoding="utf-8") as fh:
        fh.write(fig_src)
    req_path = os.path.join(td, f"{name}_req.json")
    with open(req_path, "w", encoding="utf-8") as fh:
        json.dump(req, fh, ensure_ascii=False, indent=1)
    return req_path, fig_path


def run_case(req_path, fig_path, outdir):
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1")
    proc = subprocess.run(
        [sys.executable, os.path.join(HERE, "export_artwork.py"),
         req_path, fig_path, outdir],
        capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
    return proc


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--keep", default=None, help="keep outputs in this dir instead of tmp")
    args = ap.parse_args()

    td = args.keep or tempfile.mkdtemp(prefix="artwork_selfcheck_")
    os.makedirs(td, exist_ok=True)

    cases = []
    # 1. PDF outline (all text -> vector paths)
    cases.append(write_case(td, "pdf_outline", {
        "journal": "Strict Journal", "file_name": "FigOutline.pdf", "format": "PDF",
        "width_mm": 170, "max_height_mm": 200, "dpi": 400,
        "color_mode": "RGB", "compression": None, "transparency_allowed": False,
        "fonts": "outline", "min_line_width_pt": 0.3, "max_file_size_mb": 10,
    }, BARS_FIG))
    # 2. EPS embed fonts + line width bump
    cases.append(write_case(td, "eps_embed", {
        "journal": "EPS Journal", "file_name": "Fig1.eps", "format": "EPS",
        "width_mm": 85, "max_height_mm": 120, "dpi": 300,
        "color_mode": "RGB", "compression": None, "transparency_allowed": False,
        "fonts": "embed", "min_line_width_pt": 0.5, "max_file_size_mb": 8,
    }, BARS_FIG))
    # 3. TIFF CMYK uncompressed
    cases.append(write_case(td, "tiff_cmyk", {
        "journal": "Print Journal", "file_name": "FigC.tif", "format": "TIFF",
        "width_mm": 80, "max_height_mm": 110, "dpi": 450,
        "color_mode": "CMYK", "compression": None, "transparency_allowed": False,
        "fonts": None, "min_line_width_pt": None, "max_file_size_mb": 20,
    }, BARS_FIG))
    # 4. TIFF Grayscale LZW
    cases.append(write_case(td, "tiff_gray", {
        "journal": "Gray Journal", "file_name": "FigG.tif", "format": "TIFF",
        "width_mm": 90, "max_height_mm": 120, "dpi": 300,
        "color_mode": "Grayscale", "compression": "LZW", "transparency_allowed": False,
        "fonts": None, "min_line_width_pt": None, "max_file_size_mb": 10,
    }, BARS_FIG))
    # 5. PDF embed with low-res embedded bitmap -> must measure >= 600 dpi
    cases.append(write_case(td, "pdf_bitmap", {
        "journal": "Bitmap Journal", "file_name": "Heat.pdf", "format": "PDF",
        "width_mm": 170, "max_height_mm": 120, "dpi": 600,
        "color_mode": "RGB", "compression": None, "transparency_allowed": False,
        "fonts": "embed", "min_line_width_pt": 0.4, "max_file_size_mb": 10,
    }, HEATMAP_FIG))
    # 6. TIFF with image alpha (0.9) flattened on white
    cases.append(write_case(td, "tiff_alpha", {
        "journal": "Alpha Journal", "file_name": "Heat.tif", "format": "TIFF",
        "width_mm": 120, "max_height_mm": 90, "dpi": 350,
        "color_mode": "RGB", "compression": "LZW", "transparency_allowed": False,
        "fonts": None, "min_line_width_pt": None, "max_file_size_mb": 15,
    }, HEATMAP_FIG))

    failed = []
    for req_path, fig_path in cases:
        name = os.path.basename(req_path).replace("_req.json", "")
        outdir = os.path.join(td, f"out_{name}")
        proc = run_case(req_path, fig_path, outdir)
        pf_path = os.path.join(outdir, "preflight.json")
        if not os.path.exists(pf_path):
            print(f"[FAIL] {name}: script crashed\n{proc.stderr[-400:]}")
            failed.append(name)
            continue
        with open(pf_path, encoding="utf-8") as fh:
            pf = json.load(fh)
        if pf["all_pass"]:
            print(f"[PASS] {name}: all checks pass "
                  f"({len(pf['checks'])} items)")
        else:
            bad = {k: v for k, v in pf["checks"].items() if not v["pass"]}
            print(f"[FAIL] {name}: {json.dumps(bad, ensure_ascii=False)}")
            failed.append(name)

    # determinism: rerun one case, compare exported file bytes
    req_path, fig_path = cases[3]
    outs = []
    for i in (1, 2):
        outdir = os.path.join(td, f"det{i}")
        run_case(req_path, fig_path, outdir)
        with open(os.path.join(outdir, "FigG.tif"), "rb") as fh:
            outs.append(fh.read())
    if outs[0] == outs[1]:
        print("[PASS] determinism: TIFF byte-identical across runs")
    else:
        print("[WARN] determinism: TIFF differs between runs (check content)")
    print(f"outputs kept at: {td}" if args.keep else f"tmp dir: {td}")
    print("overall:", "OK" if not failed else f"FAILED: {failed}")
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
