"""Generate fixed-length third-person arm helpers and ModelDoc constraints.

This is a fragment generator. Insert the helper bones into the DMX before the
driven upper arm, preserve bind axes, and replace the listed constraints at
their original positions. See references/samples.md for the JSON convention.
"""
import argparse
import json
import math
from pathlib import Path
import sys

from grip_audit import number, rotation, vec, require, dot, shifted


ZERO = (0., 0., 0.)
IDENTITY = ((1., 0., 0.), (0., 1., 0.), (0., 0., 1.))


def valid_name(key):
    require(isinstance(key, str) and key and key.strip() == key and
            all(ord(c) >= 32 and c not in '"\\' for c in key), 'Invalid bone name')
    return key


def euler(mat):
    """Return pitch, yaw, roll in degrees for Rz(yaw) Ry(pitch) Rx(roll)."""
    a, b, c = rotation(mat)
    h = math.hypot(a[0], b[0])
    pitch = math.atan2(-c[0], h)
    if h < 1.e-8:
        yaw, roll = math.atan2(-a[1], b[1]), 0.
    else:
        yaw, roll = math.atan2(b[0], a[0]), math.atan2(c[1], c[2])
    return tuple(map(math.degrees, (pitch, yaw, roll)))


def fmt(v):
    return '['+', '.join(f'{x:.9f}' for x in vec(v))+']'


def slot(kind, key, offset=ZERO, axes=IDENTITY, weight='1.0'):
    return ('{ _class = "AnimConstraint'+kind+'" parent_bone = "'+valid_name(key)+'" weight = '+
            weight+' relative_origin = '+fmt(offset)+' relative_angles = '+fmt(euler(axes))+' }')


def node(kind, elements, attrs=''):
    return ('{ _class = "AnimConstraint'+kind+'" '+attrs+' children = [\n'+
            ',\n'.join(elements)+'\n] }')


def world_point(parent, offset):
    p = vec(parent['world'])
    axes = rotation(parent['axes'])
    return shifted(p, [dot(row, vec(offset)) for row in axes], 1.)


def check_bind(key, bone, parent):
    axes = rotation(bone['axes'])
    require(math.dist(world_point(parent, bone['t']), vec(bone['world'])) < .0002,
            'Inconsistent rest position: '+key)
    x, y, z, w = map(number, bone['q'])
    require(abs(math.hypot(x,y,z,w)-1) < 1.e-5, 'Expected unit xyzw quaternion: '+key)
    local = ((1-2*(y*y+z*z), 2*(x*y-z*w), 2*(x*z+y*w)),
             (2*(x*y+z*w), 1-2*(x*x+z*z), 2*(y*z-x*w)),
             (2*(x*z-y*w), 2*(y*z+x*w), 1-2*(x*x+y*y)))
    projected = [[dot(a,b) for b in zip(*local)] for a in rotation(parent['axes'])]
    require(max(math.dist(a,b) for a,b in zip(axes,projected)) < .0001,
            'Inconsistent rest axes: '+key)


def at_parent(key, parent, offset):
    return dict(parent=key, t=vec(offset), q=[0., 0., 0., 1.],
                world=world_point(parent, offset), axes=rotation(parent['axes']))


