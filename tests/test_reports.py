from datetime import date
from pathlib import Path

import pytest

from src.classification import Verdict
from src.dependencies import Dependency
from src.reviews import Review
from src.reports import (
    analysis_dir,
    console_report,
    dependency_line,
    license_report,
    target_console_report,
    target_report,
    technical_report,
    write_yaml,
)
from src.scan import file_expressions, own_code_matches

SCAN = {"files": [
    {"path": "cool-repo/src/vendored.py", "detected_license_expression_spdx": "GPL-3.0-only",
     "license_detections": [{"matches": [
         {"license_expression_spdx": "GPL-3.0-only", "start_line": 3, "end_line": 5,
          "rule_identifier": "gpl-3.0_1.RULE", "score": 100.0,
          "matched_text": "This program is free software:\nGNU General Public License"}]}]},
    {"path": "cool-repo/src/plain.py", "detected_license_expression_spdx": None},
]}

DEPS = [
    Dependency("python", "aiostream", "0.7.1", "GPL-3.0-or-later", "License-Expression",
               True, ("/env/aiostream-0.7.1.dist-info/METADATA",)),
    Dependency("python", "tqdm", "4.67.1", "MPL-2.0 AND MIT", "License/classifiers"),
    Dependency("python", "wcwidth", "0.2.14", "MIT", "License/classifiers"),
    Dependency("python", "traitlets", "5.14.3", "BSD-3-Clause AND LicenseRef-scancode-unknown",
               "License/classifiers", False, ("/env/traitlets-5.14.3.dist-info/METADATA",)),
    Dependency("python", "mystery", "1.0", None, "none found"),
]


def test_analysis_dir_is_named_after_target_and_date():
    assert analysis_dir(Path("/out"), Path("/x/cool-repo"), date(2026, 12, 2)) == Path("/out/cool-repo-2026-12-02")


def test_file_expressions():
    assert file_expressions(SCAN) == {"GPL-3.0-only"}


def test_dependency_line_format():
    assert dependency_line(DEPS[3]) == ("- [transitive] [BSD-3-Clause AND LicenseRef-scancode-unknown] "
                                        "package=python:traitlets 5.14.3 [from License/classifiers]")
    assert dependency_line(Dependency("npm", "x", "1", None, "none found", direct=True)) == (
        "- [direct    ] [no license found] package=npm:x 1 [from none found]")


def test_license_report():
    matches = own_code_matches(SCAN, Path("/tmp/cool-repo"))
    assert license_report(matches, DEPS) == {
        "all_licenses": ["BSD-3-Clause", "GPL-3.0-only", "GPL-3.0-or-later", "MIT", "MPL-2.0"],
        "licenses": [
            {"licence": "BSD-3-Clause", "packages": ["python:traitlets 5.14.3"]},
            {"licence": "GPL-3.0-only", "packages": ["file:src/vendored.py"]},
            {"licence": "GPL-3.0-or-later", "packages": ["python:aiostream 0.7.1"]},
            {"licence": "MIT", "packages": ["python:tqdm 4.67.1", "python:wcwidth 0.2.14"]},
            {"licence": "MPL-2.0", "packages": ["python:tqdm 4.67.1"]},
        ],
        "unknown_licences": [
            {"package": "python:mystery 1.0", "expression": None, "manual_inspections": None},
            {"package": "python:traitlets 5.14.3",
             "expression": "BSD-3-Clause AND LicenseRef-scancode-unknown", "manual_inspections": None},
        ],
    }


