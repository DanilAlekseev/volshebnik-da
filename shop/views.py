import hashlib
import json
import time
import uuid
from pathlib import Path
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.db.models import F
from django.http import JsonResponse, HttpResponse, Http404, FileResponse
from django.shortcuts import render, get_object_or_404, redirect
from django.utils import timezone
from django.views.decorators.http import require_POST
from django.views.decorators.cache import never_cache
from .models import Product, Inquiry, InquiryItem, SubmissionWindow, EditorialMaterial

CATEGORIES = [('rings', 'Кольца'), ('earrings', 'Серьги'), ('bracelets', 'Браслеты'), ('necklaces', 'Колье и подвески')]

def common(request):
    # Establish the session before the first POST, so a lost response can be retried
    # with the same idempotency binding even when the save already succeeded.
    if not request.session.session_key:
        request.session.create()
    materials=list(EditorialMaterial.objects.filter(published=True,confirmed=True,rights_confirmed=True).select_related('product'))
    stories=[m for m in materials if m.kind=='story']
    return {'has_stories':bool(stories),'gift_story':stories[0] if stories else None,'production_materials':[m for m in materials if m.kind=='production'], 'preview': not settings.PUBLIC_RELEASE, 'policy_version': settings.POLICY_VERSION,
        'inquiries_enabled': settings.REAL_INQUIRIES_ENABLED,
        'page_canonical': settings.SITE_URL + request.path, 'recipient': settings.INQUIRY_RECIPIENT,
        'hero_url': '/media/' + hashlib.sha256(b'https://static.tildacdn.com/tild3063-3263-4461-a566-313964366438/Frame_62.png').hexdigest() + '.webp'}

def home(request):
    if request.GET.get('item'):
        item = Product.objects.filter(uid=request.GET['item'], visible=True).first()
        if item:
            return redirect(item.get_absolute_url(), permanent=True)
        return render(request, 'shop/missing.html', {**common(request), 'title': 'Украшение не найдено'}, status=404)
    products = list(Product.objects.filter(visible=True).prefetch_related('images'))
    featured = [next((p for p in products if p.uid == uid), None) for uid in ['921477712992','146499419572','412114513932','135239968252']]
    return render(request, 'shop/home.html', {**common(request), 'featured': [p for p in featured if p], 'title': 'Волшебник драгоценных подарков — ювелирный клуб'})

