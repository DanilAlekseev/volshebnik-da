"""Reviewed editorial catalogue: stable UIDs; no changes to historical order data."""
import json
from functools import lru_cache
from django.conf import settings


@lru_cache(maxsize=1)
def presentation():
    return json.loads((settings.BASE_DIR / 'data/catalog-presentation-2026-11-20.json').read_text())


def catalogue_name(product):
    return presentation()['titles'].get(product.uid, product.display_title)


def catalogue_description(product):
    noun = {'rings':'Кольцо', 'earrings':'Серьги', 'bracelets':'Браслет', 'necklaces':'Колье / подвеска'}.get(product.category, product.category_name)
    if product.sku:
        cuts = [f['value'] for f in product.characteristics if f.get('title') == 'Огранка']
        return noun + ('. Огранка: ' + cuts[0].lower() if cuts else '')
    detail = product.display_detail
    if not detail or detail.startswith('модель '):
        return noun + ' из белого золота'
    return noun + '. Огранка: ' + detail.partition(' · ')[0]


def collection_choices(products, category=''):
    models = {p.uid: p for p in products}
    choices = []
    for definition in presentation()['collections']:
        members = [models[uid] for uid in definition['uids'] if uid in models and (not category or models[uid].category == category)]
        if not members:
            continue
        cover = next((p for p in members if p.uid == definition['cover_uid']), None)
        if cover is None:
            cover = next((p for p in members if p.cover and p.cover.width >= 900), members[0])
        choices.append({**definition, 'cover': cover, 'count': len(members)})
    return choices
