import json
from html import unescape
from pathlib import Path
import bleach
from PIL import Image
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from . import __name__ as _unused
from shop.models import Product, ProductImage
from shop.catalog_policy import public_title, public_characteristics, public_tabs

CATEGORIES = {'КОЛЬЦА': ('rings', 'Кольца'), 'СЕРЬГИ': ('earrings', 'Серьги'),
    'БРАСЛЕТЫ': ('bracelets', 'Браслеты'), 'КОЛЬЕ': ('necklaces', 'Колье')}

def plain(text):
    return unescape(bleach.clean(text or '', tags=[], strip=True)).strip()

class Command(BaseCommand):
    help = 'Import supplied catalog, upsert by source UID. Media must be fetched first.'
    def add_arguments(self, parser):
        parser.add_argument('--dry-run', action='store_true')
        parser.add_argument('--source', default=str(settings.BASE_DIR / 'VolshebnikDA/handoff-2026-11-12/data/catalog-normalized-2026-11-12.json'))
    @transaction.atomic
    def handle(self, *args, **options):
        source = json.loads(Path(options['source']).read_text())['products']
        manifest = json.loads((settings.RUNTIME / 'media-manifest.json').read_text())
        if len({p['source_uid'] for p in source}) != len(source):
            raise CommandError('Duplicate source UID')
        for item in source:
            categories = [CATEGORIES[c['title']] for c in item['categories'] if c['title'] in CATEGORIES]
            if len(categories) != 1:
                raise CommandError('Product needs exactly one primary category: ' + item['source_uid'])
            category, name = categories[0]
            p, _ = Product.objects.update_or_create(uid=item['source_uid'], defaults={
                'slug': category + '-' + item['source_uid'], 'title': public_title(item), 'category': category,
                'category_name': name, 'sku': item['sku'] or '', 'visible': item['visible'], 'order': item['sort'],
                'price_mode': 'on_request', 'price_amount': None,
                'description': plain(item['description_html']), 'characteristics': public_characteristics(item['characteristics']),
                'tabs': public_tabs([{'title': t['title'], 'text': plain(t.get('data'))} for t in item['tabs'] if t.get('type') == 'text']),
                'source_data': item})
            from shop.catalog_policy import has_reviewed_photos
            if has_reviewed_photos(p):
                continue  # Reviewed galleries are managed by apply_catalog_photos.
            for index, image in enumerate(item['images']):
                asset = manifest[image['img']]
                if not (settings.MEDIA_ROOT / asset['path']).is_file():
                    raise CommandError('Missing photo: ' + asset['path'])
                with Image.open(settings.MEDIA_ROOT / asset['path']) as photo:
                    width, height = photo.size
                ProductImage.objects.update_or_create(product=p, order=index, defaults={
                    'original_url': image['img'], 'path': asset['path'], 'sha256': asset['sha256'],
                    'width':width, 'height':height, 'caption':''})
            p.images.filter(order__gte=len(item['images'])).delete()
        if options['dry_run']:
            transaction.set_rollback(True)
        self.stdout.write(self.style.SUCCESS(f'Validated {len(source)} products; dry_run={options["dry_run"]}.'))
