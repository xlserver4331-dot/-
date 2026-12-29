#!/usr/bin/env python3
"""Compare exported or decoded mesh samples with aligned FBX source vertices.

Usage (Python 3.8+, standard library)
  python skin_audit.py source.json observed.json --output report.json
  python skin_audit.py source.json decoded.json --weight-tol 0.007844 --position-tol 0.00015
  python -B test_skin_audit.py

Source JSON, one row per referenced (piece, source_id)
  {"vertices":[{"piece":"panel","source_id":7,"position":[0,1,2],
    "weights":{"joint_a":3,"joint_b":1},"outline_offset":[0,0,0.1]}]}
Observed JSON, one row per exported or decoded copy
  {"vertices":[{"piece":"panel","source_id":7,"position":[0,1,2],
    "weights":{"joint_a":0.75,"joint_b":0.25}},
    {"piece":"panel","source_id":7,"shell":true,"position":[0,1,2.1],
     "weights":{"joint_b":0.25,"joint_a":0.75}}]}

Prepare both JSON files in UTF-8 with the same rest pose, axes, origin, units
and bone names. Apply the approved uniform alignment to the source positions
before this check. Resolve joint palettes to names and combine repeated slots
per bone. Decode packed weights to fractions. Keep source IDs through export
or recover them using an independently verified correspondence.

Every source vertex requires a base row. An optional source outline_offset in
aligned units also requires a shell row, even for [0,0,0]. Seam duplicates are
allowed and checked individually. Source weights are sorted largest first
(ties keep input order), trimmed to four, then normalized. Observed weights
are never repaired. Choose tolerances for the actual encoding and units.

Exit codes are 0 for agreement, 1 for mismatches and 2 for invalid input or I/O.
This check covers sampled skin and rest positions, not live motion or topology.
"""

import argparse
import json
import math
import sys
from collections import Counter
from pathlib import Path


