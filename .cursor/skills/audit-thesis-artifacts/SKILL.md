---
name: audit-thesis-artifacts
description: Audit experimental metrics, LaTeX numerical tables, BibTeX citations, figure files, and academic writing tone for the cache eviction mini-thesis. Use when editing paper/main.tex, updating results/metrics.json, regenerating figures, checking citations, or preparing the HW3 submission.
---

# Audit Thesis Artifacts

Validates end-to-end consistency between simulation outputs (`results/metrics.json`), figures (`paper/figures/`), citations (`paper/references.bib`), and the LaTeX manuscript (`paper/main.tex`).

## Audit & Figure Workflow

Run this workflow after modifying experiment code, regenerating metrics, or editing `paper/main.tex`:

```text
Audit Progress:
- [ ] Step 1: Regenerate figures (if metrics changed)
- [ ] Step 2: Run automated 6-point thesis audit
- [ ] Step 3: Run unit & invariant test suite
- [ ] Step 4: Rebuild Overleaf upload bundle
```

### Step 1: Regenerate Vector Figures (Optional)

If `results/metrics.json` or `src/plot_figures.py` changed, re-render all `.pdf` and `.png` plots without re-running the 4M-request simulation:

```bash
python .cursor/skills/audit-thesis-artifacts/scripts/audit_paper.py --regenerate-figures
```

### Step 2: Execute Automated 6-Point Audit

Run the deterministic audit script:

```bash
python .cursor/skills/audit-thesis-artifacts/scripts/audit_paper.py
```

The script enforces six checks and exits non-zero on any violation:
1. **Reproducibility & Belady Invariant**: Confirms fixed `seed` in `results/metrics.json` and verifies `BELADY_MIN` misses never exceed any online policy under `object_mode`.
2. **Table-to-JSON Numerical Audit**: Parses every cell in `Table 1` (workload summary) and `Table 2` (10% capacity OMR/BMR) of `paper/main.tex` and verifies exact 4-decimal agreement with `results/metrics.json`.
3. **BibTeX Citation Cross-Check**: Verifies every `\cite{...}` key in `paper/main.tex` exists in `paper/references.bib` with non-empty `author`, `title`, and `year`, and flags uncited entries.
4. **Figure Asset Verification**: Confirms every `\includegraphics{...}` target in `paper/main.tex` exists under `paper/` and is non-empty.
5. **LaTeX Hygiene Check**: Detects stray Markdown backticks or unescaped underscores outside math/code macros.
6. **Academic Tone Linter**: Scans prose for discouraged AI-puffery adverbs (`dramatically`, `significantly`, `groundbreaking`, `revolutionary`, `delve`, `tapestry`).

### Step 3: Run Simulator Invariant Tests

```bash
python -m pytest -v
```

### Step 4: Pack Overleaf Bundle

Generate `paper/overleaf_upload.zip` containing `main.tex`, `references.bib`, and `figures/*.pdf`:

```bash
python .cursor/skills/audit-thesis-artifacts/scripts/audit_paper.py --pack-overleaf
```

If any check fails, fix the underlying discrepancy in `paper/main.tex` or regenerate artifacts from `run_experiment.py`—never relax tolerances or hardcode overrides.
