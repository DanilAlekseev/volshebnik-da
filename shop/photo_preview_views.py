"""Temporary, unlisted photo treatment study. Never alters catalogue image rows."""
import json
from django.conf import settings
from django.http import Http404
from django.shortcuts import render
from django.views.decorators.http import require_safe
from .models import Product
from .views import common


@require_safe
def worn_photos(request):
    path = settings.BASE_DIR / 'data/worn-photo-preview-2026-11-23.json'
    if not path.exists():
        raise Http404
    manifest = json.loads(path.read_text())
    products = {p.uid:p for p in Product.objects.filter(visible=True, uid__in=[r['uid'] for r in manifest['products']]).prefetch_related('images')}
    rows = [{**row, 'product':products[row['uid']]} for row in manifest['products'] if row['uid'] in products]
    response = render(request, 'shop/worn_photo_preview.html', {**common(request), 'title':'Фотографии на человеке — сравнение вариантов', 'photo_studies':rows})
    response['X-Robots-Tag'] = 'noindex, nofollow, noarchive'
    response['Cache-Control'] = 'no-store'
    return response
