# R0-PR1 local-only check runs

Appended by `tests/device_intelligence/r0/optional/run_r0_optional_checks.py`. Each run names the commit it ran at; the sha256 values let anyone confirm the files are unchanged at a later commit.

## Run 2026-11-18 15:45 CST: PASS

- Commit: `9168a68d8ed86a2678e1229a33846785241d4bcc` (hashed files clean: yes)
- Ran by: guppi-grokbot (Grok Bot, the R0-PR1 builder agent for GUPPI Lead), on the build box, offline under unshare -rn
- Python: 3.11.17
- Packages: jinja2 3.1.6, markupsafe 3.0.2, pyyaml 6.0.2
- Summary: `144 passed in 0.21s` (required: exactly `144 passed`)
- sha256:
  - `2650dac7eb53618cc384d07302a486051f871332ee7bc976c33cd1c37d754e9e`  src/guppi/r0/ha/guppi_r0_package.yaml
  - `39fb7bb97b0a332161e9d363f37412d73da52cfbf3bcf157c8f4515690d37e1e`  src/guppi/r0/ha/push.py
  - `2af8979a66f7d432f7934bd82ab2a74a3d25582a508072f16c51815b47891409`  tests/device_intelligence/r0/optional/check_r0_jinja_runtime.py
  - `edd57b948253345999b28224864ae0d710da6fa2e53ea231aed414d877648f22`  tests/device_intelligence/r0/optional/check_r0_yaml_parity.py
  - `cd0e164b27b63967c60146b2f9ba42d4c56be13eafb9246225c96ef3fa873227`  tests/device_intelligence/r0/optional/requirements-r0-optional.txt
- `pip install --no-index --require-hashes` output:

```
exit 0
Looking in links: /workspace/pbca/guppi-r0-pr1-fix2/INPUT/wheels
Processing /workspace/pbca/guppi-r0-pr1-fix2/INPUT/wheels/jinja2-3.1.6-py3-none-any.whl (from -r tests/device_intelligence/r0/optional/requirements-r0-optional.txt (line 1))
Processing /workspace/pbca/guppi-r0-pr1-fix2/INPUT/wheels/MarkupSafe-3.0.2-cp311-cp311-manylinux_2_17_x86_64.manylinux2014_x86_64.whl (from -r tests/device_intelligence/r0/optional/requirements-r0-optional.txt (line 2))
Processing /workspace/pbca/guppi-r0-pr1-fix2/INPUT/wheels/PyYAML-6.0.2-cp311-cp311-manylinux_2_17_x86_64.manylinux2014_x86_64.whl (from -r tests/device_intelligence/r0/optional/requirements-r0-optional.txt (line 3))
Installing collected packages: pyyaml, markupsafe, jinja2
Successfully installed jinja2-3.1.6 markupsafe-3.0.2 pyyaml-6.0.2
```

## Run 2026-11-18 16:50 CST: PASS

- Commit: `6e47f05779d075ed6e57c852d885c23aa3b75ec4` (tree clean: yes)
- Ran by: guppi-grokbot (Grok Bot, the R0-PR1 builder agent for GUPPI Lead), on the build box, offline under unshare -rn
- Python: 3.11.17
- pytest: 9.1.1
- Packages: jinja2 3.1.6, markupsafe 3.0.2, pyyaml 6.0.2
- Summary: `145 passed in 0.21s` (required: exactly `145 passed`)
- sha256:
  - `f01e4851903dae60c462b21fe4584d39e53032ac828d08349a38cbbb09dbc700`  src/guppi/r0/defaults.py
  - `2650dac7eb53618cc384d07302a486051f871332ee7bc976c33cd1c37d754e9e`  src/guppi/r0/ha/guppi_r0_package.yaml
  - `0971e147dda97fe1bf7a5533284610760be010e1c489fb4060a49655d9770426`  src/guppi/r0/ha/push.py
  - `0b1ccf08e704413ee54ba93eef169babb2e743d704bfbe5abcd3bed43f1d3220`  src/guppi/r0/ha_lint.py
  - `f533d8ab473091c380ecdac2585d7ab3d734baa0cfaf5325c3e2e3752d7b2f04`  tests/device_intelligence/r0/optional/check_r0_jinja_runtime.py
  - `edd57b948253345999b28224864ae0d710da6fa2e53ea231aed414d877648f22`  tests/device_intelligence/r0/optional/check_r0_yaml_parity.py
  - `cd0e164b27b63967c60146b2f9ba42d4c56be13eafb9246225c96ef3fa873227`  tests/device_intelligence/r0/optional/requirements-r0-optional.txt
  - `ddf8225e1a9c7b52770f3e8b6e068f8ac66bd2bca041790740a3d17cfa1d5f9f`  tests/device_intelligence/r0/optional/run_r0_optional_checks.py
