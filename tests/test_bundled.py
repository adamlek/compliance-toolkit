import pytest

from src.bundled import Section, files_installed, library_installed, parse_sections, section_expression

LICENSE_TEXT = """Copyright (c) SciPy Developers.
BSD license text.

----

Name: OpenBLAS
Files: scipy.libs/libscipy_openblas*.so
Description: bundled as a dynamically linked library
License: BSD-3-Clause
  OpenBLAS license text

Name: GCC runtime library
Files: scipy.libs/libgfortran*.so lib/scipy/_extra.py
License: GPL-3.0-or-later WITH GCC-exception-3.1
  GCC runtime text

Name: not a section, no Files or License line
"""

INSTALLED = frozenset({
    "scipy.libs/libscipy_openblas-5f890258.so",
    "scipy.libs/libgfortran-83c28eba.so.5.0.0",
    "pillow.libs/libopenjp2-e530e1bf.so.2.5.4",
    "PIL/ImageQt.py",
    "PIL/_imagingcms.cpython-312-x86_64-linux-gnu.so",
    "matplotlib/backends/qt_editor/_formlayout.py",
})


def test_parse_sections():
    assert parse_sections(LICENSE_TEXT) == [
        Section("OpenBLAS", ("scipy.libs/libscipy_openblas*.so",), "BSD-3-Clause", 6, 11, 9),
        Section("GCC runtime library", ("scipy.libs/libgfortran*.so", "lib/scipy/_extra.py"),
                "GPL-3.0-or-later WITH GCC-exception-3.1", 12, 16, 14),
    ]


def test_parse_sections_without_sections():
    assert parse_sections("MIT License\n\nPermission is hereby granted") == []


@pytest.mark.parametrize("patterns, expected", [
    (("scipy.libs/libgfortran*.so",), True),
    (("matplotlib/backends/qt_editor",), True),
    (("lib/matplotlib/backends/qt_editor",), True),
    (("numpy/core/src/multiarray/dragon4.c",), False),
    (("tools/npy_tempita/*", "scipy.libs/libscipy_openblas*.so"), True),
])
def test_files_installed(patterns, expected):
    assert files_installed(patterns, INSTALLED) is expected


def test_files_installed_without_record_counts_as_installed():
    assert files_installed(("anything",), None) is True


@pytest.mark.parametrize("name, description, expected", [
    ("OpenBLAS", "", False),
    ("libscipy_openblas", "", True),
    ("OpenJPEG", "JPEG 2000 codec (optional).", True),
    ("Little CMS 2", "Colour management (optional, used by PIL._imagingcms).", True),
    ("libimagequant", "Improved colour quantization (optional).", False),
    ("FriBiDi", "Unicode bidi algorithm library (optional, loaded at runtime by fribidi-shim).", False),
])
def test_library_installed(name, description, expected):
    assert library_installed(name, description, INSTALLED) is expected


def test_section_expression_uses_a_known_declared_license(tmp_path):
    path = tmp_path / "LICENSE.txt"
    path.write_text(LICENSE_TEXT)
    gcc = parse_sections(LICENSE_TEXT)[1]
    assert section_expression(path, gcc) == "GPL-3.0-or-later WITH GCC-exception-3.1"
