"""Write clips.json: the movement library for the exercise viewer.

  OUT=out python3 build_clips.py        (standard library only)

Each entry is a RigKit RigClip (`clip`, loads in the app as is) plus what the
viewer needs: bioMechanic movement tags to colour by, side, line to open on,
props, camera and which part stays put.

Rotations are RigKit's: character-frame degrees from the T-pose, Rx·Ry·Rz,
+X the figure's left, +Y up, +Z forward, children inside their parent. Arms can
instead be given as two directions in the chest's frame (`arm`), written for
the left side and mirrored.
"""
import json, math, os

OUT = os.environ.get('OUT', os.getcwd()).rstrip('/') + '/'
KEYS = {'hips': 'Hips', 'spine': 'Spine', 'spine1': 'Spine1', 'spine2': 'Spine2', 'neck': 'Neck',
        **{f'{s}{b}': f'{S}{B}' for s, S in (('l', 'Left'), ('r', 'Right')) for b, B in
           (('Sh', 'Shoulder'), ('Arm', 'Arm'), ('Fore', 'ForeArm'), ('Hand', 'Hand'), ('Up', 'UpLeg'), ('Leg', 'Leg'), ('Foot', 'Foot'))}}

def mul(a, b):
    x, y, z, w = a; X, Y, Z, W = b
    return [w*X + x*W + y*Z - z*Y, w*Y - x*Z + y*W + z*X, w*Z + x*Y - y*X + z*W, w*W - x*X - y*Y - z*Z]
def q(rx=0, ry=0, rz=0):
    ax = lambda d, i: [math.sin(math.radians(d) / 2) if k == i else 0 for k in range(3)] + [math.cos(math.radians(d) / 2)]
    return mul(mul(ax(rx, 0), ax(ry, 1)), ax(rz, 2))
def rot(a, v):
    p = mul(mul(a, [*v, 0]), [-a[0], -a[1], -a[2], a[3]]); return p[:3]
def arc(a, b):
    n = lambda v: [c / math.hypot(*v) for c in v]; a, b = n(a), n(b); d = sum(x*y for x, y in zip(a, b))
    if d < -.9999: return [0, 0, 1, 0]
    c = [a[1]*b[2] - a[2]*b[1], a[2]*b[0] - a[0]*b[2], a[0]*b[1] - a[1]*b[0], 1 + d]; m = math.hypot(*c)
    return [x / m for x in c]

def arm(upper, fore, sides='lr'):
    """Point the upper arm and forearm; written for the left, mirrored right."""
    out = {}
    for s in sides:
        m = 1 if s == 'l' else -1; X = [m, 0, 0]
        a = arc(X, [m * upper[0], *upper[1:]]); inv = [-a[0], -a[1], -a[2], a[3]]
        out[s + 'Arm'] = a; out[s + 'Fore'] = arc(X, rot(inv, [m * fore[0], *fore[1:]]))
    return out
def both(b, rx=0, ry=0, rz=0): return {'l' + b: q(rx, ry, rz), 'r' + b: q(rx, -ry, -rz)}
def one(b, rx=0, ry=0, rz=0): return {b: q(rx, ry, rz)}
def trunk(spine, upper=(0, 0, 0), neck=(0, 0, 0)): return {'spine': q(*spine), 'spine1': q(*upper), 'spine2': q(*upper), 'neck': q(*neck)}

entries = []
def add(id, name, group, poses, train, assist=(), seconds=1.6, **kw):
    """poses: [(t, pose)] or (start, end)."""
    if not isinstance(poses[0], tuple): poses = [(0, poses[0]), (1, poses[1])]
    keys = {k for _, p in poses for k in p}
    frames = [{'t': t, 'r': {'mixamorig:' + KEYS[k]: [round(c, 4) for c in p.get(k, [0, 0, 0, 1])] for k in sorted(keys)}} for t, p in poses]
    entries.append(dict(id=id, name=name, group=group, train=list(train), assist=list(assist), **kw,
                        clip=dict(id=id, name=name, keyframes=frames, loop='pingPong', durationSeconds=seconds)))

