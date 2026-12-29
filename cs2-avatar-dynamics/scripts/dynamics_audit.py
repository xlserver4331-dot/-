#!/usr/bin/env python3
"""Fit sampled PhysBone controls and check an independently exported manifest.

    python dynamics_audit.py example -o samples.json
    python dynamics_audit.py fit samples.json -o suggested.json
    python dynamics_audit.py audit samples.json export.json --phys phys.txt
    python -B -m unittest discover -s . -p test_dynamics_audit.py

Use UTF-8 JSON. The input has scale (Source units per metre) and segments.
Each segment names a source bone, optional target (defaults to bone), length_m,
contact_mask and params. Run "example" for a complete synthetic input.
Supply per-joint samples in params, or add t in [0,1] and curves mapping
control names to unweighted [time,value,inSlope,outSlope] multiplier keys.
Never apply curves twice. For labelled modes use the numeric inputs below.

  integrationType 0 = simplified (spring), 1 = advanced (spring is momentum)
  immobileType 0 = all motion, 1 = world motion
  limitType 0 = disabled, 1 = cone (maxAngleX in degrees)
  gravity in [-1,1], radius in metres, other continuous inputs in [0,1]

The fit result documents the required export fields. Optional parent is the
dynamic parent target or null for a root. Optional point0/point1 are local
Source vectors after any axis adjustment. Optional shape_records are named
ClothShapeSphere or ClothShapeCapsule objects with parent, layer, a, radius
and, for capsules, b. Coordinates and radii here are local Source units.

Pass the actual exporter output to audit. Passing suggested.json checks only
the calculation. --phys additionally reads one textual KV3 jiggle system.
The audit stops at the first mismatch. Unsupported inputs fail explicitly.
No operation opens a game, changes a model or tests runtime contact quality.
"""
import argparse
import json
import math
import re
import sys
from pathlib import Path


def require(condition, message):
    if not condition:
        raise ValueError(message)


def number(x, key, low=-math.inf, high=math.inf):
    require(type(x) in (float, int) and math.isfinite(x) and low <= x <= high,
            f"Invalid {key}: {x!r}")
    return x


def integer(x, key, maximum=0xffffffff):
    require(type(x) is int and 0 <= x <= maximum, f"Invalid {key}: {x!r}")
    return x


def name(value, key):
    require(isinstance(value, str) and value.strip() and value == value.strip(),
            f"Missing or invalid {key}")
    return value


def vector(x, key, size=3):
    require(isinstance(x, list) and len(x) == size, f"Invalid {key} vector")
    return [number(v, key) for v in x]


def indexed(rows, key):
    require(isinstance(rows, list) and rows, "Expected a nonempty segments array")
    result = {}
    for row in rows:
        require(isinstance(row, dict), "Expected segment object")
        label = name(row.get(key), key)
        require(label not in result, f"Duplicate {key}: {label}")
        result[label] = row
    return result


def multiplier(keys, t):
    """Cubic Hermite interpolation with clamped ends and unweighted tangents."""
    require(isinstance(keys, list), "Expected curve key array")
    if not keys:
        return 1.0
    keys = [vector(k, "curve key", 4) for k in keys]
    pairs = list(zip(keys, keys[1:]))
    require(all(a[0] < b[0] for a, b in pairs), "Curve times must increase")
    if t <= keys[0][0]:
        return keys[0][1]
    for a, b in pairs:
        if t <= b[0]:
            span = b[0] - a[0]
            u = (t - a[0]) / span
            return ((1-u)**2 * ((1+2*u)*a[1] + u*span*a[3])
                    + u*u * ((3-2*u)*b[1] + (u-1)*span*b[2]))
    return keys[-1][1]


def sample(row):
    """Only fit fixed-length segments with disabled or circular cone limits."""
    p = dict(row["params"])
    curves = row.get("curves", {})
    for key, keys in curves.items():
        require(key in ("pull", "spring", "stiffness", "gravity", "gravityFalloff",
                        "immobile", "radius", "maxAngleX"), f"Unsupported curve {key}")
        p[key] = number(p[key], key) * multiplier(keys, number(row["t"], "t", 0, 1))
    for key in ("integrationType", "immobileType", "limitType"):
        integer(p[key], key, 1)
    for key in ("pull", "spring", "immobile", "gravityFalloff"):
        number(p[key], key, 0, 1)
    if p["integrationType"]:
        number(p["stiffness"], "stiffness", 0, 1)
    if p["limitType"]:
        number(p["maxAngleX"], "maxAngleX", 0, 180)
    number(p["gravity"], "gravity", -1, 1)
    number(p["radius"], "radius", 0)
    for key in ("maxStretch", "maxSquish", "stretchMotion"):
        require(number(p.get(key, 0), key) == 0, f"Unsupported variable length ({key})")
    return p


