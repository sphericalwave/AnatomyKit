"""Skin the exported body to the 56-bone runtime rig.

  OUT=out python3 skin_body.py        (numpy, scipy, scikit-image)

Reads $OUT/body_raw.npz (export_body.py) and writes $OUT/body.bin (gzip) and
$OUT/body.json. Each bone mesh follows one rig bone. Each muscle vertex blends
up to four, by distance to the actual bone surfaces, smoothed along the muscle.
A muscle may only follow bones its class attaches to: the hands hang beside the
thighs at rest, and the arms beside the ribs, so distance alone picks wrong.

It also grows the character: one smooth closed skin around the muscles, with
hair, shorts and shoes marked on it.
"""
import gzip, json, os, re
import numpy as np
from scipy.sparse import coo_matrix, diags
from scipy.sparse.csgraph import connected_components
from scipy import ndimage as ndi
from scipy.spatial import ConvexHull, Delaunay, cKDTree
from skimage.measure import marching_cubes

HERE = os.path.dirname(os.path.abspath(__file__))
RES = os.path.join(HERE, '../../Sources/AnatomyKit/Resources/')
OUT = os.environ.get('OUT', os.getcwd()).rstrip('/') + '/'
raw = np.load(OUT + 'body_raw.npz'); pos, tri, cav = raw['pos'].astype(float), raw['tri'], raw['cav']
meta = json.loads(str(raw['meta'])); parts, rest = meta['parts'], meta['rest']

SPINE = [f'L{i}' for i in range(5, 0, -1)] + [f'T{i}' for i in range(12, 0, -1)] + [f'C{i}' for i in range(7, 0, -1)]
LIMB = ['clavicle', 'scapula', 'humerus', 'ulna', 'radius', 'hand', 'femur', 'patella', 'tibia', 'foot']
# Helper bones without a mesh. Blending two bones that are far apart in angle
# shrinks the muscle between them, so each big joint gets a bone half way, and
# the forearm's roll is spread over two steps.
HALF = {'shoulder': ('humerus', None), 'elbow': ('ulna', 'humerus'), 'hip': ('femur', 'pelvis'), 'patella': ('tibia', 'femur')}
RIG = ['pelvis'] + SPINE + ['head'] + [f'{b}.{s}' for s in 'lr' for b in LIMB + ['shoulder', 'elbow', 'hip', 'roll1', 'roll2']]
idx = {b: i for i, b in enumerate(RIG)}
TORSO = ['pelvis'] + SPINE; RIBS = [f'T{i}' for i in range(12, 0, -1)]

def rig_of(z, x):
    """Z-Biomechanics rig bone -> runtime bone."""
    s = '.l' if x > 0 else '.r'
    if z in idx: return z
    m = re.match(r'Rib(\d+)', z)
    if m: return f'T{m.group(1)}'
    for pat, b in [(r'Sternum|costal|Costal', 'T5'), (r'Clavicle|Shoulder$', 'clavicle' + s), (r'Scapula', 'scapula' + s),
                   (r'^(Left|Right)Arm', 'humerus' + s), (r'Ulna', 'ulna' + s), (r'Radius', 'radius' + s),
                   (r'UpLeg|Femur', 'femur' + s), (r'Patella', 'patella' + s), (r'Tibia|Fibula|(Left|Right)Leg', 'tibia' + s),
                   (r'foot|Foot|Toe|Metatars|Calcan|Navicul|Cuboid|Cuneif|Talus', 'foot' + s),
                   (r'hand|Hand|Finger|Thumb|carpal|Metacarp|Phalan', 'hand' + s),
                   (r'Head|Mandible|Hyoid|cartilage|Eye|Jaw', 'head'), (r'Hip|Sacr|Coccy|Pelvi', 'pelvis')]:
        if re.search(pat, z): return b
    raise SystemExit(f'no runtime bone for {z}')