def catalog(request):
    from .catalog_policy import recommended_products
    from .catalog_presentation import collection_choices, presentation
    from urllib.parse import urlencode
    products = recommended_products(Product.objects.filter(visible=True)).prefetch_related('images')
    all_models = list(products)
    counts = {key: products.filter(category=key).count() for key, _ in CATEGORIES}
    total = products.count()
    category = request.GET.get('category', '')
    q = request.GET.get('q', '')[:120].strip()
    sort = request.GET.get('sort', '')
    stone = request.GET.get('stone','')
    collection = request.GET.get('collection', '')
    if stone=='emerald':
        from django.db.models import Q
        products=products.filter(Q(title__icontains='изумруд') | Q(source_data__stone_tags__contains=['emerald']))
    elif stone=='diamond':
        from django.db.models import Q
        products=products.filter(Q(title__icontains='бриллиант') | Q(source_data__stone_tags__contains=['diamond']))
    else:
        stone=''
    if category in dict(CATEGORIES):
        products = products.filter(category=category)
    else:
        category = ''
    collections = collection_choices(all_models, category)
    definitions = {c['key']: c for c in presentation()['collections']}
    if collection in definitions:
        products = products.filter(uid__in=definitions[collection]['uids'])
    else:
        collection = ''
    for choice in collections:
        choice['url'] = '/catalog/?' + urlencode({**({'category': category} if category else {}), 'collection': choice['key']})
    if q:
        from django.db.models import Q
        named_uids = [uid for uid, name in presentation()['titles'].items() if q.casefold() in name.casefold()]
        products = products.filter(Q(title__icontains=q) | Q(uid__icontains=q) | Q(sku__icontains=q) | Q(uid__in=named_uids))
    if sort in ('name', 'name_desc'):
        from django.db.models import Case, When, Value, CharField
        from django.db.models.functions import Lower
        products = products.annotate(editorial_name=Case(*[When(uid=uid, then=Value(name)) for uid, name in presentation()['titles'].items()], default=F('title'), output_field=CharField()))
    if sort == 'name':
        products = products.order_by(Lower('editorial_name'), 'uid')
    elif sort == 'name_desc':
        products = products.order_by(Lower('editorial_name').desc(), 'uid')
    elif sort:
        sort = ''
    from django.core.paginator import Paginator
    count=products.count()
    count_word = 'модель' if count % 10 == 1 and count % 100 != 11 else 'модели' if count % 10 in (2,3,4) and count % 100 not in (12,13,14) else 'моделей'
    page=Paginator(products,24).get_page(request.GET.get('page'))
    params=request.GET.copy();params.pop('fragment',None);params.pop('page',None)
    headings = {'rings': ('Кольца', 'Для обещаний, признаний и ваших личных историй.', '970486417692'),
        'earrings': ('Серьги', 'Лёгкий жест. Выразительный акцент. Ваш характер.', '146499419572'),
        'bracelets': ('Браслеты', 'Свет, который следует за каждым движением.', '135239968252'),
        'necklaces': ('Колье и подвески', 'Личные знаки, которые хочется носить близко к сердцу.', '412114513932'),
        '': ('Украшения', 'Больше смысла. Больше вашего. Больше ценности в самом украшении.', '970486417692')}
    heading, intro, hero_uid = headings[category]
    hero_product = next((p for p in all_models if p.uid == hero_uid), all_models[0] if all_models else None)
    floral = '/static/editorial/rings-flowers.webp' if (settings.BASE_DIR / 'static/editorial/rings-flowers.webp').is_file() and category in ('', 'rings') else ''
    portrait = '/static/editorial/earrings-portrait.webp' if (settings.BASE_DIR / 'static/editorial/earrings-portrait.webp').is_file() else ''
    editorial_horizontal = '/static/editorial/solitaire-horizontal-v2.webp'
    editorial_vertical = '/static/editorial/solitaire-vertical-v2.webp'
    if category == 'earrings':
        editorial_horizontal = '/static/editorial/earrings-horizontal-v2.webp'
        editorial_vertical = portrait
    elif category in ('bracelets', 'necklaces'):
        editorial_horizontal = '/static/editorial/gift-stilllife-horizontal-v2.webp'
        editorial_vertical = editorial_horizontal
    context = {**common(request), 'products': page.object_list, 'page_obj':page, 'filter_query':params.urlencode(), 'count': count, 'total': total,
        'categories': [{'key': key, 'name': name, 'count': counts[key]} for key, name in CATEGORIES],
        'category': category, 'query': q, 'sort': sort, 'stone':stone, 'collection':collection, 'count_label':f'{count} {count_word}',
        'collections':collections, 'current_collection':definitions.get(collection), 'catalog_heading':heading, 'catalog_intro':intro,
        'hero_product':hero_product, 'floral_banner':floral, 'portrait_banner':portrait,
        'editorial_horizontal':editorial_horizontal, 'editorial_vertical':editorial_vertical,
        'show_editorial': not q and not stone and page.number == 1,
        'title': heading + ' — DAVOLSHEBNIK'}
    return render(request, 'shop/catalog_results.html' if request.GET.get('fragment') == '1' else 'shop/catalog.html', context)

