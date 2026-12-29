"""Emit ModelDoc fragments for independent, fixed-length ClothChain v2 paths.

Prepare the skeleton, local joint offsets and the unweighted tip first. Angles
use a scalar reach approximation. Full directional cones cannot be inferred.
Use --phys to compare a fresh VRF PHYS dump with the same input.
"""
import argparse
import json
import math
from pathlib import Path
import sys

from cloth_read import analyze, finite, require


def name(s):
    require(isinstance(s, str) and s.strip() and all(ord(c) >= 32 for c in s), "Bad joint or shape name")
    return s


def positive(x, label):
    require(finite(x) and x > 0, "Expected positive " + label)
    return x


def bounded(x, label, lo=0, hi=1):
    require(finite(x) and lo <= x <= hi, "Out of range " + label)
    return x


def gains(freq, zeta, reference):
    """Discrete pole fit, with a declared time base independent of the game's tick rate."""
    w = 2 * math.pi * positive(freq, 'frequency') / positive(reference, 'reference rate')
    require(0 < w < math.pi and finite(zeta) and 0 < zeta <= 1, "Bad frequency or damping ratio")
    radius = math.exp(-zeta * w)
    force = 1 - 2*radius*math.cos(w*math.sqrt(1-zeta*zeta)) + radius*radius
    velocity = 1-radius*radius
    require(.000101 < force < velocity < .9999, "Outside the supported return curve")
    strength = force**(1/3)
    damping = math.sqrt(force)*(velocity-force)/(2*math.sqrt(1-velocity))
    return strength, damping, force, velocity


def layers(mask, prefix):
    require(type(mask) is int and 0 <= mask < 16, "Expected four-bit layer mask")
    return {prefix+str(i): bool(mask & (1 << i)) for i in range(4)}


def encode(x):
    if isinstance(x, (bool,str)):
        return json.dumps(x, ensure_ascii=False)
    if isinstance(x, list):
        require(len(x)==3 and all(finite(a) for a in x), "Expected three finite coordinates")
        return '[' + ', '.join(encode(a) for a in x) + ']'
    require(finite(x), "Nonfinite field")
    return f'{x:.8f}'


def obj(data):
    return '{ ' + ' '.join(f'{k} = {encode(v)}' for k, v in data.items()) + ' }'


def guards(doc, joints):
    seen = set()
    parts, expected = [], []
    for g in doc.get('guards', []):
        kind = g['kind']
        require(kind in ('sphere','capsule'), "Only sphere and capsule guards are supported")
        key, parent = name(g['name']), name(g['parent'])
        require(key not in seen and parent not in joints, "Repeated guard or non-rigid parent")
        seen.add(key)
        layer = layers(g['mask'], 'cloth_collision_layer')
        require(g['mask'] != 0, "Inactive guard")
        data = dict(_class='ClothShape'+kind.title(), name=key, parent_bone=parent,
                    is_cloth_collider=True, **layer)
        pts = g['points']
        require(len(pts) == (2 if kind == 'capsule' else 1), "Wrong guard point count")
        for point in pts:
            require(len(point) == 4 and all(finite(t) for t in point), "Expected local x,y,z,radius")
            positive(point[-1], 'guard radius')
        if kind == 'capsule':
            require(math.dist(pts[0][:3], pts[1][:3]) > 1e-7, "Use a sphere for a collapsed capsule")
            data.update(point0=pts[0][:3], point1=pts[1][:3], radius0=pts[0][3], radius1=pts[1][3])
        else:
            data.update(center=pts[0][:3], radius=pts[0][3])
        parts.append(obj(data))
        expected.append(dict(kind=kind, parent=parent, mask=g['mask'], points=pts))
    return parts, expected


