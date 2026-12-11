"""Decisions from manual license reviews, read from a YAML file in the target project.

    - package: python:pandas 3.0.1
      licence: GPL-1.0-or-later
      decision: not-applicable
      reason: Python license history table in the bundled Python license, LICENSE:649-658.
      reviewed_by: A. Reviewer
      date: 2026-12-11

Use `file: <path>` instead of `package:` for the project's own files, and add `project: <dir>`
to limit a review to one project. A review applies to one package version: after an upgrade
the finding is reported again.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

import yaml

from src.classification import license_terms

REVIEWS_FILE = "compliance_reviews.yaml"
REQUIRED_FIELDS = ("licence", "decision", "reason")


class ReviewsError(ValueError):
    pass


@dataclass(frozen=True)
class Review:
    item: str
    licence: str
    decision: str
    reason: str
    reviewed_by: str = ""
    date: str = ""
    project: str | None = None

    def summary(self) -> dict:
        return {"decision": self.decision, "reason": self.reason,
                "reviewed_by": self.reviewed_by, "date": self.date}


def _review(entry: object, number: int) -> Review:
    if not isinstance(entry, dict):
        raise ReviewsError(f"review {number}: expected a mapping, got {entry!r}")
    item = f"file:{entry['file']}" if entry.get("file") else entry.get("package")
    missing = [field for field in REQUIRED_FIELDS if not entry.get(field)]
    if not item or missing:
        raise ReviewsError(f"review {number}: missing {', '.join(missing or ['package or file'])}")
    return Review(str(item), str(entry["licence"]), str(entry["decision"]), str(entry["reason"]),
                  str(entry.get("reviewed_by") or ""), str(entry.get("date") or ""),
                  str(entry["project"]) if entry.get("project") else None)


def load_reviews(path: Path) -> tuple[Review, ...]:
    """The reviews in `path`; none if the file does not exist."""
    if not path.is_file():
        return ()
    try:
        entries = yaml.safe_load(path.read_text()) or []
    except yaml.YAMLError as error:
        raise ReviewsError(f"{path}: {error}") from error
    if not isinstance(entries, list):
        raise ReviewsError(f"{path}: expected a list of reviews")
    return tuple(_review(entry, number) for number, entry in enumerate(entries, 1))


def find_review(reviews: Iterable[Review], item: str, expression: str | None,
                term: str | None = None, project: str | None = None) -> Review | None:
    """The review of `item` for one licence `term`, or for any licence of `expression` if no
    term is given. The review's licence may also be the full expression."""
    licences = {expression, term} if term else {expression, *license_terms(expression)}
    return next((review for review in reviews
                 if review.item == item and review.licence in licences
                 and review.project in (None, project)), None)


def unused_reviews(reviews: Iterable[Review], findings: Iterable[tuple[str, str | None, str]]) -> list[Review]:
    """Reviews that match no (item, expression, project) finding, e.g. after an upgrade."""
    findings = list(findings)
    return [review for review in reviews
            if not any(find_review([review], item, expression, project=project)
                       for item, expression, project in findings)]
