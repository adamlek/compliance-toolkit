"""Third-party libraries declared in license files and SBOMs, and whether the installed build
contains them.

Wheels such as numpy, scipy and matplotlib list bundled libraries in their license file:

    Name: GCC runtime library
    Files: scipy.libs/libgfortran*.so
    License: GPL-3.0-or-later WITH GCC-exception-3.1

The same file is shipped with every build, so a section only applies if a file matching
"Files:" is installed. The installed files are listed in the package's dist-info/RECORD.
"""

import csv
import re
from dataclasses import dataclass
from fnmatch import fnmatch
from functools import cache
from pathlib import Path, PurePosixPath

from license_expression import ExpressionError, Licensing

from src.classification import Rank, expression_rank

SECTION_FIELD = re.compile(r"^(Name|Files|Description|Availability|License):\s*(.*)$")
# "Files:" sometimes uses source tree paths, such as lib/matplotlib/_cm.py for matplotlib/_cm.py.
SOURCE_PREFIXES = ("lib/", "src/")
MIN_SHARED_PREFIX = 6
SHARED_LIBRARY = re.compile(r"\.(so|dylib|dll)(\.|$)")
MODULE_IN_DESCRIPTION = re.compile(r"\b([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)+)\b")

_LICENSING = Licensing()


@dataclass(frozen=True)
class Section:
    """One bundled library in a license file. Line numbers are 1-based."""

    name: str
    files: tuple[str, ...]
    license: str
    start_line: int
    end_line: int
    license_line: int


def parse_sections(text: str) -> list[Section]:
    """The "Name/Files/License" sections; a section runs until the next one or the end."""
    lines = text.splitlines()
    starts = [i for i, line in enumerate(lines) if line.startswith("Name: ")]
    sections = []
    for start, end in zip(starts, [*starts[1:], len(lines)], strict=False):
        fields, license_line = {}, start
        for i in range(start, end):
            field = SECTION_FIELD.match(lines[i])
            if not field:
                break
            fields.setdefault(field[1], field[2].strip())
            license_line = i if field[1] == "License" else license_line
        if fields.get("Files") and fields.get("License"):
            sections.append(Section(fields["Name"], tuple(fields["Files"].split()), fields["License"],
                                    start + 1, end, license_line + 1))
    return sections


def installed_files(dist_info: Path) -> frozenset[str] | None:
    """Paths (relative to site-packages) listed in RECORD; None if there is no RECORD."""
    record = dist_info / "RECORD"
    if not record.is_file():
        return None
    with record.open(newline="", encoding="utf-8", errors="replace") as record_file:
        return frozenset(row[0] for row in csv.reader(record_file) if row)


def _pattern_variants(pattern: str) -> set[str]:
    variants = {pattern, *(pattern.removeprefix(prefix) for prefix in SOURCE_PREFIXES)}
    # "libgfortran*.so" must match "libgfortran-83c28eba.so.5.0.0", and a directory its files.
    return variants | {f"{variant}*" for variant in variants}


def files_installed(patterns: tuple[str, ...], installed: frozenset[str] | None) -> bool:
    """True if any installed file matches the patterns, or if the installed files are unknown."""
    if installed is None:
        return True
    variants = {variant for pattern in patterns for variant in _pattern_variants(pattern)}
    return any(fnmatch(path, variant) for path in installed for variant in variants)


def _alphanumeric(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


def _is_shared_library(filename: str) -> bool:
    return filename.startswith("lib") and SHARED_LIBRARY.search(filename) is not None


def _named_like(key: str, filename: str) -> bool:
    """"libimagequant" matches libimagequant-1a2b.so; "openjpeg" matches libopenjp2-3c4d.so."""
    base = _alphanumeric(filename)
    if base.startswith((key, f"lib{key}")):
        return True
    key, base = key.removeprefix("lib"), base.removeprefix("lib")
    return (_is_shared_library(filename) and len(key) >= MIN_SHARED_PREFIX
            and base[:MIN_SHARED_PREFIX] == key[:MIN_SHARED_PREFIX])


def library_installed(name: str, description: str, installed: frozenset[str] | None) -> bool:
    """True if an installed file is named like the library, or the description names an
    installed extension module ("used by PIL._imagingcms")."""
    if installed is None:
        return True
    key = _alphanumeric(name)
    if any(_named_like(key, PurePosixPath(path).name) for path in installed):
        return True
    modules = {module.replace(".", "/") for module in MODULE_IN_DESCRIPTION.findall(description)}
    return any(path.startswith(f"{module}.") for module in modules for path in installed)


@cache
def license_file_matches(path: str) -> tuple[str | None, tuple[tuple[str, int], ...]]:
    """ScanCode's expression for a license file and (expression, start line) for each match."""
    from scancode.api import get_licenses

    result = get_licenses(path)
    matches = tuple((m.get("license_expression_spdx") or m.get("license_expression") or "",
                     m.get("start_line", 0))
                    for detection in result.get("license_detections") or []
                    for m in detection.get("matches", []))
    return result.get("detected_license_expression_spdx"), matches


def _is_known_expression(expression: str) -> bool:
    try:
        _LICENSING.parse(expression)
    except ExpressionError:
        return False
    return expression_rank(expression) != Rank.REVIEW


def _joined(expressions: list[str]) -> str:
    return " AND ".join(f"({e})" if " " in e and len(expressions) > 1 else e for e in expressions)


def section_expression(path: Path, section: Section) -> str:
    """The declared "License:" value if it is a known license expression. Otherwise ScanCode's
    match on the "License:" line (for "Apache 2.0" or deprecated ids), then its matches in the
    whole section, then the declared value as written."""
    if _is_known_expression(section.license):
        return section.license
    _, matches = license_file_matches(str(path))
    on_line = sorted({e for e, line in matches if e and line == section.license_line})
    in_section = sorted({e for e, line in matches if e and section.start_line <= line <= section.end_line})
    return _joined(on_line or in_section) or section.license