def product(request, slug):
    p = get_object_or_404(Product.objects.prefetch_related('images'), slug=slug, visible=True)
    from .catalog_policy import recommended_products
    catalog = list(recommended_products(Product.objects.filter(visible=True)).only('id','uid','slug','title','order'))
    position = next(i for i, model in enumerate(catalog) if model.pk == p.pk)
    context = {'product':p, 'product_position':position+1, 'product_total':len(catalog),
        'previous_product':catalog[position-1] if position else None,
        'next_product':catalog[position+1] if position+1<len(catalog) else None}
    if request.GET.get('fragment') == '1':
        return render(request, 'shop/product_content.html', context)
    candidates = Product.objects.filter(visible=True).exclude(pk=p.pk).prefetch_related('images')
    related = list(candidates.filter(category=p.category)[:6])
    if len(related)<4:
        related += list(candidates.exclude(pk__in=[model.pk for model in related])[:4-len(related)])
    return render(request, 'shop/product.html', {**common(request), **context, 'related_products':related,
        'title':p.title+' — DaVolshebnik'})

def selection(request):
    products = Product.objects.filter(visible=True).prefetch_related('images')
    return render(request, 'shop/selection.html', {**common(request), 'products': products, 'title': 'Избранное — DaVolshebnik'})

def privacy(request):
    return render(request, 'shop/privacy.html', {**common(request), 'title': 'Обработка персональных данных — DaVolshebnik'})

def information(request, page):
    titles = {'help': 'Помощь с выбором подарка', 'terms': 'Оплата, доставка и гарантия',
        'documents': 'Документы', 'club':'Как устроен клуб', 'contact': 'Обсудить подарок'}
    if page not in titles:
        raise Http404
    return render(request, f'shop/{page}.html', {**common(request), 'title': titles[page] + ' — DaVolshebnik'})

def media(request, filename):
    # Flat, content-addressed image storage; no arbitrary filesystem traversal.
    import re
    if not re.fullmatch(r'[a-f0-9]{64}(?:-\d+)?\.webp', filename):
        raise Http404
    path = settings.MEDIA_ROOT / filename
    if not path.is_file():
        raise Http404
    response = FileResponse(path.open('rb'), content_type='image/webp')
    response['Cache-Control'] = 'public, max-age=31536000, immutable'
    return response

