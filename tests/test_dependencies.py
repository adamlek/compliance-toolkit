import json

from src.classification import Rank
from src.dependencies import collect_dependencies, discover_workspace, read_manifest


def write_dist(site_packages, name, version, *headers):
    dist = site_packages / f"{name}-{version}.dist-info"
    dist.mkdir(parents=True)
    lines = ["Metadata-Version: 2.4", f"Name: {name}", f"Version: {version}", *headers]
    (dist / "METADATA").write_text("\n".join(lines) + "\n\n")


def write_package(directory, name, version, license_):
    directory.mkdir(parents=True)
    (directory / "package.json").write_text(json.dumps({"name": name, "version": version, "license": license_}, indent=2))


def test_read_manifest(tmp_path):
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "My_Project"\ndependencies = ["Direct_Pkg>=1", "other[extra]"]\n'
        '[project.optional-dependencies]\ndev = ["pytest"]\n')
    (tmp_path / "package.json").write_text('{"name": "web", "dependencies": {"left-pad": "1"}}')

    manifest = read_manifest(tmp_path)

    assert manifest.names == {"my-project", "web"}
    assert manifest.direct_dependencies == {"direct-pkg", "other", "pytest", "left-pad"}


def test_collect_dependencies(tmp_path):
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "x"\ndependencies = ["Direct_Pkg>=1"]\n')
    site = tmp_path / ".venv" / "lib" / "python3.12" / "site-packages"
    write_dist(site, "direct_pkg", "1.0", "License-Expression: GPL-3.0-or-later")
    write_dist(site, "classic", "2.0", "Classifier: License :: OSI Approved :: MIT License")
    write_dist(site, "mystery", "3.0")
    write_dist(site, "x", "0.1")
    node = tmp_path / "node_modules"
    write_package(node / "@scope" / "lib", "@scope/lib", "1.2.0", "ISC")
    write_package(node / "outer", "outer", "1.0.0", "MIT")
    write_package(node / "outer" / "node_modules" / "inner", "inner", "2.0.0", "Apache-2.0")
    write_package(node / "outer" / "node_modules" / "inner" / "test" / "fixture", "fixture", "0", "GPL-3.0")

    deps = {d.name: d for d in collect_dependencies(discover_workspace(tmp_path))}

    assert deps["direct_pkg"].expression == "GPL-3.0-or-later"
    assert deps["direct_pkg"].direct and deps["direct_pkg"].rank == Rank.STRONG_COPYLEFT
    assert deps["direct_pkg"].source == "License-Expression"
    assert deps["classic"].expression == "MIT" and not deps["classic"].direct
    assert "x" not in deps
    assert deps["mystery"].expression is None and deps["mystery"].rank == Rank.REVIEW
    assert deps["@scope/lib"].expression == "ISC" and deps["@scope/lib"].rank == Rank.PERMISSIVE
    assert deps["inner"].expression == "Apache-2.0"
    assert deps["inner"].evidence == (str(node / "outer" / "node_modules" / "inner" / "package.json"),)
    assert "fixture" not in deps


def test_bundled_components_from_sbom(tmp_path):
    site = tmp_path / ".venv" / "lib" / "python3.12" / "site-packages"
    write_dist(site, "wheel_pkg", "1.0", "License-Expression: Apache-2.0")
    sboms = site / "wheel_pkg-1.0.dist-info" / "sboms"
    sboms.mkdir()
    (sboms / "wheel_pkg.cdx.json").write_text(json.dumps({"components": [
        {"name": "serde", "version": "1.0.0", "purl": "pkg:cargo/serde@1.0.0",
         "licenses": [{"expression": "MIT OR Apache-2.0"}],
         "components": [{"name": "libjpeg", "licenses": [{"license": {"id": "IJG"}}]}]},
        {"name": "mystery"},
        {"name": "wheel-pkg", "version": "1.0", "purl": "pkg:pypi/wheel-pkg@1.0"},
    ]}))

    deps = {d.name: d for d in collect_dependencies(discover_workspace(tmp_path))}

    assert deps["serde"].id == "cargo:serde 1.0.0 (bundled in python:wheel_pkg 1.0)"
    assert deps["serde"].expression == "MIT OR Apache-2.0" and deps["serde"].source == "SBOM"
    assert deps["libjpeg"].expression == "IJG" and deps["libjpeg"].ecosystem == "bundled"
    assert deps["mystery"].expression is None and deps["mystery"].rank == Rank.REVIEW
    assert deps["serde"].evidence == (str(sboms / "wheel_pkg.cdx.json"),)
    assert [d.id for d in deps.values() if d.name.replace("_", "-") == "wheel-pkg"] == ["python:wheel_pkg 1.0"]


