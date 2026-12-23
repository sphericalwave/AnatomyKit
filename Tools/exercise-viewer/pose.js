// Poses the 56-bone anatomical rig from a RigKit RigClip. Clip rotations are
// character-frame deltas from the T-pose, children inside their parents; the
// anatomy rests with arms hanging, palms forward. Needs THREE.
function makePoser(body) {
  const V = (x, y, z) => new THREE.Vector3(x, y, z), Q = () => new THREE.Quaternion(), I = Q();
  const J = Object.fromEntries(Object.entries(body.joints).map(([k, v]) => [k, V(...v)]));
  const spine = body.rig.filter(b => /^[LTC]\d/.test(b));          // L5 … L1, T12 … T1, C7 … C1
  const region = { spine: spine.filter(b => b[0] === "L"), spine1: spine.slice(5, 11), spine2: spine.slice(11, 17), neck: [...spine.slice(17), "head"] };
  const arc = (a, b) => Q().setFromUnitVectors(a.clone().normalize(), b.clone().normalize());
  const about = (axis, deg) => Q().setFromAxisAngle(axis, deg * Math.PI / 180);
  const smooth = (a, b, x) => { x = Math.min(1, Math.max(0, (x - a) / (b - a))); return x * x * (3 - 2 * x); };
  const deg = r => r * 180 / Math.PI;

  // Rest geometry per side.
  const side = {};
  for (const [s, m] of [["l", 1], ["r", -1]]) {
    const X = V(m, 0, 0), ru = J["ulna." + s].clone().sub(J["humerus." + s]).normalize(), rf = J["hand." + s].clone().sub(J["ulna." + s]).normalize();
    const cArm = arc(ru, X), cFore = arc(rf.clone().applyQuaternion(cArm), X).multiply(cArm), cHand = about(V(1, 0, 0), 90).multiply(cFore);
    const ant = V(0, 0, 1).addScaledVector(ru, -ru.z).normalize();   // the way the elbow folds
    side[s] = { m, X, ru, rf, cArm, cFore, cHand, ant, hinge: rf.clone().cross(V(0, 0, 1)).normalize(), M0: new THREE.Matrix4().makeBasis(ru, ant, ru.clone().cross(ant)) };
  }

  /** Clip rotations at u (0…1), slerped between keyframes. */
  function sample(clip, u) {
    const k = clip.keyframes; let i = 0; while (i < k.length - 2 && u > k[i + 1].t) i++;
    const a = k[i], b = k[i + 1] || a, f = b.t > a.t ? Math.min(1, Math.max(0, (u - a.t) / (b.t - a.t))) : 0, out = {};
    for (const n of new Set([...Object.keys(a.r), ...Object.keys(b.r)])) {
      out[n.split(":")[1]] = Q().fromArray(a.r[n] || [0, 0, 0, 1]).slerp(Q().fromArray(b.r[n] || [0, 0, 0, 1]), f);
    }
    return out;
  }

  /** Returns { bone: {q, p} }: rotation from rest, and where the bone's joint is. */
  function pose(clip, u, opt = {}) {
    const r = sample(clip, u), R = n => r[n] || I, B = {}, rolls = {};
    const put = (b, q, parent) => {
      const p = parent ? carry(parent, J[b]) : J[b].clone();
      return B[b] = { q, p, j: J[b] };
    };
    const carry = (b, pt) => pt.clone().sub(B[b].j).applyQuaternion(B[b].q).add(B[b].p);

    put("pelvis", R("Hips").clone());
    let prev = "pelvis";
    for (const [key, names] of [["Spine", region.spine], ["Spine1", region.spine1], ["Spine2", region.spine2], ["Neck", region.neck]]) {
      const step = Q().slerp(R(key), 1 / names.length);
      for (const b of names) { put(b, B[prev].q.clone().multiply(step), prev); prev = b; }
    }

    for (const s of ["l", "r"]) {
      const S = s === "l" ? "Left" : "Right", c = side[s], chest = B.T1.q, sh = R(S + "Shoulder");
      const base = chest.clone().multiply(sh), aArm = base.clone().multiply(R(S + "Arm")), aFore = aArm.clone().multiply(R(S + "ForeArm"));
      const aHand = aFore.clone().multiply(R(S + "Hand")).multiply(c.cHand);
      const dU = c.X.clone().applyQuaternion(aArm), dF = c.X.clone().applyQuaternion(aFore);
      // Shoulder blade: past 30° of arm elevation the scapula turns up with the
      // arm, about 1° for every 2° at the shoulder, and the collarbone lifts.
      const local = dU.clone().applyQuaternion(chest.clone().invert());
      const lift = Math.max(0, deg(Math.acos(Math.max(-1, Math.min(1, -local.y)))) - 30), Z = V(0, 0, 1);
      put("clavicle." + s, base.clone().multiply(about(Z, c.m * lift * 0.12)), "T3");
      put("scapula." + s, chest.clone().multiply(Q().slerp(sh, 0.35)).multiply(about(Z, c.m * lift * 0.36)), "clavicle." + s);
      // Elbow: a clip only fixes where the arm points, not how it's twisted.
      // Turn the humerus so the elbow folds about its real hinge.
      const bend = deg(dU.angleTo(dF)), k = smooth(12, 40, bend);
      let qU = aArm.clone().multiply(c.cArm), qF = aFore.clone().multiply(c.cFore);
      const pre = qF.clone().invert().multiply(aHand);
      if (k > 0) {
        const f = dF.clone().addScaledVector(dU, -dF.dot(dU)).normalize();
        const hU = Q().setFromRotationMatrix(new THREE.Matrix4().makeBasis(dU, f, dU.clone().cross(f)).multiply(c.M0.clone().transpose()));
        const h = hU.clone().multiply(about(c.hinge, bend));
        const hF = arc(c.rf.clone().applyQuaternion(h), dF).multiply(h);
        qU.slerp(hU, k); qF.slerp(hF, k);
      }
      put("humerus." + s, qU, "scapula." + s); put("ulna." + s, qF, "humerus." + s);
      // Hand: split into forearm twist (the radius rolling over the ulna) and wrist.
      const along = c.rf.x * pre.x + c.rf.y * pre.y + c.rf.z * pre.z;
      let roll = deg(2 * Math.atan2(along, pre.w)) * c.m; if (roll > 180) roll -= 360; if (roll < -180) roll += 360;
      const wrist = about(c.rf, c.m * roll).invert().premultiply(pre);
      const grip = opt.grip ?? 80; roll = Math.max(-10, Math.min(170, roll + (grip - roll) * (opt.grip != null ? 1 : k)));
      rolls[s] = roll; const tw = about(c.rf, c.m * roll);
      put("radius." + s, qF.clone().multiply(tw), "ulna." + s);
      put("hand." + s, qF.clone().multiply(tw).multiply(Q().slerp(wrist, 1 - k)), "ulna." + s);

      put("femur." + s, B.pelvis.q.clone().multiply(R(S + "UpLeg")), "pelvis");
      put("tibia." + s, B["femur." + s].q.clone().multiply(R(S + "Leg")), "femur." + s);
      B["patella." + s] = { q: B["femur." + s].q.clone().slerp(B["tibia." + s].q, 0.5), p: B["tibia." + s].p.clone(), j: J["tibia." + s] };
      put("foot." + s, B["tibia." + s].q.clone().multiply(R(S + "Foot")), "tibia." + s);
    }
    // The radius turns about the forearm's axis, through the elbow.
    for (const s of ["l", "r"]) B["radius." + s] = { q: B["radius." + s].q, p: B["ulna." + s].p.clone(), j: J["ulna." + s] };

    // Helper bones between the real ones (see skin_body.py).
    for (const s of ["l", "r"]) {
      const between = (name, a, b, at, f = 0.5) => { B[name + "." + s] = { q: B[a].q.clone().slerp(B[b].q, f), p: B[at + "." + s].p.clone(), j: J[at + "." + s] }; };
      between("shoulder", "scapula." + s, "humerus." + s, "humerus"); between("elbow", "humerus." + s, "ulna." + s, "ulna"); between("hip", "pelvis", "femur." + s, "femur");
      // Not slerp: past 180° it would take the short way round.
      for (const [name, f] of [["roll1", 1 / 3], ["roll2", 2 / 3]]) B[name + "." + s] = { q: B["ulna." + s].q.clone().multiply(about(side[s].rf, side[s].m * rolls[s] * f)), p: B["ulna." + s].p.clone(), j: J["ulna." + s] };
    }

    // Hold the planted part still.
    const mid = (a, b) => a.clone().add(b).multiplyScalar(0.5);
    const plant = {
      feet: () => [mid(B["foot.l"].p, B["foot.r"].p), mid(J["foot.l"], J["foot.r"])],
      left: () => [B["foot.l"].p.clone(), J["foot.l"].clone()], right: () => [B["foot.r"].p.clone(), J["foot.r"].clone()],
      prone: () => plant.toes(), toes: () => [mid(carry("foot.l", J["toe.l"]), carry("foot.r", J["toe.r"])), mid(J["toe.l"], J["toe.r"])],
      hands: () => [mid(B["hand.l"].p, B["hand.r"].p), V(0, 2.3, 0)]
    };
    const [now, at] = plant[opt.plant || "feet"]();
    const move = at.sub(now); for (const b of Object.values(B)) b.p.add(move);
    if (opt.plant === "prone") {
      // Hands and toes on the floor: tip the whole body about the toes until
      // the palms land, then lay the hands flat, fingers toward the head.
      const h = mid(B["hand.l"].p, B["hand.r"].p).sub(at), lift = 0.035 - at.y, r = Math.hypot(h.y, h.z);
      const turn = Q().setFromAxisAngle(V(1, 0, 0), Math.atan2(h.y, h.z) - Math.asin(lift / r));
      for (const b of Object.values(B)) { b.q.premultiply(turn); b.p.sub(at).applyQuaternion(turn).add(at); }
      const flat = Q().setFromRotationMatrix(new THREE.Matrix4().makeBasis(V(-1, 0, 0), V(0, 0, -1), V(0, -1, 0)));
      for (const s of ["l", "r"]) B["hand." + s].q.copy(flat);
    }
    B.at = (bone, x, y, z) => carry(bone, V(x, y, z));
    B.joint = J;
    return B;
  }
  return pose;
}
