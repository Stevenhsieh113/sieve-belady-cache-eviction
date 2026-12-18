"""Unit tests for the `audit-thesis-artifacts` Agent Skill."""

from __future__ import annotations

import importlib.util
from pathlib import Path

SKILL_SCRIPT = (
    Path(__file__).resolve().parent.parent
    / ".cursor"
    / "skills"
    / "audit-thesis-artifacts"
    / "scripts"
    / "audit_paper.py"
)


def _load_audit_module():
    spec = importlib.util.spec_from_file_location("audit_paper", SKILL_SCRIPT)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_full_audit_passes_on_current_repo() -> None:
    mod = _load_audit_module()
    assert mod.run_audit(regenerate_figures=False, pack_overleaf=False) == 0


def test_audit_detects_banned_puffery_and_markdown_backticks(tmp_path: Path) -> None:
    mod = _load_audit_module()
    bad_tex = (
        "\\section{Intro}\n"
        "Our method dramatically improves `cluster017` results.\n"
        "\\section*{AI Usage Statement}\n"
    )
    errs = mod.check_figures_and_hygiene(bad_tex, tmp_path)
    assert any("backtick" in e for e in errs)
    assert any("dramatically" in e for e in errs)


def test_audit_detects_missing_bibtex_key() -> None:
    mod = _load_audit_module()
    tex = "As shown by Belady~\\cite{belady1966study,fake2099nonexistent}."
    bib = "@article{belady1966study,\n  title={A},\n  author={B},\n  year={1966}\n}\n"
    errs = mod.check_citations(tex, bib)
    assert any("fake2099nonexistent" in e for e in errs)
