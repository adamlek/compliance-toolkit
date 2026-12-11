"""Check license expressions against the license a project is to be released under.

Two rules apply to each license in an expression:

1. Rank rule: a license with a stronger copyleft than the target blocks it; weak copyleft under
   a permissive target is conditional; unknown and proprietary licenses need review.
2. Incompatible pairs: license_matrix/matrix.csv (from LicenseCheck, MIT, see
   license_matrix/LICENSE.md) marks combinations that conflict even when the rank rule allows
   them, such as Apache-2.0 code in a GPL-2.0-only project.

"A OR B" takes the better result, since the licensee can choose; "A AND B" the worse one.
"""

import csv
from enum import IntEnum
from functools import cache
from pathlib import Path

from license_expression import ExpressionError, LicenseSymbol, Licensing

from src.classification import Rank, expression_rank, license_rank, spdx_id

MATRIX_PATH = Path(__file__).resolve().parent / "license_matrix" / "matrix.csv"

# SPDX ids (lowercase, including deprecated ids still found in metadata) per matrix class.
MATRIX_CLASSES = {
    "PUBLIC": ("cc0-1.0", "cc-pddc", "licenseref-scancode-public-domain"),
    "UNLICENSE": ("unlicense", "wtfpl"),
    "MIT": ("mit",),
    "BOOST": ("bsl-1.0",),
    "BSD": ("bsd-2-clause", "bsd-3-clause"),
    "ISC": ("isc",),
    "UPL_1": ("upl-1.0",),
    "NCSA": ("ncsa",),
    "PSFL": ("psf-2.0", "python-2.0"),
    "APACHE": ("apache-2.0",),
    "ECLIPSE": ("epl-1.0", "epl-2.0"),
    "ACADEMIC_FREE": ("afl-1.1", "afl-1.2", "afl-2.0", "afl-2.1", "afl-3.0"),
    "LGPL_2": ("lgpl-2.0-only", "lgpl-2.1-only", "lgpl-2.0", "lgpl-2.1"),
    "LGPL_3": ("lgpl-3.0-only", "lgpl-3.0"),
    "LGPL_2_PLUS": ("lgpl-2.0-or-later", "lgpl-2.1-or-later", "lgpl-2.0+", "lgpl-2.1+"),
    "LGPL_3_PLUS": ("lgpl-3.0-or-later", "lgpl-3.0+"),
    "GPL_2": ("gpl-2.0-only", "gpl-2.0"),
    "GPL_3": ("gpl-3.0-only", "gpl-3.0"),
    "GPL_2_PLUS": ("gpl-2.0-or-later", "gpl-2.0+"),
    "GPL_3_PLUS": ("gpl-3.0-or-later", "gpl-3.0+"),
    "AGPL_3_PLUS": ("agpl-3.0-only", "agpl-3.0-or-later", "agpl-3.0"),
    "MPL": ("mpl-2.0",),
    "EU": ("eupl-1.1", "eupl-1.2"),
}
_CLASS_OF = {spdx_id: name for name, ids in MATRIX_CLASSES.items() for spdx_id in ids}

_LICENSING = Licensing()


class Compatibility(IntEnum):
    COMPATIBLE = 0
    CONDITIONAL = 1
    REVIEW = 2
    BLOCKING = 3


class TargetLicenseError(ValueError):
    pass


@cache
def _incompatible_pairs() -> frozenset[tuple[str, str]]:
    """(target class, dependency class) pairs marked 0 in the matrix."""
    with MATRIX_PATH.open(newline="", encoding="utf-8") as matrix_file:
        header, *rows = csv.reader(matrix_file)
    return frozenset((row[0], dependency) for row in rows
                     for dependency, cell in zip(header[1:], row[1:], strict=True) if cell == "0")


def check_target(target: str) -> str:
    """The SPDX id of `target`; raises TargetLicenseError unless it is a known open source license."""
    if license_rank(target) in (Rank.REVIEW, Rank.PROPRIETARY):
        raise TargetLicenseError(f"Unknown or non open source target license: {target}")
    return spdx_id(target)


def _rank_rule(license_rank_: Rank, target_rank: Rank) -> tuple[Compatibility, str]:
    if license_rank_ in (Rank.REVIEW, Rank.PROPRIETARY):
        return Compatibility.REVIEW, "unknown" if license_rank_ == Rank.REVIEW else "proprietary"
    if license_rank_ in (Rank.STRONG_COPYLEFT, Rank.NETWORK_COPYLEFT) and license_rank_ > target_rank:
        return Compatibility.BLOCKING, "stronger-copyleft"
    if license_rank_ == Rank.WEAK_COPYLEFT and target_rank == Rank.PERMISSIVE:
        return Compatibility.CONDITIONAL, "weak-copyleft"
    return Compatibility.COMPATIBLE, "compatible"


def _pair_key(node) -> str | None:
    """The license to look up in the matrix; none for a WITH exception that lowers the rank."""
    if isinstance(node, LicenseSymbol):
        return node.key
    base = node.license_symbol.key
    return base if expression_rank(str(node)) == license_rank(base) else None


def _symbol_compatibility(node, target: str) -> tuple[Compatibility, str]:
    result = _rank_rule(expression_rank(str(node)), license_rank(target))
    key = _pair_key(node)
    if result[0] in (Compatibility.REVIEW, Compatibility.BLOCKING) or key is None:
        return result
    pair = (_CLASS_OF.get(target.lower()), _CLASS_OF.get(key.lower()))
    if None not in pair and pair in _incompatible_pairs():
        return Compatibility.BLOCKING, "incompatible-pair"
    return result


def _node_compatibility(node, target: str) -> tuple[Compatibility, str]:
    if isinstance(node, LicenseSymbol) or getattr(node, "exception_symbol", None) is not None:
        return _symbol_compatibility(node, target)
    results = [_node_compatibility(arg, target) for arg in node.args]
    choose = min if isinstance(node, _LICENSING.OR) else max
    return choose(results, key=lambda result: result[0])


@cache
def compatibility(expression: str | None, target: str) -> tuple[Compatibility, str]:
    """(result, rule) for using code under `expression` in a project licensed `target`."""
    if not expression:
        return Compatibility.REVIEW, "no-license"
    try:
        tree = _LICENSING.parse(expression)
    except ExpressionError:
        return Compatibility.REVIEW, "unknown"
    return (Compatibility.REVIEW, "no-license") if tree is None else _node_compatibility(tree, target)
