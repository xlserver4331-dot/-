"""Audit synchronized weapon and arm samples, without depending on a particular DCC.

Distances use the units in the session. A stream is one view, clip, weapon and
hand. See references/samples.md. Matrices are row-major, local to world, with
axis vectors in the columns. The goal must be obtained independently of the
retargeted hand. This check cannot verify the visible mesh or runtime solver.
"""
import argparse
import json
import math
import sys
from pathlib import Path


def require(ok, why):
    if not ok:
        raise ValueError(why)


def number(v):
    require(type(v) in (int, float) and math.isfinite(v), "Expected finite number")
    return v


def vec(v):
    require(isinstance(v, (list, tuple)) and len(v) == 3, "Expected 3-vector")
    return tuple(map(number, v))


def sub(a, b):
    return tuple(x-y for x, y in zip(a, b))


def shifted(a, b, k):
    return tuple(x+k*y for x, y in zip(a, b))


def dot(a, b):
    return sum(x*y for x, y in zip(a, b))


def rotation(mat):
    require(isinstance(mat, (tuple, list)) and len(mat) == 3, "Expected 3x3 matrix")
    a, b, c = rows = tuple(vec(r) for r in mat)
    require(all(abs(dot(x, y)-int(i == j)) < 1e-4
                for i, x in enumerate(rows) for j, y in enumerate(rows)),
            "Scaled or non-orthogonal transform")
    cross = (a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0])
    require(dot(cross, c) > 0, "Reflected basis")
    return rows


def local(w, point):
    return tuple(dot(col, sub(vec(point), vec(w['origin'])))
                 for col in zip(*rotation(w['basis'])))


def solve_two_bone(shoulder, goal, pole, lengths):
    """Offline reach reference with a pole. Keep lengths fixed and report residual."""
    a, b, p = vec(shoulder), vec(goal), vec(pole)
    upper, lower = map(number, lengths)
    distance = math.dist(a, b)
    require(min(upper, lower, distance) > 1e-9, "Invalid length or ambiguous target")
    reach = max(abs(upper-lower), min(distance, upper+lower))
    x = tuple(v/distance for v in sub(b, a))
    along = (reach**2+upper**2-lower**2)/(2*reach)
    h = math.sqrt(max(upper**2-along**2, 0.0))
    p = sub(p, a)
    y = shifted(p, x, -dot(x, p))
    norm = math.hypot(*y)
    require(norm > 1e-9, "Collinear pole requires previous bend plane")
    return dict(elbow=shifted(shifted(a, x, along), y, h/norm),
                wrist=shifted(a, x, reach), residual=abs(distance-reach))


def audit_stream(stream, limits):
    a, b = map(number, stream['lengths'])
    require(min(a, b) > 0, "Nonpositive rest lengths")
    frames = stream['frames']
    require(isinstance(frames, list) and frames, "Empty stream")
    last = None
    baseline = None
    peaks = {}
    holds = phases = 0
    start = None
    orient = 0

    def peak(key, val):
        number(val)
        if key not in peaks or val > peaks[key]['value']:
            peaks[key] = dict(value=val, t=t)

    for f in frames:
        t = number(f['t'])
        require(last is None or t > last, "Samples must be strictly chronological")
        last = t
        arm = [vec(f[x]) for x in ('shoulder', 'elbow', 'wrist')]
        peak('length_ratio', max(abs(math.dist(arm[i], arm[i+1])/n - 1)
                                 for i, n in enumerate((a, b))))
        require(type(f['holding']) is bool, "Label contact phases explicitly")
        if not f['holding']:
            baseline = None
            continue
        holds += 1
        w = f['weapon']
        pos = local(w, arm[2])
        target = local(w, f['goal'])
        residual = sub(pos, target)
        peak('contact', math.hypot(*residual))
        reach = math.dist(arm[0], vec(f['goal']))
        peak('unreachable', max(0, reach-a-b, abs(a-b)-reach))
        if baseline is None:
            baseline = residual
            start = (pos, target)
            phases += 1
        peak('slip', math.dist(baseline, residual))
        peak('wrist_travel', math.dist(start[0], pos))
        peak('reference_travel', math.dist(start[1], target))
        if 'wrist_axes' in f or 'goal_axes' in f:
            actual, desired = rotation(f['wrist_axes']), rotation(f['goal_axes'])
            trace = sum(dot(i, j) for i, j in zip(actual, desired))
            peak('angle_deg', math.degrees(math.acos(max(-1, min(1, (trace-1)/2)))))
            orient += 1
    require(orient in (0, holds), "Incomplete orientation channel")
    require(holds or stream.get('free_only') is True, "No held frame. Mark a free-only hand explicitly")
    require(not (holds and stream.get('free_only')), "Free-only stream contains contact")
    require(not holds or 'angle_deg' not in limits or orient, "Missing orientation for angle limit")
    failures = {key: peaks[key] for key, limit in limits.items()
                if key in peaks and peaks[key]['value'] > limit}
    return dict(frames=len(frames), held=holds, phases=phases, oriented=orient, peaks=peaks,
                violations=failures, passed=not failures)


def audit(doc):
    require(isinstance(doc.get('units'), str) and doc['units'].strip(), "Supply units")
    limits = doc['limits']
    require({'length_ratio', 'contact', 'slip'} <= set(limits)
            <= {'length_ratio', 'contact', 'slip', 'angle_deg'}, "Expected length_ratio, contact, slip and optional angle_deg")
    require(all(number(x) >= 0 for x in limits.values()), "Negative limit")
    result = {}
    for s in doc['streams']:
        k = s['id']
        require(isinstance(k, str) and k.strip() and k not in result, "Invalid or repeated stream")
        result[k] = audit_stream(s, limits)
    require(result and any(t['held'] for t in result.values()), "No grip data")
    return dict(units=doc['units'], limits=limits, streams=result,
                passed=all(t['passed'] for t in result.values()), scope="Supplied transforms only")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('samples', type=Path)
    parser.add_argument('-o', '--output', type=Path)
    args = parser.parse_args()
    try:
        doc = json.loads(args.samples.read_text(encoding='utf-8-sig'))
        result = audit(doc)
        blob = json.dumps(result, indent=2, allow_nan=False, ensure_ascii=False)
        if args.output:
            require(args.output.resolve() != args.samples.resolve(), "Output would overwrite input")
            args.output.write_text(blob + '\n', encoding='utf8')
        else:
            print(blob)
        return 0 if result['passed'] else 1
    except (OSError, ValueError, KeyError, TypeError, OverflowError, AttributeError) as e:
        print(f'Invalid audit input: {e}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
