"""Export the Z-Anatomy body once, for the clip-driven exercise viewer.

  ZANATOMY_BLEND=Z-Anatomy/Startup.blend OUT=out \
    blender -b Z-Biomechanics/Startup.blend --python export_body.py

Writes $OUT/body_raw.npz: every bone, muscle and line tissue as decimated
triangles in the viewer frame (metres, +Y up, +Z forward, +X the body's left),
with its name, layer, rig bone and baked crease values, plus the rest position
of every rig bone. skin_body.py turns that into the viewer's files. Exercises
don't need Blender: the viewer poses the body from a RigKit clip.
"""
import bpy, json, os, re
import numpy as np
from mathutils import Matrix

HERE = os.path.dirname(os.path.abspath(__file__))
RES = os.path.join(HERE, '../../Sources/AnatomyKit/Resources/')
OUT = os.environ.get('OUT', os.getcwd()).rstrip('/') + '/'
BONE_RATIO, MUSCLE_RATIO = 0.2, 0.22

arm = next(o for o in bpy.data.objects if o.type == 'ARMATURE' and o.data.name == 'Armature')
for pb in arm.pose.bones: pb.matrix_basis = Matrix.Identity(4)
bpy.context.view_layer.update()

in_catalog = {m for ms in json.load(open(RES + 'meshes-zanatomy.json'))['meshes'].values() for m in ms}
# Sheets wrapped around muscles hide them and tear at the joints; keep only
# the ones the myofascial lines run through.
SHEET = re.compile(r'fascia|aponeurosis|retinacul|bursa|tendon sheath|septum|ligament|linea alba', re.I)
base = lambda n: re.sub(r'\.(l|r)$', '', n)

def crease(P, N, edges):
    """How far each vertex's neighbours rise above its tangent plane:
    positive in grooves (darken), negative on ridges (lighten)."""
    a, b = edges.T
    d = P[b] - P[a]; d /= np.linalg.norm(d, axis=1, keepdims=True) + 1e-9
    acc = np.zeros(len(P)); cnt = np.zeros(len(P))
    np.add.at(acc, a, (N[a] * d).sum(1)); np.add.at(acc, b, -(N[b] * d).sum(1))
    np.add.at(cnt, a, 1); np.add.at(cnt, b, 1)
    return np.clip(acc / np.maximum(cnt, 1) * 300, -127, 127).astype(np.int8)

parts, pos, tri, cav = [], [], [], []
def add(o, layer, ratio, dg_of, rig=''):
    ev = o.evaluated_get(dg_of); me = ev.to_mesh(); me.calc_loop_triangles()
    nv, nt = len(me.vertices), len(me.loop_triangles)
    if nt:
        P = np.empty(nv * 3); me.vertices.foreach_get('co', P); P = P.reshape(-1, 3)
        N = np.empty(nv * 3); me.vertices.foreach_get('normal', N); N = N.reshape(-1, 3)
        T = np.empty(nt * 3, int); me.loop_triangles.foreach_get('vertices', T); T = T.reshape(-1, 3)
        Ed = np.empty(len(me.edges) * 2, int); me.edges.foreach_get('vertices', Ed)
        W = np.array(o.matrix_world); P = P @ W[:3, :3].T + W[:3, 3]
        N = N @ np.linalg.inv(W[:3, :3]); N /= np.linalg.norm(N, axis=1, keepdims=True) + 1e-9
        if np.linalg.det(W[:3, :3]) < 0: T = T[:, ::-1]   # mirrored object
        parts.append(dict(name=o.name, layer=layer, rig=rig, v0=sum(map(len, pos)), nv=nv, t0=sum(map(len, tri)), nt=nt))
        pos.append(np.c_[P[:, 0], P[:, 2], -P[:, 1]]); tri.append(T); cav.append(crease(P, N, Ed.reshape(-1, 2)))
    ev.to_mesh_clear()

def decimate(objs, ratio, layer_of_view):
    for o in objs: o.modifiers.new('dec', 'DECIMATE').ratio = ratio
    layer_of_view.update(); return layer_of_view.depsgraph

bones = [o for o in bpy.data.objects if o.type == 'MESH' and o.parent == arm and o.parent_type == 'BONE' and len(o.data.polygons)]
dg = decimate(bones, BONE_RATIO, bpy.context.view_layer)
for o in bones: add(o, 'bone', BONE_RATIO, dg, o.parent_bone)

with bpy.data.libraries.load(os.environ['ZANATOMY_BLEND'], link=False) as (src, dst):
    dst.collections = [c for c in src.collections if c in ('Superficial muscles', 'Muscles', 'Fascia')]
soft = {}
for c in dst.collections:
    for o in c.all_objects:
        if o.type != 'MESH' or not len(o.data.polygons): continue
        if base(o.name) in in_catalog or (c.name != 'Fascia' and not SHEET.search(o.name)): soft.setdefault(o.name, o)
missing = in_catalog - {base(n) for n in soft}
if missing:   # line tissues that live in other collections (ligaments)
    want = [n + s for n in missing for s in ('', '.l', '.r')]
    with bpy.data.libraries.load(os.environ['ZANATOMY_BLEND'], link=False) as (src, dst2):
        dst2.objects = [n for n in src.objects if n in want]
    for o in dst2.objects:
        if o and o.type == 'MESH' and len(o.data.polygons): soft[o.name] = o
# A scene of their own, so the rig's drivers aren't re-evaluated.
scene = bpy.data.scenes.new('soft')
for o in soft.values(): scene.collection.objects.link(o)
dg = decimate(soft.values(), MUSCLE_RATIO, scene.view_layers[0])
for n, o in sorted(soft.items()): add(o, 'tissue' if SHEET.search(n) or 'tendon' in n.lower() else 'muscle', MUSCLE_RATIO, dg)

C = lambda v: [v.x, v.z, -v.y]
rest = {b.name: C(arm.matrix_world @ b.head) + C(arm.matrix_world @ b.tail) for b in arm.pose.bones}
np.savez_compressed(OUT + 'body_raw.npz', pos=np.concatenate(pos).astype(np.float32), tri=np.concatenate(tri).astype(np.int32),
                    cav=np.concatenate(cav), meta=json.dumps(dict(parts=parts, rest=rest)))
print('BODY', len(parts), 'parts', sum(map(len, pos)), 'verts', sum(map(len, tri)), 'tris; no mesh for', sorted(in_catalog - {base(n) for n in soft}))