def coefficients(p, length):
    """Heuristic response bands. These constants are tunable, not engine units."""
    pull = math.sqrt(p["pull"])
    if p["integrationType"]:
        frequency = (.97 + 2.76*pull) * (1 + .27*p["stiffness"])
        ratio = .83 - .62*p["spring"] + .10*p["stiffness"]
    else:
        frequency = .91 + 2.60*pull
        ratio = .88 - .65*p["spring"]
    local = p["immobile"] if p["immobileType"] == 0 else 0
    world = p["immobile"] - local
    omega = 2 * math.pi * frequency * (1 + .14*local)
    ratio += .08*local + .018*world
    rest = p["gravity"] * (1-p["gravityFalloff"]) if pull > 0 else 0
    mass = .15 + .205*math.sqrt(length/.08) + .085*math.sqrt(p["radius"]/.03)
    mass *= (1 + .80*rest) * (1 - .14*local - .035*world)
    return dict(stiffness=omega**2, damping=2*ratio*omega, mass=mass)


def fit(samples):
    scale = number(samples["scale"], "scale", 0)
    require(scale > 0, "Scale must be positive")
    result = {"scale": scale, "segments": [],
              "method": "Fixed-length spring approximation. Gravity falloff evaluated at rest."}
    for bone, row in indexed(samples["segments"], "bone").items():
        length = number(row["length_m"], bone + " length_m", 0)
        require(length > 0, f"{bone}: zero length")
        p = sample(row)
        limited = bool(p["limitType"])
        segment = dict(source=bone, target=row.get("target", bone), length=length*scale,
                       radius=p["radius"]*scale, contact_mask=integer(row["contact_mask"], "mask"),
                       has_angle_constraint=limited, allow_flex_length=False,
                       angle=p["maxAngleX"] if limited else 180., **coefficients(p, length))
        for key in ("point0", "point1"):
            if key in row:
                segment[key] = vector(row[key], key)
        if "parent" in row:
            segment["parent"] = row["parent"]
        result["segments"].append(segment)
    targets = indexed(result["segments"], "target")
    check_parents(targets)
    if "shape_records" in samples:
        shape_values(samples["shape_records"])
        result["shape_records"] = samples["shape_records"]
    return result


def check_parents(targets):
    done = set()
    for target in targets:
        chain = set()
        while target is not None and target not in done:
            require(target in targets, f"Unknown dynamic parent {target}")
            require(target not in chain, f"Cyclic dynamic parent at {target}")
            chain.add(target)
            target = targets[target].get("parent")
        done.update(chain)


SPHERE = "ClothShapeSphere"
CAPSULE = "ClothShapeCapsule"


def shape_values(records):
    """Represent each guard as (parent, type, layer, local endpoints with radii)."""
    require(isinstance(records, list), "Expected shape_records array")
    values = []
    for r in records:
        kind = r["kind"]
        require(kind in (SPHERE, CAPSULE), f"Unsupported shape {kind}")
        pos = []
        for i, key in enumerate(("a", "b") if kind == CAPSULE else ("a",)):
            pos.extend(vector(r[key], key))
            pos.append(number(r.get(f"radius{i}", r.get("radius")), "guard radius", 0))
        values.append((name(r["parent"], "guard parent"), kind, integer(r["layer"], "layer"), pos))
    return values


def match_shapes(expected, actual, tolerance):
    """One-to-one match even with multiple guards on the same bone and layer."""
    pending = list(actual)
    require(len(expected) == len(pending), "Guard count mismatch")
    for parent, kind, layer, coords in expected:
        options = [(max(abs(a-b) for a, b in zip(coords, r[3])), i)
                   for i, r in enumerate(pending) if r[:3] == (parent, kind, layer)]
        require(options and min(options)[0] <= tolerance, f"Guard mismatch: {parent} {kind} {layer}")
        pending.pop(min(options)[1])


# Parse only the plain-text KV3 fields used by the audit. Quoted names can
# contain brackets. Refuse multiple systems rather than mixing their arrays.
TOKEN = re.compile(r'"(?:\\.|[^"\\])*"|//[^\n]*|/\*.*?\*/|[\[\]{}]', re.S)


