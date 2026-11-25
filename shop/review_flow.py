"""Approved-home behaviour inside the isolated review copy."""
import hashlib
import json
import re
import uuid
from email import policy
from email.parser import BytesParser
from pathlib import Path
from django.conf import settings
from django.contrib.auth import login
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST, require_safe
from .models import AccessLink, ClientAccount, Inquiry, InquiryItem, Membership, Product, QuoteDraft
from .portal_services import client_for_email, consume_link, event, issue_link, normalize_email, rate_limit, client_ip
from .portal_views import current_client
from .views import common
from .notifications import dispatch

SCENES = [
    ('У витрины','Ряд украшений за стеклом. Можно присмотреться и понять, с чего начать выбор.','Смотреть каталог','#home-catalog'),
    ('Разговор у прилавка','Можно попросить помочь и спокойно сравнить варианты.','Обсудить подарок','#guest-help'),
    ('Читаем бирку','Бирка рассказывает о модели и её характеристиках. Расчёт по вашему исполнению даст производитель.','Как запросить расчёт','#how-it-works'),
    ('Модель на телефоне','Можно присмотреться к модели и вернуться к тому же украшению.','Открыть каталог','/catalog/'),
    ('Рассматриваем камень','Детали и характеристики можно рассмотреть в карточке изделия, а не только на общем снимке.','Посмотреть детали','/catalog/'),
    ('Выбираем серьги','Сравни форму и ракурсы настоящей пары в карточке украшения.','Смотреть серьги','/catalog/?category=earrings'),
    ('Подарок близкому','Представь, кому и к какому событию хочешь подарить украшение.','Обсудить идею','#guest-help'),
    ('Подбираем слова','Можно добавить личную деталь, если она доступна для выбранной модели.','Обсудить пожелание','#guest-help'),
]

SCENE_ASSETS = {'window': {'clip': 'showcase-v4/window-clip.webp', 'still': 'showcase-v4/window-still.jpg'}, 'encounter': {'clip': 'showcase-v4/encounter-clip.webp', 'still': 'showcase-v4/encounter-still.jpg'}, 'tag': {'clip': 'showcase-v4/tag-clip.gif', 'still': 'showcase-v4/tag-still.jpg'}, 'photo': {'clip': 'showcase-v4/photo-clip.webp', 'still': 'showcase-v4/photo-still.jpg'}, 'stone': {'clip': 'showcase-v4/stone-clip.webp', 'still': 'showcase-v4/stone-still.jpg'}, 'pair': {'clip': 'showcase-v4/pair-clip.webp', 'still': 'showcase-v4/pair-still.jpg'}, 'gift': {'clip': 'showcase-v4/gift-clip.webp', 'still': 'showcase-v4/gift-still.jpg'}, 'note': {'clip': 'showcase-v4/note-clip.webp', 'still': 'showcase-v4/note-still.jpg'}}
SCENES = [(*scene,SCENE_ASSETS[key]) for scene,key in zip(SCENES,['window', 'encounter', 'tag', 'photo', 'stone', 'pair', 'gift', 'note'])]

def home(request):
    if request.GET.get('item'):
        from .views import home as legacy_home
        return legacy_home(request)
    return render(request,'shop/home_approved.html',{**common(request),'title':'Продолжим знакомство — DAVOLSHEBNIK','scenes':SCENES})

def browser_digest(request):
    if not request.session.session_key:
        request.session.create()
    return salted_hmac('quote-draft-browser',request.session.session_key,algorithm='sha256').hexdigest()

def allowed_draft(request, draft_id):
    draft=get_object_or_404(QuoteDraft,pk=draft_id)
    client=current_client(request)
    if not ((client and client.verified_at and draft.owner_id==client.pk) or (not draft.owner_id and constant_time_compare(draft.session_digest,browser_digest(request)))):
        raise Http404
    return draft

def draft_rows(draft):
    products={p.uid:p for p in Product.objects.filter(uid__in=[i['uid'] for i in draft.items],visible=True).prefetch_related('images')}
    if len(products)!=len(draft.items):
        raise ValidationError('Одно из изделий сейчас недоступно. Вернитесь в каталог и уточните выбор.')
    return [{'product':products[item['uid']],'note':item['note']} for item in draft.items]