HANG = arm((.12, -1, 0), (.06, -1, .12))
HEAD = arm((.93, .22, -.25), (-.86, .5, .12))       # hands behind the head
DOWN = both('Arm', rz=-90)

# ------------------------------------------------------------------ exercises
E = 'Exercises'
lean = one('hips', rz=42)
add('side-bend-45', '45° side bend (hyper bench)', E,
    [{**lean, **trunk((0, 0, 20), (0, 0, 9), (0, 0, 6)), **HEAD}, {**lean, **trunk((0, 0, -16), (0, 0, -7), (0, 0, -4)), **HEAD}],
    ['lumbar.lateralFlex', 'thoracic.lateralFlex'], side='l', line='lateral', view=[8, 4], props=[dict(k='hyper', under=[-1, 0, 0])])
add('back-extension-45', '45° back extension', E,
    [{**one('hips', rx=118), **both('Up', rx=-75), **trunk((14, 0, 0), (8, 0, 0)), **arm((.35, -.55, .75), (-.75, .35, .55))},
     {**one('hips', rx=46), **trunk((-4, 0, 0), (-3, 0, 0)), **arm((.35, -.55, .75), (-.75, .35, .55))}],
    ['hip.extend', 'lumbar.extend'], ['thoracic.extend'], line='superficial_back', view=[118, 8], props=[dict(k='hyper', under=[0, 0, 1])])
RACK = arm((.62, -.75, -.3), (.22, .95, .12))
add('back-squat', 'Back squat', E,
    [(0, {**RACK, **both('Up', rz=9), **both('Foot', rz=-9)}),
     (1, {**RACK, **one('hips', rx=32), **trunk((4, 0, 0), (0, 0, 0), (-14, 0, 0)), **both('Up', rx=-118, rz=20), **both('Leg', rx=112, rz=-6), **both('Foot', rx=-26, rz=-8)})],
    ['knee.extend', 'hip.extend'], ['lumbar.extend'], line='superficial_front', view=[38, 6], props=[dict(k='barbell', at='back')])
add('romanian-deadlift', 'Romanian deadlift', E,
    [{**HANG, **both('Leg', rx=6), **both('Up', rx=-3), **both('Foot', rx=-3)},
     {**one('hips', rx=74), **trunk((3, 0, 0), (2, 0, 0), (-12, 0, 0)), **arm((.12, -.2, 1), (.05, -.2, 1)), **both('Up', rx=-88), **both('Leg', rx=22), **both('Foot', rx=-8)}],
    ['hip.extend'], ['lumbar.extend', 'knee.flex'], line='superficial_back', view=[70, 5], props=[dict(k='barbell', at='hands')])
add('split-squat', 'Split squat', E,
    [{**HANG, 'lUp': q(-28, 0, 0), 'lLeg': q(14), 'lFoot': q(14), 'rUp': q(24), 'rLeg': q(14), 'rFoot': q(-4)},
     {**HANG, 'lUp': q(-88, 0, 0), 'lLeg': q(92), 'lFoot': q(-4), 'rUp': q(14), 'rLeg': q(78), 'rFoot': q(-10)}],
    ['knee.extend', 'hip.extend'], ['hip.abduct'], side='l', line='lateral', view=[50, 5], plant='left', props=[dict(k='dumbbell', hand='lr')])
add('hip-thrust', 'Hip thrust', E,
    [{**one('hips', rx=-58), **trunk((8, 0, 0), (4, 0, 0), (30, 0, 0)), **arm((.35, -.8, .3), (.0, -.75, .5)), **both('Up', rx=-38), **both('Leg', rx=101), **both('Foot', rx=-5)},
     {**one('hips', rx=-92), **trunk((0, 0, 0), (2, 0, 0), (34, 0, 0)), **arm((.35, -.9, .2), (.0, -.9, .35)), **both('Up', rx=2), **both('Leg', rx=88), **both('Foot', rx=2)}],
    ['hip.extend'], ['knee.extend'], line='back_functional', view=[78, 6], props=[dict(k='barbell', at='pelvis'), dict(k='bench')])
