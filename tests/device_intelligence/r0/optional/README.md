# R0 optional runtime checks (not collected by CI)

These need third-party packages that CI does not install (the repo's only test dependency is pytest, and CI fails on any
skip). Their file names start with `check_`, so pytest's default collection (`test_*.py`) never picks them up and CI never
sees a skip. Run them explicitly, with the pinned, hash-checked packages in `requirements-r0-optional.txt`:

    pip install --require-hashes --target <dir> -r tests/device_intelligence/r0/optional/requirements-r0-optional.txt
    PYTHONPATH=<dir> unshare -rn python -m pytest -q -p no:cacheprovider \
        tests/device_intelligence/r0/optional/check_r0_jinja_runtime.py \
        tests/device_intelligence/r0/optional/check_r0_yaml_parity.py

Adding these packages to CI would change `.github/workflows/tests.yml`. That is control-plane and owner-only, so it is
proposed to the owner rather than done here. The results of the last local run are recorded in
`docs/integration/R0-PR1-RESULTS.md`.