@require_POST
def inquiry(request):
    if len(request.body) > 24000:
        return JsonResponse({'error': 'Слишком длинное обращение.'}, status=413)
    try:
        data = json.loads(request.body)
        if not isinstance(data, dict):
            raise ValueError
        key = uuid.UUID(str(data.get('idempotency_key', '')))
        name = data.get('full_name', '').strip()
        email = data.get('email', '').strip()
        message = data.get('message', '').strip()
        mode = data.get('mode')
        request_type = data.get('request_type', 'discuss_gift' if mode == 'general' else 'quote_request')
        source_path = data.get('source_path', '')
        if request_type not in ('quote_request', 'discuss_gift') or not isinstance(source_path, str) or len(source_path)>300 or (source_path and (not source_path.startswith('/') or source_path.startswith('//') or '?' in source_path or '#' in source_path or any(ord(c)<32 for c in source_path))):
            raise ValueError
        email = email.casefold()
        items = data.get('items', [])
        context = data.get('gift_context', {})
        if data.get('website'):
            return JsonResponse({'error': 'Не удалось отправить обращение.'}, status=400)
        if not 2 <= len(name) <= 120 or len(email) > 254 or len(message) > 3000:
            raise ValueError('Проверьте имя, email и длину пожеланий.')
        validate_email(email)
        if data.get('consent') is not True or data.get('policy_version') != settings.POLICY_VERSION:
            raise ValueError('Подтвердите согласие с текущей редакцией политики.')
        if mode not in ('direct', 'selection', 'general') or not isinstance(items, list) or len(items) > 20:
            raise ValueError('Проверьте состав обращения.')
        if mode == 'direct' and len(items) != 1 or mode == 'selection' and not items or mode == 'general' and items:
            raise ValueError('Состав обращения не соответствует выбранному действию.')
        if not isinstance(context, dict) or set(context) - {'recipient', 'occasion', 'budget'}:
            raise ValueError('Проверьте сведения о подарке.')
        if any(not isinstance(v, str) or len(v) > 200 for v in context.values()):
            raise ValueError('Слишком длинные сведения о подарке.')
        if mode == 'general' and not message and not any(context.values()):
            raise ValueError('Расскажите немного о подарке или задайте вопрос.')
        parsed = []
        for item in items:
            if not isinstance(item, dict) or not isinstance(item.get('uid'), str) or not isinstance(item.get('note', ''), str) or len(item.get('note', '')) > 500:
                raise ValueError('Проверьте пожелания к изделию.')
            parsed.append({'uid': item['uid'], 'note': item.get('note', '').strip()})
        if len({i['uid'] for i in parsed}) != len(parsed):
            raise ValueError('Модель повторяется в обращении.')
        products = {p.uid: p for p in Product.objects.filter(uid__in=[i['uid'] for i in parsed], visible=True)}
        if len(products) != len(parsed):
            raise ValueError('Одно из изделий недоступно. Обновите подборку.')
    except (ValueError, TypeError, AttributeError, ValidationError, KeyError):
        return JsonResponse({'error': 'Проверьте имя, email, согласие и состав обращения. Пожелания — до 3000 знаков.'}, status=400)
    if getattr(settings,'REVIEW_COPY',False) and not email.endswith('@example.com'):
        return JsonResponse({'error':'Для теста используйте адрес на example.com.'},status=400)
    if getattr(settings,'REQUIRE_VERIFIED_QUOTES',False) and request_type=='quote_request':
        from .portal_views import current_client
        client=current_client(request)
        if not client or not client.verified_at or client.email!=email:
            return JsonResponse({'error':'Сначала подтвердите email и вернитесь к сохранённому выбору.'},status=403)
    from .notifications import is_acceptance_email
    acceptance=is_acceptance_email(email)
    synthetic = bool(getattr(settings,'REVIEW_COPY',False)) or acceptance or data.get('synthetic') is True and not settings.PUBLIC_RELEASE
    if synthetic and not acceptance and not email.endswith('@example.com'):
        return JsonResponse({'error': 'Для теста используйте адрес на example.com.'}, status=400)
    if not settings.REAL_INQUIRIES_ENABLED and not synthetic:
        return JsonResponse({'error': 'Это предварительная версия. Приём обращений откроется после запуска сайта.'}, status=503)
    normalized = {'request_type':request_type, 'source_path':source_path, 'mode': mode, 'name': name, 'email': email, 'message': message, 'items': parsed,
        'gift_context': context, 'policy': settings.POLICY_VERSION, 'synthetic': synthetic}
    digest = hashlib.sha256(json.dumps(normalized, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    # A session binding stops a different browser from probing an idempotency key.
    if not request.session.session_key:
        request.session.create()
    session_key = request.session.session_key
    digest = hashlib.sha256((digest + session_key).encode()).hexdigest()
    prior = Inquiry.objects.filter(idempotency_key=key).first()
    if prior:
        if prior.payload_hash != digest:
            return JsonResponse({'error': 'Повтор изменён. Отправьте новое обращение.'}, status=409)
        return JsonResponse({'ok': True, 'reference': str(prior.id)[:8], 'synthetic': prior.synthetic})
    # Durable rate limit shared by all workers; identity contains no plain IP/contact.
    ip = request.META.get('REMOTE_ADDR', '')
    if settings.TRUST_PROXY:
        import ipaddress
        try:
            ip = str(ipaddress.ip_address(request.META.get('HTTP_X_VOLSHEBNIK_CLIENT_IP', ip)))
        except ValueError:
            pass
    rate_key = hashlib.sha256(f'{settings.SECRET_KEY}:{ip}:{int(time.time() // 3600)}'.encode()).hexdigest()
    with transaction.atomic():
        window, _ = SubmissionWindow.objects.get_or_create(key=rate_key)
        window = SubmissionWindow.objects.select_for_update().get(pk=window.pk)
        if window.count >= 12:
            return JsonResponse({'error': 'Слишком много попыток. Попробуйте позднее.'}, status=429)
        window.count += 1
        window.save(update_fields=['count'])
        obj, created = Inquiry.objects.get_or_create(idempotency_key=key, defaults={
            'payload_hash': digest, 'request_type':request_type, 'source_path':source_path, 'mode': mode, 'full_name': name, 'email': email, 'message': message,
            'gift_context': context, 'policy_version': settings.POLICY_VERSION, 'synthetic': synthetic})
        if not created and obj.payload_hash != digest:
            return JsonResponse({'error': 'Повтор изменён. Отправьте новое обращение.'}, status=409)
        if created:
            from .portal_views import current_client
            from .portal_services import event
            client = current_client(request)
            if client and client.verified_at and client.email == email:
                obj.owner = client
                obj.save(update_fields=['owner'])
            event(obj,None,'received','Обращение получено. Клуб изучит пожелания и свяжется с вами.')
            for item in parsed:
                p = products[item['uid']]
                InquiryItem.objects.create(inquiry=obj, product=p, product_uid=p.uid, title=p.title,
                    price_label=p.price_label, note=item['note'])
    return JsonResponse({'ok': True, 'reference': str(obj.id)[:8], 'synthetic': synthetic}, status=201 if created else 200)

def robots(request):
    body = 'User-agent: *\n' + ('Allow: /\nDisallow: /admin/\nDisallow: /api/\nDisallow: /account/\nSitemap: https://davolshebnik.ru/sitemap.xml\n' if settings.PUBLIC_RELEASE else 'Disallow: /\n')
    return HttpResponse(body, content_type='text/plain')

def sitemap(request):
    from xml.sax.saxutils import escape
    paths = ['/', '/club/', '/catalog/', '/personalization/', '/help/', '/terms/', '/documents/', '/contact/', '/privacy/'] + [p.get_absolute_url() for p in Product.objects.filter(visible=True)]
    return HttpResponse('<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">' + ''.join('<url><loc>' + escape(settings.SITE_URL + p) + '</loc></url>' for p in paths) + '</urlset>', content_type='application/xml')

def health(request):
    from django.db import connection
    with connection.cursor() as cursor:
        cursor.execute('SELECT 1')
    return JsonResponse({'status': 'ok'})

def public_products(request):
    products = Product.objects.filter(visible=True).prefetch_related('images')
    return JsonResponse({'products': [{'uid': p.uid, 'title': p.catalogue_name, 'price': p.price_label,
        'url': p.get_absolute_url(), 'image': p.cover.thumbnail_url if p.cover else ''} for p in products]})

def missing(request, exception=None):
    return render(request, 'shop/missing.html', {**common(request), 'title': 'Страница не найдена'}, status=404)


def personalization(request):
    model=Product.objects.filter(uid='921477712992',visible=True).prefetch_related('images').first()
    return render(request,'shop/personalization.html',{**common(request),'model':model,'examples':EditorialMaterial.objects.filter(kind='personalization',published=True,confirmed=True,rights_confirmed=True),'title':'Личные детали подарка — DaVolshebnik'})


def editorial(request, kind):
    materials=EditorialMaterial.objects.filter(kind=kind,published=True,confirmed=True,rights_confirmed=True).select_related('product')
    if not materials.exists():
        raise Http404
    return render(request,'shop/editorial.html',{**common(request),'materials':materials,'title':('Истории подарков' if kind=='story' else 'О производстве')+' — DaVolshebnik'})

@never_cache
def editorial_image(request, material_id, second=False):
    materials=EditorialMaterial.objects.all()
    if not (request.user.is_authenticated and request.user.has_perm('shop.view_editorialmaterial')):
        materials=materials.filter(published=True,confirmed=True,rights_confirmed=True)
    obj=get_object_or_404(materials,pk=material_id)
    image=obj.second_image if second else obj.image
    if not image:
        raise Http404
    import mimetypes
    try:
        return FileResponse(image.open('rb'),content_type=mimetypes.guess_type(image.name)[0] or 'application/octet-stream')
    except FileNotFoundError:
        raise Http404


def story_detail(request, material_id):
    material=get_object_or_404(EditorialMaterial,pk=material_id,kind='story',published=True,confirmed=True,rights_confirmed=True)
    return render(request,'shop/story_detail.html',{**common(request),'material':material,'title':material.title+' — DaVolshebnik'})
