#!/usr/bin/env python3
"""Refuse commits and pushes that would publish private data.

This repository holds code only. Receipts, tokens, personal names, store
locations and the household's own article assignments must never end up in it.
This script is the last line of defence and runs as git hook (pre-commit,
commit-msg, pre-push) and in CI.

Checks
------
1. Forbidden paths: databases, receipt dumps, token files, screenshots, ...
2. Built-in content rules: e-mail addresses, private IPv4 addresses, JWTs and
   other long secret-looking strings.
3. Personal patterns from ``.private-patterns`` (git-ignored, never committed).
   One pattern per line::

       # comment
       Some Name              case-insensitive whole word
       sub:fragment           case-insensitive substring
       re:\\b12345\\d{2}\\b   regular expression (case-insensitive)

   Matches are reported with the pattern's line number only; the matched
   text itself is masked so the report can be shared safely.

A line may opt out of the built-in rules 2 (not of rule 3) with the marker
``check-private: allow``.

Usage
-----
    scripts/check_private.py --staged          files staged for commit (pre-commit hook)
    scripts/check_private.py --message FILE    a commit message (commit-msg hook)
    scripts/check_private.py --push            unpushed commits: messages + content (pre-push hook)
    scripts/check_private.py --all             every tracked or untracked, not ignored file
    scripts/check_private.py FILE ...          the given files

Set ``EINKAUF_PRIVATE_PATTERNS`` to use a pattern file at another location.
Exit status: 0 clean, 1 findings, 2 usage error.
"""
from __future__ import annotations

import fnmatch
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PATTERN_FILE = Path(os.environ.get("EINKAUF_PRIVATE_PATTERNS", ROOT / ".private-patterns"))
ALLOW_MARKER = "check-private: allow"

FORBIDDEN_PATHS = [
    "*.db", "*.db-*", "*.sqlite", "*.sqlite3", "*.har", "*.token", ".env", ".env.*",
    "bons_*.json", "stand.json", "*token*.json", ".private-patterns",
    ".storage/*", "*/.storage/*", "einkauf_daten/*", "*/einkauf_daten/*", "private/*", "screenshots/*",
]
ALLOWED_TSV = {"custom_components/einkauf/categories/assignments.example.tsv"}
# docs/images/: README screenshots, generated from invented data by tools/screenshots/make_screenshots.js
ALLOWED_IMAGE_DIRS = ("custom_components/einkauf/brand/", "brand/", "docs/images/")
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".heic"}

ALLOWED_EMAIL_DOMAINS = ("example.com", "example.org", "example.net", "users.noreply.github.com", "noreply@anthropic.com")
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@([A-Za-z0-9-]+\.)+[A-Za-z]{2,}")
PRIVATE_IP = re.compile(
    r"\b(?:10\.\d{1,3}|192\.168|172\.(?:1[6-9]|2\d|3[01]))\.\d{1,3}\.\d{1,3}\b"
)
JWT = re.compile(r"eyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}")
LONG_SECRET = re.compile(r"(?<![A-Za-z0-9+/_-])[A-Za-z0-9+/_-]{40,}={0,2}")


@dataclass
class Finding:
    where: str
    line: int
    rule: str
    snippet: str

    def __str__(self) -> str:
        loc = f"{self.where}:{self.line}" if self.line else self.where
        return f"  {loc}: {self.rule}{f'  [{self.snippet}]' if self.snippet else ''}"


def mask(text: str) -> str:
    text = text.strip()
    if len(text) <= 4:
        return "*" * len(text)
    return text[:2] + "*" * min(len(text) - 4, 12) + text[-2:]


