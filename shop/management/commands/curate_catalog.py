"""Hide explicitly reviewed unsuitable images; retain all products and order relations."""
import json
from pathlib import Path
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from shop.catalog_presentation import presentation
from shop.models import Product


class Command(BaseCommand):
    help = 'Apply the reviewed catalogue visibility list; create an exact rollback snapshot.'

    def add_arguments(self, parser):
        parser.add_argument('--dry-run', action='store_true')
        parser.add_argument('--snapshot', help='Required for apply; exclusive new snapshot file')
        parser.add_argument('--restore', help='Restore only the recorded visibility flags')

    @transaction.atomic
    def handle(self, *args, **options):
        if options['restore']:
            records = json.loads(Path(options['restore']).read_text())['products']
            for row in records:
                Product.objects.filter(uid=row['uid']).update(visible=row['visible'])
            self.stdout.write(f'Restored visibility: {len(records)}')
            return
        changes = presentation()['hidden']
        records = list(Product.objects.select_for_update().filter(uid__in=[r['uid'] for r in changes]).values('uid', 'visible'))
        if len(records) != len(changes):
            raise CommandError('The reviewed models do not match this database')
        if options['dry_run']:
            self.stdout.write(f'Reviewed: {len(records)}; currently visible: {sum(r["visible"] for r in records)}; no changes')
            return
        if not options['snapshot']:
            raise CommandError('Supply --snapshot before changing catalogue visibility')
        with Path(options['snapshot']).open('x') as output:
            json.dump({'products': records}, output, ensure_ascii=False, indent=2)
        Product.objects.filter(uid__in=[r['uid'] for r in changes]).update(visible=False)
        self.stdout.write(f'Hidden: {len(records)}; product rows and order references retained')
