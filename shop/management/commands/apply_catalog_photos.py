"""Apply visually reviewed source photographs without changing product identity or terms."""
import hashlib
import json
import re
from pathlib import Path
from PIL import Image
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from shop.models import Product, ProductImage


class Command(BaseCommand):
    help = 'Apply reviewed galleries and populate truthful responsive image dimensions.'

    def add_arguments(self, parser):
        parser.add_argument('--source', default=str(settings.BASE_DIR / 'data/catalog-photos-2026-11-19.json'))
        parser.add_argument('--dry-run', action='store_true')

    @transaction.atomic
    def handle(self, *args, **options):
        plans = json.loads(Path(options['source']).read_text())['products']
        if len({p['uid'] for p in plans}) != len(plans):
            raise CommandError('Duplicate gallery UID')
        for plan in plans:
            if not Product.objects.filter(uid=plan['uid']).exists():
                raise CommandError('Unknown product: ' + plan['uid'])
            for asset in plan['images']:
                if not re.fullmatch(r'[a-f0-9]{64}\.webp', asset['path']):
                    raise CommandError('Invalid asset path')
                path = settings.MEDIA_ROOT / asset['path']
                if not path.is_file() or hashlib.file_digest(path.open('rb'), 'sha256').hexdigest() != asset['sha256']:
                    raise CommandError('Missing or changed photo: ' + asset['path'])
                with Image.open(path) as image:
                    if list(image.size) != [asset['width'], asset['height']]:
                        raise CommandError('Photo dimensions do not match manifest')
        for plan in plans:
            product = Product.objects.get(uid=plan['uid'])
            styled = {photo.order: photo for photo in product.images.all() if photo.is_worn_photo}
            if any(index >= len(plan['images']) for index in styled):
                raise CommandError('Reviewed worn photo would be deleted; reconcile gallery first')
            for index, asset in enumerate(plan['images']):
                if index in styled:
                    source_sha = styled[index].original_url.partition('#styled-from=')[2]
                    if source_sha != asset['sha256'] and styled[index].path != asset['path']:
                        raise CommandError('Reviewed worn photo no longer matches gallery source; reconcile first')
                    continue
                fields = {key: asset[key] for key in ('path','sha256','width','height','caption')}
                if asset.get('keep_existing_source'):
                    old = product.images.filter(path=asset['path']).first()
                    if not old:
                        raise CommandError('Retained photo is not attached to this product')
                    fields['original_url'] = old.original_url
                else:
                    fields['original_url'] = asset['original_url']
                ProductImage.objects.update_or_create(product=product, order=index, defaults=fields)
            product.images.filter(order__gte=len(plan['images'])).delete()
        # Metadata/variants also cover retained photos and PDF fallbacks. Never upscale.
        count = 0
        for photo in ProductImage.objects.all():
            path = settings.MEDIA_ROOT / photo.path
            with Image.open(path) as image:
                width, height = image.size
                for size in (480, 900, 1440):
                    variant = path.with_name(path.stem + f'-{size}.webp')
                    if not variant.exists():
                        copy = image.convert('RGBA' if 'A' in image.getbands() else 'RGB')
                        copy.thumbnail((size, size), Image.Resampling.LANCZOS)
                        copy.save(variant, 'WEBP', quality=88, method=6)
            ProductImage.objects.filter(pk=photo.pk).update(width=width, height=height)
            count += 1
        if options['dry_run']:
            transaction.set_rollback(True)
        self.stdout.write(f'Validated {len(plans)} galleries; dimensions for {count} photos; dry_run={options["dry_run"]}.')