def test_collect_dependencies_passes_package_lists_to_track(tmp_path):
    site = tmp_path / ".venv" / "lib" / "python3.12" / "site-packages"
    write_dist(site, "a", "1.0", "License-Expression: MIT")
    write_dist(site, "b", "1.0", "License-Expression: MIT")
    write_package(tmp_path / "node_modules" / "c", "c", "1.0.0", "ISC")
    calls = []

    def track(items, label):
        calls.append((label, len(items)))
        return items

    deps = collect_dependencies(discover_workspace(tmp_path), track=track)

    assert calls == [("Python packages", 2), ("npm packages", 1)]
    assert sorted(d.name for d in deps) == ["a", "b", "c"]


def test_discover_workspace_finds_environments_at_any_depth(tmp_path):
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "root"\n')
    (tmp_path / "services" / "api" / "src").mkdir(parents=True)
    (tmp_path / "services" / "api" / "pyproject.toml").write_text('[project]\nname = "api"\n')
    for env in [".venv", "services/api/.venv", "tools/venv", "services/worker/env"]:
        (tmp_path / env / "lib").mkdir(parents=True)
    (tmp_path / "services" / "worker" / "env" / "pyvenv.cfg").write_text("home = /usr/bin\n")
    (tmp_path / "web" / "node_modules" / "x").mkdir(parents=True)
    (tmp_path / ".venv" / "lib" / "nested" / ".venv").mkdir(parents=True)
    (tmp_path / ".tox" / "py312").mkdir(parents=True)
    (tmp_path / ".tox" / "py312" / "pyvenv.cfg").write_text("")

    workspace = discover_workspace(tmp_path)

    assert {(workspace.label(e.path), e.kind, workspace.label(e.project)) for e in workspace.environments} == {
        (".venv", "python", "."),
        ("services/api/.venv", "python", "services/api"),
        ("services/worker/env", "python", "."),
        ("tools/venv", "python", "."),
        ("web/node_modules", "npm", "."),
    }
    assert set(workspace.projects) == {tmp_path, tmp_path / "services" / "api"}


def test_collect_dependencies_from_nested_environments(tmp_path):
    (tmp_path / "service-a").mkdir()
    (tmp_path / "service-a" / "pyproject.toml").write_text(
        '[project]\nname = "service-a"\ndependencies = ["aiostream", "libcommon"]\n')
    (tmp_path / "libs" / "common").mkdir(parents=True)
    (tmp_path / "libs" / "common" / "pyproject.toml").write_text('[project]\nname = "libcommon"\n')
    site_a = tmp_path / "service-a" / ".venv" / "lib" / "python3.12" / "site-packages"
    write_dist(site_a, "aiostream", "0.7.1", "License-Expression: GPL-3.0-or-later")
    write_dist(site_a, "libcommon", "0.1", "License-Expression: MIT")
    write_dist(site_a, "requests", "2.0", "License-Expression: Apache-2.0")
    site_b = tmp_path / "service-b" / "api" / ".venv" / "lib" / "python3.12" / "site-packages"
    write_dist(site_b, "requests", "2.0", "License-Expression: Apache-2.0")
    write_package(tmp_path / "web" / "node_modules" / "left-pad", "left-pad", "1.0.0", "WTFPL")

    deps = {(d.project, d.name): d for d in collect_dependencies(discover_workspace(tmp_path))}

    assert set(deps) == {("service-a", "aiostream"), ("service-a", "requests"),
                         ("service-b/api", "requests"), ("web", "left-pad")}
    assert deps["service-a", "aiostream"].direct
    assert not deps["service-a", "requests"].direct
    assert not deps["service-b/api", "requests"].direct