@require_POST
def create_draft(request):
    try:
        data=json.loads(request.body)
        key=uuid.UUID(data['intent_key'])
        items=data['items']
        if not isinstance(items,list) or not 1<=len(items)<=20:
            raise ValueError
        parsed=[]
        for item in items:
            uid=item['uid'];note=item.get('note','')
            if not isinstance(uid,str) or not isinstance(note,str) or len(note)>500:
                raise ValueError
            parsed.append({'uid':uid,'note':note.strip()})
        if len({i['uid'] for i in parsed})!=len(parsed) or Product.objects.filter(uid__in=[i['uid'] for i in parsed],visible=True).count()!=len(parsed):
            raise ValueError
        source=data.get('source_path','/catalog/')
        if not isinstance(source,str) or not source.startswith('/') or source.startswith('//') or len(source)>300 or any(c in source for c in ['?','#','\r','\n']):
            raise ValueError
    except (ValueError,KeyError,TypeError,AttributeError):
        return JsonResponse({'error':'Проверьте выбранные модели и пожелания.'},status=400)
    digest=browser_digest(request)
    client=current_client(request)
    with transaction.atomic():
        draft,created=QuoteDraft.objects.get_or_create(intent_key=key,defaults={'session_digest':digest,'items':parsed,'source_path':source,'owner':client if client and client.verified_at else None,'contact_email':client.email if client and client.verified_at else ''})
        if not created and (draft.items!=parsed or not (constant_time_compare(draft.session_digest,digest) or (client and draft.owner_id==client.pk))):
            return JsonResponse({'error':'Выбор изменился. Начните новый запрос.'},status=409)
    url=reverse('quote_review',args=[draft.pk]) if draft.owner_id else reverse('account_login')+'?draft='+str(draft.pk)
    return JsonResponse({'url':url,'draft':str(draft.pk),'created':created})

@never_cache
def sign_in(request):
    draft=None
    if request.GET.get('draft'):
        try:draft=allowed_draft(request,uuid.UUID(request.GET['draft']))
        except (ValueError,ValidationError):raise Http404
    client=current_client(request)
    if client:
        return redirect('quote_review',draft.pk) if draft and draft.owner_id==client.pk else redirect('account')
    context={**common(request),'title':'Вступай в клуб — DAVOLSHEBNIK','draft':draft,'rows':draft_rows(draft) if draft else []}
    if request.method=='POST':
        try:
            email=normalize_email(request.POST.get('email',''))
            if settings.REVIEW_COPY and not email.endswith('@example.com'):
                raise ValidationError('Для теста используйте вымышленный адрес на example.com.')
            if draft and draft.expires_at<=timezone.now():
                raise ValidationError('Срок хранения выбора истёк. Откройте каталог и выберите изделие заново.')
            if not rate_limit('review-login-ip',client_ip(request),30) or not rate_limit('review-login-email',email,8):
                raise ValidationError('Слишком много запросов. Попробуйте позднее.')
            target=client_for_email(email,synthetic=True)
            if not target.user.is_active:
                raise ValidationError('Не удалось подготовить ссылку. Обратитесь в клуб.')
            if draft:
                draft.contact_email=email;draft.save(update_fields=['contact_email','updated_at'])
            link=issue_link(target,delivery='email')
            link.quote_draft=draft;link.save(update_fields=['quote_draft'])
            dispatch(link)
            context['requested']=True
            context['resend_url']=request.get_full_path()
        except ValidationError as exc:
            context['error']=' '.join(exc.messages)
    return render(request,'shop/account/review_login.html',context)

