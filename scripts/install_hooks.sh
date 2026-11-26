#!/bin/sh
# Activate the privacy hooks for this clone (run once after cloning).
cd "$(dirname "$0")/.." || exit 1
chmod +x .githooks/* scripts/check_private.py
git config core.hooksPath .githooks
echo "Hooks active: pre-commit, commit-msg, pre-push (.githooks/)."
[ -f .private-patterns ] || echo "Tip: create .private-patterns (git-ignored) with your own names, places and IDs."
