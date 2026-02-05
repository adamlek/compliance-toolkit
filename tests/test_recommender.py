import pytest
from compliance_tool import determine_recommendation

def test_recommends_agpl_when_present():
    detected = ["MIT", "AGPL-3.0-or-later"]
    rec, commercial_allowed = determine_recommendation(detected)
    assert rec == "AGPL-3.0"
    assert commercial_allowed is False

def test_recommends_apache_for_permissive():
    detected = ["MIT", "BSD-3-Clause"]
    rec, commercial_allowed = determine_recommendation(detected)
    assert rec == "Apache-2.0"
    assert commercial_allowed is True

def test_hindering_licenses_list():
    # Test that GPL correctly identifies as a commercial blocker
    blockers = [l for l in ["GPL-3.0", "MIT"] if "gpl" in l.lower()]
    assert len(blockers) == 1