@never_cache
def access(request,link_id):
    link=get_object_or_404(AccessLink.objects.select_related('client','quote_draft'),pk=link_id)
    context={**common(request),'title':'Подтвердите вход — DAVOLSHEBNIK','link':link,'key':request.POST.get('key','')}
    unavailable=bool(link.used_at or link.revoked_at or link.expires_at<=timezone.now())
    if request.method=='POST' and not unavailable:
        if not rate_limit('review-consume',client_ip(request),40):
            context['error']='Слишком много попыток. Попробуйте позднее.'
        else:
            client=consume_link(link.pk,request.POST.get('key',''))
            if client:
                login(request,client.user,backend='django.contrib.auth.backends.ModelBackend')
                request.session.set_expiry(12*3600)
                draft=link.quote_draft
                if draft and draft.contact_email==client.email and draft.expires_at>timezone.now():
                    with transaction.atomic():
                        draft=QuoteDraft.objects.select_for_update().get(pk=draft.pk)
                        if draft.owner_id not in (None,client.pk):raise Http404
                        draft.owner=client;draft.save(update_fields=['owner','updated_at'])
                    return redirect('quote_review',draft.pk)
                return redirect('account')
            context['error']='Ссылка недоступна: проверьте полную ссылку из письма.'
    if unavailable:
        context['error']='Срок ссылки истёк, она уже использована или отозвана. Запросите новую — сохранённый выбор останется.'
    return render(request,'shop/account/review_access.html',context,status=400 if request.method=='POST' and context.get('error') else 200)

@require_POST
@never_cache
def resend(request,link_id):
    link=get_object_or_404(AccessLink.objects.select_related('client','quote_draft'),pk=link_id)
    digest=hashlib.sha256(request.POST.get('key','').encode()).hexdigest()
    if not constant_time_compare(link.token_hash,digest) or not link.client.user.is_active:
        return render(request,'shop/review_message.html',{**common(request),'title':'Не удалось повторить отправку','message':'Откройте полную ссылку из письма или запросите вход заново.'},status=400)
    draft=link.quote_draft
    if draft and (draft.contact_email!=link.client.email or draft.expires_at<=timezone.now()):
        return render(request,'shop/review_message.html',{**common(request),'title':'Выбор требует уточнения','message':'Вернитесь в каталог. Срок хранения выбора истёк или адрес был изменён.'},status=400)
    if not rate_limit('review-resend',str(link.client_id),8):
        return render(request,'shop/review_message.html',{**common(request),'title':'Попробуйте позднее','message':'Слишком много запросов новой ссылки.'},status=429)
    new=issue_link(link.client,delivery='email');new.quote_draft=draft;new.save(update_fields=['quote_draft']);dispatch(new)
    return render(request,'shop/review_message.html',{**common(request),'title':'Новая ссылка подготовлена','message':'В тестовой копии письмо доступно в перехватчике. Выбранное изделие и пожелания сохранены.'})

