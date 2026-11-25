import hashlib
import io
import json
import tempfile
from pathlib import Path
from PIL import Image
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings
from shop.catalog_policy import has_reviewed_photos
from shop.models import Product, ProductImage


class ReviewedPhotoTests(TestCase):
    def setUp(self):
        self.product = Product.objects.create(uid='photo-test', slug='photo-test', title='Test', category='rings', category_name='Кольца', price_mode='on_request')
        self.photo = ProductImage.objects.create(product=self.product, path='original.webp', sha256='a'*64, width=400, height=400, original_url='https://example.org/original')
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        image = Image.new('RGBA', (32, 32), (100, 100, 100, 0))
        buf = io.BytesIO()
        image.save(buf, 'WEBP')
        raw = buf.getvalue()
        sha = hashlib.sha256(raw).hexdigest()
        for suffix in ('', '-480', '-900', '-1440'):
            (self.root / (sha + suffix + '.webp')).write_bytes(raw)
        self.after = dict(path=sha+'.webp', sha256=sha, width=32, height=32, caption='', original_url='https://example.org/retouch#retouched-from='+'a'*64)
        self.plan = self.root / 'plan.json'
        self.plan.write_text(json.dumps({'changes':[{'image_id':self.photo.pk, 'uid':self.product.uid, 'expected_path':'original.webp', 'after':self.after}]}))

    def test_apply_repeat_and_restore_preserve_photo_identity(self):
        before = {key:getattr(self.photo, key) for key in self.after}
        with override_settings(MEDIA_ROOT=self.root):
            call_command('apply_photo_refinement', plan=str(self.plan), dry_run=True)
            self.photo.refresh_from_db()
            self.assertEqual(self.photo.path, 'original.webp')
            snapshot = str(self.root/'snapshot.json')
            call_command('apply_photo_refinement', plan=str(self.plan), snapshot=snapshot)
            call_command('apply_photo_refinement', plan=str(self.plan), snapshot=str(self.root/'repeat.json'))
            self.photo.refresh_from_db()
            self.assertTrue(self.photo.limited_resolution)
            self.assertTrue(has_reviewed_photos(self.product))
            self.assertEqual(self.product.images.count(), 1)
            call_command('apply_photo_refinement', restore=snapshot)
        self.photo.refresh_from_db()
        self.assertEqual({key:getattr(self.photo,key) for key in before}, before)

    def test_changed_original_and_corrupted_asset_are_rejected(self):
        with override_settings(MEDIA_ROOT=self.root):
            ProductImage.objects.filter(pk=self.photo.pk).update(path='newer.webp')
            with self.assertRaises(CommandError):
                call_command('apply_photo_refinement', plan=str(self.plan), dry_run=True)
            ProductImage.objects.filter(pk=self.photo.pk).update(path='original.webp')
            (self.root/self.after['path']).write_bytes(b'corrupt')
            with self.assertRaises(CommandError):
                call_command('apply_photo_refinement', plan=str(self.plan), dry_run=True)
        self.photo.refresh_from_db()
        self.assertEqual(self.photo.path, 'original.webp')

    def test_opaque_photo_needs_explicit_plan_and_keeps_identity(self):
        buf = io.BytesIO()
        Image.new('RGB', (32, 32), 'white').save(buf, 'WEBP')
        raw = buf.getvalue()
        sha = hashlib.sha256(raw).hexdigest()
        for suffix in ('', '-480', '-900', '-1440'):
            (self.root / (sha + suffix + '.webp')).write_bytes(raw)
        after = {**self.after, 'path':sha+'.webp', 'sha256':sha, 'original_url':'https://example.org/processed#styled-from='+'a'*64}
        plan = {'changes':[{'image_id':self.photo.pk, 'uid':self.product.uid, 'expected_path':'original.webp', 'after':after}]}
        with override_settings(MEDIA_ROOT=self.root):
            self.plan.write_text(json.dumps(plan))
            with self.assertRaises(CommandError):
                call_command('apply_photo_refinement', plan=str(self.plan), dry_run=True)
            plan['changes'][0]['requires_alpha'] = False
            self.plan.write_text(json.dumps(plan))
            call_command('apply_photo_refinement', plan=str(self.plan), snapshot=str(self.root/'opaque.json'))
        self.photo.refresh_from_db()
        self.assertTrue(self.photo.is_worn_photo)
        self.assertTrue(has_reviewed_photos(self.product))
        self.assertEqual(self.product.card_alternate.pk, self.photo.pk)

    def test_worn_photo_is_preferred_over_a_second_product_render(self):
        ProductImage.objects.create(product=self.product, order=1, path='other.webp', sha256='b'*64, original_url='https://example.org/other')
        worn = ProductImage.objects.create(product=self.product, order=2, path='worn.webp', sha256='c'*64, original_url='https://example.org/worn#styled-from='+'b'*64)
        self.assertEqual(self.product.card_alternate.pk, worn.pk)
