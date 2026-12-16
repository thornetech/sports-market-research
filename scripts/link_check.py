"""Documentation link checker (gate rule 6).

Scans Markdown files for internal links (``[text](path)``) and verifies the
referenced repository-relative targets exist. External URLs (http/https) and
pure anchors (``#section``) are skipped. Exits non-zero on any broken
internal link.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

LINK_RE = re.compile(r"\[[^\]]*\]\(([^)]+)\)")


def _md_files() -> list[Path]:
    # Every top-level Markdown file (README, CHANGELOG, SECURITY, CONTRIBUTING,
    # ...) plus everything under docs/ — not just README + docs (review n2).
    files = sorted(REPO_ROOT.glob("*.md"))
    docs = REPO_ROOT / "docs"
    if docs.exists():
        files.extend(sorted(docs.rglob("*.md")))
    return files


def check() -> list[str]:
    findings: list[str] = []
    for md in _md_files():
        text = md.read_text(encoding="utf-8")
        rel_md = md.relative_to(REPO_ROOT)
        for m in LINK_RE.finditer(text):
            target = m.group(1).strip()
            # Skip external URLs, anchors, mailto.
            if target.startswith(("http://", "https://", "mailto:", "#")):
                continue
            # Strip anchor from a file link.
            path_part = target.split("#", 1)[0]
            if not path_part:
                continue
            resolved = (md.parent / path_part).resolve()
            try:
                resolved.relative_to(REPO_ROOT)
            except ValueError:
                findings.append(f"{rel_md}: link escapes repo root: {target}")
                continue
            if not resolved.exists():
                findings.append(f"{rel_md}: broken link -> {target}")
    return findings


def main() -> int:
    findings = check()
    if findings:
        print(f"LINK CHECK: {len(findings)} broken internal link(s)", file=sys.stderr)
        for f in findings:
            print("  " + f, file=sys.stderr)
        return 1
    print("link check: clean (all internal links resolve)")
    return 0


if __name__ == "__main__":
    sys.exit(main())