J_ = lambda name, s: np.array(rest[name if s == '.l' else name.replace('Left', 'Right')][:3])
verts = lambda p: slice(p['v0'], p['v0'] + p['nv'])
W = np.zeros((len(pos), len(RIG)), np.float32)
for p in parts:
    if p['layer'] == 'bone':
        p['x'] = pos[verts(p)][:, 0].mean(); p['bone'] = rig_of(p['rig'], p['x']); W[verts(p), idx[p['bone']]] = 1
trees = {}
for b in RIG:
    sel = [pos[verts(p)] for p in parts if p.get('bone') == b and not re.search('ostal|ternum', p['name'])]
    if sel: trees[b] = cKDTree(np.concatenate(sel))
print('rig bones without a mesh:', [b for b in RIG if b not in trees])

def allowed(name, c, s):
    """Rig bones a muscle can follow, from its name and where it sits."""
    L = lambda *b: [f'{x}{s}' for x in b]
    x, y = abs(c[0]), c[1]
    if re.search(r'deltoid|spinatus|teres|subscapularis|coracobrach', name, re.I) and y > 1.1: return L('clavicle', 'scapula', 'humerus')
    if re.search(r'pectoralis major|latissimus', name, re.I): return TORSO + L('clavicle', 'humerus')
    if re.search(r'trapezius|rhomboid|levator scap|serratus anterior|pectoralis minor|subclavius|omohyoid|clavipectoral', name, re.I): return SPINE + ['head'] + L('clavicle', 'scapula')
    if x > .17 and y > .55: return L('scapula', 'humerus', 'ulna', 'radius', 'hand')
    if re.search(r'psoas|iliacus', name, re.I): return ['pelvis'] + [f'L{i}' for i in range(1, 6)] + ['T12'] + L('femur')
    if re.search(r'glut|piriformis|obturator|gemell|quadratus femoris', name, re.I): return ['pelvis'] + L('femur')
    if y < .86 and x > .02: return ['pelvis'] + L('femur', 'patella', 'tibia', 'foot')
    if y > 1.38: return ['head'] + SPINE[-11:] + L('clavicle')
    return TORSO + ['head']

# The flat tendons of the obliques and transversus run over the rectus and
# would hide it, so those triangles are left out.
rectus = cKDTree(np.concatenate([pos[verts(p)] for p in parts if p['name'].startswith('Rectus abdominis')]))
keep = np.ones(len(tri), bool)
for p in parts:
    if re.search(r'abdominal oblique|Transversus abdominis', p['name']):
        t = slice(p['t0'], p['t0'] + p['nt']); mid = pos[tri[t] + p['v0']].mean(1)
        keep[t] = ~((rectus.query(mid)[0] < .012) & (mid[:, 2] > 0))