- `pip install --no-index --require-hashes` output:

```
exit 0
Looking in links: /workspace/pbca/guppi-r0-pr1-fix2/INPUT/wheels
Processing /workspace/pbca/guppi-r0-pr1-fix2/INPUT/wheels/jinja2-3.1.6-py3-none-any.whl (from -r tests/device_intelligence/r0/optional/requirements-r0-optional.txt (line 1))
Processing /workspace/pbca/guppi-r0-pr1-fix2/INPUT/wheels/MarkupSafe-3.0.2-cp311-cp311-manylinux_2_17_x86_64.manylinux2014_x86_64.whl (from -r tests/device_intelligence/r0/optional/requirements-r0-optional.txt (line 2))
Processing /workspace/pbca/guppi-r0-pr1-fix2/INPUT/wheels/PyYAML-6.0.2-cp311-cp311-manylinux_2_17_x86_64.manylinux2014_x86_64.whl (from -r tests/device_intelligence/r0/optional/requirements-r0-optional.txt (line 3))
Installing collected packages: pyyaml, markupsafe, jinja2


Successfully installed jinja2-3.1.6 markupsafe-3.0.2 pyyaml-6.0.2
WARNING: Running pip as the 'root' user can result in broken permissions and conflicting behaviour with the system package manager, possibly rendering your system unusable. It is recommended to use a virtual environment instead: https://pip.pypa.io/warnings/venv. Use the --root-user-action option if you know what you are doing and want to suppress this warning.
```

## Run 2026-11-18 17:27 CST: PASS

- Commit: `42acb8d2c2457c249cf5adaf77f962101f3eab82` (tree clean: yes; ignored src/tests: none)
- Ran by: guppi-grokbot (Grok Bot, the R0-PR1 builder agent for GUPPI Lead), on the build box, offline under unshare -rn
- Python: 3.11.17
- pytest: 9.1.1
- Packages: jinja2 3.1.6, markupsafe 3.0.2, pyyaml 6.0.2
- Summary: `145 passed in 0.30s` (required: exactly `145 passed`)
- sha256:
  - `f01e4851903dae60c462b21fe4584d39e53032ac828d08349a38cbbb09dbc700`  src/guppi/r0/defaults.py
  - `2650dac7eb53618cc384d07302a486051f871332ee7bc976c33cd1c37d754e9e`  src/guppi/r0/ha/guppi_r0_package.yaml
  - `fae2e44c21f90ec74803d2e9228c929464566f209b563057b529c57b590b6c8b`  src/guppi/r0/ha/push.py
  - `0b1ccf08e704413ee54ba93eef169babb2e743d704bfbe5abcd3bed43f1d3220`  src/guppi/r0/ha_lint.py
  - `9306221f68348f3b4f6f90cfdc16fe32593a99c0c5ca37af501d2b83c14c965a`  tests/device_intelligence/r0/optional/check_r0_jinja_runtime.py
  - `edd57b948253345999b28224864ae0d710da6fa2e53ea231aed414d877648f22`  tests/device_intelligence/r0/optional/check_r0_yaml_parity.py
  - `cd0e164b27b63967c60146b2f9ba42d4c56be13eafb9246225c96ef3fa873227`  tests/device_intelligence/r0/optional/requirements-r0-optional.txt
  - `195f77c6180d35d876762c54239ebb80cddb36e2078e0ad357cd3417531c1852`  tests/device_intelligence/r0/optional/run_r0_optional_checks.py
- `pip install --no-index --require-hashes` output:

