"""Build the console summary and the license and technical YAML reports."""

from collections import defaultdict
from collections.abc import Iterable
from datetime import date
from pathlib import Path

import yaml

from src.classification import Verdict, is_unknown, license_terms
from src.compatibility import Compatibility, compatibility
from src.reviews import Review, find_review
from src.dependencies import Dependency
from src.scan import Match


def analysis_dir(analyses_root: Path, target: Path, day: date) -> Path:
    return analyses_root / f"{target.resolve().name}-{day:%Y-%m-%d}"


def dependency_line(dep: Dependency) -> str:
    marker = "direct    " if dep.direct else "transitive"
    line = f"- [{marker}] [{dep.expression or 'no license found'}] package={dep.id} [from {dep.source}]"
    return line if dep.project == "." else f"{line} [project={dep.project}]"


def _by_rank(items: Iterable) -> list[tuple]:
    groups = defaultdict(list)
    for item in items:
        groups[item.rank].append(item)
    return sorted(groups.items(), reverse=True)


def _sorted_dependencies(deps: Iterable[Dependency]) -> list[Dependency]:
    return sorted(deps, key=lambda d: (not d.direct, d.name.lower()))


def console_report(matches: list[Match], deps: list[Dependency], environments: list[str],
                   verdict: Verdict, out_dir: Path, max_paths: int = 5, not_installed: int = 0) -> str:
    lines = ["", "## Own code (ScanCode file scan)"]
    if not matches:
        lines.append("  No license notices detected.")
    for rank, group in _by_rank(matches):
        lines.append(f"  {rank.label}: {len(group)} match(es)")
        lines += [f"    - [{m.expression}] {m.path}:{m.start_line}" for m in group[:max_paths]]
        if len(group) > max_paths:
            lines.append(f"    ... and {len(group) - max_paths} more (see technical_report.yaml)")

    lines += ["", "## Dependencies (installed package metadata)"]
    if environments:
        lines.append(f"  Environments checked: {', '.join(environments)}")
        lines.append(f"  {len(deps)} packages, {sum(d.direct for d in deps)} declared directly by a project")
        if not_installed:
            lines.append(f"  {not_installed} bundled components listed by packages but not in this build "
                         "(see technical_report.yaml)")
    else:
        lines += ["  No installed dependencies found. Install them first (e.g. `uv sync`, `npm ci`)",
                  "  or pass --deps-env PATH; otherwise dependency licenses are NOT checked."]
    for rank, group in _by_rank(deps):
        lines.append(f"  {rank.label}: {len(group)}")
        lines += [f"    {dependency_line(dep)}" for dep in _sorted_dependencies(group)]

    lines += ["", f"Recommendation: {verdict.recommendation}",
              f"Commercial release possible: {'yes' if verdict.commercial_ok else 'no'}"]
    if verdict.blockers:
        lines.append(f"Blockers: {', '.join(verdict.blockers)}")
    if verdict.review:
        lines.append(f"Needs manual review in own code: {len(verdict.review)} expression(s)")
    lines += ["", f"Results and reports written to {out_dir}"]
    return "\n".join(lines)


def _item_name(entry: dict) -> str:
    return f"file:{entry['file']}" if "file" in entry else entry["package"]


def _inspection(reviews: Iterable[Review], entry: dict, expression: str | None) -> dict | None:
    review = find_review(reviews, _item_name(entry), expression, project=entry.get("project"))
    return review.summary() if review else None


def _index_by_licence(records: Iterable[tuple[str | None, object, dict]],
                      reviews: Iterable[Review] = ()) -> tuple[dict, list]:
    """Group (expression, entry, unknown entry) records into ({licence: entries}, unknown entries).

    Each licence of a compound expression is listed separately. Unknown licences are kept
    out of the per-licence lists and returned separately for manual inspection, with the
    decision from a matching review.
    """
    index, unknown = defaultdict(list), []
    for expression, entry, unknown_entry in records:
        terms = license_terms(expression)
        for term in terms:
            if not is_unknown(term):
                index[term].append(entry)
        if any(map(is_unknown, terms)):
            unknown.append({**unknown_entry, "manual_inspections": _inspection(reviews, unknown_entry, expression)})
    return dict(sorted(index.items())), unknown


def _in_report_order(matches: list[Match], deps: list[Dependency]):
    return (sorted(matches, key=lambda m: (m.path, m.start_line)),
            sorted(deps, key=lambda d: d.name.lower()))


def _records(matches: list[Match], deps: list[Dependency]) -> list[tuple[str | None, str, dict]]:
    """(expression, name, entry) for every file match and dependency, in report order."""
    matches, deps = _in_report_order(matches, deps)
    return [*((m.expression, f"file:{m.path}", {"file": m.path, "expression": m.expression})
              for m in matches),
            *((d.expression, d.id, {"package": d.id, "expression": d.expression}) for d in deps)]