for p in parts:
    if p['layer'] == 'bone' and not re.search('ostal|ternum', p['name']): continue
    v = pos[verts(p)]; c = v.mean(0)
    s = '.l' if c[0] > 0 else '.r'
    rib = p['layer'] == 'bone'
    A = [b for b in (RIBS if rib else allowed(p['name'], c, s)) if b in trees]
    d = np.stack([trees[b].query(v)[0] for b in A], 1)
    w = 1 / (d + .012) ** 3; w /= w.sum(1, keepdims=True)
    # Smooth along the mesh. Seams split a muscle into shells, so weld first.
    _, inv = np.unique(np.round(v * 2000), axis=0, return_inverse=True); inv = inv.ravel(); n = inv.max() + 1
    t = inv[tri[p['t0']:p['t0'] + p['nt']]]; e = np.concatenate([t[:, [0, 1]], t[:, [1, 2]], t[:, [2, 0]]]); e = np.concatenate([e, e[:, ::-1]])
    adj = coo_matrix((np.ones(len(e)), (e[:, 0], e[:, 1])), (n, n)).tocsr(); adj.data[:] = 1
    mix = diags(1 / np.maximum(adj.sum(1).A1 if hasattr(adj.sum(1), 'A1') else np.asarray(adj.sum(1)).ravel(), 1)) @ adj
    u = np.zeros((n, len(A))); np.add.at(u, inv, w); u /= u.sum(1, keepdims=True)
    for _ in range(14): u = .4 * u + .6 * (mix @ u)
    u /= u.sum(1, keepdims=True) + 1e-12
    full = np.zeros((p['nv'], len(RIG))); full[:, [idx[b] for b in A]] = u[inv]
    if not rib:
        col = lambda b: full[:, idx[b + s]]
        ulna, hand = J_('LeftForeArm', s), J_('LeftHand', s); ax = hand - ulna
        roll = np.clip(((v - ulna) @ ax) / (ax @ ax), 0, 1) * 3          # 0 at the elbow, 3 at the wrist
        fore = col('ulna') + col('radius')
        for k, b in enumerate(['ulna', 'roll1', 'roll2', 'radius']): full[:, idx[b + s]] = fore * np.clip(1 - abs(roll - k), 0, None)
        for half, (far, near) in HALF.items():
            f = col(far).copy()
            trunk = [idx[t] for t in TORSO + ['head', 'clavicle' + s, 'scapula' + s]]
            n = full[:, trunk].sum(1) if near is None else full[:, idx['pelvis']].copy() if near == 'pelvis' else col(near).copy()
            m = np.minimum(f, n)                                        # overlap goes to the half-way bone
            if near is None: full[:, trunk] *= ((n - m) / np.maximum(n, 1e-9))[:, None]
            else: full[:, idx['pelvis' if near == 'pelvis' else near + s]] -= m
            full[:, idx[far + s]] = f - m; full[:, idx[half + s]] += 2 * m
    W[verts(p)] = full

# ------------------------------------------------------------------ mannequin
# One closed skin, grown with the arms held out and the legs apart so they don't
# fuse to the body, then carried back to the rest pose by its own weights.
VOX = .006
at = lambda b, s: J_({'arm': 'LeftArm', 'leg': 'LeftUpLeg'}[b], '.' + s)
def turn(joint, deg):
    a = np.radians(deg); M = np.eye(4); M[:2, :2] = [[np.cos(a), -np.sin(a)], [np.sin(a), np.cos(a)]]; M[:3, 3] = joint - M[:3, :3] @ joint; return M
STANCE = np.stack([np.eye(4)] * len(RIG))
for s, m in (('l', 1), ('r', -1)):
    for b in ['humerus', 'elbow', 'ulna', 'radius', 'roll1', 'roll2', 'hand']: STANCE[idx[f'{b}.{s}']] = turn(at('arm', s), 55 * m)
    STANCE[idx[f'shoulder.{s}']] = turn(at('arm', s), 27.5 * m)
    for b in ['femur', 'patella', 'tibia', 'foot']: STANCE[idx[f'{b}.{s}']] = turn(at('leg', s), 12 * m)
    STANCE[idx[f'hip.{s}']] = turn(at('leg', s), 6 * m)
def carry(v, w, inverse=False):
    M = np.einsum('ij,jkl->ikl', w / w.sum(1, keepdims=True), STANCE); M = np.linalg.inv(M) if inverse else M
    return np.einsum('ikl,il->ik', M[:, :3, :3], v) + M[:, :3, 3]
def ball(r): g = np.mgrid[-r:r + 1, -r:r + 1, -r:r + 1]; return (g ** 2).sum(0) <= r * r + .5

