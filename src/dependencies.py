"""Read the licenses of installed dependencies from their package metadata."""

import email
import json
import os
import re
import tomllib
from collections import defaultdict
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, replace
from pathlib import Path

from src.bundled import (
    files_installed,
    installed_files,
    library_installed,
    license_file_matches,
    parse_sections,
    section_expression,
)
from src.classification import Rank, expression_rank


Track = Callable[[list, str], Iterable]

PYTHON_ENV_NAMES = {".venv", "venv"}
MANIFESTS = ("pyproject.toml", "package.json")
SKIP_DIRS = {".git", ".hg", ".svn", ".tox", ".nox", "__pycache__", ".mypy_cache",
             ".pytest_cache", ".ruff_cache"}


@dataclass(frozen=True)
class Dependency:
    ecosystem: str
    name: str
    version: str
    expression: str | None
    source: str
    direct: bool = False
    evidence: tuple[str, ...] = ()
    bundled_in: str | None = None
    project: str = "."
    locations: tuple[tuple[str, str], ...] = ()
    required_by: tuple[str, ...] = ()
    absent_because: str | None = None

    @property
    def id(self) -> str:
        own = f"{self.ecosystem}:{self.name} {self.version}".rstrip()
        return f"{own} (bundled in {self.bundled_in})" if self.bundled_in else own

    @property
    def installed(self) -> bool:
        """False for bundled components that the installed build does not contain."""
        return self.absent_because is None

    @property
    def rank(self) -> Rank:
        return expression_rank(self.expression)


@dataclass(frozen=True)
class ProjectManifest:
    names: frozenset[str]
    direct_dependencies: frozenset[str]


