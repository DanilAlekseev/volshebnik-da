"""Import the reviewed public projection of the supplied Moroz PDF, not its private notes/prices."""
import hashlib
import json
import re
from PIL import Image
from pathlib import Path
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from shop.models import Product, ProductImage


class Command(BaseCommand):
    help = 'Upsert reviewed Moroz models without replacing the original Tilda catalogue.'

    def add_arguments(self, parser):
        parser.add_argument('--source', default=str(settings.BASE_DIR / 'data/catalog-moroz-2026-11-19.json'))
        parser.add_argument('--dry-run', action='store_true')

    @transaction.atomic
    def handle(self, *args, **options):
        document = json.loads(Path(options['source']).read_text())
        rows = document['products']
        if len({p['uid'] for p in rows}) != len(rows):
            raise CommandError('Duplicate import UID')
        # Validate every asset before changing any records.
        for row in rows:
            if not re.fullmatch(r'moroz-[a-f0-9]{20}', row['uid']):
                raise CommandError('Invalid stable source UID')
            for asset in row['images']:
                if not re.fullmatch(r'[a-f0-9]{64}\.webp', asset['path']):
                    raise CommandError('Invalid image path')
                path = settings.MEDIA_ROOT / asset['path']
                if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != asset['sha256']:
                    raise CommandError('Missing or changed source image: ' + asset['path'])
                if any(not path.with_name(path.stem + f'-{size}.webp').is_file() for size in (480, 900)):
                    raise CommandError('Missing responsive image')
        created = updated = 0
        for row in rows:
            old = Product.objects.filter(uid=row['uid']).first()
            if old and old.source_data.get('source') != document['source']:
                raise CommandError('UID is owned by another source')
            values = {key: row[key] for key in ('slug','title','category','category_name','sku','order','description','characteristics','tabs','source_data')}
            values.update(price_mode='on_request', price_amount=None)
            # Existing visibility/manufacturer are manager decisions, not an import side effect.
            if not old:
                values['visible'] = True
            product, new = Product.objects.update_or_create(uid=row['uid'], defaults=values)
            created += new
            updated += not new
            from shop.catalog_policy import has_reviewed_photos
            if has_reviewed_photos(product):
                continue
            for index, asset in enumerate(row['images']):
                with Image.open(settings.MEDIA_ROOT / asset['path']) as photo:
                    width, height = photo.size
                ProductImage.objects.update_or_create(product=product, order=index, defaults={**asset,'width':width,'height':height,'caption':''})
        if options['dry_run']:
            transaction.set_rollback(True)
        self.stdout.write(f'Validated {len(rows)} models: created={created}, updated={updated}, dry_run={options["dry_run"]}.')