wide = carry(pos, W); gtri = tri + np.repeat([p['v0'] for p in parts], [p['nt'] for p in parts])[:, None]
face = (W[:, idx['head']] > .5) | (pos[:, 1] > 1.55)            # jaw and face muscles would flare the neck
gt = gtri[~face[gtri].any(1)]; pts = np.concatenate([wide[~face], wide[gt].mean(1)] + [(wide[gt[:, a]] + wide[gt[:, b]]) / 2 for a, b in ((0, 1), (1, 2), (2, 0))])
lo = wide.min(0) - .08; n = np.ceil((wide.max(0) + .08 - lo) / VOX).astype(int); vol = np.zeros(n, bool)
vol[tuple(np.floor((pts - lo) / VOX).astype(int).T)] = True
vol = ndi.binary_erosion(ndi.binary_fill_holes(ndi.binary_dilation(vol, ball(4))), ball(3))
# The head is the hull of the skull: no eye sockets, nose or jaw line.
skull = np.zeros(len(pos), bool)
for p in parts: skull[verts(p)] = p['layer'] == 'bone' and p.get('bone') == 'head'
hull = wide[skull & (pos[:, 1] > 1.49)]
c = np.stack(np.meshgrid(*[np.arange(k) for k in n], indexing='ij'), -1).reshape(-1, 3) * VOX + lo; near = (c > hull.min(0)).all(1) & (c < hull.max(0)).all(1)
inside = (((c - [0, 1.572, .018]) / [.066, .076, .080]) ** 2).sum(1) < 1       # rounder jaw
inside[near] = Delaunay(hull[ConvexHull(hull).vertices]).find_simplex(c[near]) >= 0
soft = ndi.gaussian_filter(vol.astype(np.float32), 2.2); hs = ndi.gaussian_filter(ndi.binary_dilation(inside.reshape(n), ball(1)).astype(np.float32), 3.2)
v, f, _, _ = marching_cubes(ndi.gaussian_filter(np.maximum(soft, hs), 1), .45)
v = (v + .5) * VOX + lo; f = f[:, ::-1]
e = np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]]); adj = coo_matrix((np.ones(len(e) * 2), (np.r_[e[:, 0], e[:, 1]], np.r_[e[:, 1], e[:, 0]])), (len(v),) * 2).tocsr()
_, lab = connected_components(adj); big = np.bincount(lab).argmax(); f = f[lab[f[:, 0]] == big]         # drop inner bubbles
adj.data[:] = 1; mix = diags(1 / np.maximum(np.asarray(adj.sum(1)).ravel(), 1)) @ adj
for k in (.5, -.52) * 14: v = v + k * (mix @ v - v)             # Taubin: smooth without shrinking
d, nn = cKDTree(wide).query(v, 16); w = 1 / (d + .006) ** 2; w /= w.sum(1, keepdims=True)
u = np.einsum('ij,ijk->ik', w, W[nn])
for _ in range(40): u = .4 * u + .6 * (mix @ u)
def normals(v):
    m = np.zeros_like(v); fn = np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]])
    for k in range(3): np.add.at(m, f[:, k], fn)
    return m / (np.linalg.norm(m, axis=1, keepdims=True) + 1e-12)
open_v, back = v, np.linalg.inv(np.einsum('ij,jkl->ikl', u / u.sum(1, keepdims=True), STANCE)); v = carry(v, u, True)
ramp = lambda d: np.clip(d / .012, -1, 1)
arm = u[:, [idx[f'{b}.{s}'] for s in 'lr' for b in ['shoulder', 'humerus', 'elbow', 'ulna', 'radius', 'roll1', 'roll2', 'hand']]].sum(1)
# What each point wears, kept in the crease channel: 64 and up hair, -64 and down shorts or shoes.
hair = np.where(v[:, 1] > 1.5, ramp(v[:, 1] - (1.607 + .62 * v[:, 2] + .22 * v[:, 0] + .006 * np.sin(v[:, 0] * 110))), -1)
cloth = np.maximum(np.where(arm < .3, ramp(np.minimum(v[:, 1] - .60, .985 - v[:, 1])), -1), ramp(.085 + .12 * np.clip(-v[:, 2], 0, .1) - v[:, 1]))
# Normals too come from the open pose: at rest the armpit is folded shut.
grow = normals(open_v) * (.017 * np.clip(hair * .5 + .5, 0, 1) + .006 * np.clip(cloth * .5 + .5, 0, 1))[:, None]
v = v + np.einsum('ikl,il->ik', back[:, :3, :3], grow); nrm = np.einsum('ikl,il->ik', back[:, :3, :3], normals(open_v + grow))
nrm /= np.linalg.norm(nrm, axis=1, keepdims=True)
wear = np.where(hair > -1, 64 + 63 * hair, np.where(cloth > -1, -64 - 63 * cloth, 0)).round().astype(np.int8)
hand = u[:, [idx['hand.l'], idx['hand.r']]].sum(1); where = np.where(v[f].mean(1)[:, 1] > 1.5, 0, np.where(hand[f].mean(1) > .5, 1, 2))
v0 = len(pos)
for k, name in enumerate(['head', 'hand', 'body']):            # same points, so no seam between them
    parts.append(dict(name=name, layer='shell', v0=v0, nv=len(v), t0=len(tri), nt=int((where == k).sum()))); tri = np.concatenate([tri, f[where == k]])