def unique_fields(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError(f"duplicate JSON field or bone {key!r}")
        obj[key] = value
    return obj


def load(path):
    with path.open(encoding="utf-8-sig") as stream:
        return json.load(stream, object_pairs_hook=unique_fields)


def number(value, where):
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError(f"{where} must be a finite number")
    return float(value)


def vector(value, where):
    if not isinstance(value, list) or len(value) != 3:
        raise ValueError(f"{where} must contain three coordinates")
    return tuple(number(x, where) for x in value)


def rows(doc, source):
    label = "source" if source else "observed"
    if not isinstance(doc, dict) or not isinstance(doc.get("vertices"), list):
        raise ValueError(f"{label} must contain a vertices array")
    if source and not doc["vertices"]:
        raise ValueError("source vertices cannot be empty")
    for i, row in enumerate(doc["vertices"]):
        where = f"{label}.vertices[{i}]"
        if not isinstance(row, dict):
            raise ValueError(f"{where} must be an object")
        piece, sid = row.get("piece"), row.get("source_id")
        if not isinstance(piece, str) or not piece.strip() or type(sid) is not int or sid < 0:
            raise ValueError(f"{where} requires a piece name and nonnegative integer source_id")
        shell = row.get("shell", False)
        if type(shell) is not bool or (source and shell) or (not source and "outline_offset" in row):
            raise ValueError(f"{where} expects source outline_offset or observed boolean shell")
        pos = vector(row.get("position"), where + ".position")
        raw = row.get("weights")
        if not isinstance(raw, dict):
            raise ValueError(f"{where}.weights must map bone names to numbers")
        weights = {}
        for name, value in raw.items():
            value = number(value, where + ".weights")
            if not isinstance(name, str) or not name.strip() or value < 0:
                raise ValueError(f"{where} contains an invalid bone name or negative weight")
            if value:
                weights[name] = value
        yield i, (piece, sid), shell, pos, weights, row


def audit(source, observed, *, position_tol=1e-5, weight_tol=1e-6, sum_tol=1e-5, limit=20):
    """Compare two parsed JSON objects and return a JSON-serializable report."""
    tolerances = dict(position=position_tol, weight=weight_tol, weight_sum=sum_tol)
    if any(number(x, "tolerance") < 0 for x in tolerances.values()) or limit < 0:
        raise ValueError("tolerances and example limit must be nonnegative")
    expected = {}
    required = set()
    trimmed = 0
    max_discarded = 0.0
    for i, key, _, pos, weights, row in rows(source, True):
        if key in expected:
            raise ValueError(f"duplicate source vertex {key!r}")
        if not weights:
            raise ValueError(f"source.vertices[{i}] has no positive weight")
        ordered = sorted(weights.items(), key=lambda pair: -pair[1])
        total = math.fsum(w for _, w in ordered[:4])
        kept = {name: w / total for name, w in ordered[:4]}
        if len(ordered) > 4:
            trimmed += 1
            discarded = math.fsum(w for _, w in ordered[4:]) / math.fsum(weights.values())
            max_discarded = max(max_discarded, discarded)
        shell_pos = None
        required.add((key, False))
        if "outline_offset" in row:
            offset = vector(row["outline_offset"], f"source.vertices[{i}].outline_offset")
            shell_pos = tuple(number(x + y, "shell position") for x, y in zip(pos, offset))
            required.add((key, True))
        expected[key] = pos, shell_pos, kept

    reasons = Counter()
    examples = []
    maximum = dict(position=0.0, weight=0.0, weight_sum=0.0)
    base_count = shell_count = bad_rows = 0

    def issue(reason, key, shell, i=None, **details):
        reasons[reason] += 1
        if len(examples) < limit:
            examples.append(dict(reason=reason, piece=key[0], source_id=key[1],
                                 shell=shell, observed_row=i, **details))

    for i, key, shell, pos, actual, _ in rows(observed, False):
        shell_count += int(shell)
        base_count += int(not shell)
        if key not in expected:
            issue("unknown_vertex", key, shell, i)
            bad_rows += 1
            continue
        base, outline, wanted = expected[key]
        target = outline if shell else base
        if target is None:
            issue("unexpected_outline", key, shell, i)
            bad_rows += 1
            continue
        required.discard((key, shell))
        pos_err = number(math.dist(pos, target), "position error")
        sum_err = abs(math.fsum(actual.values()) - 1.0)
        delta = {n: abs(actual.get(n, 0.0) - wanted.get(n, 0.0))
                 for n in sorted(actual.keys() | wanted.keys())}
        bone = max(delta, key=delta.get)
        maximum["position"] = max(maximum["position"], pos_err)
        maximum["weight_sum"] = max(maximum["weight_sum"], sum_err)
        maximum["weight"] = max(maximum["weight"], delta[bone])
        extra = sorted(actual.keys() - wanted.keys())
        if extra:
            issue("unexpected_bones", key, shell, i, bones=extra)
        if len(actual) > 4:
            issue("too_many_influences", key, shell, i, count=len(actual))
        if not actual:
            issue("unweighted", key, shell, i)
        if pos_err > position_tol:
            issue("position", key, shell, i, distance=pos_err, expected=target, observed=pos)
        if sum_err > sum_tol:
            issue("weight_sum", key, shell, i, error=sum_err)
        if delta[bone] > weight_tol:
            issue("weight", key, shell, i, bone=bone, expected=wanted.get(bone, 0.0),
                  observed=actual.get(bone, 0.0), error=delta[bone])
        if extra or not actual or len(actual) > 4 or pos_err > position_tol or sum_err > sum_tol or delta[bone] > weight_tol:
            bad_rows += 1
    for key, shell in sorted(required):
        issue("missing_outline" if shell else "missing_base", key, shell)
    return dict(passed=not reasons, source_vertices=len(expected), observed_base_rows=base_count,
                observed_outline_rows=shell_count, source_vertices_over_four=trimmed,
                max_discarded_source_fraction=max_discarded, mismatched_observed_rows=bad_rows,
                missing_rows=len(required), tolerances=tolerances, max_error=maximum,
                issues=dict(reasons), examples=examples)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("source", type=Path)
    parser.add_argument("observed", type=Path)
    parser.add_argument("--position-tol", type=float, default=1e-5, help="Euclidean distance in aligned units")
    parser.add_argument("--weight-tol", type=float, default=1e-6, help="absolute error per bone")
    parser.add_argument("--sum-tol", type=float, default=1e-5, help="absolute error from unit weight sum")
    parser.add_argument("--limit", type=int, default=20, help="maximum examples, all failures are counted")
    parser.add_argument("--output", type=Path, help="save JSON here instead of printing it")
    args = parser.parse_args(argv)
    try:
        if args.output and args.output.exists() and any(args.output.samefile(p) for p in (args.source, args.observed)):
            raise ValueError("output would overwrite input")
        report = audit(load(args.source), load(args.observed), position_tol=args.position_tol,
                       weight_tol=args.weight_tol, sum_tol=args.sum_tol, limit=args.limit)
        text = json.dumps(report, indent=2, allow_nan=False)
        if args.output:
            args.output.write_text(text + "\n", encoding="utf-8")
        else:
            print(text)
        return 0 if report["passed"] else 1
    except (ValueError, OSError, OverflowError) as exc:
        print(f"skin_audit: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
