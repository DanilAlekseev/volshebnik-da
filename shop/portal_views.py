import uuid
from django.conf import settings
from django.contrib.auth import login, logout
from django.core.exceptions import ValidationError
from django.http import FileResponse, Http404
from django.shortcuts import render, redirect, get_object_or_404
from django.views.decorators.http import require_POST
from django.views.decorators.cache import never_cache
from .models import ClientAccount, Inquiry, ClientDocument, OfferDecision
from .portal_services import client_for_email, issue_link, consume_link, rate_limit, client_ip, normalize_email, decide, next_step, event
from .views import common

def current_client(request):
    if not request.user.is_authenticated:
        return None
    return ClientAccount.objects.filter(user=request.user, user__is_active=True).first()

@never_cache
def sign_in(request):
    if current_client(request):
        return redirect('account')
    context = {**common(request),'title':'Вход в кабинет — DaVolshebnik'}
    if request.method == 'POST':
        if not rate_limit('login-ip',client_ip(request),8):
            context['error'] = 'Слишком много запросов. Попробуйте позднее.'
            return render(request,'shop/account/login.html',context,status=429)
        context['requested'] = True
        try:
            email = normalize_email(request.POST.get('email',''))
            # Same public response for new/existing addresses and throttled addresses.
            if rate_limit('login-email',email,3):
                client = client_for_email(email, synthetic=email.endswith('@example.com'))
                if client.user.is_active:
                    issue_link(client,delivery='email')
        except ValidationError:
            pass
    return render(request,'shop/account/login.html',context)

@never_cache
def access(request, link_id):
    context = {**common(request),'title':'Подтвердить вход — DaVolshebnik'}
    if request.method == 'POST':
        if not rate_limit('consume-ip',client_ip(request),20):
            context['error']='Слишком много попыток. Запросите новую ссылку позднее.'
        else:
            client = consume_link(link_id, request.POST.get('key',''))
            if client:
                login(request,client.user,backend='django.contrib.auth.backends.ModelBackend')
                request.session.set_expiry(12*3600)
                return redirect('account')
            context['error']='Ссылка недоступна: срок истёк, она уже использована или отозвана. Запросите новую.'
    return render(request,'shop/account/access.html',context,status=400 if context.get('error') else 200)

@never_cache
def account(request):
    client = current_client(request)
    if not client:
        return redirect('account_login')
    inquiries = list(client.inquiries.prefetch_related('items').order_by('-created_at'))
    for inquiry in inquiries:
        from .club_services import order_summary
        summary=order_summary(inquiry)
        inquiry.stage_label=summary['label'] if summary else inquiry.get_client_status_display()
        inquiry.next_step=summary['next'] if summary else next_step(inquiry)
    return render(request,'shop/account/dashboard.html',{**common(request),'title':'Мой кабинет — DaVolshebnik',
        'client':client,'inquiries':inquiries,'membership':getattr(client,'membership',None)})

@never_cache
def detail(request, inquiry_id):
    client = current_client(request)
    if not client:
        return redirect('account_login')
    obj = get_object_or_404(Inquiry.objects.prefetch_related('items','items__product__images','offers','documents'),pk=inquiry_id,owner=client)
    error = None
    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'comment':
            text = request.POST.get('comment','').strip()
            key = request.POST.get('key','')
            keys = request.session.get('portal_comments',[])
            if key not in keys and (not 1 <= len(text) <= 2000 or not rate_limit('comments',str(client.pk),10)):
                error='Напишите сообщение до 2000 знаков или попробуйте позднее.'
            elif key not in keys:
                try:
                    uuid.UUID(key)
                    event(obj,request.user,'client_message',text)
                    request.session['portal_comments']=(keys+[key])[-30:]
                except ValueError:
                    error='Обновите страницу и повторите сообщение.'
            if not error:
                return redirect('account_detail',inquiry_id=obj.id)
        else:
            try:
                decide(client,obj.id,request.POST.get('offer'),action,request.POST.get('comment',''))
                return redirect('account_detail',inquiry_id=obj.id)
            except LookupError:
                raise Http404
            except ValidationError as exc:
                error=exc.messages[0]
        obj.refresh_from_db()
    offers = list(obj.offers.filter(published=True).select_related('decision'))
    latest = offers[0] if offers else None
    decision = OfferDecision.objects.filter(offer=latest).first() if latest else None
    documents = [d for d in obj.documents.select_related('offer') if d.client_visible and (not d.offer_id or d.offer.published)]
    steps=['Обращение','Предложение','Заказ','Изготовление','Получение']
    index={'received':0,'clarification':0,'preparing':0,'offered':1,'changes_requested':1,'agreed':1,'order_confirmed':2,'making':3,'ready':4,'delivered':4}.get(obj.client_status)
    progress=[{'label':label,'state':'complete' if i<index or obj.client_status=='delivered' else 'current' if i==index else '', 'current':i==index} for i,label in enumerate(steps)] if index is not None else []
    for doc in documents:
        doc.file_type={'pdf':'PDF','png':'PNG','jpg':'JPG','jpeg':'JPEG','webp':'WebP'}.get(doc.file.name.rsplit('.',1)[-1].lower(),'Файл')
    offer_entries=[]
    seen=set()
    for current in offers:
        if current.manufacturer_id in seen: continue
        seen.add(current.manufacturer_id)
        current_decision=getattr(current,'decision',None)
        offer_entries.append({'offer':current,'decision':current_decision,'offers':[v for v in offers if v.manufacturer_id==current.manufacturer_id],
            'can_decide':bool(current.terms_revision_id and not current_decision and obj.client_status not in {'order_confirmed','making','ready','delivered','closed'})})
    from .club_services import order_summary
    summary=order_summary(obj)
    context={**common(request),'order_summary':summary,'offer_entries':offer_entries,'production_orders':obj.production_orders.select_related('manufacturer','offer','contract').order_by('created_at'),'progress':progress,'history_open':not (summary and summary.get('complete')) and obj.client_status not in {'delivered','closed'},'title':'Обращение '+str(obj.id)[:8]+' — DaVolshebnik','client':client,'inquiry':obj,
        'offers':offers,'offer':latest,'decision':decision,'documents':documents,
        'events':obj.events.filter(client_visible=True).select_related('actor'), 'next_step':summary['next'] if summary else next_step(obj),
        'error':error,'comment_key':str(uuid.uuid4()),'can_decide':bool(latest and latest.terms_revision_id) and not decision and obj.client_status not in {'order_confirmed','making','ready','delivered','closed'}}
    return render(request,'shop/account/detail.html',context,status=409 if error else 200)

@never_cache
def document(request, document_id):
    obj = get_object_or_404(ClientDocument.objects.select_related('inquiry__owner','offer'),pk=document_id)
    staff = request.user.is_authenticated and request.user.has_perm('shop.view_clientdocument')
    if staff:
        from .models import ManufacturerAccess
        grant=ManufacturerAccess.objects.filter(user=request.user).first()
        if grant:
            staff=bool(obj.production_order_id and obj.production_order.manufacturer_id==grant.manufacturer_id)
    client = current_client(request)
    owner = client and obj.inquiry.owner_id == client.pk and obj.client_visible and (not obj.offer_id or obj.offer.published)
    if not staff and not owner:
        raise Http404
    try:
        return FileResponse(obj.file.open('rb'),as_attachment=True,filename=obj.file.name.rsplit('/',1)[-1])
    except FileNotFoundError:
        raise Http404

@require_POST
def sign_out(request):
    logout(request)
    return redirect('account_login')
