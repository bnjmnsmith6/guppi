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
- refuses if the hashed files differ from the checked-out commit
- installs with `pip install --no-index --require-hashes`
- requires exactly "144 passed"
- appends a PASS or FAIL record (commit, sha256 values, pip output, Python and package versions, summary, who and when) to
  `docs/integration/R0-PR1-OPTIONAL-RUNS.md`

Running them in CI would change `.github/workflows/tests.yml`. That is owner-only, and it is an optional later owner choice; it
is not needed to merge R0-PR1 (`docs/integration/R0-PR1-RESULTS.md`, section 8).
