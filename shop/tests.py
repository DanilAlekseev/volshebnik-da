import json
import uuid
from unittest.mock import patch
from django.conf import settings
from django.core.management import call_command
from django.test import TestCase, Client, override_settings
from .models import Product, Inquiry, InquiryItem


class CatalogAndInquiryTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command('import_catalog', verbosity=0)

    def payload(self, **changes):
        data = {'idempotency_key': str(uuid.uuid4()), 'mode': 'direct',
            'items': [{'uid': '836580342752', 'note': 'Размер 17'}],
            'full_name': 'Тестовый посетитель', 'email': 'synthetic@example.com', 'message': 'Синтетическая проверка',
            'consent': True, 'policy_version': settings.POLICY_VERSION, 'synthetic': True, 'gift_context': {}}
        data.update(changes)
        return data

    def send(self, data, client=None):
        return (client or self.client).post('/api/inquiries/', json.dumps(data), content_type='application/json')

    def test_import_is_repeatable_and_retains_exact_data(self):
        call_command('import_catalog', verbosity=0)
        self.assertEqual(Product.objects.count(), 20)
        self.assertEqual(Product.objects.filter(price_mode='from').count(), 0)
        self.assertEqual(Product.objects.filter(price_amount__isnull=True).count(), 20)
        self.assertEqual(sum(p.images.count() for p in Product.objects.all()), 32)
        expected = [('rings', 10), ('earrings', 7), ('bracelets', 2), ('necklaces', 1)]
        for category, count in expected:
            self.assertEqual(Product.objects.filter(category=category).count(), count)
        emerald = Product.objects.get(uid='146499419572')
        self.assertEqual(sum(c['title'] == 'Дополнительная вставка' for c in emerald.characteristics), 3)

    def test_moroz_import_preserves_old_catalog_and_is_repeatable(self):
        from .models import ProductImage
        old = list(Product.objects.values())
        old_images = list(ProductImage.objects.values())
        call_command('import_moroz_catalog', dry_run=True, verbosity=0)
        self.assertEqual(Product.objects.count(), 20)
        call_command('import_moroz_catalog', verbosity=0)
        first = list(Product.objects.filter(uid__startswith='moroz-').values_list('uid', flat=True))
        self.assertEqual(len(first), 48)
        call_command('import_moroz_catalog', verbosity=0)
        self.assertEqual(Product.objects.count(), 68)
        self.assertEqual(list(Product.objects.filter(uid__in=[p['uid'] for p in old]).values()), old)
        self.assertEqual(list(ProductImage.objects.filter(pk__in=[p['id'] for p in old_images]).values()), old_images)
        model = Product.objects.get(uid=first[0])
        model.visible = False
        model.save()
        call_command('import_moroz_catalog', verbosity=0)
        model.refresh_from_db()
        self.assertFalse(model.visible)

    def test_new_catalog_search_pagination_and_inquiry_context(self):
        call_command('import_moroz_catalog', verbosity=0)
        model = Product.objects.filter(uid__startswith='moroz-').last()
        response = self.client.get('/catalog/')
        self.assertEqual(response.context['count'], 68)
        self.assertEqual(len(response.context['products']), 24)
        response = self.client.get('/catalog/', {'q': model.sku})
        self.assertEqual([p.uid for p in response.context['products']], [model.uid])
        response = self.send(self.payload(items=[{'uid':model.uid,'note':'Помочь с размером'}]))
        self.assertEqual(response.status_code, 201)
        item = InquiryItem.objects.get()
        self.assertEqual(item.product_uid, model.uid)
        self.assertEqual(item.title, model.title)
        self.assertEqual(item.note, 'Помочь с размером')

    def test_moroz_public_projection_excludes_private_notes_and_prices(self):
        from pathlib import Path
        document = json.loads((settings.BASE_DIR / 'data/catalog-moroz-2026-11-19.json').read_text())
        self.assertEqual(len(document['coverage']), 68)
        for row in document['products']:
            text = json.dumps(row, ensure_ascii=False).casefold()
            for forbidden in ('отгрузка опт', 'продажа', 'примечание', 'от вики', 'сертификаты сделать'):
                self.assertNotIn(forbidden, text)
            self.assertNotIn('price_amount', row)
            self.assertTrue(row['images'])

    def test_catalog_provides_inert_product_details_for_immediate_opening(self):
        response = self.client.get('/catalog/')
        self.assertEqual(response.content.count(b'<template data-product-fragment='), 20)
        self.assertContains(response, 'data-product-fragment="/jewelry/rings-970486417692/"')
        self.assertNotContains(self.client.get('/selection/'), 'data-product-fragment=')

    def test_home_personal_example_is_deferred_without_removing_gift_entry(self):
        response = self.client.get('/')
        self.assertNotContains(response, 'personal-section')
        self.assertNotContains(response, 'Сделать подарок личным')
        self.assertContains(response, 'Обсудить подарок')

    def test_responsive_photo_sizes_do_not_claim_missing_resolution(self):
        from .models import ProductImage
        image = ProductImage(path='a'*64+'.webp', width=300, height=600)
        self.assertIn('240w', image.srcset)
        self.assertIn(image.url+' 300w', image.srcset)
        self.assertNotIn('900w', image.srcset)
        self.assertNotIn('2000w', image.srcset)
        self.assertTrue(image.limited_resolution)
        image.width, image.height = 1800, 2400
        self.assertIn('1080w', image.srcset)
        self.assertIn(image.url+' 1800w', image.srcset)
        self.assertFalse(image.limited_resolution)

    def test_reviewed_photos_preserve_models_and_survive_source_refresh(self):
        from .models import ProductImage
        call_command('import_moroz_catalog', verbosity=0)
        before = list(Product.objects.values())
        call_command('apply_catalog_photos', dry_run=True, verbosity=0)
        self.assertEqual(ProductImage.objects.count(), 80)
        call_command('apply_catalog_photos', verbosity=0)
        self.assertEqual(list(Product.objects.values()), before)
        images = list(ProductImage.objects.order_by('pk').values())
        self.assertEqual(len(images), 94)
        self.assertFalse(ProductImage.objects.filter(width=0).exists())
        call_command('apply_catalog_photos', verbosity=0)
        self.assertEqual(list(ProductImage.objects.order_by('pk').values()), images)
        reviewed = list(ProductImage.objects.filter(original_url__startswith='https://cloud.mail.ru/stock/').order_by('pk').values())
        call_command('import_catalog', verbosity=0)
        call_command('import_moroz_catalog', verbosity=0)
        self.assertEqual(list(ProductImage.objects.filter(pk__in=[p['id'] for p in reviewed]).order_by('pk').values()), reviewed)

    def test_invalid_photo_checksum_cannot_partially_replace_a_gallery(self):
        import tempfile
        from pathlib import Path
        from django.core.management.base import CommandError
        from .models import ProductImage
        plan = json.loads((settings.BASE_DIR / 'data/catalog-photos-2026-11-19.json').read_text())
        plan['products'] = [plan['products'][0]]
        plan['products'][0]['images'][0]['sha256'] = '0'*64
        before = list(ProductImage.objects.values())
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/'photos.json'
            path.write_text(json.dumps(plan))
            with self.assertRaises(CommandError):
                call_command('apply_catalog_photos', source=str(path))
        self.assertEqual(list(ProductImage.objects.values()), before)

    def test_recommended_sort_prioritises_good_photos_without_hiding_others(self):
        first = Product.objects.first()
        first.images.filter(order=0).update(width=300, height=500)
        response = self.client.get('/catalog/')
        self.assertEqual(response.context['count'], 20)
        self.assertNotEqual(response.context['products'][0].uid, first.uid)
        response = self.client.get('/catalog/', {'q':first.uid})
        self.assertEqual([p.uid for p in response.context['products']], [first.uid])

    def test_direct_and_selection_are_independent(self):
        response = self.send(self.payload())
        self.assertEqual(response.status_code, 201)
        inquiry = Inquiry.objects.get()
        self.assertEqual(list(inquiry.items.values_list('product_uid', flat=True)), ['836580342752'])
        self.assertEqual(inquiry.items.get().note, 'Размер 17')
        response = self.send(self.payload(mode='selection', items=[{'uid': '921477712992'}]))
        self.assertEqual(response.status_code, 201)
        self.assertEqual(Inquiry.objects.count(), 2)

    def test_idempotency_and_changed_payload(self):
        data = self.payload()
        self.assertEqual(self.send(data).status_code, 201)
        self.assertEqual(self.send(data).status_code, 200)
        self.assertEqual(Inquiry.objects.count(), 1)
        self.assertEqual(InquiryItem.objects.count(), 1)
        data['message'] = 'Изменено'
        self.assertEqual(self.send(data).status_code, 409)
        self.assertEqual(self.send(self.payload(idempotency_key=data['idempotency_key']), Client()).status_code, 409)

    def test_untrusted_product_values_are_ignored_and_snapshot_survives(self):
        self.send(self.payload(items=[{'uid': '921477712992', 'title': 'Подмена', 'price': 1}]))
        item = InquiryItem.objects.get()
        self.assertNotEqual(item.title, 'Подмена')
        self.assertEqual(item.price_label, 'Индивидуальный расчёт')
        Product.objects.filter(uid='921477712992').update(title='Новое имя')
        item.refresh_from_db()
        self.assertNotEqual(item.title, 'Новое имя')

    def test_invalid_uid_consent_email_and_mode(self):
        for changes in [{'items': [{'uid': 'unknown'}]}, {'consent': False}, {'email': 'bad'},
                        {'mode': 'general'}, {'policy_version': 'old'}, {'items': []},
                        {'items': [{'uid': '836580342752'}, {'uid': '836580342752'}]}]:
            self.assertEqual(self.send(self.payload(**changes)).status_code, 400)
        self.assertEqual(Inquiry.objects.count(), 0)

    def test_general_gift_without_product(self):
        response = self.send(self.payload(mode='general', items=[], message='', gift_context={'recipient': 'Супруге', 'occasion': 'Годовщина', 'budget': ''}))
        self.assertEqual(response.status_code, 201)
        self.assertEqual(InquiryItem.objects.count(), 0)

    def test_staging_blocks_real_contacts(self):
        self.assertEqual(self.send(self.payload(synthetic=False)).status_code, 503)
        self.assertEqual(self.send(self.payload(email='real@gmail.com')).status_code, 400)

    def test_session_exists_before_first_submission(self):
        self.client.get('/')
        self.assertTrue(self.client.cookies.get(settings.SESSION_COOKIE_NAME))
        data = self.payload()
        self.assertEqual(self.send(data).status_code, 201)
        self.assertEqual(self.send(data).status_code, 200)
        self.assertEqual(Inquiry.objects.count(), 1)

    def test_rate_limit_is_durable(self):
        for _ in range(12):
            self.assertEqual(self.send(self.payload()).status_code, 201)
        self.assertEqual(self.send(self.payload()).status_code, 429)

    def test_csrf_is_enforced(self):
        client = Client(enforce_csrf_checks=True)
        self.assertEqual(self.send(self.payload(), client).status_code, 403)
        client.get('/')
        response = client.post('/api/inquiries/', json.dumps(self.payload()), content_type='application/json',
            HTTP_X_CSRFTOKEN=client.cookies['csrftoken'].value)
        self.assertEqual(response.status_code, 201)

    def test_admin_and_inquiry_data_are_private(self):
        self.send(self.payload())
        pk = Inquiry.objects.get().id
        self.assertEqual(self.client.get('/admin/shop/inquiry/').status_code, 302)
        self.assertEqual(self.client.get(f'/api/inquiries/{pk}/').status_code, 404)
        self.assertEqual(self.client.get('/api/inquiries/').status_code, 405)
        self.assertNotContains(self.client.get('/catalog/'), 'synthetic@example.com')

    def test_search_and_prices_cover_whole_catalog(self):
        response = self.client.get('/catalog/', {'q': 'изумруд'})
        self.assertEqual(response.context['count'], 2)
        response = self.client.get('/catalog/', {'sort': 'asc'})
        items = list(response.context['products'])
        self.assertEqual(len(items),20)
        self.assertTrue(all(p.price_mode=='on_request' for p in items))
        self.assertEqual(len({p.title for p in items}),20)
        self.assertIsNone(items[-1].price_amount)
        p = Product.objects.get(uid='836580342752')
        self.assertEqual(self.client.get(p.get_absolute_url()).status_code, 200)
        self.assertRedirects(self.client.get('/?item=836580342752'), p.get_absolute_url(), status_code=301)
        self.assertEqual(self.client.get('/?item=unknown').status_code, 404)

    @override_settings(EMAIL_HOST='smtp.example.com', DEFAULT_FROM_EMAIL='sender@example.com', EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
    def test_notification_pipeline_and_synthetic_exclusion(self):
        self.send(self.payload())
        call_command('deliver_inquiries', verbosity=0)
        from django.core import mail
        self.assertEqual(len(getattr(mail, 'outbox', [])), 0)
        inquiry = Inquiry.objects.get()
        inquiry.synthetic = False
        inquiry.save()
        call_command('deliver_inquiries', verbosity=0)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ['davakov75@gmail.com'])
        self.assertIn('836580342752', mail.outbox[0].body)
        call_command('deliver_inquiries', verbosity=0)
        self.assertEqual(len(mail.outbox), 1)

    @override_settings(EMAIL_HOST='smtp.example.com', DEFAULT_FROM_EMAIL='sender@example.com')
    @patch('shop.management.commands.deliver_inquiries.EmailMessage.send', side_effect=OSError)
    def test_delivery_failure_preserves_request(self, send):
        self.send(self.payload())
        Inquiry.objects.update(synthetic=False)
        call_command('deliver_inquiries', verbosity=0)
        inquiry = Inquiry.objects.get()
        self.assertEqual(inquiry.email_status, 'failed')
        self.assertEqual(inquiry.items.count(), 1)
        self.assertIsNotNone(inquiry.email_next_attempt)

    @override_settings(EMAIL_HOST='smtp.example.com', DEFAULT_FROM_EMAIL='DaVolshebnik <sender@example.com>', EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
    def test_explicit_synthetic_delivery_is_labelled_and_not_repeated(self):
        self.send(self.payload())
        inquiry = Inquiry.objects.get()
        call_command('deliver_inquiries', test_inquiry=inquiry.id, verbosity=0)
        from django.core import mail
        self.assertEqual(len(mail.outbox), 1)
        self.assertTrue(mail.outbox[0].subject.startswith('[ТЕСТ]'))
        self.assertEqual(mail.outbox[0].reply_to, ['synthetic@example.com'])
        self.assertIn('@example.com>', mail.outbox[0].extra_headers['Message-ID'])
        call_command('deliver_inquiries', test_inquiry=inquiry.id, verbosity=0)
        self.assertEqual(len(mail.outbox), 1)

    def test_catalog_pagination_counts_all_matches_and_import_refreshes_card(self):
        for n in range(30):
            Product.objects.create(uid=f'qa{n}',slug=f'qa-{n}',title=f'Контрольная модель {n}',category='rings',category_name='Кольца',price_mode='on_request',description='Только тест')
        response=self.client.get('/catalog/',{'category':'rings','q':'Контрольная'})
        self.assertEqual(response.context['count'],30)
        self.assertEqual(len(response.context['products']),24)
        response=self.client.get('/catalog/',{'category':'rings','q':'Контрольная','page':2})
        self.assertEqual(response.context['count'],30)
        self.assertEqual(len(response.context['products']),6)
        import tempfile
        from pathlib import Path
        original=json.loads(Path(settings.BASE_DIR/'VolshebnikDA/handoff-2026-11-12/data/catalog-normalized-2026-11-12.json').read_text())
        sample=original['products'][0]
        sample['title']='Изменённый источник для проверки'
        with tempfile.NamedTemporaryFile(mode='w',suffix='.json') as stream:
            json.dump(original,stream);stream.flush();call_command('import_catalog',source=stream.name,verbosity=0)
        obj=Product.objects.get(uid=sample['source_uid'])
        self.assertContains(self.client.get(obj.get_absolute_url()),'Изменённый источник для проверки')
        self.assertEqual(Product.objects.filter(uid=sample['source_uid']).count(),1)
        self.assertEqual(obj.source_data['price'],sample['price'])
        self.assertEqual(obj.price_mode,'on_request')

    def test_product_browsing_never_links_hidden_models(self):
        models=list(Product.objects.all())
        current,hidden=models[0],models[1]
        hidden.visible=False;hidden.save(update_fields=['visible'])
        response=self.client.get(current.get_absolute_url())
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.context['product_total'],19)
        self.assertIsNone(response.context['previous_product'])
        self.assertEqual(response.context['next_product'].pk,models[2].pk)
        self.assertNotContains(response,hidden.get_absolute_url())
        self.assertNotIn(current.pk,[p.pk for p in response.context['related_products']])

    def test_gallery_controls_only_describe_available_photographs(self):
        one=Product.objects.get(uid='836580342752')
        three=Product.objects.get(uid='970486417692')
        first=self.client.get(one.get_absolute_url(),{'fragment':'1'})
        several=self.client.get(three.get_absolute_url(),{'fragment':'1'})
        self.assertEqual(first.content.count(b'data-gallery-slide'),1)
        self.assertNotContains(first,'data-gallery-step')
        self.assertEqual(several.content.count(b'data-gallery-slide'),3)
        self.assertContains(several,'Фото 1 из 3')
        self.assertContains(several,three.title)
        one.images.all().delete()
        missing=self.client.get(one.get_absolute_url(),{'fragment':'1'})
        self.assertEqual(missing.status_code,200)
        self.assertContains(missing,'Фото пока не добавлены.')
        self.assertNotContains(missing,'data-zoom="')
