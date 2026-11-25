"""Durable delivery metadata. No message bodies, contact values or tokens in errors/logs."""
import smtplib
import socket
from datetime import timedelta
from email.utils import parseaddr
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.mail import EmailMultiAlternatives
from django.db import transaction
from django.db.models import Q
from django.template.loader import render_to_string
from django.utils import timezone
from .models import Inquiry,AccessLink,InquiryEvent,DeliveryAttempt

EVENT_TYPES={'client_decision','client_message','offer_published','manager_update','contract_signed','production_update'}
ERRORS={'authentication':'Почтовый сервер отклонил авторизацию.', 'timeout':'Истекло время соединения.',
    'connection':'Нет соединения с почтовым сервером.', 'recipient':'Почтовый сервер отклонил получателя.',
    'rejected':'Почтовый сервер отклонил письмо.', 'transport':'Ошибка почтового транспорта.', 'not_accepted':'Почтовый сервер не подтвердил приём письма.'}

def allowed_test_emails():
    owner=settings.INQUIRY_RECIPIENT.casefold()
    local,_,domain=owner.partition('@')
    return [e.strip().casefold() for e in getattr(settings,'ACCEPTANCE_EMAILS',[]) if e.strip().casefold().partition('@')[2]==domain and e.strip().casefold().partition('@')[0].startswith(local+'+')]

def is_acceptance_email(email):
    return str(email).strip().casefold() in allowed_test_emails()

def error_code(exc):
    if isinstance(exc,smtplib.SMTPAuthenticationError):return 'authentication'
    if isinstance(exc,(TimeoutError,socket.timeout)):return 'timeout'
    if isinstance(exc,smtplib.SMTPRecipientsRefused):return 'recipient'
    if isinstance(exc,smtplib.SMTPResponseException):return 'rejected'
    if isinstance(exc,OSError):return 'connection'
    return 'transport'

def source_kwargs(obj):
    return {'inquiry' if isinstance(obj,Inquiry) else 'access_link' if isinstance(obj,AccessLink) else 'event':obj}

def message_data(obj):
    if isinstance(obj,Inquiry):
        synthetic=obj.synthetic;ref=str(obj.pk)[:8]
        rows=[f'Обращение: {obj.pk}',f'Действие: {obj.get_request_type_display()}',f'Источник: {obj.source_path or "ранняя версия формы"}',
            f'Имя: {obj.full_name}',f'Email: {obj.email}',f'Пожелания: {obj.message}']
        rows += [f'{key}: {value}' for key,value in obj.gift_context.items()]
        rows += [f'{i.title} | UID {i.product_uid} | {i.price_label}\nПожелания: {i.note}' for i in obj.items.all()]
        url=f'{settings.SITE_URL}/admin/shop/inquiry/{obj.pk}/change/'
        return synthetic,'inquiry',f'DaVolshebnik · обращение {ref}','\n\n'.join(rows),settings.INQUIRY_RECIPIENT,obj.email,url,'Открыть обращение'
    if isinstance(obj,AccessLink):
        return obj.client.synthetic,'access','DaVolshebnik — вход в личный кабинет',(
            'Ссылка для входа в ваш кабинет DaVolshebnik:\n\n'+obj.access_url()+'\n\nСсылка действует до '+obj.expires_at.astimezone(timezone.get_current_timezone()).strftime('%d.%m.%Y %H:%M')+
            ' МСК, используется один раз. После открытия нажмите «Войти». Не передавайте ссылку другим людям.\nЕсли вы не запрашивали вход, не используйте ссылку.'),obj.client.email,settings.INQUIRY_RECIPIENT,obj.access_url(),'Открыть кабинет'
    to_manager=obj.event_type in {'client_decision','client_message'}
    url=f'{settings.SITE_URL}/admin/shop/inquiry/{obj.inquiry_id}/change/' if to_manager else f'{settings.SITE_URL}/account/inquiries/{obj.inquiry_id}/'
    text=(f'Обращение: {obj.inquiry_id}\n\n{obj.text}' if to_manager else f'По вашему обращению {str(obj.inquiry_id)[:8]} есть обновление.\n{obj.text}\nДля входа используйте email из обращения.')
    return obj.inquiry.synthetic,'event',f'DaVolshebnik · обновление обращения {str(obj.inquiry_id)[:8]}',text+f'\n\n{url}',settings.INQUIRY_RECIPIENT if to_manager else obj.inquiry.email,obj.inquiry.email if to_manager else settings.INQUIRY_RECIPIENT,url,'Открыть обращение'