def test_technical_report():
    target = Path("/tmp/cool-repo")
    tech = technical_report(own_code_matches(SCAN, target), DEPS)
    assert tech["all_licences"] == ["BSD-3-Clause", "GPL-3.0-only", "GPL-3.0-or-later", "MIT", "MPL-2.0"]
    assert tech["GPL-3.0-only"] == [{
        "file": "src/vendored.py", "lines": "3-5", "expression": "GPL-3.0-only",
        "path": f"{target}/src/vendored.py:3", "rule": "gpl-3.0_1.RULE", "score": 100.0,
        "matched_text": "This program is free software:\nGNU General Public License"}]
    assert tech["GPL-3.0-or-later"] == [{
        "package": "python:aiostream 0.7.1", "project": ".", "direct": True, "expression": "GPL-3.0-or-later",
        "source": "License-Expression", "paths": ["/env/aiostream-0.7.1.dist-info/METADATA"]}]
    assert tech["unknown_licences"][1] == {
        "package": "python:traitlets 5.14.3", "project": ".", "direct": False,
        "expression": "BSD-3-Clause AND LicenseRef-scancode-unknown", "source": "License/classifiers",
        "paths": ["/env/traitlets-5.14.3.dist-info/METADATA"], "manual_inspections": None}


def test_console_report_is_plain_text():
    verdict = Verdict("GPL-3.0-only", False, ("GPL-3.0-or-later",), ())
    report = console_report([], DEPS, [".venv (python)"], verdict, Path("/out"))
    assert "Commercial release possible: no" in report
    assert "Blockers: GPL-3.0-or-later" in report
    assert "    - [direct    ] [GPL-3.0-or-later] package=python:aiostream 0.7.1 [from License-Expression]" in report
    assert "Environments checked: .venv (python)" in report
    assert report.isascii()


def test_bundled_component_entries():
    component = Dependency("cargo", "serde", "1.0.0", "MIT OR Apache-2.0", "SBOM",
                           evidence=("/env/x.dist-info/sboms/x.cdx.json",), bundled_in="python:x 1.0")
    assert license_report([], [component])["licenses"][1] == {
        "licence": "MIT", "packages": ["cargo:serde 1.0.0 (bundled in python:x 1.0)"]}
    assert technical_report([], [component])["MIT"][0]["bundled_in"] == "python:x 1.0"


def test_write_yaml_uses_block_style_for_multiline_text(tmp_path):
    path = tmp_path / "report.yaml"
    write_yaml(path, {"a": [{"matched_text": "line one\nline two"}]})
    assert path.read_text() == "a:\n- matched_text: |-\n    line one\n    line two\n"


def test_dependencies_from_subprojects():
    dep = Dependency("python", "requests", "2.0", "Apache-2.0", "License-Expression", project="service-b/api")
    assert dependency_line(dep).endswith("[from License-Expression] [project=service-b/api]")
    same_package_elsewhere = Dependency("python", "requests", "2.0", "Apache-2.0", "License-Expression")
    assert license_report([], [dep, same_package_elsewhere])["licenses"] == [
        {"licence": "Apache-2.0", "packages": ["python:requests 2.0"]}]
    assert [e["project"] for e in technical_report([], [dep, same_package_elsewhere])["Apache-2.0"]] == [
        "service-b/api", "."]


def test_target_report_lists_blocking_conditional_and_review():
    report = target_report(own_code_matches(SCAN, Path("/x/cool-repo")), DEPS, "MIT")
    assert report == {
        "target_license": "MIT",
        "compatible": False,
        "blocking": [
            {"licence": "GPL-3.0-only", "rule": "stronger-copyleft", "packages": [
                {"file": "src/vendored.py", "paths": ["/x/cool-repo/src/vendored.py:3"]}]},
            {"licence": "GPL-3.0-or-later", "rule": "stronger-copyleft", "packages": [
                {"package": "python:aiostream 0.7.1", "project": ".", "direct": True, "required_by": [],
                 "paths": ["/env/aiostream-0.7.1.dist-info/METADATA"]}]},
        ],
        "conditional": [{"licence": "MPL-2.0", "rule": "weak-copyleft", "packages": [
            {"package": "python:tqdm 4.67.1", "project": ".", "direct": False, "required_by": [],
             "paths": []}]}],
        "needs_review": [
            {"package": "python:mystery 1.0", "expression": None, "manual_inspections": None},
            {"package": "python:traitlets 5.14.3",
             "expression": "BSD-3-Clause AND LicenseRef-scancode-unknown", "manual_inspections": None},
        ],
        "reviewed": [],
        "not_in_this_build": [],
    }


