# CLAUDE.md

## Working preferences

- Make a git commit after each significant change, rather than leaving substantial work uncommitted.
- Run quick tests after every change: the test files that cover the code you touched, e.g.
  `.\.venv\Scripts\python.exe -m pytest -q tests/test_border_split.py`.
  Use pytest, not `unittest` (the Qt UI tests need pytest-qt).
