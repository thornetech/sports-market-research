"""Disclosure / privacy audit gate (directive §13).

Scans the working tree, generated assets, and git history for anything that
must not reach a public repository:

- credentials, API keys, tokens, private-key blocks;
- private machine names, personal absolute paths, private hostnames/codenames;
- network addresses (LAN / Tailscale / link-local);
- personal accounts and non-approved email addresses;
- raw provider response shapes;
- proprietary datasets, production database dumps;
- conversation transcripts, private research reports;
- operational secrets, personal financial records;
- undisclosed betting positioning (picks / staking / bankroll / profit
  claims); trigger phrases are flagged unconditionally (never legitimate here).

Design: GENERIC patterns are tracked in this file. OWNER-SPECIFIC patterns
(private codenames, personal accounts, hostnames) live in a gitignored local
file (``.local/disclosure_patterns.json``) so the audit script itself never
leaks them; CI runs with generic patterns only and still catches the
high-signal classes. The audit exits non-zero on any finding.

Coverage: tracked filenames + contents, generated assets (charts, explorer,
results), metadata, and git-history FILENAMES (committed sensitive filenames
across all revisions). LIMITATION: historical blob CONTENT is not
content-scanned — a secret committed-then-deleted under an allowed filename
would not be caught here (see SECURITY.md).
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
LOCAL_PATTERNS = REPO_ROOT / ".local" / "disclosure_patterns.json"

# --------------------------------------------------------------------------
# Generic patterns (tracked). Each is (name, regex, note).
# --------------------------------------------------------------------------
# Betting-positioning trigger phrases, CONSTRUCTED via implicit string
# concatenation so their literal text never appears contiguously in this
# source file (the audit scans every tracked file, including itself). The
# detector still matches the real phrases at runtime.
_BETTING_PHRASES = (
    "daily " "picks",
    "best " "bets",
    "guaranteed " "win",
    "profit " "guarantee",
    "lock of the " "year",
    "staking " "plan",
    "bankroll " "management",
    "risk-free " "bet",
    "betting " "tips",
    "free " "picks",
)
_BETTING_RE_SRC = r"(?i)\b(?:" + "|".join(re.escape(p) for p in _BETTING_PHRASES) + r")\b"

GENERIC_PATTERNS: list[tuple[str, str, str]] = [
    ("private_home_path", r"/home/[a-z][a-z0-9_-]+/", "personal absolute path"),
    ("macos_user_path", r"/Users/[A-Za-z0-9_.-]+/", "personal absolute path"),
    ("windows_user_path", r"[A-Za-z]:\\Users\\", "personal absolute path"),
    ("lan_ip", r"\b10\.\d{1,3}\.\d{1,3}\.\d{1,3}\b", "private LAN address"),
    ("cgsnat_ip", r"\b100\.(?:6[4-9]|[7-9]\d|1[01]\d|12[0-7])\.\d{1,3}\.\d{1,3}\b", "Tailscale/CGNAT address"),
    ("private_ip_192", r"\b192\.168\.\d{1,3}\.\d{1,3}\b", "private LAN address"),
    ("private_ip_172", r"\b172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3}\b", "private LAN address"),
    ("link_local_ip", r"\b169\.254\.\d{1,3}\.\d{1,3}\b", "link-local address"),
    ("api_key_assign", r"(?i)(api[_-]?key|apikey|access[_-]?token|auth[_-]?token|secret[_-]?key|client[_-]?secret)\s*[=:]\s*['\"]?[A-Za-z0-9_\-]{8,}", "credential assignment"),
    ("api_key_query", r"(?i)[?&](apiKey|api_key|key|token)=[A-Za-z0-9_\-]{8,}", "credential in URL query"),
    ("aws_key", r"\bAKIA[0-9A-Z]{16}\b", "AWS access key id"),
    ("github_token", r"\bgh[pousr]_[A-Za-z0-9]{36,}\b", "GitHub token"),
    ("openai_key", r"\bsk-[A-Za-z0-9]{20,}\b", "OpenAI-style key"),
    ("private_key_block", r"-----BEGIN [A-Z ]*PRIVATE KEY-----", "private key block"),
    ("long_hex_secret", r"\b[0-9a-fA-F]{40,}\b", "possible key/hash (40+ hex)"),
    ("personal_email", r"\b[A-Za-z0-9._%+-]+@(?:gmail|yahoo|outlook|hotmail|icloud|proton(?:mail)?)\.[A-Za-z.]{2,}\b", "personal email address"),
    ("betting_picks", _BETTING_RE_SRC, "betting positioning"),
    # Structural private-identifier shapes (SPORTS-03.2 F-1): hyphenated
    # project codenames appearing as directory-name tokens, inside paths,
    # filenames, comments, fixtures, embedded data or documentation. The
    # token SHAPE is generic; owner-specific NAMES live in the gitignored
    # .local/disclosure_patterns.json.
    ("private_staging_token",
     r"\b[a-z][a-z0-9]*(?:-[a-z0-9]+)*-staging\b",
     "private project staging directory token"),
    ("private_codename_path",
     r"\b[a-z][a-z0-9]*(?:-[a-z0-9]+){2,}/(?:scripts|reports|results|src)/",
     "hyphenated codename directory path with code segment"),
]

# Approved email pattern (noreply GitHub) — explicitly allowed.
ALLOWED_EMAIL = re.compile(r"[\w.+-]+@users\.noreply\.github\.com$")

# Hash-context allowlist: a long hex string immediately preceded by a
# hash-like FIELD NAME (sha256/hash/digest/checksum) is a content integrity
# hash (this repository publishes SHA-256 hashes deliberately — protocol
# freeze, byte-identity verification), not a credential. Restricted to
# identifier-like keywords on purpose: broad prose words (frozen / protocol /
# baseline / population / restored / corrupted) would let a real secret hide
# as e.g. "frozen token: <40-hex>".
HASH_CONTEXT = re.compile(
    r"(?i)(sha256|sha1|sha512|hash|digest|checksum|_hash|hash_)"
    r"[\"']?\s*[:=]\s*[\"']?\s*$")

# File extensions / names that should never appear (data dumps, transcripts).
FORBIDDEN_FILE_PATTERNS = [
    (r".*\.db$", "production/live database"),
    (r".*\.sqlite$", "production/live database"),
    (r".*\.env$", "environment/credential file"),
    (r".*\.pem$", "private key file"),
    (r".*\.key$", "private key file"),
    (r".*(?:session|transcript|conversation).*\.json$", "conversation transcript"),
    (r".*\.parquet$", "proprietary dataset"),
    (r".*raw.*response.*\.json$", "raw provider response"),
]


def _load_owner_patterns() -> list[tuple[str, str, str]]:
    if not LOCAL_PATTERNS.exists():
        return []
    try:
        obj = json.loads(LOCAL_PATTERNS.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return []
    out = []
    for name, pat in obj.get("patterns", {}).items():
        out.append((f"owner:{name}", pat, "owner-specific disclosure pattern"))
    return out


def _git(*args: str) -> str:
    try:
        r = subprocess.run(["git", "-C", str(REPO_ROOT), *args],
                           capture_output=True, text=True, timeout=60)
        return r.stdout
    except (subprocess.SubprocessError, OSError):
        return ""


def _tracked_files() -> list[Path]:
    out = _git("ls-files")
    files = []
    for line in out.splitlines():
        line = line.strip()
        if not line:
            continue
        p = REPO_ROOT / line
        if p.is_file():
            files.append(p)
    return files


def _generated_assets() -> list[Path]:
    """Charts, explorer, and results (rendered graphics + HTML reviewed too)."""
    assets = []
    for glob in ("charts/*.svg", "explorer/*.html", "dashboard/*.html",
                 "results/**/*.csv",
                 "results/**/*.json", "docs/**/*.svg"):
        assets.extend(REPO_ROOT.glob(glob))
    return [a for a in assets if a.is_file()]


def _is_binary(path: Path) -> bool:
    try:
        with path.open("rb") as fh:
            chunk = fh.read(1024)
        return b"\x00" in chunk
    except OSError:
        return True


def _scan_text(rel: str, text: str, patterns, findings: list) -> None:
    for name, pat, note in patterns:
        try:
            rx = re.compile(pat)
        except re.error:
            continue
        for m in rx.finditer(text):
            matched = m.group(0)
            # Email allowlist: skip approved noreply addresses.
            if name == "personal_email" and ALLOWED_EMAIL.search(matched):
                continue
            # Hash-context allowlist: a 40+ hex string adjacent to a
            # hash-like field name is a content integrity hash (this
            # repository publishes them deliberately), not a secret.
            if name == "long_hex_secret":
                ctx = text[max(0, m.start() - 48):m.start()]
                if HASH_CONTEXT.search(ctx):
                    continue
                # GitHub Action SHA pin (uses: owner/repo@<full-sha>) is a
                # dependency pin, not a secret (CI pins action commits).
                pre = text[max(0, m.start() - 64):m.start()]
                if re.search(r"uses:\s+[^\s@]+@[^\s@]*$", pre):
                    continue
            findings.append({
                "pattern": name, "file": rel, "note": note,
                "match": matched[:80],
            })


def audit() -> list[dict]:
    patterns = GENERIC_PATTERNS + _load_owner_patterns()
    findings: list[dict] = []

    # 1. Forbidden filenames.
    for f in _tracked_files():
        rel = str(f.relative_to(REPO_ROOT))
        for pat, note in FORBIDDEN_FILE_PATTERNS:
            if re.match(pat, rel):
                findings.append({"pattern": "forbidden_filename", "file": rel,
                                 "note": note, "match": rel})

    # 2. Content scan of tracked files + generated assets.
    scanned = set()
    for f in _tracked_files() + _generated_assets():
        if f in scanned or _is_binary(f):
            continue
        scanned.add(f)
        rel = str(f.relative_to(REPO_ROOT))
        try:
            text = f.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        _scan_text(rel, text, patterns, findings)

    # 3. Git history: committed sensitive filenames across revisions.
    hist_files = _git("log", "--all", "--name-only", "--pretty=format:").splitlines()
    for hf in set(h for h in hist_files if h.strip()):
        for pat, note in FORBIDDEN_FILE_PATTERNS:
            if re.match(pat, hf.strip()):
                findings.append({"pattern": "history_forbidden_filename",
                                 "file": hf.strip(), "note": note, "match": hf.strip()})

    # 2b/3b. Filename scan: codename-shaped tracked AND history filenames
    # (standalone words, hyphenated directory names, filenames).
    for f in _tracked_files():
        rel = str(f.relative_to(REPO_ROOT))
        _scan_text(rel, rel, patterns, findings)
    for hf in set(h.strip() for h in hist_files if h.strip()):
        _scan_text(hf, hf, patterns, findings)

    return findings


def main() -> int:
    findings = audit()
    # De-duplicate.
    seen = set()
    unique = []
    for f in findings:
        key = (f["pattern"], f["file"], f["match"])
        if key not in seen:
            seen.add(key)
            unique.append(f)
    if unique:
        print(f"DISCLOSURE AUDIT: {len(unique)} finding(s)", file=sys.stderr)
        for f in unique[:50]:
            print(f"  [{f['pattern']}] {f['file']}: {f['match']!r} ({f['note']})",
                  file=sys.stderr)
        if len(unique) > 50:
            print(f"  ... and {len(unique)-50} more", file=sys.stderr)
        return 1
    print("disclosure audit: clean (no findings)")
    return 0


if __name__ == "__main__":
    sys.exit(main())