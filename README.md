# Org Compliance Toolkit

License compliance and open source readiness checks for a repository, built on
[ScanCode Toolkit](https://github.com/aboutcode-org/scancode-toolkit) and run with
[uv](https://github.com/astral-sh/uv).

The tool:

1. Scans the project's own files for license notices.
2. Reads the licenses of the installed dependencies from their package metadata, including
   third-party components bundled inside packages (CycloneDX SBOMs).
3. Classifies every license and flags those that block a permissive or commercial release.
4. Recommends a license for the project and can generate the `LICENSE` file from the official
   SPDX template.
5. Writes a license report and a technical report for verification.
6. Optionally checks every license against a target license and reports what blocks it.

## Requirements

- [uv](https://docs.astral.sh/uv/getting-started/installation/):

  ```bash
  curl -LsSf https://astral.sh/uv/install.sh | sh
  ```

- The target project's dependencies must be installed (for example `uv sync` or `npm ci`), so
  that a virtualenv and/or `node_modules` exist. Without them, dependency licenses are not checked
  and the tool prints a warning.

## Dependency environments

The tool searches the whole target directory for installed dependencies, at any depth:

- Python virtualenvs: directories named `.venv` or `venv`, and any directory containing a
  `pyvenv.cfg` file.
- npm: every `node_modules` directory.

It does not descend into environments themselves, version control directories or tool caches
(`.git`, `.tox`, `.nox`, `__pycache__`, ...). Each environment belongs to the nearest directory
above it with a `pyproject.toml` or `package.json`; that manifest decides which packages are
direct dependencies. Packages that are themselves projects in the target directory (for example
a shared library installed into a service's virtualenv) are treated as own code and not reported.

Environments are excluded from the ScanCode file scan; their licenses are read from package
metadata instead. The console lists every environment that was checked.

## Bundled libraries

Some wheels contain third-party libraries, and the tool reports each as a separate component,
`bundled:<name> (bundled in <package>)`. They are read from two places:

- CycloneDX SBOMs in `dist-info/sboms/`.
- Sections in the package's license file, as used by numpy, scipy and matplotlib:

  ```
  Name: GCC runtime library
  Files: scipy.libs/libgfortran*.so
  License: GPL-3.0-or-later WITH GCC-exception-3.1
  ```

  The text before the first section is the package's own license. If the `License:` value is
  not a known SPDX expression (for example `Apache 2.0`), ScanCode's match on that line is used.

The same license file and SBOM are shipped with every build of a package, so the tool checks
which components the installed build contains, using the file list in `dist-info/RECORD`:

| Component | Counted if |
| --- | --- |
| License file section | An installed file matches a `Files:` pattern. |
| SBOM component, `scope: excluded` | Never; it is only used to build the package. |
| SBOM component, `scope: optional` | An installed file is named like it (`libimagequant*`, `libopenjp2*` for OpenJPEG), or its description names an installed extension module. |
| Other SBOM components | Always. |

Components that are not installed are left out of the result and listed under `not_installed`
in `technical_report.yaml` and `not_in_this_build` in `target_report.yaml`, with the reason.
What a wheel contains depends on the platform, so run the check on the platform you ship.

## Manual reviews

Findings that need a person's judgement, such as a license file that only mentions GPL, are
recorded in `compliance_reviews.yaml` in the target directory (or the file given with
`--reviews`):

```yaml
- package: python:pandas 3.0.1
  licence: GPL-1.0-or-later
  decision: not-applicable
  reason: Python license history table in the bundled Python license, LICENSE:649-658.
  reviewed_by: A. Reviewer
  date: 2026-12-11
```

| Field | Meaning |
| --- | --- |
| `package` / `file` | The package as written in the reports (`python:pandas 3.0.1`), or a project file path. |
| `licence` | The licence the decision is about, or the full expression for unknown licences. |
| `decision`, `reason` | Free text, required. |
| `reviewed_by`, `date` | Optional. |
| `project` | Optional: limit the review to one project in the target. |

A review applies to one package version, so the finding returns after an upgrade. Reviewed
findings move to `reviewed` in `target_report.yaml` and no longer block; for unknown licences
the decision also fills `manual_inspections` in the other reports. The console warns about
reviews that match no finding.

## Running the tool

From the root of this repository:

```bash
uv run python3 compliance_tool.py path/to/project
```

The script declares its own dependencies, so it can also be run from any directory, for example
from inside the target project:

```bash
uv run /path/to/compliance-toolkit/compliance_tool.py .
```

### Options

| Option | Description |
| --- | --- |
| `target` | Project directory to scan (default: current directory). |
| `--target LICENSE` | Report the licenses that block releasing under this SPDX license id (alias `--target-license`). |
| `--reviews PATH` | Manual review decisions (default: `TARGET/compliance_reviews.yaml`). See [Manual reviews](#manual-reviews). |
| `--deps-env PATH` | Check only this Python environment instead of every environment under the target. |
| `--include-deps` | Also file-scan the dependency environments. Slow; normally not needed. |
| `--apply` | Write `TARGET/LICENSE` from the SPDX template of the target license, or of the recommended license without `--target`. With `--target`, nothing is written while blockers remain. |
| `--setup` | Write `TARGET/.github/workflows/compliance.yml` to run the check in GitHub Actions. |

The organization name used in generated `LICENSE` files is set by `ORG_NAME` in
`compliance_tool.py`.

## Output

Each run writes to `analyses/<project>-<YYYY-MM-DD>/` in this repository. A second run on the
same day overwrites the files in that folder.

| File | Content |
| --- | --- |
| `results.json` | Raw ScanCode output for the project's own files. |
| `license_report.yaml` | Every license found and the packages that use it. |
| `technical_report.yaml` | The same licenses with full detail for verification. |
| `target_report.yaml` | Only with `--target`: the licenses that block or put conditions on the target license. |

The console shows a summary per license type, every dependency, the recommended license and
whether a commercial release is possible. When run in a terminal, progress bars are shown for
the file scan and for reading the dependencies; they are hidden when the output is redirected
or runs in CI.

### license_report.yaml

```yaml
all_licenses:
- Apache-2.0
- MIT
licenses:
- licence: Apache-2.0
  packages:
  - python:asttokens 3.0.0
- licence: MIT
  packages:
  - python:jedi 0.19.2
  - file:src/vendored.py
unknown_licences:
- package: python:traitlets 5.14.3
  expression: BSD-3-Clause AND LicenseRef-scancode-unknown
  manual_inspections: null
```

- Packages are written as `<ecosystem>:<name> <version>`. Components bundled inside another
  package are written as `cargo:serde 1.0.0 (bundled in python:tokenizers 0.23.1)`.
- License notices in the project's own files are listed as `file:<path>`.
- A package whose license expression contains several licenses is listed under each of them.
- A package used by several projects in the target is listed once; the technical report shows
  each project.
- `unknown_licences` collects every package or file with a license that could not be identified
  (unknown, vague, unparseable or missing). Record the result of the manual check in
  `manual_inspections`.

### technical_report.yaml

Grouped by license like the license report, with the details needed to verify each finding:

```yaml
all_licences:
- GPL-3.0-or-later
GPL-3.0-or-later:
- file: src/vendored.py
  lines: 2-5
  expression: GPL-3.0-or-later
  path: /home/user/project/src/vendored.py:2
  rule: gpl-3.0-plus_7.RULE
  score: 100.0
  matched_text: |-
    # This program is free software: you can redistribute it and/or modify
    # it under the terms of the GNU General Public License ...
- package: python:aiostream 0.7.1
  project: services/api
  direct: true
  expression: GPL-3.0-or-later
  source: License-Expression
  paths:
  - /home/user/project/services/api/.venv/lib/python3.12/site-packages/aiostream-0.7.1.dist-info/METADATA
unknown_licences: []
```

| Field | Meaning |
| --- | --- |
| `path` / `paths` | File the license was found in or read from. |
| `matched_text` | The text ScanCode matched in the project's own file. |
| `rule`, `score` | ScanCode rule that matched and its match score. |
| `project` | Directory of the project whose environment contains the package, relative to the target (`.` for the target itself). |
| `direct` | `true` if that project declares the package itself, `false` if it is pulled in by another package. |
| `source` | Where the dependency license was read: `License-Expression`, `License/classifiers`, `bundled license file`, `license file section`, `package.json`, `SBOM` or `none found`. |
| `bundled_in` | For bundled components: the package that contains them. |
| `not_installed` | Bundled components that a package lists but the installed build does not contain, with the `reason`. |

### target_report.yaml

```yaml
target_license: GPL-2.0-only
compatible: false
blocking:
- licence: Apache-2.0
  rule: incompatible-pair
  packages:
  - package: python:asttokens 3.0.0
    project: .
    direct: false
    required_by:
    - 'python:executing 2.2.1 [extra: tests]'
    - python:stack-data 0.6.3
    paths:
    - /home/user/project/.venv/lib/python3.12/site-packages/asttokens-3.0.0.dist-info/METADATA:8
conditional: []
needs_review:
- package: python:traitlets 5.14.3
  expression: BSD-3-Clause AND LicenseRef-scancode-unknown
  manual_inspections: null
reviewed:
- licence: GPL-1.0-or-later
  package: python:pandas 3.0.1
  project: .
  decision: not-applicable
  reason: Python license history table in the bundled Python license, LICENSE:649-658.
  reviewed_by: A. Reviewer
  date: '2026-12-11'
  paths:
  - /home/user/project/.venv/lib/python3.12/site-packages/pandas-3.0.1.dist-info/LICENSE:649
not_in_this_build:
- package: bundled:libimagequant 4.4.1 (bundled in python:pillow 13.0.0)
  project: .
  expression: GPL-3.0-or-later
  reason: optional in the SBOM and no installed file is named like it
  paths:
  - /home/user/project/.venv/lib/python3.12/site-packages/pillow-13.0.0.dist-info/sboms/pillow-13.0.0.cdx.json
```

- `compatible` is `false` if anything that is not reviewed blocks the target license. The tool
  then exits with code 1, so a CI job fails.
- `reviewed` lists findings with a matching entry in the reviews file; `not_in_this_build` lists
  bundled components the installed build does not contain. Neither affects `compatible`.
- A package is listed under each blocking or conditional license in its expression. With
  `A OR B` only the better alternative is listed; with `A AND B` both are.
- `paths` gives the file and line where that license was found: the `License-Expression`,
  `License` or classifier line in `METADATA`, the `license` field in `package.json`, the match
  in a bundled license file, or the SBOM. For the project's own files it is the matched line.
  The console prints the same paths under each package.
- `direct` and `required_by` show why a package is installed: `direct: true` if the project's
  manifest declares it, and `required_by` lists the installed Python packages whose
  `Requires-Dist` names it. `[extra: x]` means the requirement only applies when that extra is
  installed. An empty `required_by` on a package that is not `direct` means nothing installed
  declares it, for example a tool installed by hand. Bundled components show `bundled_in`
  instead.
- `rule` gives the reason:

| Rule | Result | Meaning |
| --- | --- | --- |
| `stronger-copyleft` | blocking | Strong or network copyleft under a less restrictive target (GPL under MIT, AGPL under GPL). |
| `incompatible-pair` | blocking | The combination is marked incompatible in the license matrix (Apache-2.0 under GPL-2.0-only, GPL-2.0-only under GPL-3.0-only). |
| `weak-copyleft` | conditional | Weak copyleft (LGPL, MPL, GPL with a linking exception) under a permissive target. Depends on how the code is linked and distributed. |
| `unknown`, `proprietary`, `no-license` | needs review | Listed under `needs_review` for manual inspection. |

The license matrix is `src/license_matrix/matrix.csv`, taken from
[LicenseCheck](https://github.com/FHPythonUtils/LicenseCheck) (MIT, see
`src/license_matrix/LICENSE.md`). It covers common licenses; other licenses are checked with the
rank rule only.

## License classification

Licenses are classified with ScanCode's license database. In an expression, `A OR B` takes the
less restrictive license (the licensee can choose) and `A AND B` the more restrictive one.

| Type | Examples | Effect on the result |
| --- | --- | --- |
| Permissive | MIT, Apache-2.0, BSD, ISC, public domain | None. |
| Weak copyleft | LGPL, MPL, GPL with a linking exception (GCC runtime, Classpath) | None. |
| Needs review | Unknown, vague (`LicenseRef-scancode-other-*`), unparseable or missing | Listed under `unknown_licences`. |
| Strong copyleft | GPL | Blocker; recommends `GPL-3.0-only`. |
| Network copyleft | AGPL | Blocker; recommends `AGPL-3.0-only`. |
| Proprietary/commercial | `LicenseRef-scancode-commercial-license` | Listed under its license; not a blocker. Check it before release. |

Without blockers, the recommended license is `Apache-2.0`.

## GitHub Actions

Add a workflow to the target repository, or generate it with `--setup`:

```yaml
name: License Compliance
on: [pull_request, workflow_dispatch]

jobs:
  license-check:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - name: Run Org Compliance Check
        uses: your-org/compliance-toolkit/.github/actions/license-check@main
        with:
          apply_fix: 'false' # 'true' generates and commits a LICENSE file
```

Replace `your-org` with the organization that hosts this repository. The action scans a fresh
checkout, so dependency licenses are only checked if the workflow installs the dependencies
(for example `uv sync`) before the check.

## Project structure

```
compliance_tool.py        command line arguments and the pipeline
src/
  classification.py       license ranks, expression parsing, compliance verdict
  compatibility.py        compatibility of licenses with a target license
  license_matrix/         license compatibility matrix (from LicenseCheck)
  scan.py                 running ScanCode and reading its matches
  dependencies.py         licenses of installed Python and npm packages and SBOM components
  bundled.py              license file sections and which bundled files are installed
  reviews.py              manual review decisions
  reports.py              console summary, license and technical reports
  actions.py              LICENSE template and GitHub workflow
tests/                    one test module per module in src/
```

## Development

```bash
uv run ruff check .
uv run pytest
```
