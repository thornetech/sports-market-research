"""Disclosure audit tests: the audit must CATCH real secrets and allow
legitimate content (negative control for the privacy gate, directive §13).

A validator that cannot detect an introduced defect is worthless; these tests
prove the audit fires on secrets and stays quiet on hashes / domain terms /
the approved noreply identity.

IMPORTANT: every trigger literal (secret, path, IP, key, email, betting
phrase) is CONSTRUCTED at runtime via concatenation, so no contiguous trigger
text appears in this source file. The disclosure audit scans every tracked
file (including tests); a literal here would fail both the audit and
``test_repo_itself_is_clean``. The constructed strings are passed to the
detector at runtime, so detection is still genuinely exercised.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT = REPO_ROOT / "scripts" / "disclosure_audit.py"


def _load_audit():
    spec = importlib.util.spec_from_file_location("disclosure_audit", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def audit_mod():
    return _load_audit()


def _findings_for(audit_mod, text: str, pattern_name: str) -> list:
    findings = []
    pats = [(n, p, note) for (n, p, note) in audit_mod.GENERIC_PATTERNS if n == pattern_name]
    audit_mod._scan_text("test.txt", text, pats, findings)
    return findings


# --- runtime-constructed trigger literals (never contiguous in source) ---
_HOME_PATH = "/home/" + "someuser/projects/x.py"
_LAN_192 = "192.168." + "1.50:4010"
_CGSNAT = "100.101." + "102.103"
_CRED_ASSIGN = "ODDS_API_" + "KEY=abc123XYZ789def"
_AWS_KEY = "AKIA" + "IOSFODNN7EXAMPLE"
_GITHUB_TOKEN = "ghp_" + "a" * 36
_PERSONAL_EMAIL = "someone" + "@gmail." + "com"
_NOREPLY = "368499693+thorne-tech@users.noreply.github.com"
_BARE_HEX = "deadbeef" * 8            # 64 hex chars, no hash context
_SHA_IN_HASH_CTX = "0108f722" + "992ed958" + "bc7165c7" + "d9d305c9" + \
                   "986ff14f" + "6387644c" + "8bdace0b" + "5eacefb"
_DAILY_PICKS = "daily " + "picks"
_STAKING_PLAN = "staking " + "plan"
_BANKROLL = "bankroll " + "management"


def test_catches_private_home_path(audit_mod):
    f = _findings_for(audit_mod, "config at " + _HOME_PATH, "private_home_path")
    assert len(f) == 1


def test_catches_lan_ip(audit_mod):
    assert len(_findings_for(audit_mod, "server at " + _LAN_192, "private_ip_192")) == 1
    assert len(_findings_for(audit_mod, "tailscale " + _CGSNAT, "cgsnat_ip")) == 1


def test_catches_api_key_assignment(audit_mod):
    assert len(_findings_for(audit_mod, _CRED_ASSIGN, "api_key_assign")) == 1


def test_catches_aws_and_github_tokens(audit_mod):
    assert len(_findings_for(audit_mod, _AWS_KEY, "aws_key")) == 1
    assert len(_findings_for(audit_mod, _GITHUB_TOKEN, "github_token")) == 1


def test_catches_personal_email_but_allows_noreply(audit_mod):
    assert len(_findings_for(audit_mod, "contact me at " + _PERSONAL_EMAIL,
                             "personal_email")) == 1
    # The approved GitHub noreply identity must NOT be flagged.
    assert _findings_for(audit_mod, _NOREPLY, "personal_email") == []


def test_catches_betting_positioning_but_allows_domain_vocab(audit_mod):
    assert len(_findings_for(audit_mod, "our " + _DAILY_PICKS + " and " + _STAKING_PLAN,
                             "betting_picks")) >= 1
    assert len(_findings_for(audit_mod, "our " + _BANKROLL + " guarantee",
                             "betting_picks")) >= 1
    # Legitimate statistical/market terminology must NOT trip the screen.
    assert _findings_for(audit_mod, "we removed the vig and computed the closing line",
                         "betting_picks") == []
    assert _findings_for(audit_mod, "moneyline odds with overround and implied probability",
                         "betting_picks") == []


def test_sha256_hash_in_context_is_allowed(audit_mod):
    """A 64-hex SHA-256 in a hash field is a content integrity hash, not a secret."""
    text = '"protocol_sha256": "' + _SHA_IN_HASH_CTX + '"'
    assert _findings_for(audit_mod, text, "long_hex_secret") == []
    text2 = '"baseline_hash": "' + _SHA_IN_HASH_CTX + '"'
    assert _findings_for(audit_mod, text2, "long_hex_secret") == []


def test_bare_long_hex_without_hash_context_is_flagged(audit_mod):
    """A long hex string NOT in a hash field is still suspicious."""
    text = 'value = "' + _BARE_HEX + '"'
    f = _findings_for(audit_mod, text, "long_hex_secret")
    assert len(f) == 1


def test_betting_positioning_fires_inside_domain_vocab(audit_mod):
    # M-2 regression: a positioning trigger embedded in legitimate domain
    # vocabulary must STILL fire. The old ±40-char DOMAIN_ALLOWLIST skip let
    # a trigger phrase pass when surrounded by market vocabulary, which
    # neutralized the screen throughout this repo's own domain.
    text = "the moneyline vig on today's " + _DAILY_PICKS + " board"
    assert len(_findings_for(audit_mod, text, "betting_picks")) >= 1


def test_hash_context_bypass_no_longer_exempts_prose_word(audit_mod):
    # m-2 regression: a real 40+ hex secret after a PROSE word (not a
    # hash-like field name) must be flagged. The old HASH_CONTEXT keyed on
    # prose words (frozen/protocol/baseline/population/restored/corrupted)
    # and let e.g. "protocol: <40-hex>" pass as a false integrity hash.
    text = "protocol: " + _BARE_HEX
    assert len(_findings_for(audit_mod, text, "long_hex_secret")) == 1


def test_repo_itself_is_clean(audit_mod):
    """The actual repository passes the audit (no findings)."""
    findings = audit_mod.audit()
    assert findings == [], f"disclosure findings in repo: {findings[:5]}"


def test_forbidden_filenames_detected(audit_mod):
    """The forbidden-filename patterns match data dumps / transcripts / keys."""
    import re
    pats = audit_mod.FORBIDDEN_FILE_PATTERNS
    assert any(re.match(p, "nba.db") for p, _ in pats)
    assert any(re.match(p, "config.env") for p, _ in pats)
    assert any(re.match(p, "key.pem") for p, _ in pats)
    assert any(re.match(p, "data/session_transcript.json") for p, _ in pats)


# --- SPORTS-03.2 F-1: structural codename detection (FICTIONAL equivalents;
# real owner codenames live only in the gitignored .local patterns file) ---

def test_generic_staging_token_fires(audit_mod):
    findings = _findings_for(
        audit_mod,
        "notes/" + "phantom-" + "lane-" + "staging" + "/scripts/x.py",
        "private_staging_token")
    assert findings, "hyphenated *-staging codename token not detected"


def test_generic_codename_path_fires(audit_mod):
    findings = _findings_for(
        audit_mod,
        "tree/" + "velvet-" + "harbor-" + "line" + "/reports/x.md",
        "private_codename_path")
    assert findings, "hyphenated codename directory path not detected"


def test_owner_local_patterns_flag_fictional_codename(audit_mod, tmp_path,
                                                       monkeypatch):
    import json
    pat = tmp_path / "disclosure_patterns.json"
    pat.write_text(json.dumps({"patterns": {
        "fictional_codename": r"\bvelvet-harbor-tree\b"}}), encoding="utf-8")
    monkeypatch.setattr(audit_mod, "LOCAL_PATTERNS", pat)
    owner = audit_mod._load_owner_patterns()
    assert owner, "owner-local patterns not loaded"
    findings = []
    audit_mod._scan_text("notes.md", "see velvet-harbor-tree notes",
                         owner, findings)
    assert findings, "owner-local codename pattern not detected"


def test_committed_tree_free_of_staging_tokens():
    """No committed public surface carries a *-staging codename token."""
    import re
    rx = re.compile(r"\b[a-z][a-z0-9]*(?:-[a-z0-9]+)*-staging\b")
    for rel in ("dashboard/generate.py", "dashboard/index.html",
                "explorer/index.html", "README.md", "CHANGELOG.md"):
        text = (REPO_ROOT / rel).read_text(encoding="utf-8")
        assert not rx.search(text), f"staging token in {rel}"