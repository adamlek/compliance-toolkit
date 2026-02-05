from compliance_tool import evaluate_compliance

def test_permissive_licenses():
    # Scenario: Project only uses MIT and BSD
    rec, comm_ok, blockers = evaluate_compliance(["MIT", "BSD-3-Clause"])
    assert rec == "Apache-2.0"
    assert comm_ok is True
    assert len(blockers) == 0

def test_agpl_blocker():
    # Scenario: Project uses an AGPL library
    rec, comm_ok, blockers = evaluate_compliance(["MIT", "AGPL-3.0-only"])
    assert rec == "AGPL-3.0"
    assert comm_ok is False
    assert "AGPL-3.0-only" in blockers

def test_gpl_blocker():
    # Scenario: Project uses GPL
    rec, comm_ok, blockers = evaluate_compliance(["GPL-2.0-or-later"])
    assert rec == "GPL-3.0"
    assert comm_ok is False