def guide(doc):
    bones = doc['bones']
    require(isinstance(bones, dict) and bool(bones), 'Missing bind transforms')
    require(doc.get('axis') == '+Y', 'Rebase the arms to local +Y before using this emitter')
    outputs = [valid_name(a[k]) for a in doc['arms'] for k in ('upper', 'lower', 'wrist')]
    require(outputs and len(set(outputs)) == len(outputs), 'Missing or repeated arm joints')
    helpers, solved = {}, {}
    reserved = {valid_name(k).casefold() for k in bones}
    require(len(reserved) == len(bones), 'Duplicate case-insensitive bone names')

    def external(key):
        key = valid_name(key)
        ancestor = key
        seen = set()
        while ancestor is not None:
            require(ancestor not in outputs and ancestor not in seen, 'Feedback through '+key)
            seen.add(ancestor)
            ancestor = bones[ancestor]['parent']
        return key

    def add(name, rest):
        valid_name(name)
        require(name.casefold() not in reserved, 'Helper name in use: '+name)
        reserved.add(name.casefold())
        helpers[name] = rest
        return name

    def slave(key):
        b = helpers[key] if key in helpers else bones[key]
        return slot('Slave', key, b['world'], b['axes'])

    def point(key, data):
        refs = [external(p['driver']) for p in data]
        weights = [number(p['weight']) for p in data]
        require(refs and len(set(refs)) == len(refs) and min(weights) > 0 and
                abs(math.fsum(weights)-1.) < 1.e-8, 'Bad point constraint')
        parts = [slot('BoneInput', k, p['t'], weight=f'{w:.9f}')
                 for p, k, w in zip(data, refs, weights)]
        return node('Point', [slave(key)]+parts)

    def orient(key, target, axes):
        return node('Orient', [slot('Slave', key), slot('BoneInput', external(target), ZERO, axes)])

    def aim(key, target, offset, up_bone, up, twist=0):
        up = vec(up)
        require(abs(math.hypot(*up)-1) < 1.e-5, 'Expected a unit up vector')
        require(abs(number(twist)) <= 180, 'Twist uses degrees')
        # A +Y roll preserves the segment direction. Encode a full ZYX triple.
        c, s = math.cos(math.radians(twist)), math.sin(math.radians(twist))
        angles = euler(((c, 0., s), (0., 1., 0.), (-s, 0., c)))
        options = 'aim_offset = '+fmt(angles)+' up_vector = '+fmt(up)+' up_type = 0'
        return node('Aim', [slave(key), slot('BoneInput', target, offset),
                            slot('BoneInput', external(up_bone), weight='0.0')], options)

    for arm in doc['arms']:
        u, l, w = (arm[k] for k in ('upper','lower','wrist'))
        upper, lower, wrist = (bones[key] for key in (u,l,w))
        external(upper['parent'])
        require(lower['parent'] == u and wrist['parent'] == l, 'Expected upper, lower, wrist hierarchy')
        for key in (u,l,w):
            b = bones[key]
            check_bind(key,b,bones[b['parent']])
        lengths = [math.hypot(*vec(b['t'])) for b in (lower, wrist)]
        require(all(n > 1.e-6 and math.dist(b['t'], (0.,n,0.)) < n*1.e-5
                    for b,n in zip((lower,wrist),lengths)), 'Expected positive +Y arm segments')
        steps = arm['iterations']
        require(type(steps) is int and 1 <= steps <= 64, 'Choose 1..64 projection iterations')
        base = valid_name(arm.get('prefix', u+'_guide'))
        ids = arm.get('names', {})
        before = len(helpers)
        up0, up1 = external(arm['upper_driver']), external(arm['lower_driver'])
        hand = external(arm['hand_driver'])
        uu, lu = arm['upper_up'], arm['lower_up']
        goal, local = hand, vec(arm['offset'])
        controls = []
        if 'inputs' in arm:
            goal = add(ids.get('goal',base+'_goal'), at_parent(hand, bones[hand], local))
            controls.append(point(goal, arm['inputs']))
            local = ZERO
        require(('pole' in arm) != ('seed_axes' in arm), 'Use exactly one elbow seed')
        if 'pole' in arm:
            pole = add(ids.get('pole',base+'_pole'), at_parent(up0, bones[up0], ZERO))
            controls.append(point(pole, arm['pole']))
        root = ids.get('upper',base+'_a_')
        back = ids.get('back',base+'_b_')
        current = add(root+'0', upper)
        if 'pole' in arm:
            controls.append(aim(current, pole, ZERO, up0, uu))
        else:
            controls.append(orient(current, up0, arm['seed_axes']))
        for i in range(steps):
            parent = bones[hand] if goal == hand else helpers[goal]
            rev = add(back+str(i), at_parent(goal, parent, local))
            controls.append(aim(rev, current, [0.,lengths[0],0.], up1, lu))
            current = add(root+str(i+1), upper) if i+1 < steps else u
            controls.append(aim(current, rev, [0.,lengths[1],0.], up0, uu,
                                arm.get('upper_twist_deg',0) if current == u else 0))
        solved[u] = dict(insert_before=u, helper_order=list(helpers)[before:], lengths=lengths,
                         replace={u:',\n'.join(controls),
                                  l:aim(l, goal, local, up1, lu, arm.get('lower_twist_deg',0)),
                                  w:orient(w, hand, arm['hand_axes'])})
    return dict(helpers=helpers, arms=solved, scope='DMX bind additions and ModelDoc fragments only')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest',type=Path)
    parser.add_argument('-o','--output', type=Path)
    args = parser.parse_args()
    try:
        result = guide(json.loads(args.manifest.read_text(encoding='utf-8-sig')))
        blob = json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2)
        if args.output:
            with args.output.open('x',encoding='utf8') as f:
                f.write(blob+'\n')
        else:
            print(blob)
        return 0
    except (KeyError, TypeError, ValueError, AttributeError, IndexError, OverflowError, OSError) as exc:
        print('Unsupported arm configuration:',exc,file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
