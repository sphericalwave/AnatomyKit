"""Assemble $OUT/exercise-anatomy.html from skin_body.py and build_clips.py output.

  OUT=out python3 build_viewer.py
"""
import base64, json, os

HERE = os.path.dirname(os.path.abspath(__file__)) + '/'
RES = HERE + '../../Sources/AnatomyKit/Resources/'
OUT = os.environ.get('OUT', os.getcwd()).rstrip('/') + '/'
load = lambda p: json.load(open(p))
muscles = load(RES + 'muscles.json')
data = dict(body=load(OUT + 'body.json'), clips=load(OUT + 'clips.json'), lines=load(RES + 'lines.json'),
            muscles=[dict(id=m['id'], actions=[[a['direction'], a['role']] for a in m.get('actions', [])]) for m in muscles],
            names={m['id']: m['name'] for m in muscles}, dirs=load(RES + 'aliases.json')['torqueMovement'])
unknown = {t for c in data['clips'] for t in c['train'] + c['assist']} - set(data['dirs'])
assert not unknown, f'unknown movement tags: {unknown}'
assert {c['line'] for c in data['clips'] if 'line' in c} <= {l['id'] for l in data['lines']}
page = open(HERE + 'viewer.html').read()
for key, value in (('__POSE__', open(HERE + 'pose.js').read()), ('__DATA__', json.dumps(data, separators=(',', ':')).replace('</', '<\\/')),
                   ('__BODY__', base64.b64encode(open(OUT + 'body.bin', 'rb').read()).decode())):
    page = page.replace(key, value)
open(OUT + 'exercise-anatomy.html', 'w').write(page)
print('wrote', OUT + 'exercise-anatomy.html', len(page) // 1024, 'KB')