def group(text, start):
    stack = []
    for token in TOKEN.finditer(text, start):
        v = token.group()
        if v in ("[", "{"):
            stack.append("]" if v == "[" else "}")
        elif v in ("]", "}"):
            require(stack and stack.pop() == v, "Unbalanced PHYS data")
            if not stack:
                return text[start:token.end()]
    raise ValueError("Incomplete PHYS group")


def offset(text, key):
    hits = list(re.finditer(r"\b" + re.escape(key) + r"\s*=\s*", text))
    require(len(hits) == 1, f"Expected one {key} field, found {len(hits)}")
    return hits[0].end()


def field(text, key):
    start = offset(text, key)
    if text[start:start+1] == "[":
        raw = group(text, start)
        return json.loads(re.sub(r",\s*\]", "]", raw))
    m = re.match(r"[^\s,}\]]+", text[start:])
    require(m is not None, f"Missing PHYS value {key}")
    return json.loads(m.group())


def objects(text, key):
    start = offset(text, key)
    require(text[start:start+1] == "[", f"Expected array {key}")
    data = group(text, start)[1:-1]
    i = 0
    while i < len(data):
        if data[i].isspace() or data[i] == ",":
            i += 1
            continue
        require(data[i] == "{", f"Expected object in {key}")
        obj = group(data, i)
        yield obj
        i += len(obj)


def compiled_shapes(text, names, static):
    values = []
    for key, kind in (("m_TaperedCapsuleRigids", CAPSULE), ("m_SphereRigids", SPHERE)):
        for shape in objects(text, key):
            node = integer(field(shape, "nNode"), "guard node", static-1)
            layer = integer(field(shape, "nCollisionMask"), "guard layer")
            points = field(shape, "vSphere")
            if kind == CAPSULE:
                require(len(points) == 2, "Expected two capsule endpoints")
                coords = vector(points[0], "a", 4) + vector(points[1], "b", 4)
            else:
                coords = vector(points, "sphere", 4)
            values.append((names[node], kind, layer, coords))
    return values


def check_phys(text, exported, check, tolerance):
    text = TOKEN.sub(lambda m: " " if m.group().startswith("/") else m.group(), text)
    names = field(text, "m_CtrlName")
    count = integer(field(text, "m_nNodeCount"), "node count")
    static = integer(field(text, "m_nStaticNodes"), "static node count", count)
    require(isinstance(names, list) and all(name(n, "controller") for n in names)
            and len(names) == len(set(names)) == count, "Invalid controller names or count")
    targets = indexed(exported["segments"], "target")
    nodes = list(objects(text, "m_JiggleBones"))
    ordered = []
    roots = masked = parents = points = 0
    for obj in nodes:
        node = integer(field(obj, "m_nNode"), "dynamic node", count-1)
        target = names[node]
        require(node >= static and target in targets and target not in ordered,
                f"Unexpected or duplicate PHYS target {target}")
        s = targets[target]
        i = field(obj, "m_nJiggleParent")
        if i in (-1, 0xffffffff):
            parent = None
            roots += 1
        else:
            parent = ordered[integer(i, "jiggle parent", len(ordered)-1)]
        if "parent" in s:
            require(parent == s["parent"], f"{target} PHYS parent mismatch")
            parents += 1
        ordered.append(target)
        flags = integer(field(obj, "m_nFlags"), "flags")
        require(flags & 0x20, f"{target} length constraint disabled")
        require(bool(flags & 0x10) == s["has_angle_constraint"] and not flags & 0x0c,
                f"{target} PHYS angle constraint mismatch")
        mask = integer(field(obj, "m_nCollisionMask"), "collision mask")
        require(mask == s["contact_mask"], f"{target} PHYS mask mismatch")
        for src, dest in (("Length", "length"), ("TipMass", "mass"),
                          ("YawStiffness", "stiffness"), ("PitchStiffness", "stiffness"),
                          ("YawDamping", "damping"), ("PitchDamping", "damping")):
            check(target, src, field(obj, "m_fl"+src), s[dest])
        if s["has_angle_constraint"]:
            check(target, "angle radians", field(obj, "m_flAngleLimit"), math.radians(s["angle"]))
        if mask:
            masked += 1
            for j in (0, 1):
                check(target, f"radius{j}", field(obj, f"m_flRadius{j}"), s["radius"])
        for j in (0, 1):
            if f"point{j}" in s:
                check(target, f"point{j}", field(obj, f"m_vPoint{j}"), s[f"point{j}"])
                points += 1
    require(set(ordered) == set(targets), "Missing PHYS targets")
    guards = None
    if "shape_records" in exported:
        shapes = compiled_shapes(text, names, static)
        match_shapes(shape_values(exported["shape_records"]), shapes, tolerance)
        guards = len(shapes)
    return dict(jiggles=len(nodes), roots=roots, verified_parent_links=parents,
                verified_local_points=points, verified_guards=guards,
                verified_radius_pairs=masked, inactive_radius_pairs_skipped=len(nodes)-masked)


