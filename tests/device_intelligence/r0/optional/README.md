# R0 optional runtime checks (not collected by CI)

These need third-party packages that CI does not install (the repo's only test dependency is pytest, and CI fails on any
skip). Their file names start with `check_`, so pytest's default collection (`test_*.py`) never picks them up.

They **fail closed**: both import their packages plainly, so a missing package is a collection error with a non-zero exit,
never a skip.

**Run them only through the runner**, which records the run (offline; the wheels are the three pinned in
`requirements-r0-optional.txt`):

    unshare -rn python tests/device_intelligence/r0/optional/run_r0_optional_checks.py \
        --wheels <dir with the three wheels> --ran-by "<who>" [--pip-python <a Python 3.11 with pip>]

The runner:
- refuses unless the whole worktree is clean (`git status --porcelain` with no path filter)
- hashes both check files, the requirements, the runner, the package, `push.py`, `ha_lint.py` and `defaults.py`
- installs with `pip install --no-index --require-hashes`
- requires exactly "145 passed"
- appends a PASS or FAIL record (commit, whether the tree is clean, sha256 values, pip output, Python, pytest and package
  versions, summary, who and when) to `docs/integration/R0-PR1-OPTIONAL-RUNS.md`

Running them in CI would change `.github/workflows/tests.yml`. That is owner-only. Recommendation (GUPPI Lead and
Bedrock): merge R0-PR1 without that change; Ben decides by merging (`docs/integration/R0-PR1-RESULTS.md`, section 8).
