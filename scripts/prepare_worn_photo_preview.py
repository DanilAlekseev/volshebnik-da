"""Package reviewed imagegen previews. Only format conversion, no pixel retouch."""
import hashlib
import io
import json
from pathlib import Path
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
WORK = ROOT / '.runtime/worn-photo-preview-2026-11-23'
jobs = json.loads((ROOT / 'docs/worn-photo-preview-2026-11-23/generation.json').read_text())
sources = json.loads((WORK / 'selected.json').read_text())
manifest_path = ROOT / '.runtime/media-manifest.json'
manifest = json.loads(manifest_path.read_text())
backup = WORK / 'manifest.before.json'
if not backup.exists():
    backup.write_text(json.dumps(manifest, ensure_ascii=False, indent=2))


def public_photo(asset):
    path = asset['path']
    w, h = asset['width'], asset['height']
    candidates = {}
    for size in (480, 900, 1440):
        pixel_width = max(1, round(w * min(1, size / max(w, h))))
        candidates[pixel_width] = '/media/' + path.replace('.webp', f'-{size}.webp')
    candidates[w] = '/media/' + path
    return {'url':'/media/'+path, 'thumbnail':'/media/'+path.replace('.webp', '-480.webp'), 'srcset':', '.join(f'{url} {width}w' for width,url in sorted(candidates.items())), 'width':w, 'height':h}


rows = []
for source in sources:
    original = Image.open(ROOT / 'media' / source['path'])
    row = {'uid':source['uid'], 'key':source['key'], 'label':{'ring':'Кольцо на руке', 'pendant':'Подвеска на шее', 'earrings':'Серьги'}[source['key']], 'original':public_photo({'path':source['path'], 'width':original.width, 'height':original.height}), 'looks':[]}
    for job in [j for j in jobs if j['uid'] == source['uid']]:
        raw = Path(job['output']).read_bytes()
        source_sha = hashlib.sha256(raw).hexdigest()
        source_path = '.runtime/media-originals/' + source_sha + '.source'
        (ROOT / source_path).write_bytes(raw)
        image = Image.open(io.BytesIO(raw)).convert('RGB')
        buf = io.BytesIO()
        image.save(buf, 'WEBP', quality=88, method=4)
        blob = buf.getvalue()
        sha = hashlib.sha256(blob).hexdigest()
        path = ROOT / 'media' / (sha + '.webp')
        path.write_bytes(blob)
        for size in (480, 900, 1440):
            variant = image.copy()
            variant.thumbnail((size, size), Image.Resampling.LANCZOS)
            variant.save(path.with_name(sha + f'-{size}.webp'), 'WEBP', quality=86, method=4)
        manifest['https://davolshebnik.ru/media/' + path.name] = {'path':path.name, 'sha256':sha, 'source_path':source_path, 'source_sha256':source_sha}
        light = job['style'] == 'light'
        row['looks'].append({**public_photo({'path':path.name, 'width':image.width, 'height':image.height}), 'key':job['style'], 'letter':'А' if light else 'Б', 'title':'Светлое' if light else 'Глубокий бордовый', 'description':'Мягкий свет, светлый фон с едва заметным бордовым оттенком.' if light else 'Глубокий фон и более выраженный объём света и тени.', 'sha256':sha, 'source_path':source_path, 'review_note':''})
    rows.append(row)
manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2)+'\n')
(ROOT / 'data/worn-photo-preview-2026-11-23.json').write_text(json.dumps({'products':rows}, ensure_ascii=False, indent=2)+'\n')
print('Prepared', sum(len(r['looks']) for r in rows), 'preview assets; catalogue database unchanged')
