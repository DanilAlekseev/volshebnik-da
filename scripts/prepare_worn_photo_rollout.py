"""Package visually reviewed light edits; preserve source files and gallery IDs."""
import hashlib
import io
import json
from pathlib import Path
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
WORK = ROOT / '.runtime/worn-photo-rollout-2026-11-23'
rows = json.loads((WORK / 'reviewed-inputs.json').read_text())
manifest_path = ROOT / '.runtime/media-manifest.json'
manifest = json.loads(manifest_path.read_text())
backup = WORK / 'manifest.before.json'
if not backup.exists():
    backup.write_text(json.dumps(manifest, ensure_ascii=False, indent=2))
changes = []
for row in rows:
    raw = Path(row['output']).read_bytes()
    source_sha = hashlib.sha256(raw).hexdigest()
    source_path = '.runtime/media-originals/' + source_sha + '.source'
    (ROOT / source_path).write_bytes(raw)
    image = Image.open(io.BytesIO(raw)).convert('RGB')
    buf = io.BytesIO()
    image.save(buf, 'WEBP', quality=88, method=4)
    asset = buf.getvalue()
    sha = hashlib.sha256(asset).hexdigest()
    path = ROOT / 'media' / (sha + '.webp')
    path.write_bytes(asset)
    for size in (480, 900, 1440):
        variant = image.copy()
        variant.thumbnail((size, size), Image.Resampling.LANCZOS)
        variant.save(path.with_name(sha + f'-{size}.webp'), 'WEBP', quality=86, method=4)
    url = 'https://davolshebnik.ru/media/' + path.name + '#styled-from=' + row['before']['sha256']
    manifest[url] = {'path':path.name, 'sha256':sha, 'source_path':source_path, 'source_sha256':source_sha}
    after = {'path':path.name, 'sha256':sha, 'width':image.width, 'height':image.height, 'caption':row['before']['caption'], 'original_url':url}
    changes.append({'image_id':row['image_id'], 'uid':row['uid'], 'index':row['index'], 'expected_path':row['before']['path'], 'after':after, 'requires_alpha':False})
manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2)+'\n')
(ROOT / 'data/worn-photo-rollout-2026-11-23.json').write_text(json.dumps({'changes':changes}, ensure_ascii=False, indent=2)+'\n')
print('Prepared',len(changes),'light worn-photo replacements; no database writes')
