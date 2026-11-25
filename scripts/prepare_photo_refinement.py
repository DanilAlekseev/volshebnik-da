"""Convert reviewed imagegen outputs to responsive WebP; no raster retouch here."""
import hashlib
import io
import json
from pathlib import Path
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
WORK = ROOT / '.runtime/photo-refinement-2026-11-23'
JOBS = json.loads((ROOT / 'docs/photo-refinement-2026-11-23/generation.json').read_text())
BEFORE = {p['uid']: p for p in json.loads((WORK / 'before.json').read_text())}
APPROVED = {'yellow-princess', 'pear-drops', 'round-pear-earrings', 'classic-solitaire'}
manifest_path = ROOT / '.runtime/media-manifest.json'
manifest = json.loads(manifest_path.read_text())
changes = []
for job in JOBS:
    if job['key'] not in APPROVED:
        continue
    raw = Path(job['output']).read_bytes()
    source_sha = hashlib.sha256(raw).hexdigest()
    source_path = '.runtime/media-originals/' + source_sha + '.source'
    (ROOT / source_path).write_bytes(raw)
    image = Image.open(io.BytesIO(raw)).convert('RGBA')
    if image.getchannel('A').getextrema()[0] != 0:
        raise ValueError('Expected transparent cutout: ' + job['key'])
    buf = io.BytesIO()
    image.save(buf, 'WEBP', quality=92, method=6)
    asset = buf.getvalue()
    sha = hashlib.sha256(asset).hexdigest()
    path = ROOT / 'media' / (sha + '.webp')
    path.write_bytes(asset)
    for size in (480, 900, 1440):
        variant = image.copy()
        variant.thumbnail((size, size), Image.Resampling.LANCZOS)
        variant.save(path.with_name(sha + f'-{size}.webp'), 'WEBP', quality=90, method=6)
    product = BEFORE[job['uid']]
    old = product['images'][0]
    url = 'https://davolshebnik.ru/media/' + path.name + '#retouched-from=' + old['sha256']
    manifest[url] = {'path': path.name, 'sha256': sha, 'source_path': source_path, 'source_sha256': source_sha}
    after = {**{k: old[k] for k in ('caption',)}, 'path': path.name, 'sha256': sha, 'width': image.width, 'height': image.height, 'original_url': url}
    changes.append({'image_id': old['id'], 'uid': job['uid'], 'sku': product['sku'], 'expected_path': old['path'], 'after': after, 'method': 'imagegen conservative retouch, transparent background; visual comparison', 'key': job['key']})
plan = {'date': '2026-11-23', 'changes': changes}
(ROOT / 'data/photo-refinement-2026-11-23.json').write_text(json.dumps(plan, ensure_ascii=False, indent=2) + '\n')
manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n')
print('Prepared', len(changes), 'reviewed photographs; database unchanged')