def normalize_name(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _requirement_name(requirement: str) -> str | None:
    match = re.match(r"\s*([A-Za-z0-9][A-Za-z0-9._-]*)", requirement)
    return match.group(1) if match else None


def read_manifest(project_dir: Path) -> ProjectManifest:
    """The project's own package names and its declared dependencies."""
    names, direct = set(), set()
    pyproject = project_dir / "pyproject.toml"
    if pyproject.is_file():
        project = tomllib.loads(pyproject.read_text()).get("project", {})
        names.add(project.get("name", ""))
        requirements = [*project.get("dependencies", []),
                        *(r for group in project.get("optional-dependencies", {}).values() for r in group)]
        direct.update(filter(None, map(_requirement_name, requirements)))
    package_json = project_dir / "package.json"
    if package_json.is_file():
        package = json.loads(package_json.read_text())
        names.add(package.get("name", ""))
        for section in ("dependencies", "peerDependencies", "optionalDependencies"):
            direct.update(package.get(section, {}))
    return ProjectManifest(frozenset(normalize_name(n) for n in names if n),
                           frozenset(normalize_name(n) for n in direct))


def _scancode_declared_license(metadata_path: Path) -> str | None:
    """The free-text "License:" field and trove classifiers, interpreted by ScanCode."""
    from packagedcode.pypi import PythonInstalledWheelMetadataFile

    try:
        for package_data in PythonInstalledWheelMetadataFile.parse(str(metadata_path)):
            if package_data.declared_license_expression_spdx:
                return package_data.declared_license_expression_spdx
    except (AttributeError, TypeError, ValueError):  # ScanCode's parser fails on some metadata layouts.
        return None
    return None


def _lines_starting_with(path: Path, prefixes: tuple[str, ...]) -> list[str]:
    """"path:line" for every line that starts with one of `prefixes`, ignoring indentation."""
    text = path.read_text(errors="replace").splitlines()
    return [f"{path}:{number}" for number, line in enumerate(text, 1) if line.lstrip().startswith(prefixes)]


def _declared_at(expression: str, path: Path, prefixes: tuple[str, ...]) -> tuple[tuple[str, str], ...]:
    return tuple((expression, location) for location in _lines_starting_with(path, prefixes) or [str(path)])


def _license_files(dist_info: Path) -> list[Path]:
    return [p for p in sorted(dist_info.rglob("*")) if p.is_file()
            and (p.parent.name == "licenses" or p.name.upper().startswith(("LICENSE", "COPYING")))]


def _license_file_detections(path: Path) -> tuple[str | None, list[tuple[str, str]]]:
    """The package's own license in the file and (expression, "path:line") for each match.

    In a file with bundled library sections, only the text before the first section counts.
    """
    detected, matches = license_file_matches(str(path))
    sections = parse_sections(path.read_text(errors="replace"))
    if sections:
        matches = tuple((e, line) for e, line in matches if line < sections[0].start_line)
        detected = " AND ".join(sorted({e for e, _ in matches if e})) or None
    return detected, [(expression, f"{path}:{line}") for expression, line in matches]


def _bundled_license(dist_info: Path) -> tuple[str | None, tuple[str, ...], tuple[tuple[str, str], ...]]:
    """License detection on the license files shipped in dist-info: (expression, files, locations)."""
    found = {p: _license_file_detections(p) for p in _license_files(dist_info)}
    found = {p: detections for p, detections in found.items() if detections[0]}
    expression = " AND ".join(sorted({expression for expression, _ in found.values()})) or None
    locations = tuple(match for _, matches in found.values() for match in matches)
    return expression, tuple(map(str, found)), locations


def read_python_dependency(dist_info: Path) -> Dependency:
    """Try the PEP 639 License-Expression first (ScanCode 32 ignores it), then the older
    metadata fields, then the bundled license files."""
    metadata_path = dist_info / "METADATA"
    metadata = email.message_from_string(metadata_path.read_text(errors="replace"))
    name, version = metadata.get("Name", dist_info.name), metadata.get("Version", "?")
    evidence = (str(metadata_path),)

    if expression := metadata.get("License-Expression"):
        return Dependency("python", name, version, expression, "License-Expression", evidence=evidence,
                          locations=_declared_at(expression, metadata_path, ("License-Expression:",)))
    if expression := _scancode_declared_license(metadata_path):
        return Dependency("python", name, version, expression, "License/classifiers", evidence=evidence,
                          locations=_declared_at(expression, metadata_path,
                                                 ("License:", "Classifier: License ::")))
    expression, files, locations = _bundled_license(dist_info)
    if expression:
        return Dependency("python", name, version, expression, "bundled license file", evidence=files,
                          locations=locations)
    return Dependency("python", name, version, None, "none found", evidence=evidence)


def _sbom_components(items: list | None) -> Iterator[dict]:
    for component in items or []:
        yield component
        yield from _sbom_components(component.get("components"))


def _sbom_license(component: dict) -> str | None:
    declared = []
    for entry in component.get("licenses") or []:
        if entry.get("expression"):
            declared.append(entry["expression"])
        elif isinstance(entry.get("license"), dict):
            declared.append(entry["license"].get("id") or entry["license"].get("name"))
    unique = [d for d in dict.fromkeys(declared) if d]
    if len(unique) <= 1:
        return unique[0] if unique else None
    return " AND ".join(f"({d})" if " " in d else d for d in unique)


def _purl_type(component: dict) -> str:
    purl = component.get("purl") or ""
    return purl.removeprefix("pkg:").split("/", 1)[0] if purl.startswith("pkg:") else "bundled"


def _is_own_component(component: dict, parent: Dependency) -> bool:
    purl = component.get("purl") or ""
    return (normalize_name(component.get("name") or "") == normalize_name(parent.name)
            or purl.lower().startswith(f"pkg:pypi/{normalize_name(parent.name)}@"))


def _sbom_absence(component: dict, installed: frozenset[str] | None) -> str | None:
    """Why an SBOM component is not in the installed build, or None if it is (or may be)."""
    scope = component.get("scope")
    if scope == "excluded":
        return "build-time only (SBOM scope: excluded)"
    if scope == "optional" and not library_installed(component.get("name") or "",
                                                     component.get("description") or "", installed):
        return "optional in the SBOM and no installed file is named like it"
    return None


def bundled_dependencies(dist_info: Path, parent: Dependency,
                         installed: frozenset[str] | None = None) -> Iterator[Dependency]:
    """Third-party code compiled into a wheel, from the CycloneDX SBOMs in dist-info/sboms/."""
    for sbom in sorted(dist_info.glob("sboms/*.json")):
        try:
            data = json.loads(sbom.read_text())
        except (OSError, ValueError):
            continue
        for component in _sbom_components(data.get("components") if isinstance(data, dict) else None):
            if _is_own_component(component, parent):
                continue
            expression = _sbom_license(component)
            yield Dependency(_purl_type(component), component.get("name") or "?",
                             component.get("version") or "?", expression,
                             "SBOM" if expression else "none found",
                             evidence=(str(sbom),), bundled_in=parent.id,
                             absent_because=_sbom_absence(component, installed))


def section_dependencies(dist_info: Path, parent: Dependency,
                         installed: frozenset[str] | None = None) -> Iterator[Dependency]:
    """Libraries declared in "Name/Files/License" sections of the package's license files."""
    for path in _license_files(dist_info):
        for section in parse_sections(path.read_text(errors="replace")):
            present = files_installed(section.files, installed)
            expression = section_expression(path, section) if present else section.license
            yield Dependency("bundled", section.name, "", expression, "license file section",
                             evidence=(str(path),), bundled_in=parent.id,
                             locations=((expression, f"{path}:{section.license_line}"),),
                             absent_because=None if present else
                             f"no installed file matches {' '.join(section.files)}")


def python_dist_infos(env_dir: Path) -> list[Path]:
    site_packages = [*env_dir.glob("lib/python*/site-packages"), *env_dir.glob("Lib/site-packages")]
    return [metadata.parent for directory in sorted(site_packages)
            for metadata in sorted(directory.glob("*.dist-info/METADATA"))]


def requires_dist(dist_info: Path) -> list[tuple[str, str | None]]:
    """(normalized name, extra or None) for each Requires-Dist entry of an installed package."""
    metadata = email.message_from_string((dist_info / "METADATA").read_text(errors="replace"))
    requirements = []
    for requirement in metadata.get_all("Requires-Dist") or []:
        name = _requirement_name(requirement)
        extra = re.search(r"""extra\s*==\s*['"]([^'"]+)['"]""", requirement)
        if name:
            requirements.append((normalize_name(name), extra.group(1) if extra else None))
    return requirements


def requirers(dist_infos: Iterable[Path]) -> dict[str, tuple[str, ...]]:
    """For each package name, the installed packages that list it in Requires-Dist.

    A requirement that only applies to an extra is written as "python:name 1.0 [extra: pdf]".
    """
    found = defaultdict(list)
    for dist_info in dist_infos:
        metadata = email.message_from_string((dist_info / "METADATA").read_text(errors="replace"))
        parent = f"python:{metadata.get('Name', dist_info.name)} {metadata.get('Version', '?')}"
        for name, extra in requires_dist(dist_info):
            label = f"{parent} [extra: {extra}]" if extra else parent
            if label not in found[name]:
                found[name].append(label)
    return {name: tuple(labels) for name, labels in found.items()}


def python_package_dependencies(dist_info: Path) -> list[Dependency]:
    """An installed package and the components bundled inside it."""
    dependency = read_python_dependency(dist_info)
    installed = installed_files(dist_info)
    return [dependency, *section_dependencies(dist_info, dependency, installed),
            *bundled_dependencies(dist_info, dependency, installed)]


def _npm_license(package: dict) -> str | None:
    declared = package.get("license") or package.get("licenses")
    if isinstance(declared, dict):
        declared = declared.get("type")
    if isinstance(declared, list):
        types = [item.get("type") if isinstance(item, dict) else item for item in declared]
        declared = " OR ".join(f"({t})" for t in types if t)
    return declared or None


def _package_dirs(node_modules: Path) -> Iterator[Path]:
    """Package directories, including scoped (@scope/name) and nested node_modules."""
    for entry in sorted(node_modules.iterdir()):
        if not entry.is_dir() or entry.name.startswith("."):
            continue
        packages = sorted(entry.iterdir()) if entry.name.startswith("@") else [entry]
        for package in packages:
            if (package / "package.json").is_file():
                yield package
            if (package / "node_modules").is_dir():
                yield from _package_dirs(package / "node_modules")


def read_npm_dependency(package_dir: Path) -> Dependency | None:
    package_json = package_dir / "package.json"
    try:
        package = json.loads(package_json.read_text())
    except (json.JSONDecodeError, UnicodeDecodeError):
        return None
    if not package.get("name"):
        return None
    expression = _npm_license(package)
    return Dependency("npm", package["name"], package.get("version", "?"), expression,
                      "package.json" if expression else "none found",
                      evidence=(str(package_json),),
                      locations=_declared_at(expression, package_json, ('"license',)) if expression else ())


def _unique(dependencies: Iterable[Dependency]) -> Iterator[Dependency]:
    """Drop repeats of the same package in the same project, e.g. nested node_modules copies."""
    seen = set()
    for dep in dependencies:
        key = (dep.project, dep.ecosystem, dep.name, dep.version, dep.bundled_in)
        if key not in seen:
            seen.add(key)
            yield dep


@dataclass(frozen=True)
class Environment:
    """A directory with installed packages: a Python virtualenv or a node_modules tree."""

    kind: str
    path: Path
    project: Path


@dataclass(frozen=True)
class Workspace:
    """The environments and project directories (with a manifest) under a scan target."""

    root: Path
    environments: tuple[Environment, ...]
    projects: tuple[Path, ...]

    def label(self, path: Path) -> str:
        return path.relative_to(self.root).as_posix() if path.is_relative_to(self.root) else str(path)


def _is_python_env(directory: Path) -> bool:
    return directory.name in PYTHON_ENV_NAMES or (directory / "pyvenv.cfg").is_file()


def _has_manifest(directory: Path) -> bool:
    return any((directory / name).is_file() for name in MANIFESTS)


def _owning_project(directory: Path, root: Path) -> Path:
    """The nearest directory, from `directory` up to `root`, with a project manifest."""
    for candidate in (directory, *directory.parents):
        if _has_manifest(candidate):
            return candidate
        if candidate == root:
            break
    return directory


def discover_workspace(root: Path) -> Workspace:
    """Walk `root` once, collecting environments at any depth without descending into them."""
    environments, projects = [], []
    for current, dirs, _ in os.walk(root):
        here = Path(current)
        if _has_manifest(here):
            projects.append(here)
        descend = []
        for name in sorted(dirs):
            path = here / name
            if name in SKIP_DIRS:
                continue
            if name == "node_modules":
                environments.append(Environment("npm", path, _owning_project(here, root)))
            elif _is_python_env(path):
                environments.append(Environment("python", path, _owning_project(here, root)))
            else:
                descend.append(name)
        dirs[:] = descend
    return Workspace(root, tuple(environments), tuple(projects))


def _attribute(deps: Iterable[Dependency], env: Environment, workspace: Workspace,
               manifests: dict[Path, ProjectManifest], own_names: frozenset[str],
               required_by: dict[str, tuple[str, ...]]) -> Iterator[Dependency]:
    """Assign each dependency to the environment's project and drop the workspace's own packages."""
    project = workspace.label(env.project)
    direct_names = manifests[env.project].direct_dependencies
    for dep in deps:
        name = normalize_name(dep.name)
        if dep.bundled_in:
            yield replace(dep, project=project)
        elif name not in own_names:
            yield replace(dep, project=project, direct=name in direct_names,
                          required_by=required_by.get(name, ()))


def _untracked(items: list, label: str) -> Iterable:
    return items


def collect_dependencies(workspace: Workspace, track: Track = _untracked) -> list[Dependency]:
    """Dependencies installed in every environment of the workspace.

    `track(items, label)` wraps each list of packages before it is read, for example to show
    a progress bar.
    """
    manifests = {path: read_manifest(path)
                 for path in {env.project for env in workspace.environments} | set(workspace.projects)}
    own_names = frozenset(name for manifest in manifests.values() for name in manifest.names)
    python_packages = [(env, dist_info) for env in workspace.environments if env.kind == "python"
                       for dist_info in python_dist_infos(env.path)]
    npm_packages = [(env, package_dir) for env in workspace.environments if env.kind == "npm"
                    for package_dir in _package_dirs(env.path)]

    required_by = {env: requirers(dist_info for e, dist_info in python_packages if e == env)
                   for env in workspace.environments if env.kind == "python"}

    def read(env: Environment, deps: Iterable[Dependency]) -> Iterator[Dependency]:
        return _attribute(deps, env, workspace, manifests, own_names, required_by.get(env, {}))

    found = [
        *(dep for env, dist_info in track(python_packages, "Python packages")
          for dep in read(env, python_package_dependencies(dist_info))),
        *(dep for env, package_dir in track(npm_packages, "npm packages")
          for dep in read(env, filter(None, [read_npm_dependency(package_dir)]))),
    ]
    return list(_unique(found))