def audit(samples, exported, phys=None, tolerance=2e-5):
    number(tolerance, "tolerance", 0)
    expected = fit(samples)
    errors = {}

    def check(target, key, actual, wanted):
        if isinstance(wanted, list):
            diff = max(abs(a-b) for a, b in zip(vector(actual, key), wanted))
        else:
            diff = abs(number(actual, key)-wanted)
        require(diff <= tolerance, f"{target} {key}: got {actual}, expected {wanted}")
        errors[key] = max(errors.get(key, 0), diff)

    check("export", "scale", exported["scale"], expected["scale"])
    rows = indexed(exported["segments"], "source")
    check_parents(indexed(exported["segments"], "target"))
    require(set(rows) == {s["source"] for s in expected["segments"]}, "Source names differ")
    limited = 0
    for s in expected["segments"]:
        row = rows[s["source"]]
        target = s["target"]
        for k in ("target", "contact_mask", "allow_flex_length", "has_angle_constraint", "parent"):
            if k in s:
                require(k in row and type(row[k]) is type(s[k]) and row[k] == s[k],
                        f"{target} export {k} mismatch")
        for k in ("length", "radius", "stiffness", "damping", "mass", "point0", "point1"):
            if k in s:
                check(target, k, row[k], s[k])
        if s["has_angle_constraint"]:
            check(target, "angle", row["angle"], s["angle"])
            limited += 1
    if "shape_records" in expected:
        match_shapes(shape_values(expected["shape_records"]),
                     shape_values(exported["shape_records"]), tolerance)
    compiled = check_phys(phys, exported, check, tolerance) if phys is not None else None
    return dict(status="PASS_EXPORT_AND_PHYS" if compiled else "PASS_EXPORT_ONLY",
                segments=len(rows), limited=limited, unlimited=len(rows)-limited,
                tolerance=tolerance, max_abs_errors=errors, compiled=compiled,
                runtime_verified=False)


def example():
    p = dict(integrationType=0, immobileType=1, pull=.2, spring=.4, immobile=.2,
             gravity=.1, gravityFalloff=.5, radius=.01, limitType=1, maxAngleX=25)
    return dict(scale=40, segments=[
        dict(bone="strand_a", target="joint_a", parent=None, length_m=.08,
             contact_mask=1, point0=[0, 0, 0], point1=[0, 3.2, 0], params=p),
        dict(bone="strand_b", target="joint_b", parent="joint_a", length_m=.06,
             contact_mask=0, params=dict(p, integrationType=1, stiffness=.3, limitType=0)),
    ])


def read_json(path):
    def unique(pairs):
        result = dict(pairs)
        require(len(result) == len(pairs), "Duplicate JSON key")
        return result
    return json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=unique)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="action", required=True)
    for action in ("example", "fit", "audit"):
        sub = commands.add_parser(action)
        if action != "example":
            sub.add_argument("samples", type=Path)
        if action == "audit":
            sub.add_argument("export", type=Path)
            sub.add_argument("--phys", type=Path, help="Decoded plain-text KV3 PHYS")
            sub.add_argument("--tolerance", default=2e-5, type=float)
        sub.add_argument("-o", "--output", type=Path, help="Write JSON instead of stdout")
    args = parser.parse_args(argv)
    try:
        if args.output:
            for key in ("samples", "export", "phys"):
                path = getattr(args, key, None)
                require(not path or path.resolve() != args.output.resolve(), "Output would overwrite input")
        if args.action == "example":
            result = example()
        elif args.action == "fit":
            result = fit(read_json(args.samples))
        else:
            text = args.phys.read_text(encoding="utf-8-sig") if args.phys else None
            result = audit(read_json(args.samples), read_json(args.export), text, args.tolerance)
        data = json.dumps(result, indent=2, allow_nan=False)
        if args.output:
            args.output.write_text(data+"\n", encoding="utf-8")
        else:
            print(data)
        return 0
    except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError) as exc:
        print(json.dumps({"status": "FAIL", "error": str(exc)}), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
