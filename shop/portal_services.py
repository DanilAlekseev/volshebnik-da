import hashlib
import time
from datetime import timedelta
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import transaction, IntegrityError
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac
from .models import ClientAccount, AccessLink, Inquiry, InquiryEvent, Offer, OfferDecision, SubmissionWindow, Membership

def normalize_email(email):
    email = str(email).strip().casefold()
    validate_email(email)
    if len(email) > 254:
        raise ValidationError('Слишком длинный адрес.')
    return email

def client_for_email(email, name='', synthetic=False):
    import uuid
    email = normalize_email(email)
    from .notifications import is_acceptance_email
    synthetic=synthetic or is_acceptance_email(email)
    try:
        with transaction.atomic():
            client = ClientAccount.objects.filter(email=email).first()
            if client:
                return client
            # Never reuse staff identity or an existing password account by email.
            user = get_user_model().objects.create_user(username='client_' + uuid.uuid4().hex, email=email)
            return ClientAccount.objects.create(user=user, email=email, full_name=name, synthetic=synthetic)
    except IntegrityError:
        return ClientAccount.objects.get(email=email)

def issue_link(client, actor=None, delivery='manual'):
    link = AccessLink(client=client, issued_by=actor, delivery=delivery,
        expires_at=timezone.now()+timedelta(minutes=30), email_status='pending' if delivery=='email' else 'manual')
    link.token_hash = hashlib.sha256(link.token().encode()).hexdigest()
    link.save()
    return link

def consume_link(link_id, token):
    with transaction.atomic():
        link = AccessLink.objects.select_for_update().select_related('client__user').filter(pk=link_id).first()
        digest = hashlib.sha256(str(token).encode()).hexdigest()
        if not link or not constant_time_compare(link.token_hash, digest) or link.used_at or link.revoked_at or link.expires_at <= timezone.now() or not link.client.user.is_active:
            return None
        link.used_at = timezone.now()
        link.save(update_fields=['used_at'])
        client = ClientAccount.objects.select_for_update().get(pk=link.client_id)
        if not client.verified_at:
            client.verified_at = link.used_at
            client.save(update_fields=['verified_at'])
        from .club_services import register_member
        register_member(client)
        # Email dots and plus-tags are intentionally not rewritten.
        Inquiry.objects.filter(owner__isnull=True, email__iexact=client.email).update(owner=client)
        return client

def rate_limit(scope, identity, limit, seconds=900):
    key = salted_hmac('portal-rate', f'{scope}:{identity}:{int(time.time()//seconds)}', algorithm='sha256').hexdigest()
    with transaction.atomic():
        window, _ = SubmissionWindow.objects.get_or_create(key=key)
        window = SubmissionWindow.objects.select_for_update().get(pk=window.pk)
        if window.count >= limit:
            return False
        window.count += 1
        window.save(update_fields=['count'])
    return True

def client_ip(request):
    import ipaddress
    candidate = request.META.get('HTTP_X_VOLSHEBNIK_CLIENT_IP') if settings.TRUST_PROXY else None
    try:
        return str(ipaddress.ip_address(candidate or request.META.get('REMOTE_ADDR','127.0.0.1')))
    except ValueError:
        return 'unknown'

def event(inquiry, actor, kind, text, visible=True):
    return InquiryEvent.objects.create(inquiry=inquiry, actor=actor, event_type=kind, text=text, client_visible=visible,
        email_status='pending' if visible and kind in {'client_decision','client_message','offer_published','manager_update','contract_signed','production_update'} else 'not_required')

def decide(client, inquiry_id, offer_id, action, comment=''):
    with transaction.atomic():
        inquiry = Inquiry.objects.select_for_update().filter(pk=inquiry_id, owner=client).first()
        if not inquiry:
            raise LookupError
        candidate=inquiry.offers.filter(pk=offer_id,published=True).first()
        latest = inquiry.offers.filter(published=True,manufacturer_id=candidate.manufacturer_id).first() if candidate else None
        if not latest or str(latest.pk) != str(offer_id):
            raise ValidationError('Предложение обновилось. Прочитайте текущую версию перед действием.')
        if not latest.terms_revision_id:
            raise ValidationError('Для этого предложения редакция условий ранее не была закреплена. Попросите менеджера подготовить новую версию перед согласованием.')
        if inquiry.client_status in {'order_confirmed','making','ready','delivered','closed'}:
            raise ValidationError('По этому обращению действие уже завершено. Напишите менеджеру.')
        if action not in {'accept','change'} or len(comment) > 2000 or action == 'change' and not comment.strip():
            raise ValidationError('Для изменения опишите пожелание (до 2000 знаков).')
        previous = OfferDecision.objects.filter(offer=latest).first()
        if previous:
            if previous.action == action and previous.comment == comment.strip():
                return False
            raise ValidationError('По этой версии уже записано решение. Дождитесь обновлённого предложения.')
        OfferDecision.objects.create(offer=latest, client=client, action=action, comment=comment.strip(),terms_revision=latest.terms_revision)
        inquiry.client_status = 'agreed' if action == 'accept' else 'changes_requested'
        inquiry.save(update_fields=['client_status'])
        text = f'Предложение версии {latest.version} согласовано.' if action == 'accept' else f'Запрошено изменение предложения версии {latest.version}: {comment.strip()}'
        event(inquiry, client.user, 'client_decision', text)
        return True

def next_step(inquiry):
    return {'received':'Клуб изучит ваше обращение и уточнит детали.',
        'clarification':'Посмотрите последнее сообщение клуба и ответьте на уточнение.',
        'preparing':'Клуб готовит предложение по выбранному исполнению.',
        'offered':'Ознакомьтесь с предложением: можно согласовать его или запросить изменение.',
        'changes_requested':'Клуб рассмотрит ваши пожелания и подготовит новую версию.',
        'agreed':'Предложение согласовано. Менеджер уточнит оформление заказа; это ещё не подтверждение оплаты.',
        'order_confirmed':'Заказ подтверждён менеджером. Дальнейшие шаги — по согласованным условиям.',
        'making':'Идёт изготовление согласованного исполнения.', 'ready':'Согласуйте с клубом получение украшения.',
        'delivered':'Изделие передано. По вопросам сопровождения напишите в клуб.',
        'closed':'Обращение закрыто. Вы можете начать новое обсуждение.'}.get(inquiry.client_status,'Уточните следующий шаг у менеджера.')

def confirm_membership(inquiry, actor):
    # Compatibility wrapper: ordering/payment never registers a guest.
    from .club_services import register_member
    return register_member(inquiry.owner) if inquiry.owner_id else None