```
exit 0
Looking in links: /workspace/pbca/guppi-r0-pr1-fix2/INPUT/wheels
Processing /workspace/pbca/guppi-r0-pr1-fix2/INPUT/wheels/jinja2-3.1.6-py3-none-any.whl (from -r tests/device_intelligence/r0/optional/requirements-r0-optional.txt (line 1))
Processing /workspace/pbca/guppi-r0-pr1-fix2/INPUT/wheels/MarkupSafe-3.0.2-cp311-cp311-manylinux_2_17_x86_64.manylinux2014_x86_64.whl (from -r tests/device_intelligence/r0/optional/requirements-r0-optional.txt (line 2))
Processing /workspace/pbca/guppi-r0-pr1-fix2/INPUT/wheels/PyYAML-6.0.2-cp311-cp311-manylinux_2_17_x86_64.manylinux2014_x86_64.whl (from -r tests/device_intelligence/r0/optional/requirements-r0-optional.txt (line 3))
Installing collected packages: pyyaml, markupsafe, jinja2


Successfully installed jinja2-3.1.6 markupsafe-3.0.2 pyyaml-6.0.2
WARNING: Running pip as the 'root' user can result in broken permissions and conflicting behaviour with the system package manager, possibly rendering your system unusable. It is recommended to use a virtual environment instead: https://pip.pypa.io/warnings/venv. Use the --root-user-action option if you know what you are doing and want to suppress this warning.
```

## Run 2026-11-18 17:52 CST: PASS

- Commit: `273448a9d209f148b72d72609797b2716c6ab312` (tree clean: yes; ignored: none)
- Ran by: guppi-grokbot (Grok Bot, the R0-PR1 builder agent for GUPPI Lead), on the build box, offline under unshare -rn
- Python: 3.11.17
- pytest: 9.1.1
- Packages: jinja2 3.1.6, markupsafe 3.0.2, pyyaml 6.0.2
- Summary: `145 passed in 0.30s` (required: exactly `145 passed`)
- sha256:
  - `f01e4851903dae60c462b21fe4584d39e53032ac828d08349a38cbbb09dbc700`  src/guppi/r0/defaults.py
  - `2650dac7eb53618cc384d07302a486051f871332ee7bc976c33cd1c37d754e9e`  src/guppi/r0/ha/guppi_r0_package.yaml
  - `fae2e44c21f90ec74803d2e9228c929464566f209b563057b529c57b590b6c8b`  src/guppi/r0/ha/push.py
  - `0b1ccf08e704413ee54ba93eef169babb2e743d704bfbe5abcd3bed43f1d3220`  src/guppi/r0/ha_lint.py
  - `9306221f68348f3b4f6f90cfdc16fe32593a99c0c5ca37af501d2b83c14c965a`  tests/device_intelligence/r0/optional/check_r0_jinja_runtime.py
  - `edd57b948253345999b28224864ae0d710da6fa2e53ea231aed414d877648f22`  tests/device_intelligence/r0/optional/check_r0_yaml_parity.py
  - `cd0e164b27b63967c60146b2f9ba42d4c56be13eafb9246225c96ef3fa873227`  tests/device_intelligence/r0/optional/requirements-r0-optional.txt
  - `18d636259913b9d549a56a8638a5382cb22ac98a11a4332703522893ede6caee`  tests/device_intelligence/r0/optional/run_r0_optional_checks.py
- `pip install --no-index --require-hashes` output:

```
exit 0
Looking in links: /workspace/pbca/guppi-r0-pr1-fix2/INPUT/wheels
Processing /workspace/pbca/guppi-r0-pr1-fix2/INPUT/wheels/jinja2-3.1.6-py3-none-any.whl (from -r tests/device_intelligence/r0/optional/requirements-r0-optional.txt (line 1))
Processing /workspace/pbca/guppi-r0-pr1-fix2/INPUT/wheels/MarkupSafe-3.0.2-cp311-cp311-manylinux_2_17_x86_64.manylinux2014_x86_64.whl (from -r tests/device_intelligence/r0/optional/requirements-r0-optional.txt (line 2))
Processing /workspace/pbca/guppi-r0-pr1-fix2/INPUT/wheels/PyYAML-6.0.2-cp311-cp311-manylinux_2_17_x86_64.manylinux2014_x86_64.whl (from -r tests/device_intelligence/r0/optional/requirements-r0-optional.txt (line 3))
Installing collected packages: pyyaml, markupsafe, jinja2


Successfully installed jinja2-3.1.6 markupsafe-3.0.2 pyyaml-6.0.2
WARNING: Running pip as the 'root' user can result in broken permissions and conflicting behaviour with the system package manager, possibly rendering your system unusable. It is recommended to use a virtual environment instead: https://pip.pypa.io/warnings/venv. Use the --root-user-action option if you know what you are doing and want to suppress this warning.
```

