"""Public presentation rules; original source data remains unchanged for provenance."""
import re


def has_reviewed_photos(product):
    from django.db.models import Q
    return product.images.filter(Q(original_url__startswith='https://cloud.mail.ru/stock/') | Q(original_url__contains='#retouched-from=') | Q(original_url__contains='#styled-from=')).exists()

def recommended_products(queryset):
    from django.db.models import OuterRef, Subquery, Case, When, Value, IntegerField
    from .models import ProductImage
    cover = ProductImage.objects.filter(product_id=OuterRef('pk')).order_by('order','id')
    return queryset.annotate(cover_width=Subquery(cover.values('width')[:1]), cover_origin=Subquery(cover.values('original_url')[:1])).annotate(
        photo_rank=Case(When(cover_origin__contains='#retouched-from=', then=Value(1)), When(cover_width__gte=900, then=Value(0)), default=Value(1), output_field=IntegerField())
    ).order_by('photo_rank','order','id')

def public_title(item):
    title=item['title']
    cuts=[]
    for field in item.get('characteristics',[]):
        match=re.search(r'Огранка:\s*([^,]+)',field.get('value',''))
        if match and match.group(1).lower() not in cuts:
            cuts.append(match.group(1).lower())
    detail=' / '.join(cuts) if cuts else 'модель '+item['source_uid'][-6:]
    # Two round-cut settings can have different numbers of stones.
    if cuts==['круг']:
        quantities=[int(x) for f in item.get('characteristics',[]) for x in re.findall(r'количество:\s*(\d+)\s*шт',f.get('value',''))]
        if quantities:
            detail+=' · '+str(sum(quantities))+' шт.'
    return title+' · '+detail

def public_characteristics(fields):
    return [f for f in fields if not any(term in f.get('title','').casefold() for term in ('стоимость','цена'))]

COST_TEXT='Стоимость рассчитывается индивидуально после уточнения модели, размера, параметров металла, камней и подтверждённых изменений. Исполнение, стоимость, сроки и условия согласуются до заказа.'

def public_tabs(tabs):
    return [{**tab,'text':COST_TEXT if 'стоимост' in tab.get('title','').lower() else tab.get('text','')} for tab in tabs]