def dispatch(obj,force_test=False):
    link=isinstance(obj,AccessLink)
    status='email_status';attempts='attempts' if link else 'email_attempts';next_field='next_attempt' if link else 'email_next_attempt'
    synthetic,kind,subject,text,recipient,reply_to,url,label=message_data(obj)
    test_email=obj.client.email if link else obj.email if isinstance(obj,Inquiry) else obj.inquiry.email
    if synthetic and not getattr(settings,'REVIEW_COPY',False) and not (force_test and isinstance(obj,Inquiry)) and not is_acceptance_email(test_email):return False
    if link and (obj.used_at or obj.revoked_at or obj.expires_at<=timezone.now() or not obj.client.user.is_active):return False
    if obj.email_status=='sent':return False
    if isinstance(obj,InquiryEvent) and (obj.event_type not in EVENT_TYPES or not obj.client_visible):return False
    count=getattr(obj,attempts)+1
    domain=parseaddr(settings.DEFAULT_FROM_EMAIL)[1].rsplit('@',1)[-1]
    root=f'{kind}-{obj.pk}'
    mid=f'<{root}{"-retry"+str(count) if count>1 else ""}@{domain}>'
    headers={'Message-ID':mid,'Auto-Submitted':'auto-generated','X-Auto-Response-Suppress':'All'}
    if count>1:headers.update({'References':f'<{root}@{domain}>'})
    if synthetic:subject='[ТЕСТ] '+subject;text='ТЕСТ ПРИЁМКИ — вымышленные данные.\n\n'+text
    message=EmailMultiAlternatives(subject,text,settings.DEFAULT_FROM_EMAIL,[recipient],reply_to=[reply_to],headers=headers)
    message.attach_alternative(render_to_string('shop/emails/notification.html',{'subject':subject,'text':text,'action_url':url,'action_label':label}),'text/html')
    setattr(obj,attempts,count);obj.email_last_attempt=timezone.now()
    try:
        if message.send()!=1:
            raise ValueError('not_accepted')
    except Exception as exc:
        obj.email_status='failed';obj.email_error='not_accepted' if isinstance(exc,ValueError) else error_code(exc)
        setattr(obj,next_field,timezone.now()+timedelta(minutes=min(60,2**min(count,6))))
    else:
        obj.email_status='sent';obj.email_error='';obj.email_sent_at=timezone.now();setattr(obj,next_field,None)
        if isinstance(obj,InquiryEvent):obj.notification_sent=True
    fields=['email_status',attempts,next_field,'email_error','email_sent_at','email_last_attempt']
    if isinstance(obj,InquiryEvent):fields.append('notification_sent')
    obj.save(update_fields=fields)
    DeliveryAttempt.objects.create(**source_kwargs(obj),status=obj.email_status,error=obj.email_error)
    return obj.email_status=='sent'

def retry(obj,actor):
    with transaction.atomic():
        obj=type(obj).objects.select_for_update().get(pk=obj.pk)
        if isinstance(obj,AccessLink) and obj.delivery!='email':
            raise ValidationError('Ссылка предназначена для ручной передачи. Для письма создайте ссылку с доставкой по email.')
        if isinstance(obj,AccessLink) and (obj.used_at or obj.revoked_at or obj.expires_at<=timezone.now()):
            raise ValidationError('Ссылка недействительна. Создайте новую ссылку в карточке клиента.')
        if isinstance(obj,InquiryEvent) and (obj.event_type not in EVENT_TYPES or not obj.client_visible):
            raise ValidationError('Это событие не предназначено для почтовой отправки.')
        # Preserve accepted messages; explicit resending is limited to unsent/failed delivery.
        if obj.email_status=='sent':raise ValidationError('Письмо уже принято почтовым сервером. Для входа можно создать новую ссылку.')
        obj.email_status='pending'
        nf='next_attempt' if isinstance(obj,AccessLink) else 'email_next_attempt'
        setattr(obj,nf,None);obj.save(update_fields=['email_status',nf])
        DeliveryAttempt.objects.create(**source_kwargs(obj),status='queued',actor=actor)
        return obj

def due_filter(next_field):
    return Q(**{next_field+'__isnull':True})|Q(**{next_field+'__lte':timezone.now()})