@never_cache
def quote_review(request,draft_id):
    draft=allowed_draft(request,draft_id)
    client=current_client(request)
    if not client or not client.verified_at or draft.owner_id!=client.pk:
        return redirect(reverse('account_login')+'?draft='+str(draft.pk))
    try:rows=draft_rows(draft)
    except ValidationError as exc:return render(request,'shop/review_message.html',{**common(request),'title':'Выбор требует уточнения','message':' '.join(exc.messages)},status=409)
    context={**common(request),'title':'Проверь свой выбор — DAVOLSHEBNIK','draft':draft,'rows':rows,'client':client}
    if request.method=='POST':
        try:
            name=request.POST.get('full_name','').strip()
            message=request.POST.get('message','').strip()
            items=[{'uid':row['product'].uid,'note':request.POST.get('note_'+row['product'].uid,'').strip()} for row in rows]
            if not 2<=len(name)<=120 or len(message)>3000 or any(len(i['note'])>500 for i in items):
                raise ValidationError('Проверьте имя и длину пожеланий.')
            if request.POST.get('consent')!='on' or request.POST.get('policy_version')!=settings.POLICY_VERSION:
                raise ValidationError('Подтвердите согласие с текущей политикой.')
            payload={'name':name,'email':client.email,'message':message,'items':items,'policy':settings.POLICY_VERSION}
            digest=hashlib.sha256(json.dumps(payload,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
            with transaction.atomic():
                locked=QuoteDraft.objects.select_for_update().get(pk=draft.pk)
                if locked.owner_id!=client.pk:raise Http404
                if locked.inquiry_id:
                    if locked.submission_hash!=digest:
                        raise ValidationError('Этот запрос уже отправлен. Для новых пожеланий начните новый запрос из карточки.')
                    return JsonResponse({'url':reverse('quote_review',args=[locked.pk])}) if request.headers.get('Accept')=='application/json' else redirect('quote_review',locked.pk)
                if locked.expires_at<=timezone.now():
                    raise ValidationError('Срок хранения выбора истёк. Начните новый запрос из карточки.')
                obj=Inquiry.objects.create(idempotency_key=locked.submission_key,payload_hash=digest,owner=client,request_type='quote_request',mode='direct' if len(items)==1 else 'selection',source_path=locked.source_path,full_name=name,email=client.email,message=message,gift_context={},policy_version=settings.POLICY_VERSION,synthetic=True)
                for item,row in zip(items,rows):
                    InquiryItem.objects.create(inquiry=obj,product=row['product'],product_uid=item['uid'],title=row['product'].title,price_label=row['product'].price_label,note=item['note'])
                event(obj,client.user,'received','Тестовый запрос расчёта получен после подтверждения почты и явной отправки.')
                locked.items=items;locked.inquiry=obj;locked.submission_hash=digest;locked.save(update_fields=['items','inquiry','submission_hash','updated_at'])
            dispatch(obj)
            return JsonResponse({'url':reverse('quote_review',args=[draft.pk])}) if request.headers.get('Accept')=='application/json' else redirect('quote_review',draft.pk)
        except ValidationError as exc:
            context['error']=' '.join(exc.messages)
            if request.headers.get('Accept')=='application/json':return JsonResponse({'error':context['error']},status=409 if draft.inquiry_id else 400)
            context['form_name']=request.POST.get('full_name','');context['form_message']=request.POST.get('message','')
            for row in rows:row['note']=request.POST.get('note_'+row['product'].uid,'')
    return render(request,'shop/quote_review.html',context,status=409 if context.get('error') and draft.inquiry_id else 200)

def review_only(request):
    if not settings.REVIEW_COPY or request.META.get('REMOTE_ADDR') not in ('127.0.0.1','::1'):
        raise Http404

@require_safe
@never_cache
def mailbox(request):
    review_only(request)
    mails=[]
    folder=Path(settings.EMAIL_FILE_PATH)
    for path in sorted(folder.glob('*.eml'),key=lambda p:p.stat().st_mtime,reverse=True):
        msg=BytesParser(policy=policy.default).parsebytes(path.read_bytes())
        body=msg.get_body(preferencelist=('plain',));text=body.get_content() if body else ''
        links=re.findall(r'(?:'+re.escape(settings.SITE_URL)+r'|http://(?:127\.0\.0\.1|localhost):18165)/account/access/[a-f0-9-]+/#key=[a-f0-9]{64}',text)
        links=[re.sub(r'^http://(?:127\.0\.0\.1|localhost):18165',settings.SITE_URL,url) for url in links]
        mails.append({'subject':str(msg['Subject']),'to':str(msg['To']),'text':text,'links':links,'id':path.stem})
    return render(request,'shop/review_mailbox.html',{**common(request),'title':'Перехватчик тестовых писем','mails':mails})

@require_safe
@never_cache
def journal(request):
    review_only(request)
    return render(request,'shop/review_journal.html',{**common(request),'title':'Журнал тестовой копии','access_links':AccessLink.objects.order_by('-created_at'),'drafts':QuoteDraft.objects.select_related('owner','inquiry').order_by('-created_at'),'inquiries':Inquiry.objects.order_by('-created_at'),'memberships':Membership.objects.select_related('client').order_by('registration_at'),'clients':ClientAccount.objects.order_by('created_at'),'inquiry_count':Inquiry.objects.count(),'quote_count':Inquiry.objects.filter(request_type='quote_request').count(),'member_count':Membership.objects.count()})