def license_report(matches: list[Match], deps: list[Dependency], reviews: Iterable[Review] = ()) -> dict:
    """Every licence found and the packages and project files that use it."""
    index, unknown = _index_by_licence(_records(matches, deps), reviews)
    return {"all_licenses": list(index),
            "licenses": [{"licence": term, "packages": _without_repeats(entries)}
                         for term, entries in index.items()],
            "unknown_licences": _without_repeats(unknown)}


def _target_items(matches: list[Match], deps: list[Dependency]) -> list[tuple[str | None, dict, list]]:
    """(expression, entry, [(expression, "path:line")]) for every file match and dependency."""
    matches, deps = _in_report_order(matches, deps)
    return [*((m.expression, {"file": m.path}, [(m.expression, f"{m.location}:{m.start_line}")])
              for m in matches),
            *((d.expression, {"package": d.id, "project": d.project, **_requirement_fields(d)},
               list(d.locations) or [(d.expression or "", path) for path in d.evidence])
              for d in deps)]


def _requirement_fields(d: Dependency) -> dict:
    """Why the package is installed: declared by the project, required by other packages
    (Requires-Dist) or bundled inside another package."""
    if d.bundled_in:
        return {"bundled_in": d.bundled_in}
    return {"direct": d.direct, "required_by": list(d.required_by)} if d.ecosystem == "python" \
        else {"direct": d.direct}


def _paths_for(term: str, locations: list[tuple[str, str]]) -> list[str]:
    """The locations whose license contains `term`; all locations if none match it alone."""
    return [path for expression, path in locations if term in license_terms(expression)] or \
        [path for _, path in locations]


def _merged(entries: list[dict]) -> list[dict]:
    """Combine entries for the same file or package in the same project, keeping every path."""
    merged = {}
    for entry in entries:
        key = tuple((k, tuple(v) if isinstance(v, list) else v) for k, v in entry.items() if k != "paths")
        merged.setdefault(key, {**entry, "paths": []})["paths"] += \
            [path for path in entry["paths"] if path not in merged[key]["paths"]]
    return list(merged.values())


def _locations(d: Dependency) -> list[tuple[str, str]]:
    return list(d.locations) or [(d.expression or "", path) for path in d.evidence]


def _not_installed_entry(d: Dependency) -> dict:
    return {"package": d.id, "project": d.project, "expression": d.expression,
            "reason": d.absent_because, "paths": [path for _, path in _locations(d)]}


def target_report(matches: list[Match], deps: list[Dependency], target: str,
                  reviews: Iterable[Review] = (), not_installed: Iterable[Dependency] = ()) -> dict:
    """The licences that block or put conditions on releasing the project under `target`.

    A package is listed under each blocking or conditional licence in its expression, with the
    files and lines where that licence was found. Alternatives that "OR" makes unnecessary are
    left out: under "LGPL-2.1-only OR GPL-2.0-only" only the LGPL is listed. Findings with a
    matching review are listed under "reviewed" instead and do not block.
    """
    reviews = tuple(reviews)
    groups = {Compatibility.BLOCKING: defaultdict(list), Compatibility.CONDITIONAL: defaultdict(list)}
    needs_review, reviewed = [], []
    for expression, entry, locations in _target_items(matches, deps):
        name, project = _item_name(entry), entry.get("project")
        status, _ = compatibility(expression, target)
        if status == Compatibility.REVIEW:
            review = find_review(reviews, name, expression, project=project)
            item = {k: v for k, v in entry.items() if k in ("file", "package")}
            if review:
                reviewed.append({"licence": review.licence, **item, **review.summary(),
                                 "paths": [path for _, path in locations]})
            else:
                needs_review.append({**item, "expression": expression, "manual_inspections": None})
        elif status in groups:
            for term in license_terms(expression):
                term_status = compatibility(term, target)[0]
                if term_status not in groups or term_status > status:
                    continue
                paths = _paths_for(term, locations)
                if review := find_review(reviews, name, expression, term=term, project=project):
                    item = {k: v for k, v in entry.items() if k in ("file", "package", "project")}
                    reviewed.append({"licence": term, **item, **review.summary(), "paths": paths})
                else:
                    groups[term_status][term].append({**entry, "paths": paths})

    def listed(group: dict) -> list:
        return [{"licence": term, "rule": compatibility(term, target)[1], "packages": _merged(entries)}
                for term, entries in sorted(group.items())]

    return {"target_license": target,
            "compatible": not groups[Compatibility.BLOCKING],
            "blocking": listed(groups[Compatibility.BLOCKING]),
            "conditional": listed(groups[Compatibility.CONDITIONAL]),
            "needs_review": _without_repeats(needs_review),
            "reviewed": _merged(reviewed),
            "not_in_this_build": [_not_installed_entry(d) for d in sorted(not_installed, key=lambda d: d.id)]}


