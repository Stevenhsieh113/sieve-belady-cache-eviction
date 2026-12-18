"""Automated audit & packaging utility for the HW3 Cache Eviction Mini-Thesis.

Performs 6 deterministic checks linking `results/metrics.json`, `paper/main.tex`,
`paper/references.bib`, and `paper/figures/`, plus optional figure regeneration
and Overleaf ZIP packaging.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import zipfile
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[4]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

BANNED_PUFFERY = (
    "dramatically",
    "significantly",
    "groundbreaking",
    "revolutionary",
    "delve",
    "tapestry",
    "remarkable",
    "remarkably",
)


def check_metrics_invariants(metrics: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    if "seed" not in metrics or not isinstance(metrics["seed"], int):
        errors.append("Missing integer 'seed' in results/metrics.json.")

    algos = metrics["config"]["algorithms"]
    for cluster, cdata in metrics["clusters"].items():
        for frac, fmap in cdata["object_mode"].items():
            bel = fmap["BELADY_MIN"]["object_misses"]
            for algo in algos:
                m = fmap[algo]["object_misses"]
                omr = fmap[algo]["object_miss_ratio"]
                if not (0.0 <= omr <= 1.0):
                    errors.append(f"{cluster} object_mode@{frac} {algo}: invalid OMR {omr}")
                if algo != "BELADY_MIN" and bel > m:
                    errors.append(
                        f"Belady invariant violated on {cluster}@{frac}: BELADY={bel} > {algo}={m}"
                    )
    return errors


def check_tables_against_json(tex: str, metrics: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    algos_order = ["FIFO", "LRU", "CLOCK", "LFU", "SIEVE", "BELADY_MIN"]

    # Check Table 1 workload stats
    for cluster, cdata in metrics["clusters"].items():
        st = cdata["trace_stats"]
        active_str = f"{st['active_requests_excl_delete']:,}"
        uniq_str = f"{st['unique_keys']:,}"
        ohw_str = f"{st['one_hit_wonder_ratio'] * 100:.2f}\\%"
        fp_str = f"{st['canonical_footprint_mb']:.2f}"
        zvr_str = f"{st['zero_val_size_read_ratio'] * 100:.2f}\\%"
        for token_label, token in [
            ("active_reqs", active_str),
            ("unique_keys", uniq_str),
            ("one_hit_pct", ohw_str),
            ("footprint_mb", fp_str),
            ("zero_val_pct", zvr_str),
        ]:
            if token not in tex:
                errors.append(f"Table 1 mismatch for {cluster} ({token_label}): expected '{token}' in main.tex")

    # Check Table 2 10% capacity rows (all 4 clusters x 3 metrics x 6 algorithms = 72 numbers!)
    for cluster, cdata in metrics["clusters"].items():
        checks = [
            ("Obj-Mode OMR", cdata["object_mode"]["0.1"], "object_miss_ratio"),
            ("Byte-Mode OMR", cdata["byte_mode"]["0.1"], "object_miss_ratio"),
            ("Byte-Mode BMR", cdata["byte_mode"]["0.1"], "byte_miss_ratio"),
        ]
        # Extract section for this cluster in Table 2
        for row_label, mode_entry, field in checks:
            pattern = re.compile(re.escape(row_label) + r"\s*&(.+?)\\\\")
            # Find all occurrences and match the right cluster order
            matches = pattern.findall(tex)
            cluster_idx = metrics["config"]["clusters"].index(cluster)
            if cluster_idx >= len(matches):
                errors.append(f"Could not locate Table 2 row '{row_label}' for {cluster}")
                continue
            raw_cells = [re.sub(r"\\textbf\{([^}]+)\}", r"\1", c).strip() for c in matches[cluster_idx].split("&")]
            if len(raw_cells) != len(algos_order):
                errors.append(f"Table 2 column count mismatch on {cluster} '{row_label}': got {len(raw_cells)}")
                continue
            for algo, cell_val in zip(algos_order, raw_cells):
                expected = f"{mode_entry[algo][field]:.4f}"
                if cell_val != expected:
                    errors.append(
                        f"Table 2 value mismatch on {cluster} '{row_label}' {algo}: "
                        f"tex='{cell_val}' vs json='{expected}'"
                    )
    return errors


def check_citations(tex: str, bib: str) -> list[str]:
    errors: list[str] = []
    cited_keys: set[str] = set()
    for m in re.finditer(r"\\cite\{([^}]+)\}", tex):
        for k in m.group(1).split(","):
            cited_keys.add(k.strip())

    bib_entries: dict[str, str] = {}
    for m in re.finditer(r"@\w+\{\s*([^,\s]+)\s*,([\s\S]*?)\n\}", bib):
        bib_entries[m.group(1).strip()] = m.group(2)

    for k in sorted(cited_keys):
        if k not in bib_entries:
            errors.append(f"Missing BibTeX entry for cited key: '{k}'")
        else:
            body = bib_entries[k].lower()
            for req_field in ("title", "author", "year"):
                if req_field not in body:
                    errors.append(f"BibTeX entry '{k}' missing required field '{req_field}'")

    uncited = set(bib_entries.keys()) - cited_keys
    if uncited:
        errors.append(f"Uncited BibTeX entries present: {sorted(uncited)}")
    return errors


def check_figures_and_hygiene(tex: str, paper_dir: Path) -> list[str]:
    errors: list[str] = []
    for m in re.finditer(r"\\includegraphics(?:\[[^\]]*\])?\{([^}]+)\}", tex):
        rel = m.group(1).strip()
        fpath = paper_dir / rel
        if not fpath.is_file() or fpath.stat().st_size == 0:
            errors.append(f"Missing or empty figure referenced in main.tex: {rel}")

    # Check for stray Markdown backticks in LaTeX body
    for lineno, line in enumerate(tex.splitlines(), start=1):
        stripped = line.split("%", 1)[0]
        if "`" in stripped:
            errors.append(f"Line {lineno} in main.tex contains Markdown backtick (`); use \\texttt{{}} or ``...''.")

    # Check banned AI-tone puffery words (case-insensitive whole word)
    lower_tex = tex.lower()
    for word in BANNED_PUFFERY:
        if re.search(rf"\b{re.escape(word)}\b", lower_tex):
            errors.append(f"Banned AI-puffery word detected in main.tex: '{word}'")

    if "\\section*{AI Usage Statement}" not in tex:
        errors.append("Missing required '\\section*{AI Usage Statement}' in main.tex.")
    return errors


def pack_overleaf_zip(paper_dir: Path) -> Path:
    out_zip = paper_dir / "overleaf_upload.zip"
    with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.write(paper_dir / "main.tex", arcname="main.tex")
        zf.write(paper_dir / "arxiv.sty", arcname="arxiv.sty")
        zf.write(paper_dir / "references.bib", arcname="references.bib")
        for pdf in sorted((paper_dir / "figures").glob("*.pdf")):
            zf.write(pdf, arcname=f"figures/{pdf.name}")
    return out_zip


def run_audit(regenerate_figures: bool = False, pack_overleaf: bool = False) -> int:
    metrics_path = REPO_ROOT / "results" / "metrics.json"
    paper_dir = REPO_ROOT / "paper"
    tex_path = paper_dir / "main.tex"
    bib_path = paper_dir / "references.bib"

    if not metrics_path.is_file():
        print(f"[FAIL] Missing {metrics_path}. Run `python run_experiment.py` first.")
        return 1

    if regenerate_figures:
        from src.plot_figures import generate_all_figures
        figs = generate_all_figures(metrics_path, paper_dir / "figures")
        print(f"[OK] Regenerated {len(figs)} figure files in paper/figures/.")

    metrics = json.loads(metrics_path.read_text(encoding="utf-8"))
    tex = tex_path.read_text(encoding="utf-8")
    bib = bib_path.read_text(encoding="utf-8")

    errors: list[str] = []
    errors.extend(check_metrics_invariants(metrics))
    errors.extend(check_tables_against_json(tex, metrics))
    errors.extend(check_citations(tex, bib))
    errors.extend(check_figures_and_hygiene(tex, paper_dir))

    if errors:
        print(f"[AUDIT FAILED] Found {len(errors)} issue(s):")
        for e in errors:
            print(f"  - {e}")
        return 1

    print("[AUDIT PASSED] All 6 thesis audit checks succeeded:")
    print("  1. Reproducibility seed & Belady optimality invariants: OK")
    print("  2. LaTeX Table 1 & Table 2 (72 metric cells) vs results/metrics.json: 100% exact match")
    print("  3. BibTeX citations (all cited keys verified, zero orphans): OK")
    print("  4. Referenced PDF figures present & non-empty: OK")
    print("  5. LaTeX syntax hygiene (zero stray backticks): OK")
    print("  6. Academic tone check (zero banned AI-puffery adverbs) & AI Usage Statement: OK")

    if pack_overleaf:
        zpath = pack_overleaf_zip(paper_dir)
        print(f"[OK] Packed Overleaf bundle: {zpath} ({zpath.stat().st_size:,} bytes)")

    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Audit HW3 thesis artifacts and tables.")
    parser.add_argument("--regenerate-figures", action="store_true", help="Re-render figures from metrics.json")
    parser.add_argument("--pack-overleaf", action="store_true", help="Create paper/overleaf_upload.zip")
    args = parser.parse_args()
    raise SystemExit(run_audit(regenerate_figures=args.regenerate_figures, pack_overleaf=args.pack_overleaf))


if __name__ == "__main__":
    main()