def test_target_report_is_compatible_without_blockers():
    report = target_report([], DEPS[1:], "GPL-3.0-only")
    assert report["compatible"] is True
    assert report["blocking"] == report["conditional"] == []


def test_target_console_report():
    text = target_console_report(target_report([], DEPS, "MIT"))
    assert "- [GPL-3.0-or-later] python:aiostream 0.7.1 (stronger-copyleft)" in text
    assert "Release under MIT possible: no" in text


def test_target_report_points_to_the_lines_of_each_licence():
    scipy = Dependency("python", "scipy", "1.17.0", "BSD-3-Clause AND GPL-3.0-or-later AND GPL-3.0-only",
                       "bundled license file", evidence=("/env/scipy/LICENSE.txt",), project="api",
                       locations=(("BSD-3-Clause", "/env/scipy/LICENSE.txt:4"),
                                  ("GPL-3.0-or-later", "/env/scipy/LICENSE.txt:133"),
                                  ("GPL-3.0-or-later", "/env/scipy/LICENSE.txt:136"),
                                  ("GPL-3.0-only", "/env/scipy/LICENSE.txt:238")))
    report = target_report([], [scipy], "MIT")
    assert [(e["licence"], e["packages"][0]["paths"]) for e in report["blocking"]] == [
        ("GPL-3.0-only", ["/env/scipy/LICENSE.txt:238"]),
        ("GPL-3.0-or-later", ["/env/scipy/LICENSE.txt:133", "/env/scipy/LICENSE.txt:136"]),
    ]
    text = target_console_report(report)
    assert "    - [GPL-3.0-only] python:scipy 1.17.0 (stronger-copyleft) [project=api]\n" \
           "        required by: no installed package (Requires-Dist)\n" \
           "        /env/scipy/LICENSE.txt:238" in text


def test_target_report_merges_matches_in_the_same_file():
    scan = {"files": [{"path": "repo/LICENSE", "license_detections": [
        {"matches": [{"license_expression_spdx": "AGPL-3.0-only", "start_line": 1, "end_line": 1}]},
        {"matches": [{"license_expression_spdx": "AGPL-3.0-only", "start_line": 20, "end_line": 600}]}]}]}
    report = target_report(own_code_matches(scan, Path("/x/repo")), [], "MIT")
    assert report["blocking"][0]["packages"] == [{"file": "LICENSE", "paths": ["/x/repo/LICENSE:1",
                                                                                "/x/repo/LICENSE:20"]}]


@pytest.mark.parametrize("expression, blocking, conditional", [
    ("GPL-3.0-only AND LGPL-2.1-only", ["GPL-3.0-only"], ["LGPL-2.1-only"]),
    ("GPL-3.0-only OR LGPL-2.1-only", [], ["LGPL-2.1-only"]),
    ("GPL-3.0-only OR MIT", [], []),
])
def test_target_report_lists_every_licence_that_applies(expression, blocking, conditional):
    dep = Dependency("python", "pkg", "1.0", expression, "License-Expression")
    report = target_report([], [dep], "MIT")
    assert [e["licence"] for e in report["blocking"]] == blocking
    assert [e["licence"] for e in report["conditional"]] == conditional


