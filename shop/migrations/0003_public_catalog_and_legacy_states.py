"""Public presentation rules; original source data remains unchanged for provenance."""
import re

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

from django.db import migrations

def update(apps,schema_editor):
    Product=apps.get_model('shop','Product')
    Inquiry=apps.get_model('shop','Inquiry')
    for obj in Product.objects.all().iterator():
        if obj.source_data.get('source_uid'):
            obj.title=public_title(obj.source_data)
        obj.price_mode='on_request';obj.price_amount=None
        obj.characteristics=public_characteristics(obj.characteristics)
        obj.tabs=public_tabs(obj.tabs)
        obj.save(update_fields=['title','price_mode','price_amount','characteristics','tabs'])
    Inquiry.objects.filter(mode='general').update(request_type='discuss_gift')
    Inquiry.objects.filter(status='contacted').update(client_status='preparing')
    Inquiry.objects.filter(status='closed').update(client_status='closed')

class Migration(migrations.Migration):
    dependencies=[('shop','0002_inquiry_client_status_inquiry_internal_note_and_more')]
    operations=[migrations.RunPython(update,migrations.RunPython.noop)]