def load_patterns() -> list[tuple[int, re.Pattern]]:
    if not PATTERN_FILE.exists():
        return []
    patterns = []
    for no, raw in enumerate(PATTERN_FILE.read_text(encoding="utf-8").splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("re:"):
            rx = line[3:]
        elif line.startswith("sub:"):
            rx = re.escape(line[4:])
        else:
            rx = r"(?<![\w])" + re.escape(line) + r"(?![\w])"
        try:
            patterns.append((no, re.compile(rx, re.IGNORECASE)))
        except re.error as err:
            print(f"check_private: invalid pattern on line {no} of {PATTERN_FILE.name}: {err}", file=sys.stderr)
            sys.exit(2)
    return patterns


def looks_secret(token: str) -> bool:
    """Long strings that mix upper, lower and digits look like tokens, plain words or paths do not."""
    if "/" in token and token.count("/") > 2:
        return False  # path or URL
    return bool(re.search(r"[A-Z]", token) and re.search(r"[a-z]", token) and re.search(r"\d", token))


def check_path(path: str) -> list[Finding]:
    p = path.replace(os.sep, "/")
    name = p.rsplit("/", 1)[-1]
    out = []
    for pat in FORBIDDEN_PATHS:
        if fnmatch.fnmatch(p, pat) or fnmatch.fnmatch(name, pat):
            out.append(Finding(p, 0, f"forbidden file type ({pat})", ""))
            break
    if p.endswith(".tsv") and p not in ALLOWED_TSV:
        out.append(Finding(p, 0, "forbidden file type (*.tsv, only the example is allowed)", ""))
    if Path(p).suffix.lower() in IMAGE_SUFFIXES and not p.startswith(ALLOWED_IMAGE_DIRS):
        out.append(Finding(p, 0, "image outside brand/ and docs/images/ (screenshots may show real data)", ""))
    return out


def check_text(where: str, text: str, patterns: list[tuple[int, re.Pattern]], builtin: bool = True) -> list[Finding]:
    out = []
    for no, line in enumerate(text.splitlines(), 1):
        for pno, rx in patterns:
            m = rx.search(line)
            if m:
                out.append(Finding(where, no, f"private pattern (line {pno} of .private-patterns)", mask(m.group(0))))
        if not builtin or ALLOW_MARKER in line:
            continue
        for m in EMAIL.finditer(line):
            if not m.group(0).lower().endswith(ALLOWED_EMAIL_DOMAINS):
                out.append(Finding(where, no, "e-mail address", mask(m.group(0))))
        for m in PRIVATE_IP.finditer(line):
            out.append(Finding(where, no, "private IP address", mask(m.group(0))))
        for m in JWT.finditer(line):
            out.append(Finding(where, no, "JWT / access token", mask(m.group(0))))
        for m in LONG_SECRET.finditer(line):
            if not JWT.search(m.group(0)) and looks_secret(m.group(0)):
                out.append(Finding(where, no, "long secret-looking string", mask(m.group(0))))
    return out


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, check=True, capture_output=True, text=True).stdout


def git_bytes(*args: str) -> bytes:
    return subprocess.run(["git", *args], cwd=ROOT, check=True, capture_output=True).stdout


def decode(data: bytes) -> str | None:
    if b"\0" in data[:8000]:
        return None  # binary: only the path rules apply
    return data.decode("utf-8", errors="replace")


def check_files(paths: list[str], read, patterns) -> list[Finding]:
    out = []
    for path in paths:
        out += check_path(path)
        out += check_text(path, path, patterns, builtin=False)  # names in file names
        text = decode(read(path))
        if text is not None:
            out += check_text(path, text, patterns, builtin=not path.endswith("check_private.py"))
    return out


def staged(patterns) -> list[Finding]:
    paths = [p for p in git("diff", "--cached", "--name-only", "--diff-filter=ACMR", "-z").split("\0") if p]
    return check_files(paths, lambda p: git_bytes("show", f":{p}"), patterns)


def all_files(patterns) -> list[Finding]:
    paths = [p for p in git("ls-files", "-co", "--exclude-standard", "-z").split("\0") if p]
    return check_files([p for p in paths if (ROOT / p).is_file()], lambda p: (ROOT / p).read_bytes(), patterns)


def unpushed(patterns) -> list[Finding]:
    try:
        rng = ["@{u}..HEAD"] if git("rev-parse", "--abbrev-ref", "@{u}").strip() else ["HEAD"]
    except subprocess.CalledProcessError:
        rng = ["HEAD"]  # no upstream yet: everything is about to be published
    out = []
    for sha in git("rev-list", *rng).split():
        out += check_text(f"commit {sha[:8]} message", git("log", "-1", "--format=%an%n%ae%n%B", sha), patterns)
        for path in [p for p in git("show", "--name-only", "--format=", "-z", sha).split("\0") if p]:
            out += check_path(f"{path} (commit {sha[:8]})")
    return out + all_files(patterns)


def main(argv: list[str]) -> int:
    patterns = load_patterns()
    if not patterns:
        print("check_private: no .private-patterns found – only built-in rules are active.", file=sys.stderr)
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 2 if not argv else 0
    if argv[0] == "--staged":
        findings = staged(patterns)
    elif argv[0] == "--message" and len(argv) == 2:
        text = Path(argv[1]).read_text(encoding="utf-8")
        text = "\n".join(line for line in text.splitlines() if not line.startswith("#"))
        findings = check_text("commit message", text, patterns)
    elif argv[0] == "--push":
        findings = unpushed(patterns)
    elif argv[0] == "--all":
        findings = all_files(patterns)
    else:
        findings = check_files(argv, lambda p: Path(p).read_bytes(), patterns)
    if findings:
        print(f"check_private: {len(findings)} finding(s) – nothing may be published like this:")
        for f in findings:
            print(f)
        print("Fix the data, or – for a false positive in code – add the marker "
              f"'{ALLOW_MARKER}' to that line (built-in rules only).")
        return 1
    print(f"check_private: clean ({len(patterns)} private patterns, built-in rules).")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