def test_dependencies_record_the_line_the_license_is_declared_on(tmp_path):
    site = tmp_path / ".venv" / "lib" / "python3.12" / "site-packages"
    write_dist(site, "gpl_pkg", "1.0", "License-Expression: GPL-3.0-or-later")
    write_package(tmp_path / "node_modules" / "left-pad", "left-pad", "1.0.0", "WTFPL")
    deps = {d.name: d for d in collect_dependencies(discover_workspace(tmp_path))}
    metadata = site / "gpl_pkg-1.0.dist-info" / "METADATA"
    assert deps["gpl_pkg"].locations == (("GPL-3.0-or-later", f"{metadata}:4"),)
    package_json = tmp_path / "node_modules" / "left-pad" / "package.json"
    assert deps["left-pad"].locations == (("WTFPL", f"{package_json}:4"),)


def test_dependencies_record_which_packages_require_them(tmp_path):
    site = tmp_path / ".venv" / "lib" / "python3.12" / "site-packages"
    write_dist(site, "pymupdf", "1.25.3", "License-Expression: AGPL-3.0-only")
    write_dist(site, "pymupdf4llm", "0.0.17", "License-Expression: MIT", "Requires-Dist: pymupdf>=1.24")
    write_dist(site, "docs", "1.0", "License-Expression: MIT", 'Requires-Dist: PyMuPDF; extra == "pdf"')
    deps = {d.name: d for d in collect_dependencies(discover_workspace(tmp_path))}
    assert deps["pymupdf"].required_by == ("python:docs 1.0 [extra: pdf]", "python:pymupdf4llm 0.0.17")
    assert deps["docs"].required_by == ()


def test_bundled_libraries_from_license_file_sections(tmp_path):
    site = tmp_path / ".venv" / "lib" / "python3.12" / "site-packages"
    write_dist(site, "scipy", "1.18.1", "License-Expression: BSD-3-Clause")
    dist = site / "scipy-1.18.1.dist-info"
    (dist / "LICENSE.txt").write_text(
        "BSD text\n\nName: GCC runtime library\nFiles: scipy.libs/libgfortran*.so\n"
        "License: GPL-3.0-or-later WITH GCC-exception-3.1\n\n"
        "Name: tempita\nFiles: tools/npy_tempita/*\nLicense: MIT\n")
    (dist / "RECORD").write_text("scipy.libs/libgfortran-83c28eba.so.5.0.0,,\nscipy/__init__.py,,\n")
    deps = {d.name: d for d in collect_dependencies(discover_workspace(tmp_path))}
    gcc, tempita = deps["GCC runtime library"], deps["tempita"]
    assert gcc.id == "bundled:GCC runtime library (bundled in python:scipy 1.18.1)"
    assert gcc.expression == "GPL-3.0-or-later WITH GCC-exception-3.1"
    assert gcc.installed and gcc.locations == ((gcc.expression, f"{dist / 'LICENSE.txt'}:5"),)
    assert not tempita.installed
    assert tempita.absent_because == "no installed file matches tools/npy_tempita/*"


def test_sbom_components_not_in_the_build(tmp_path):
    site = tmp_path / ".venv" / "lib" / "python3.12" / "site-packages"
    write_dist(site, "pillow", "13.0.0", "License-Expression: MIT-CMU")
    dist = site / "pillow-13.0.0.dist-info"
    (dist / "RECORD").write_text("pillow.libs/libjpeg-6dc8d115.so.62.4.0,,\n")
    (dist / "sboms").mkdir()
    (dist / "sboms" / "pillow.cdx.json").write_text(json.dumps({"components": [
        {"name": "PIL._imaging", "purl": "pkg:pypi/pillow@13.0.0#c-ext/PIL._imaging",
         "licenses": [{"license": {"id": "MIT-CMU"}}]},
        {"name": "libjpeg", "version": "3.2.0", "licenses": [{"license": {"id": "IJG"}}]},
        {"name": "libimagequant", "version": "4.4.1", "scope": "optional",
         "licenses": [{"license": {"id": "GPL-3.0-or-later"}}]},
        {"name": "pybind11", "scope": "excluded", "licenses": [{"license": {"id": "BSD-3-Clause"}}]},
    ]}))
    deps = {d.name: d for d in collect_dependencies(discover_workspace(tmp_path))}
    assert "PIL._imaging" not in deps
    assert deps["libjpeg"].installed
    assert deps["libimagequant"].absent_because == "optional in the SBOM and no installed file is named like it"
    assert deps["pybind11"].absent_because == "build-time only (SBOM scope: excluded)"