## Run 2026-11-18 20:03 CST: PASS

- Commit: `40e0a789715d4c32b1ffddb87b28a8508a816268` (tree clean: yes; ignored: none; index flags: none)
- Ran by: guppi-grokbot (Grok Bot, the R0-PR1 builder agent for GUPPI Lead), on the build box, offline under unshare -rn
- Python: 3.11.17
- pytest: 9.1.1
- Packages: jinja2 3.1.6, markupsafe 3.0.2, pyyaml 6.0.2
- Summary: `145 passed in 1.24s` (required: exactly `145 passed`)
- sha256:
  - `f01e4851903dae60c462b21fe4584d39e53032ac828d08349a38cbbb09dbc700`  'src/guppi/r0/defaults.py'
  - `2650dac7eb53618cc384d07302a486051f871332ee7bc976c33cd1c37d754e9e`  'src/guppi/r0/ha/guppi_r0_package.yaml'
  - `fae2e44c21f90ec74803d2e9228c929464566f209b563057b529c57b590b6c8b`  'src/guppi/r0/ha/push.py'
  - `84c6653dbc4d923bf05fae4025976f9f58e06e35154f92257c8d6bafdf74dbec`  'src/guppi/r0/ha_lint.py'
  - `9306221f68348f3b4f6f90cfdc16fe32593a99c0c5ca37af501d2b83c14c965a`  'tests/device_intelligence/r0/optional/check_r0_jinja_runtime.py'
  - `edd57b948253345999b28224864ae0d710da6fa2e53ea231aed414d877648f22`  'tests/device_intelligence/r0/optional/check_r0_yaml_parity.py'
  - `cd0e164b27b63967c60146b2f9ba42d4c56be13eafb9246225c96ef3fa873227`  'tests/device_intelligence/r0/optional/requirements-r0-optional.txt'
  - `9ab1e9d98998ea3b5d88f5433d841a546d6532fb195560c0b80b0f1f69263eca`  'tests/device_intelligence/r0/optional/run_r0_optional_checks.py'
- `pip install --no-index --require-hashes` output:

```
exit 0
Looking in links: /workspace/pbca/guppi-r0-pr1-fix2/INPUT/wheels
Processing /workspace/pbca/guppi-r0-pr1-fix2/INPUT/wheels/jinja2-3.1.6-py3-none-any.whl (from -r tests/device_intelligence/r0/optional/requirements-r0-optional.txt (line 1))
Processing /workspace/pbca/guppi-r0-pr1-fix2/INPUT/wheels/MarkupSafe-3.0.2-cp311-cp311-manylinux_2_17_x86_64.manylinux2014_x86_64.whl (from -r tests/device_intelligence/r0/optional/requirements-r0-optional.txt (line 2))
Processing /workspace/pbca/guppi-r0-pr1-fix2/INPUT/wheels/PyYAML-6.0.2-cp311-cp311-manylinux_2_17_x86_64.manylinux2014_x86_64.whl (from -r tests/device_intelligence/r0/optional/requirements-r0-optional.txt (line 3))
Installing collected packages: pyyaml, markupsafe, jinja2


Successfully installed jinja2-3.1.6 markupsafe-3.0.2 pyyaml-6.0.2
WARNING: Running pip as the 'root' user can result in broken permissions and conflicting behaviour with the system package manager, possibly rendering your system unusable. It is recommended to use a virtual environment instead: https://pip.pypa.io/warnings/venv. Use the --root-user-action option if you know what you are doing and want to suppress this warning.
```

