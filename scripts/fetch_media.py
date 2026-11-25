"""Download original supplied photography and produce local responsive WebP assets."""
import concurrent.futures
import hashlib
import io
import json
import urllib.request
from pathlib import Path
from PIL import Image, ImageOps

BASE = Path(__file__).resolve().parent.parent
OUT = BASE / 'media'
OUT.mkdir(exist_ok=True)
ORIGINALS = BASE / '.runtime/media-originals'
ORIGINALS.mkdir(mode=0o700, exist_ok=True)
source = BASE / 'VolshebnikDA/handoff-2026-11-12/data/catalog-normalized-2026-11-12.json'
products = json.loads(source.read_text())['products']
urls = {i['img'] for p in products for i in p['images']}
urls.add('https://static.tildacdn.com/tild3063-3263-4461-a566-313964366438/Frame_62.png')

def fetch(url):
    key = hashlib.sha256(url.encode()).hexdigest()
    target = OUT / (key + '.webp')
    original = ORIGINALS / (key + '.source')
    if not original.exists():
        with urllib.request.urlopen(url, timeout=45) as response:
            raw = response.read(20_000_000)
        Image.open(io.BytesIO(raw)).verify()
        original.write_bytes(raw)
    if not target.exists():
        raw = original.read_bytes()
        image = ImageOps.exif_transpose(Image.open(io.BytesIO(raw))).convert('RGB')
        image.thumbnail((2000, 2000))
        image.save(target, 'WEBP', quality=92)
        for width in (480, 900):
            resized = image.copy()
            resized.thumbnail((width, width))
            resized.save(OUT / f'{key}-{width}.webp', 'WEBP', quality=86)
    return url, {'path': target.name, 'sha256': hashlib.sha256(target.read_bytes()).hexdigest(),
        'source_path': str(original.relative_to(BASE)), 'source_sha256': hashlib.sha256(original.read_bytes()).hexdigest()}

manifest_path = BASE / '.runtime/media-manifest.json'
manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else {}
with concurrent.futures.ThreadPoolExecutor(max_workers=6) as executor:
    manifest.update(dict(executor.map(fetch, sorted(urls))))
(BASE / '.runtime/media-manifest.json').write_text(json.dumps(manifest, indent=2))
print(f'Downloaded and verified {len(manifest)} local originals, with responsive variants.')

fonts = BASE / 'static/fonts'
fonts.mkdir(parents=True, exist_ok=True)
for family, name, file in [('oranienbaum', 'Oranienbaum-Regular.ttf', 'editorial.ttf'),
                          ('inter', 'Inter%5Bopsz,wght%5D.ttf', 'body.ttf')]:
    for remote, local in [(name, file), ('OFL.txt', family + '-OFL.txt')]:
        path = fonts / local
        if not path.exists():
            with urllib.request.urlopen(f'https://raw.githubusercontent.com/google/fonts/main/ofl/{family}/{remote}', timeout=30) as r:
                path.write_bytes(r.read())
print('Fonts and their OFL licenses saved locally.')