add('pull-up', 'Pull-up', E,
    [{**arm((.42, .9, .05), (.1, 1, .05)), **both('Leg', rx=12), **both('Up', rx=-4)},
     {**arm((.72, -.66, .1), (.1, 1, .12)), **trunk((-3, 0, 0), (-6, 0, 0), (-8, 0, 0)), **both('Leg', rx=12), **both('Up', rx=-4)}],
    ['gh.adduct', 'elbow.flex'], ['scapula.depress', 'scapula.downwardRotate'], line='superficial_front_arm', view=[158, 0], plant='hands', grip=165, props=[dict(k='bar')])
add('push-up', 'Push-up', E,
    [{**one('hips', rx=66), **arm((.32, .02, 1), (.0, .02, 1)), **trunk((0, 0, 0), (0, 0, 0), (-18, 0, 0)), **both('Foot', rx=8)},
     {**one('hips', rx=84), **arm((.78, -.45, -.18), (.1, .08, 1)), **trunk((0, 0, 0), (0, 0, 0), (-18, 0, 0)), **both('Foot', rx=-4)}],
    ['gh.horizontalAdduct', 'elbow.extend'], ['scapula.protract', 'lumbar.flex'], line='superficial_front_arm', view=[62, 12], plant='prone', grip=165)
add('overhead-press', 'Overhead press', E,
    [arm((.55, -.8, .3), (-.02, 1, .1)),
     {**arm((.3, .95, -.02), (.0, 1, .0)), **trunk((-2, 0, 0))}],
    ['gh.abduct', 'elbow.extend'], ['scapula.upwardRotate', 'gh.flex'], line='deep_back_arm', view=[24, 4], grip=165, props=[dict(k='barbell', at='hands')])
add('lateral-raise', 'Dumbbell lateral raise', E,
    [{**arm((.14, -1, .06), (.14, -1, .16))}, {**arm((.97, -.06, .25), (.96, -.06, .38))}],
    ['gh.abduct'], ['scapula.upwardRotate'], line='superficial_back_arm', view=[24, 5], grip=150, props=[dict(k='dumbbell', hand='lr')])
add('biceps-curl', 'Dumbbell curl', E,
    [{**arm((.1, -1, 0), (.14, -1, .1))}, {**arm((.1, -1, .12), (.0, .82, .6))}],
    ['elbow.flex'], ['wrist.flex'], line='deep_front_arm', view=[38, 5], grip=8, props=[dict(k='dumbbell', hand='lr')])
add('hanging-leg-raise', 'Hanging leg raise', E,
    [{**arm((.4, .92, .05), (.08, 1, .05)), **both('Up', rx=4), **both('Leg', rx=6)},
     {**arm((.4, .9, .25), (.08, 1, .3)), **one('hips', rx=-28), **trunk((22, 0, 0), (10, 0, 0)), **both('Up', rx=-88), **both('Leg', rx=6), **both('Foot', rx=20)}],
    ['hip.flex', 'lumbar.flex'], ['thoracic.flex'], line='superficial_front', view=[58, 4], plant='hands', grip=165, props=[dict(k='bar')])
add('jefferson-curl', 'Jefferson curl', E,
    [{**HANG}, {**one('hips', rx=62), **trunk((42, 0, 0), (24, 0, 0), (30, 0, 0)), **arm((.12, .82, .57), (.05, .82, .57)), **both('Up', rx=-66), **both('Leg', rx=2), **both('Foot', rx=2)}],
    ['lumbar.extend', 'thoracic.extend', 'hip.extend'], ['cervical.extend'], line='superficial_back', view=[78, 5], seconds=2.4, props=[dict(k='barbell', at='hands')])