print('skin', len(f), 'tris'); pos = np.concatenate([pos, v]); W = np.concatenate([W, u.astype(np.float32)]); cav = np.concatenate([cav, wear]); keep = np.r_[keep, np.ones(len(f), bool)]

top = np.argsort(-W, 1)[:, :4]; wv = np.take_along_axis(W, top, 1); wv /= wv.sum(1, keepdims=True)
wq = np.round(wv * 255).astype(int); wq[:, 0] += 255 - wq.sum(1)

# ------------------------------------------------------------------ names
struct = {m: cid for cid, ms in json.load(open(RES + 'meshes-zanatomy.json'))['meshes'].items() for m in ms}
out = []; kept = np.r_[0, np.cumsum(keep)]
for p in parts:
    x = pos[verts(p)][:, 0]; b = re.sub(r'\.(l|r)$', '', p['name'])
    side = p['name'][-1] if re.search(r'\.(l|r)$', p['name']) else ('' if abs(x.mean()) < .01 else 'l' if x.mean() > 0 else 'r')
    out.append([struct.get(b, '') if p['layer'] != 'bone' else '', b, side, 'bmts'['bone muscle tissue shell'.split().index(p['layer'])], int(kept[p['t0']]), int(kept[p['t0'] + p['nt']] - kept[p['t0']])])
tri = (tri + np.repeat([p['v0'] for p in parts], [p['nt'] for p in parts])[:, None])[keep]
lo, hi = pos.min(0), pos.max(0)
blob = (np.round((pos - lo) / (hi - lo) * 65535).astype('<u2').tobytes() + tri.astype('<u4').tobytes()
        + top.astype(np.uint8).tobytes() + np.clip(wq, 0, 255).astype(np.uint8).tobytes() + cav.tobytes()
        + np.round(nrm * 127).astype(np.int8).tobytes())          # skin only: its points come last
open(OUT + 'body.bin', 'wb').write(gzip.compress(blob, 9))

# Joint centres, from the rig's rest pose.
J = {'pelvis': 'Hips', 'head': 'Head', **{b: b for b in SPINE}}
for s, S in (('l', 'Left'), ('r', 'Right')):
    J |= {f'clavicle.{s}': S + 'Shoulder', f'scapula.{s}': f'Scapula.{s}', f'humerus.{s}': S + 'Arm', f'ulna.{s}': S + 'ForeArm', f'radius.{s}': f'Radius.{s}',
          f'hand.{s}': S + 'Hand', f'femur.{s}': S + 'UpLeg', f'tibia.{s}': S + 'Leg', f'foot.{s}': S + 'Foot', f'toe.{s}': S + 'ToeBase'}
joints = {k: [round(x, 4) for x in rest[v][:3]] for k, v in J.items()}
json.dump(dict(verts=len(pos), tris=len(tri), lo=lo.tolist(), hi=hi.tolist(), rig=RIG, joints=joints, parts=out), open(OUT + 'body.json', 'w'))
print('bounds', lo.round(3), hi.round(3)); print({k: joints[k] for k in ['humerus.l', 'ulna.l', 'hand.l', 'femur.l', 'tibia.l', 'foot.l']})
print('body.bin', os.path.getsize(OUT + 'body.bin') // 1024, 'KB; line structures', len({p[0] for p in out if p[0]}))
