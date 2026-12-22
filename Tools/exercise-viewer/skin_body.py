"""Skin the exported body to the 56-bone runtime rig.

  OUT=out python3 skin_body.py        (numpy, scipy, scikit-image)

Reads $OUT/body_raw.npz (export_body.py) and writes $OUT/body.bin (gzip) and
$OUT/body.json. Each bone mesh follows one rig bone. Each muscle vertex blends
up to four, by distance to the actual bone surfaces, smoothed along the muscle.
A muscle may only follow bones its class attaches to: the hands hang beside the
thighs at rest, and the arms beside the ribs, so distance alone picks wrong.

It also grows the mannequin: a smooth, faceless shell around the muscles, in
separate pieces so an arm doesn't fuse to the ribs or the legs to each other.
"""
import gzip, json, os, re
import numpy as np
from scipy.sparse import coo_matrix, diags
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
VOX = .006
main = np.array([RIG[i] for i in W.argmax(1)])
limb = lambda names, s: np.isin(main, [f'{n}.{s}' for n in names])
ARM = ['shoulder', 'humerus', 'elbow', 'ulna', 'radius', 'roll1', 'roll2']; LEG = ['hip', 'femur', 'patella', 'tibia', 'foot']
bone_v = np.zeros(len(pos), bool)
for p in parts: bone_v[verts(p)] = p['layer'] == 'bone'
head = (main == 'head') & bone_v & (pos[:, 1] > 1.46)
# Pecs, lats and the cuff reach the arm but belong to the torso: in the arm piece
# they'd hang off it like a wing.
arm_v = np.zeros(len(pos), bool)
for p in parts: arm_v[verts(p)] = bool(re.search(r'deltoid|biceps brachii|triceps|brachialis|brachioradialis|Humerus|intermuscular septum of arm', p['name'], re.I))
arms = {s: limb(ARM, s) & (arm_v | (pos[:, 1] < 1.18)) & (abs(pos[:, 0]) > .1) for s in 'lr'}
wrist = {s: J_('LeftHand', '.' + s)[1] for s in 'lr'}
groups = {'head': head, 'torso': ~arm_v & ~(limb(ARM[1:] + ['hand'], 'l') | limb(ARM[1:] + ['hand'], 'r') | limb(['tibia', 'foot', 'patella'], 'l') | limb(['tibia', 'foot', 'patella'], 'r')) & (pos[:, 1] > .80) & (pos[:, 1] < 1.56) & (abs(pos[:, 0]) < .21)}
for s in 'lr':
    groups[f'arm.{s}'] = arms[s]; groups[f'leg.{s}'] = limb(LEG, s) & (pos[:, 1] < .97); groups[f'hand.{s}'] = limb(['hand', 'radius', 'roll2'], s) & (pos[:, 1] < wrist[s] + .05)
gtri = tri + np.repeat([p['v0'] for p in parts], [p['nt'] for p in parts])[:, None]; mids = pos[gtri].mean(1)
def ball(r): g = np.mgrid[-r:r + 1, -r:r + 1, -r:r + 1]; return (g ** 2).sum(0) <= r * r + .5
def shell(name, sel):
    pts = np.concatenate([pos[sel], mids[sel[gtri].all(1)]])
    lo = pts.min(0) - .06; n = np.ceil((pts.max(0) + .06 - lo) / VOX).astype(int); vol = np.zeros(n, bool)
    kind = name.split('.')[0]
    if kind == 'head':      # the convex hull has no eye sockets, nose or jaw line
        c = np.stack(np.meshgrid(*[np.arange(k) for k in n], indexing='ij'), -1).reshape(-1, 3) * VOX + lo
        vol = (Delaunay(pts[ConvexHull(pts).vertices]).find_simplex(c) >= 0).reshape(n); vol = ndi.binary_dilation(vol, ball(1)); sigma = 3
    else:
        vol[tuple(np.floor((pts - lo) / VOX).astype(int).T)] = True
        close = {'torso': 5, 'arm': 3, 'leg': 4, 'hand': 1}[kind]
        vol = ndi.binary_dilation(vol, ball(close)); vol = ndi.binary_fill_holes(vol)
        for ax in range(3):   # cavities open at a cut end: fill slice by slice
            if ax == 1: vol = np.stack([ndi.binary_fill_holes(vol[:, i]) for i in range(n[1])], 1)
        vol = ndi.binary_erosion(vol, ball(close - 1)) if close > 1 else vol
        sigma = {'torso': 2.4, 'arm': 1.6, 'leg': 1.9, 'hand': .8}[kind]
    v, f, _, _ = marching_cubes(np.pad(ndi.gaussian_filter(vol.astype(np.float32), sigma), 1), .45)
    v = (v - 1 + .5) * VOX + lo; f = f[:, ::-1]
    e = np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]]); adj = coo_matrix((np.ones(len(e) * 2), (np.r_[e[:, 0], e[:, 1]], np.r_[e[:, 1], e[:, 0]])), (len(v),) * 2).tocsr()
    adj.data[:] = 1; mix = diags(1 / np.maximum(np.asarray(adj.sum(1)).ravel(), 1)) @ adj
    for k in (.5, -.52) * 8: v = v + k * (mix @ v - v)          # Taubin: smooth without shrinking
    src = np.flatnonzero(sel); d, nn = cKDTree(pos[src]).query(v, 12); w = 1 / (d + .004) ** 2; w /= w.sum(1, keepdims=True)
    u = np.einsum('ij,ijk->ik', w, W[src[nn]])
    if kind == 'head': u[:] = 0; u[:, idx['head']] = 1
    for _ in range(90 if kind == 'torso' else 18): u = .4 * u + .6 * (mix @ u)
    return v, f, u
new = []
for name, sel in groups.items():
    v, f, u = shell(name, sel); print('shell', name, len(f), 'tris'); new.append((name, v, f, u))
for name, v, f, u in new:
    parts.append(dict(name=name, layer='shell', v0=len(pos), nv=len(v), t0=len(tri), nt=len(f)))
    pos = np.concatenate([pos, v]); tri = np.concatenate([tri, f]); W = np.concatenate([W, u.astype(np.float32)]); cav = np.concatenate([cav, np.zeros(len(v), np.int8)]); keep = np.r_[keep, np.ones(len(f), bool)]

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
        + top.astype(np.uint8).tobytes() + np.clip(wq, 0, 255).astype(np.uint8).tobytes() + cav.tobytes())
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