def build(doc):
    reference = doc['reference_hz']
    require(isinstance(doc['chains'],list) and doc['chains'], "Missing chains")
    nodes, roots, rods, paths = set(), [], {}, []
    for chain in doc['chains']:
        root = name(chain['root'])
        require(root not in nodes and chain['links'], "Reused root or empty path")
        roots.append(root)
        nodes.add(root)
        parent, reach, rows = root, 0., []
        for i, link in enumerate(chain['links']):
            key = name(link['child'])
            require(key not in nodes, "Duplicate joint. Split branches at distinct anchors")
            nodes.add(key)
            length = positive(link['length'], 'rest length')
            mass = positive(link['mass'], 'mass')
            radius = bounded(link['radius'], 'radius', 0, math.inf)
            gravity = bounded(link['gravity_z'], 'gravity', -1, 1)
            angle = link.get('angle_degrees')
            limited = angle is not None
            angle = bounded(angle if limited else 180, 'cone', 1e-6, 180)
            reach += 2*length*math.sin(math.radians(angle)*.5)
            strength, damping, force, velocity = gains(link['frequency_hz'], link['zeta'], reference)
            mask = link['mask']
            fields = dict(joint_name=key, joint_parent=parent, simulate=True, allow_rotation=True,
                          lock_translation=True, twist_relax=1., stretch_spring=1.,
                          goal_strength=strength, goal_damping=damping,
                          stray_radius=reach if limited else 0., stray_radius_stretchiness=0.,
                          mass=mass, drag=bounded(link['drag'],'drag'), collision_radius=radius,
                          gravity_z=gravity, local_force=bounded(link['local_force'],'local force'),
                          local_rotation=0., motion_bias=0., stiff_hinge=.93 if limited else 0.,
                          stiff_hinge_angle=angle, **layers(mask, 'collision_layer_'),
                          bend_spring=0., torsion_spring=0.)
            if not i:
                rows.append(obj(dict(fields, joint_name=root, joint_parent='', simulate=False,
                                     collision_radius=0., stray_radius=0.)))
            rows.append(obj(fields))
            rods[key] = dict(parent=parent, length=length, radius=radius, inv_mass=1/mass, mask=mask,
                             force=force, velocity=velocity, gravity=360*gravity,
                             limit=reach if limited else None, has_bend=bool(limited and i))
            parent=key
        paths.append('{ _class = "ClothChain" name = '+encode('chain_'+root)+
                     ' root_bone = '+encode(root)+' chain = { version = 2 selection = [] joints = [\n'+
                     ',\n'.join(rows)+'\n] } }')
    geom, shapes = guards(doc,nodes)
    params = ('{ _class = "ClothParams" explicit_masses = true default_exp_air_drag = 0.12 '
              'default_vel_air_drag = 0.0 extra_iterations = 2 extra_goal_iterations = 1 }')
    parts = [params, '{ _class = "ClothNodeList" children = [\n'+',\n'.join(paths)+'\n] }']
    if geom:
        parts.append('{ _class = "ClothShapeList" children = [\n'+',\n'.join(geom)+'\n] }')
    return ',\n'.join(parts)+'\n', dict(roots=roots, rods=rods, guards=shapes)


def verify(expected, text, tol=5e-5):
    data = analyze(text,True)
    require(set(data['roots']) == set(expected['roots']), "Root mismatch")
    require(data['rods'].keys() == expected['rods'].keys(), "Different set of simulated nodes")
    for key, e in expected['rods'].items():
        actual=data['rods'][key]
        for attr, value in e.items():
            if attr == 'has_bend':
                good = (actual['bend'] is not None) == value
            elif attr in ('parent','mask') or value is None:
                good = actual[attr] == value
            else:
                good = actual[attr] is not None and abs(actual[attr]-value) <= tol
            require(good, key+' '+attr+' mismatch')
    pending = list(data['guards'])
    for e in expected['guards']:
        choices = [(max(abs(x-y) for a, b in zip(g['points'], e['points']) for x,y in zip(a,b)), i)
                   for i, g in enumerate(pending) if all(g[k] == e[k] for k in ('kind','parent','mask'))]
        require(choices and min(choices)[0] <= tol, "Missing or displaced guard on "+e['parent'])
        pending.pop(min(choices)[1])
    require(not pending, "Unexpected extra guard")
    return dict(chains=len(data['roots']), links=len(data['rods']), guards=len(data['guards']),
                scope='Compiled scalar PHYS only')


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('manifest',type=Path)
    ap.add_argument('-o','--output',type=Path)
    ap.add_argument('--phys',type=Path)
    args=ap.parse_args()
    try:
        blob, ref=build(json.loads(args.manifest.read_text(encoding='utf-8-sig')))
        if args.phys:
            print(json.dumps(verify(ref, args.phys.read_text(encoding='utf-8-sig'))))
        if args.output:
            with args.output.open('x', encoding='utf8') as f:
                f.write(blob)
        elif not args.phys:
            print(blob,end='')
        return 0
    except (ValueError, KeyError, TypeError, AttributeError, IndexError, OverflowError, OSError) as e:
        print('Invalid or unsupported chain:',e,file=sys.stderr)
        return 1


if __name__=='__main__':
    raise SystemExit(main())