add('calf-raise', 'Standing calf raise', E, [{**HANG, **both('Foot', rx=-2)}, {**HANG, **both('Foot', rx=38)}],
    ['ankle.plantarflex'], ['subtalar.invert'], line='superficial_back', view=[150, 4], plant='toes', seconds=1.1)

# ------------------------------------------------------------------ single movements
# The same two-pose demos as bioMechanic's Movement+Demo.swift, one per tag.
FWD = both('Arm', ry=-90); FFWD = both('Fore', ry=-90); THUMB = both('Hand', rx=-90); KNEE = one('lLeg', rx=90)
up = lambda **a: {'spine1': q(**a), 'spine2': q(**a)}
FRONT, SIDE, BACK, TOP = [20, 5], [70, 5], [160, 5], [20, 55]
def mv(tag, joint, label, a, b, view, **kw):
    add('m-' + tag.replace('.', '-').lower(), f'{joint}: {label}', 'Single movements', [a, b], [tag], seconds=1.4, view=view, **kw)
D = DOWN; L = dict(side='l'); LP = dict(side='l', plant='right')
mv('cervical.flex', 'Neck', 'flexion', D, {**D, 'neck': q(40)}, SIDE)
mv('cervical.extend', 'Neck', 'extension', D, {**D, 'neck': q(-45)}, SIDE)
mv('cervical.lateralFlex', 'Neck', 'lateral flexion', D, {**D, 'neck': q(0, 0, -35)}, FRONT, **L)
mv('cervical.rotate', 'Neck', 'rotation', D, {**D, 'neck': q(0, 70)}, FRONT)
mv('thoracic.flex', 'Mid back', 'flexion', D, {**D, **up(rx=22)}, SIDE)
mv('thoracic.extend', 'Mid back', 'extension', D, {**D, **up(rx=-14)}, [120, 5])
mv('thoracic.lateralFlex', 'Mid back', 'lateral flexion', D, {**D, **up(rz=-16)}, FRONT, **L)
mv('thoracic.rotate', 'Mid back', 'rotation', D, {**D, **up(ry=28)}, FRONT)
mv('lumbar.flex', 'Low back', 'flexion', D, {**D, 'spine': q(30)}, SIDE)
mv('lumbar.extend', 'Low back', 'extension', D, {**D, 'spine': q(-20)}, [120, 5])
mv('lumbar.lateralFlex', 'Low back', 'lateral flexion', D, {**D, 'spine': q(0, 0, -18)}, FRONT, **L)
mv('lumbar.rotate', 'Low back', 'rotation', D, {**D, 'spine': q(0, 14)}, FRONT)
mv('scapula.elevate', 'Shoulder blade', 'elevation', D, {**both('Sh', rz=20), **both('Arm', rz=-110)}, BACK)
mv('scapula.depress', 'Shoulder blade', 'depression', D, {**both('Sh', rz=-10), **both('Arm', rz=-80)}, BACK)
mv('scapula.protract', 'Shoulder blade', 'protraction', FWD, {**FWD, **both('Sh', ry=-20)}, [40, 30])
mv('scapula.retract', 'Shoulder blade', 'retraction', FWD, {**FWD, **both('Sh', ry=20)}, BACK)
mv('scapula.upwardRotate', 'Shoulder blade', 'upward rotation', D, both('Arm', rz=70), BACK)
mv('scapula.downwardRotate', 'Shoulder blade', 'downward rotation', both('Arm', rz=70), D, BACK)
mv('gh.flex', 'Shoulder', 'flexion', D, both('Arm', rx=-150, rz=-90), SIDE)
mv('gh.extend', 'Shoulder', 'extension', D, both('Arm', rx=45, rz=-90), [120, 5])
mv('gh.abduct', 'Shoulder', 'abduction', D, both('Arm', rz=70), FRONT)
mv('gh.adduct', 'Shoulder', 'adduction', {}, D, FRONT)
mv('gh.externalRotate', 'Shoulder', 'external rotation', FFWD, {**FFWD, **both('Arm', rx=-80)}, BACK)
mv('gh.internalRotate', 'Shoulder', 'internal rotation', FFWD, {**FFWD, **both('Arm', rx=60)}, FRONT)
mv('gh.horizontalAbduct', 'Shoulder', 'horizontal abduction', FWD, both('Arm', ry=15), BACK)
mv('gh.horizontalAdduct', 'Shoulder', 'horizontal adduction', {}, both('Arm', ry=-100), FRONT)
mv('elbow.flex', 'Elbow', 'flexion', D, {**D, **both('Fore', ry=-140)}, [40, 5], grip=8)
mv('elbow.extend', 'Elbow', 'extension', {**D, **both('Fore', ry=-140)}, D, [140, 5], grip=80)
mv('forearm.pronate', 'Forearm', 'pronation', THUMB, both('Hand', rx=20), [30, 20])
mv('forearm.supinate', 'Forearm', 'supination', {}, THUMB, [30, 20])
mv('wrist.flex', 'Wrist', 'flexion', {}, both('Hand', rz=-60), FRONT)
mv('wrist.extend', 'Wrist', 'extension', {}, both('Hand', rz=50), FRONT)
mv('wrist.radialDeviate', 'Wrist', 'radial deviation', {}, both('Hand', ry=-25), TOP)
mv('wrist.ulnarDeviate', 'Wrist', 'ulnar deviation', {}, both('Hand', ry=35), TOP)
mv('hip.flex', 'Hip', 'flexion', D, {**D, 'lUp': q(-80), 'lLeg': q(80)}, [45, 5], **LP)
mv('hip.extend', 'Hip', 'extension', D, {**D, 'lUp': q(30)}, [120, 5], **LP)
mv('hip.abduct', 'Hip', 'abduction', D, {**D, 'lUp': q(0, 0, 35)}, [35, 5], **LP)
mv('hip.adduct', 'Hip', 'adduction', D, {**D, 'lUp': q(-15, 0, -15)}, FRONT, **LP)
mv('hip.internalRotate', 'Hip', 'internal rotation', {**D, **KNEE}, {**D, **KNEE, 'lUp': q(0, -35)}, BACK, **LP)
mv('hip.externalRotate', 'Hip', 'external rotation', {**D, **KNEE}, {**D, **KNEE, 'lUp': q(0, 35)}, BACK, **LP)
mv('knee.flex', 'Knee', 'flexion', D, {**D, 'lLeg': q(110)}, [130, 5], **LP)
mv('knee.extend', 'Knee', 'extension', {**D, 'lLeg': q(110)}, D, [45, 5], **LP)
mv('knee.internalRotate', 'Knee', 'internal rotation', {**D, **KNEE}, {**D, 'lLeg': q(90, -30)}, BACK, **LP)
mv('knee.externalRotate', 'Knee', 'external rotation', {**D, **KNEE}, {**D, 'lLeg': q(90, 30)}, BACK, **LP)
mv('ankle.dorsiflex', 'Ankle', 'dorsiflexion', D, {**D, **both('Foot', rx=-25)}, [40, 5])
mv('ankle.plantarflex', 'Ankle', 'plantarflexion', D, {**D, **both('Foot', rx=35)}, [130, 5])
mv('subtalar.invert', 'Foot', 'inversion', D, {**D, **both('Foot', rz=-25)}, FRONT)
mv('subtalar.evert', 'Foot', 'eversion', D, {**D, **both('Foot', rz=15)}, FRONT)

os.makedirs(OUT, exist_ok=True)
json.dump(entries, open(OUT + 'clips.json', 'w'), separators=(',', ':'))
print(len(entries), 'clips,', sum(e['group'] == E for e in entries), 'exercises')
