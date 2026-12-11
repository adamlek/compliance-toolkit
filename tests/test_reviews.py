import pytest

from src.reviews import Review, ReviewsError, find_review, load_reviews, unused_reviews

PANDAS = Review("python:pandas 3.0.1", "GPL-1.0-or-later", "not-applicable", "Python license history.")
TRAITLETS = Review("python:traitlets 5.14.3", "LicenseRef-scancode-unknown", "accepted", "BSD-3-Clause.",
                   project="api")


def test_load_reviews(tmp_path):
    path = tmp_path / "compliance_reviews.yaml"
    path.write_text("""
- package: python:pandas 3.0.1
  licence: GPL-1.0-or-later
  decision: not-applicable
  reason: Python license history.
- file: src/vendored.py
  licence: GPL-3.0-only
  decision: removed
  reason: Replaced.
  reviewed_by: A. Reviewer
  date: 2026-12-11
  project: api
""")
    assert load_reviews(path) == (
        PANDAS,
        Review("file:src/vendored.py", "GPL-3.0-only", "removed", "Replaced.", "A. Reviewer", "2026-12-11", "api"),
    )


def test_load_reviews_without_file(tmp_path):
    assert load_reviews(tmp_path / "missing.yaml") == ()


@pytest.mark.parametrize("content", ["- package: python:x 1.0\n  licence: MIT\n", "package: x\n", "- [unclosed"])
def test_load_reviews_rejects_invalid_files(tmp_path, content):
    path = tmp_path / "reviews.yaml"
    path.write_text(content)
    with pytest.raises(ReviewsError):
        load_reviews(path)


def test_find_review_by_term():
    expression = "BSD-3-Clause AND GPL-1.0-or-later"
    assert find_review([PANDAS], "python:pandas 3.0.1", expression, term="GPL-1.0-or-later") == PANDAS
    assert find_review([PANDAS], "python:pandas 3.0.1", expression, term="BSD-3-Clause") is None
    assert find_review([PANDAS], "python:pandas 2.3.3", expression, term="GPL-1.0-or-later") is None


def test_find_review_by_expression_and_project():
    expression = "BSD-3-Clause AND LicenseRef-scancode-unknown"
    assert find_review([TRAITLETS], "python:traitlets 5.14.3", expression, project="api") == TRAITLETS
    assert find_review([TRAITLETS], "python:traitlets 5.14.3", expression, project="db") is None


def test_unused_reviews():
    findings = [("python:pandas 3.0.1", "BSD-3-Clause AND GPL-1.0-or-later", "db")]
    assert unused_reviews([PANDAS, TRAITLETS], findings) == [TRAITLETS]
