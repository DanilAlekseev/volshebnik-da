"""Apply individually reviewed photo replacements without changing product identity."""
import hashlib
import json
import re
from pathlib import Path
from PIL import Image
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from shop.models import ProductImage


FIELDS = ('path', 'sha256', 'width', 'height', 'caption', 'original_url')


class Command(BaseCommand):
    help = 'Apply or restore a reviewed photo-only plan; retain original files and image IDs.'

    def add_arguments(self, parser):
        parser.add_argument('--plan')
        parser.add_argument('--snapshot')
        parser.add_argument('--restore')
        parser.add_argument('--dry-run', action='store_true')

    @transaction.atomic
    def handle(self, *args, **options):
        if options['restore']:
            records = json.loads(Path(options['restore']).read_text())['changes']
            for row in records:
                photo = ProductImage.objects.select_for_update().get(pk=row['image_id'], product__uid=row['uid'])
                if photo.path not in (row['before']['path'], row['after']['path']):
                    raise CommandError('Photo changed after this snapshot; review before restoring')
                ProductImage.objects.filter(pk=photo.pk).update(**row['before'])
            if options['dry_run']:
                transaction.set_rollback(True)
            self.stdout.write(f'Restored {len(records)} image records; dry_run={options["dry_run"]}')
            return
        if not options['plan']:
            raise CommandError('Supply --plan or --restore')
        plans = json.loads(Path(options['plan']).read_text())['changes']
        if len({row['image_id'] for row in plans}) != len(plans):
            raise CommandError('Repeated image ID')
        changes = []
        for row in plans:
            photo = ProductImage.objects.select_for_update().get(pk=row['image_id'], product__uid=row['uid'])
            after = {key: row['after'][key] for key in FIELDS}
            if photo.path not in (row['expected_path'], after['path']):
                raise CommandError('Original image no longer matches the reviewed plan')
            if not re.fullmatch(r'[a-f0-9]{64}\.webp', after['path']):
                raise CommandError('Invalid asset path')
            path = settings.MEDIA_ROOT / after['path']
            with path.open('rb') as source:
                if hashlib.file_digest(source, 'sha256').hexdigest() != after['sha256']:
                    raise CommandError('Asset checksum mismatch')
            with Image.open(path) as image:
                has_alpha = 'A' in image.getbands()
                if image.size != (after['width'], after['height']) or (row.get('requires_alpha', True) and not has_alpha):
                    raise CommandError('Dimensions or alpha channel do not match the reviewed asset')
            for size in (480, 900, 1440):
                with Image.open(path.with_name(path.stem + f'-{size}.webp')) as variant:
                    if ('A' in variant.getbands()) != has_alpha or max(variant.size) > min(size, max(after['width'], after['height'])):
                        raise CommandError('Responsive derivative loses alpha or invents resolution')
            changes.append({'image_id': photo.pk, 'uid': row['uid'], 'before': {key: getattr(photo, key) for key in FIELDS}, 'after': after})
        if options['dry_run']:
            self.stdout.write(f'Validated {len(changes)} photo replacements; no database writes')
            return
        if not options['snapshot']:
            raise CommandError('An exclusive --snapshot file is required for rollback')
        with Path(options['snapshot']).open('x') as snapshot:
            json.dump({'changes': changes}, snapshot, ensure_ascii=False, indent=2)
        for row in changes:
            ProductImage.objects.filter(pk=row['image_id']).update(**row['after'])
        self.stdout.write(f'Applied {len(changes)} reviewed replacements; product records and image IDs preserved')
