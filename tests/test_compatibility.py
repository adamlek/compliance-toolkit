import pytest

from src.compatibility import Compatibility, TargetLicenseError, check_target, compatibility

C = Compatibility


@pytest.mark.parametrize("expression, target, expected", [
    ("MIT", "Apache-2.0", (C.COMPATIBLE, "compatible")),
    ("Zlib", "MIT", (C.COMPATIBLE, "compatible")),
    ("GPL-3.0-only", "MIT", (C.BLOCKING, "stronger-copyleft")),
    ("AGPL-3.0-only", "GPL-3.0-only", (C.BLOCKING, "stronger-copyleft")),
    ("LGPL-2.1-or-later", "MIT", (C.CONDITIONAL, "weak-copyleft")),
    ("LGPL-2.1-or-later", "GPL-3.0-only", (C.COMPATIBLE, "compatible")),
    ("GPL-3.0-or-later WITH GCC-exception-3.1", "MIT", (C.CONDITIONAL, "weak-copyleft")),
    ("Apache-2.0", "GPL-2.0-only", (C.BLOCKING, "incompatible-pair")),
    ("Apache-2.0", "GPL-3.0-only", (C.COMPATIBLE, "compatible")),
    ("GPL-2.0-only", "GPL-3.0-only", (C.BLOCKING, "incompatible-pair")),
    ("GPL-2.0-or-later", "GPL-3.0-only", (C.COMPATIBLE, "compatible")),
    ("Apache-2.0 OR GPL-2.0-only", "MIT", (C.COMPATIBLE, "compatible")),
    ("MIT AND GPL-3.0-only", "MIT", (C.BLOCKING, "stronger-copyleft")),
    ("BSD-3-Clause AND LicenseRef-scancode-unknown", "MIT", (C.REVIEW, "unknown")),
    ("LicenseRef-scancode-commercial-license", "MIT", (C.REVIEW, "proprietary")),
    ("not a (valid expression", "MIT", (C.REVIEW, "unknown")),
    (None, "MIT", (C.REVIEW, "no-license")),
])
def test_compatibility(expression, target, expected):
    assert compatibility(expression, target) == expected


@pytest.mark.parametrize("given, expected", [("mit", "MIT"), ("GPL-2.0", "GPL-2.0-only")])
def test_check_target_returns_the_spdx_id(given, expected):
    assert check_target(given) == expected


@pytest.mark.parametrize("given", ["not-a-license", "LicenseRef-scancode-commercial-license"])
def test_check_target_rejects_unknown_and_proprietary(given):
    with pytest.raises(TargetLicenseError):
        check_target(given)
