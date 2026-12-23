# Exercise viewer

One anatomical figure that performs any movement, highlighting primary and secondary
muscles, a myofascial line, or both. The body is exported once. Each movement is only a
RigKit `RigClip` plus bioMechanic movement tags, so adding one needs no Blender.

## Build

Inputs: the two Z-Anatomy `.blend` files (see `../zanatomy/README.md`).

```sh
B=/Applications/Blender.app/Contents/MacOS/Blender; export OUT=~/dev/artifacts/z-anatomy/out
ZANATOMY_BLEND=Z-Anatomy/Startup.blend $B --disable-autoexec -b Z-Biomechanics/Startup.blend --python export_body.py  # once, ~30 s
python3 skin_body.py      # once, ~10 s; needs numpy, scipy, scikit-image
python3 build_clips.py    # after editing movements
python3 build_viewer.py   # -> $OUT/exercise-anatomy.html, one self-contained page
```

## Add a movement

Add an `add(...)` call in `build_clips.py`: two or more poses, `train` tags (their prime
movers are primary) and `assist` tags (their prime movers, and helpers of the `train` tags,
are secondary). Optional: `side`, `line` to open on, `view` [azimuth, elevation],
`plant` (feet, left, right, toes, hands, prone), `grip` (0 palm up, 80 neutral, 165 palm
down) and `props`. `clip` in the output is a plain `RigClip`, so an exercise's
`demoClipJSON`, including one captured from video, works the same way.

## How the pose works (`pose.js`)

- 19 clip joints drive 56 bones. Spine rotations are spread over the vertebrae.
- Clips don't fix how a limb is twisted, so the humerus is turned to fold the elbow about
  its real hinge. Past 30 degrees of arm elevation the shoulder blade and collarbone follow.
- Muscles blend up to four bones they can attach to (`allowed` in `skin_body.py`). Helper
  bones half way across big joints, and along the forearm, stop them collapsing.

## Look

A friendly cartoon athlete in a bright room, so nothing reads as a cadaver: primary red,
secondary amber, line blue. `skin_body.py` grows one closed skin around the muscles, with the
arms held out and legs apart so nothing fuses, and marks hair, shorts and shoes on it.
In the viewer, highlighted muscles are drawn to a side image and the skin picks them up as
soft-edged paint; deeper ones are fainter. "All muscles" and "Skeleton" show the anatomy.

## Limits

- Paint edges are softened by about a centimetre. Use "All muscles" for exact outlines.
- Muscles stretch and bend but don't bulge. Fingers don't grip.
- The obliques' flat tendons are trimmed where they cover the rectus abdominis.
- Movement poses are hand-authored, and muscle roles and lines are `reviewed: false`.
- No muscle data yet for `thoracic.lateralFlex` or `wrist.ulnarDeviate`.
- The built page contains Z-Anatomy geometry: CC BY-SA 4.0, credit shown in the page.