def test_target_report_shows_why_a_package_is_installed():
    deps = [
        Dependency("python", "PyMuPDF", "1.25.3", "AGPL-3.0-only", "License-Expression",
                   required_by=("python:pymupdf4llm 0.0.17", "python:docs 1.0 [extra: pdf]")),
        Dependency("python", "aiostream", "0.7.1", "GPL-3.0-or-later", "License-Expression", direct=True,
                   required_by=("python:svea 0.1.0",)),
        Dependency("bundled", "libimagequant", "4.4.1", "GPL-3.0-or-later", "SBOM",
                   bundled_in="python:pillow 13.0.0"),
    ]
    report = target_report([], deps, "MIT")
    entries = {e["package"]: e for licence in report["blocking"] for e in licence["packages"]}
    assert entries["python:PyMuPDF 1.25.3"]["required_by"] == ["python:pymupdf4llm 0.0.17",
                                                             "python:docs 1.0 [extra: pdf]"]
    bundled = entries["bundled:libimagequant 4.4.1 (bundled in python:pillow 13.0.0)"]
    assert bundled["bundled_in"] == "python:pillow 13.0.0"
    text = target_console_report(report)
    assert "        required by: python:pymupdf4llm 0.0.17, python:docs 1.0 [extra: pdf]" in text
    assert "        declared by the project\n        required by: python:svea 0.1.0" in text
    assert "        bundled in: python:pillow 13.0.0" in text


PANDAS_REVIEW = Review("python:pandas 3.0.1", "GPL-1.0-or-later", "not-applicable",
                       "Python license history table, LICENSE:649-658.", "A. Reviewer", "2026-12-11")


def test_target_report_moves_reviewed_findings_out_of_blocking():
    pandas = Dependency("python", "pandas", "3.0.1", "BSD-3-Clause AND GPL-1.0-or-later", "bundled license file",
                        project="db", locations=(("GPL-1.0-or-later", "/env/pandas/LICENSE:649"),))
    traitlets = DEPS[3]
    review = Review("python:traitlets 5.14.3", "LicenseRef-scancode-unknown", "accepted", "BSD-3-Clause.")
    report = target_report([], [pandas, traitlets], "MIT", reviews=[PANDAS_REVIEW, review])
    assert report["compatible"] is True
    assert report["blocking"] == report["needs_review"] == []
    assert report["reviewed"] == [
        {"licence": "GPL-1.0-or-later", "package": "python:pandas 3.0.1", "project": "db",
         "decision": "not-applicable", "reason": "Python license history table, LICENSE:649-658.",
         "reviewed_by": "A. Reviewer", "date": "2026-12-11", "paths": ["/env/pandas/LICENSE:649"]},
        {"licence": "LicenseRef-scancode-unknown", "package": "python:traitlets 5.14.3",
         "decision": "accepted", "reason": "BSD-3-Clause.", "reviewed_by": "", "date": "",
         "paths": ["/env/traitlets-5.14.3.dist-info/METADATA"]},
    ]
    text = target_console_report(report)
    assert "  Reviewed: 2\n    - [GPL-1.0-or-later] python:pandas 3.0.1: not-applicable [project=db]" in text


def test_target_report_lists_components_not_in_this_build():
    absent = Dependency("bundled", "libimagequant", "4.4.1", "GPL-3.0-or-later", "SBOM",
                        evidence=("/env/pillow/sboms/pillow.cdx.json",), bundled_in="python:pillow 13.0.0",
                        absent_because="optional in the SBOM and no installed file is named like it")
    report = target_report([], [], "MIT", not_installed=[absent])
    assert report["compatible"] is True
    assert report["not_in_this_build"] == [{
        "package": "bundled:libimagequant 4.4.1 (bundled in python:pillow 13.0.0)", "project": ".",
        "expression": "GPL-3.0-or-later",
        "reason": "optional in the SBOM and no installed file is named like it",
        "paths": ["/env/pillow/sboms/pillow.cdx.json"]}]
    assert technical_report([], [], not_installed=[absent])["not_installed"] == report["not_in_this_build"]


def test_reviews_fill_manual_inspections():
    review = Review("python:traitlets 5.14.3", "LicenseRef-scancode-unknown", "accepted", "BSD-3-Clause.")
    unknown = license_report([], DEPS, reviews=[review])["unknown_licences"]
    assert unknown[1] == {"package": "python:traitlets 5.14.3",
                          "expression": "BSD-3-Clause AND LicenseRef-scancode-unknown",
                          "manual_inspections": {"decision": "accepted", "reason": "BSD-3-Clause.",
                                                 "reviewed_by": "", "date": ""}}
