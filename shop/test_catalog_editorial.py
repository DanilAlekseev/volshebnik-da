import json
import tempfile
from pathlib import Path
from django.core.management import call_command
from django.test import TestCase
from shop.catalog_presentation import presentation
from shop.models import Product, ProductImage


class EditorialCatalogTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command('import_catalog', verbosity=0)
        call_command('import_moroz_catalog', verbosity=0)

    def test_curated_visibility_is_reversible_and_keeps_distinct_executions(self):
        before = list(Product.objects.order_by('uid').values('uid', 'visible'))
        images = list(ProductImage.objects.order_by('pk').values())
        with tempfile.TemporaryDirectory() as tmp:
            path = str(Path(tmp) / 'before.json')
            call_command('curate_catalog', snapshot=path, verbosity=0)
            self.assertEqual(Product.objects.count(), 68)
            self.assertEqual(Product.objects.filter(visible=True).count(), 60)
            self.assertEqual(list(ProductImage.objects.order_by('pk').values()), images)
            # The same image was supplied for three different stone shapes: preserve rows.
            for uid in ['moroz-fccff6995878622a810a', 'moroz-62978fea381b179ea52f', 'moroz-dd073fdcb17f01248c88']:
                self.assertTrue(Product.objects.filter(uid=uid).exists())
            self.assertTrue(Product.objects.get(uid='moroz-fccff6995878622a810a').visible)
            call_command('curate_catalog', restore=path, verbosity=0)
            self.assertEqual(list(Product.objects.order_by('uid').values('uid', 'visible')), before)

    def test_category_collection_and_search_combine_over_entire_catalog(self):
        response = self.client.get('/catalog/', {'category':'rings','collection':'colour-of-feeling'})
        self.assertEqual(response.status_code, 200)
        expected = Product.objects.filter(visible=True,category='rings',uid__in=presentation()['collections'][1]['uids'])
        self.assertEqual(response.context['count'], expected.count())
        self.assertEqual(response.context['catalog_heading'], 'Кольца')
        self.assertContains(response, 'Фильтр и сортировка')
        self.assertNotContains(response, 'category-tabs')
        response = self.client.get('/catalog/', {'q':'Полярная звезда'})
        self.assertEqual([p.uid for p in response.context['products']], ['921477712992'])
        response = self.client.get('/catalog/', {'collection':'does-not-exist','stone':'invalid','sort':'price'})
        self.assertEqual(response.context['count'], 68)
        self.assertEqual(response.context['collection'], '')
        self.assertEqual(response.context['sort'], '')

    def test_filter_fragment_contains_instant_product_data_but_no_hero(self):
        response = self.client.get('/catalog/', {'fragment':'1','category':'earrings','collection':'colour-of-feeling'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content.count(b'<template data-product-fragment='), len(response.context['products']))
        self.assertNotContains(response, '<section class="catalog-hero')
        self.assertNotContains(response, 'catalog-story-tile--portrait')