def _requirement_lines(entry: dict) -> list[str]:
    if "file" in entry:
        return []
    if "bundled_in" in entry:
        return [f"bundled in: {entry['bundled_in']}"]
    lines = ["declared by the project"] if entry["direct"] else []
    if "required_by" in entry:
        lines.append(f"required by: {', '.join(entry['required_by'])}" if entry["required_by"]
                     else "required by: no installed package (Requires-Dist)")
    return lines


def _target_line(licence: dict, entry: dict) -> list[str]:
    name = f"file:{entry['file']}" if "file" in entry else entry["package"]
    project = "" if entry.get("project", ".") == "." else f" [project={entry['project']}]"
    return [f"    - [{licence['licence']}] {name} ({licence['rule']}){project}",
            *(f"        {line}" for line in _requirement_lines(entry)),
            *(f"        {path}" for path in entry["paths"])]


def _reviewed_line(entry: dict) -> list[str]:
    name = f"file:{entry['file']}" if "file" in entry else entry["package"]
    project = "" if entry.get("project", ".") == "." else f" [project={entry['project']}]"
    return [f"    - [{entry['licence']}] {name}: {entry['decision']}{project}", f"        {entry['reason']}"]


def target_console_report(report: dict) -> str:
    lines = ["", f"## Target license: {report['target_license']}"]
    for key in ("blocking", "conditional"):
        lines.append(f"  {key.capitalize()}: {sum(len(e['packages']) for e in report[key])}")
        lines += [line for licence in report[key] for entry in licence["packages"]
                  for line in _target_line(licence, entry)]
    lines.append(f"  Reviewed: {len(report['reviewed'])}")
    lines += [line for entry in report["reviewed"] for line in _reviewed_line(entry)]
    lines += [f"  Needs review: {len(report['needs_review'])} (see target_report.yaml)",
              f"  Not in this build: {len(report['not_in_this_build'])} bundled components (see target_report.yaml)",
              f"Release under {report['target_license']} possible: {'yes' if report['compatible'] else 'no'}"]
    return "\n".join(lines)


def _without_repeats(entries: list) -> list:
    """The same package used by several projects is listed once."""
    unique = []
    for entry in entries:
        if entry not in unique:
            unique.append(entry)
    return unique


def _technical_match(m: Match) -> dict:
    return {"file": m.path, "lines": f"{m.start_line}-{m.end_line}", "expression": m.expression,
            "path": f"{m.location}:{m.start_line}", "rule": m.rule, "score": m.score,
            "matched_text": m.matched_text}


def _technical_dependency(d: Dependency) -> dict:
    entry = {"package": d.id, "project": d.project, "direct": d.direct,
             "expression": d.expression, "source": d.source, "paths": list(d.evidence)}
    return {**entry, "bundled_in": d.bundled_in} if d.bundled_in else entry


def technical_report(matches: list[Match], deps: list[Dependency], reviews: Iterable[Review] = (),
                     not_installed: Iterable[Dependency] = ()) -> dict:
    """Every licence with the full expression and the file each licence is defined in, and the
    bundled components that packages list but the installed build does not contain."""
    matches, deps = _in_report_order(matches, deps)
    entries = [*((m.expression, _technical_match(m)) for m in matches),
               *((d.expression, _technical_dependency(d)) for d in deps)]
    index, unknown = _index_by_licence(((expression, entry, entry) for expression, entry in entries), reviews)
    absent = [_not_installed_entry(d) for d in sorted(not_installed, key=lambda d: d.id)]
    return {"all_licences": list(index), **index, "unknown_licences": unknown,
            **({"not_installed": absent} if absent else {})}


class _NoAliasDumper(yaml.SafeDumper):
    """Write repeated entries in full instead of as YAML anchors."""

    def ignore_aliases(self, data):
        return True


def _represent_str(dumper: yaml.SafeDumper, text: str) -> yaml.Node:
    style = "|" if "\n" in text else None
    return dumper.represent_scalar("tag:yaml.org,2002:str", text, style=style)


_NoAliasDumper.add_representer(str, _represent_str)


def write_yaml(path: Path, data: dict) -> None:
    path.write_text(yaml.dump(data, Dumper=_NoAliasDumper, sort_keys=False,
                              allow_unicode=True, width=120))
