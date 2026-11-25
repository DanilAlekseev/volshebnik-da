"""Audited local workflow; CRM adapters must call the same checks, not write statuses."""
from datetime import timedelta
from decimal import Decimal
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import models, transaction
from django.utils import timezone
from .models import (ManufacturerAccess, Product, ProductionOrder, Contract, Payment,
                     ProductionEvent, ClientAccount, Membership)


def validate_technical_card(offer):
    card=offer.technical_card
    fields={'model_uid','metal','fineness','size','inserts','engraving','features'}
    if not isinstance(card,dict) or not fields.issubset(card):
        raise ValidationError('Техническая карта: model_uid, metal, fineness, size, inserts, engraving, features. Неизвестные параметры сначала уточните.')
    if not offer.manufacturer_confirmation.strip(): raise ValidationError('Нужно подтверждение технической карты производителем.')
    if any(not isinstance(card[k],str) or not card[k].strip() for k in fields-{'inserts'}):
        raise ValidationError('Все параметры должны быть заполнены; отсутствие гравировки/вставок укажите явно.')
    if any(card[k].strip().casefold() in {'неизвестно','уточнить','на уточнении','?'} for k in fields-{'inserts'}):
        raise ValidationError('Неизвестные параметры нельзя публиковать как подтверждённые.')
    if not isinstance(card['inserts'],list): raise ValidationError('Вставки — список подтверждённых параметров.')
    for stone in card['inserts']:
        if not isinstance(stone,dict) or not isinstance(stone.get('description'),str) or not stone['description'].strip() or stone.get('origin') not in {'natural','laboratory','not_applicable'}:
            raise ValidationError('Для каждой вставки нужны description и origin: natural / laboratory / not_applicable.')
    if not Product.objects.filter(uid=card['model_uid'],manufacturer_id=offer.manufacturer_id).exists():
        raise ValidationError('Модель должна быть связана с указанным производителем.')
    if not offer.inquiry.items.filter(product_uid=card['model_uid']).exists():
        raise ValidationError('Модель не входит в обращение.')


def register_member(client):
    """Only confirmed email registers; technical contacts remain nonmembers."""
    with transaction.atomic():
        client=ClientAccount.objects.select_for_update().get(pk=client.pk)
        if not client.verified_at: return None
        if not client.registration_source:
            client.registered_at=client.verified_at
            client.registration_source='email_confirmation'
            client.save(update_fields=['registered_at','registration_source'])
        member,_=Membership.objects.get_or_create(client=client,defaults={
            'registration_at':client.registered_at,'source':client.registration_source})
        return member


def authorized(actor, manufacturer_id, payment=False):
    if not actor or not actor.is_active: raise PermissionDenied('Нет полномочий.')
    # A club superuser may record documented evidence in the explicitly manual phase.
    if actor.is_superuser: return
    grant=ManufacturerAccess.objects.filter(user=actor,manufacturer_id=manufacturer_id).first()
    if not grant or (payment and not grant.can_confirm_payment): raise PermissionDenied('Нет полномочий этого производства.')


def scoped_orders(user):
    if not user or not user.is_active: return ProductionOrder.objects.none()
    if user.is_superuser: return ProductionOrder.objects.all()
    grant=ManufacturerAccess.objects.filter(user=user).first()
    return ProductionOrder.objects.filter(manufacturer_id=grant.manufacturer_id) if grant else ProductionOrder.objects.none()


def create_order(offer, calendar, actor, production_days=None):
    with transaction.atomic():
        from .models import Inquiry, Offer
        Inquiry.objects.select_for_update().get(pk=offer.inquiry_id)
        offer=Offer.objects.get(pk=offer.pk)
        authorized(actor,offer.manufacturer_id)
        if offer.inquiry.offers.filter(published=True,manufacturer_id=offer.manufacturer_id).first().pk!=offer.pk:
            raise ValidationError('Нельзя оформить заказ по устаревшей версии.')
        if production_days is None:production_days=offer.production_days
        if production_days!=offer.production_days or production_days is None:raise ValidationError('Срок должен совпадать с согласованной версией предложения.')
        existing=ProductionOrder.objects.filter(offer=offer).first()
        if existing: return existing
        obj=ProductionOrder(inquiry=offer.inquiry,manufacturer=offer.manufacturer,offer=offer,
            calendar=calendar,production_days=production_days)
        obj.full_clean(); obj.save();return obj


def working_due(start, days, calendar):
    if not calendar.confirmed: raise ValidationError('Календарь не подтверждён.')
    day=timezone.localtime(start).date()
    left=days
    while left:
        day+=timedelta(days=1)
        if day.isoformat() in calendar.working_days or (day.weekday()<5 and day.isoformat() not in calendar.holidays): left-=1
    return day


def record_contract(order, document, number, amount, signed_at, evidence, actor):
    with transaction.atomic():
        order=ProductionOrder.objects.select_for_update().get(pk=order.pk)
        authorized(actor,order.manufacturer_id)
        existing=Contract.objects.filter(order=order).first()
        if existing:
            if (existing.document_id,existing.number,existing.amount,existing.signed_at,existing.signing_source)==(document.pk,number,Decimal(str(amount)),signed_at,evidence): return existing
            raise ValidationError('Договор уже зафиксирован. Для изменения нужен отдельный процесс сверки.')
        if not signed_at or signed_at>timezone.now(): raise ValidationError('Нужна фактическая дата подписания, не в будущем.')
        if signed_at<order.offer.decision.created_at: raise ValidationError('Подписание раньше согласования версии требует отдельной сверки.')
        obj=Contract(order=order,document=document,number=number,amount=amount,signed_at=signed_at,signing_source=evidence,recorded_by=actor)
        obj.save(); order.status='payment';order.save(update_fields=['status'])
        from .portal_services import event
        event(order.inquiry,actor,'contract_signed',f'Заказ {str(order.pk)[:8]}: подписание договора № {number} подтверждено. Договор заключён с производителем {order.manufacturer.name}.')
        return obj


def record_payment(order, external_id, amount, received_at, evidence, actor):
    with transaction.atomic():
        order=ProductionOrder.objects.select_for_update().select_related('offer','calendar').get(pk=order.pk)
        authorized(actor,order.manufacturer_id,payment=True)
        amount=Decimal(str(amount))
        old=Payment.objects.filter(external_id=external_id).first()
        if old:
            if (old.order_id,old.amount,old.received_at,old.evidence)!=(order.pk,amount,received_at,evidence):
                raise ValidationError('ID платежа уже использован с другими данными.')
            return old
        contract=Contract.objects.filter(order=order,signed_at__isnull=False).first()
        if not contract: raise ValidationError('Сначала подтвердите подписанный договор.')
        if received_at<contract.signed_at: raise ValidationError('Поступление раньше подписанного договора требует отдельной сверки.')
        payment=Payment(order=order,external_id=external_id,amount=amount,received_at=received_at,evidence=evidence,recorded_by=actor)
        payment.full_clean()
        models.Model.save(payment)
        payments=list(order.payments.order_by('received_at','recorded_at','pk'))
        total=Decimal('0');full_at=None
        for item in payments:
            total+=item.amount
            if total>=contract.amount and full_at is None: full_at=item.received_at
            if total<contract.amount: full_at=None
        if total<0: raise ValidationError('Возврат превышает подтверждённые поступления.')
        if total<contract.amount and order.full_paid_at:
            order.status='review';order.save(update_fields=['status'])
            _audit(order,'review','payment-review:'+str(payment.pk),received_at,'После возврата нужна сверка. Историческая дата полной оплаты сохранена.',actor)
        elif full_at and not order.full_paid_at:
            order.full_paid_at=full_at;order.production_due=working_due(full_at,order.production_days,order.calendar);order.status='paid'
            order.save(update_fields=['full_paid_at','production_due','status'])
            _audit(order,'paid','full-payment:'+str(order.pk),full_at,'Производитель подтвердил поступление полной суммы договора. Срок изготовления начат от фактической даты поступления.',actor)
        elif full_at and full_at!=order.full_paid_at:
            order.status='review';order.save(update_fields=['status'])
            _audit(order,'review','payment-date-review:'+str(payment.pk),received_at,'Поздние данные меняют расчёт даты полной оплаты. Требуется сверка; прежняя дата не переписана.',actor)
        return payment


def _audit(order,kind,external_id,occurred_at,evidence,actor):
    obj=ProductionEvent.objects.create(order=order,kind=kind,external_id=external_id,occurred_at=occurred_at,evidence=evidence,actor=actor)
    from .portal_services import event
    names=dict(ProductionEvent._meta.get_field('kind').choices)
    public_text=f'Заказ {str(order.pk)[:8]} · {names[kind]}. Дата события: {timezone.localtime(occurred_at):%d.%m.%Y %H:%M}.'
    if kind=='paid':public_text+=' Полная оплата подтверждена; передача производству фиксируется отдельно.'
    if kind=='review':public_text+=' Подтверждения проверяются менеджером; исторические данные сохраняются.'
    event(order.inquiry,actor,'production_update',public_text)
    return obj


def advance_order(order,kind,external_id,occurred_at,evidence,actor):
    with transaction.atomic():
        order=ProductionOrder.objects.select_for_update().get(pk=order.pk)
        authorized(actor,order.manufacturer_id)
        old=ProductionEvent.objects.filter(external_id=external_id).first()
        if old:
            if (old.order_id,old.kind,old.occurred_at,old.evidence)!=(order.pk,kind,occurred_at,evidence):
                raise ValidationError('ID события уже использован с другими данными.')
            return old
        sequence={'making':'paid','ready':'making','shipped':'ready','received':'shipped'}
        if kind not in sequence or order.status!=sequence[kind]: raise ValidationError('Событие не соответствует текущему этапу; данные не изменены.')
        if not evidence.strip() or occurred_at>timezone.now(): raise ValidationError('Нужны основание и реальная дата события.')
        latest=order.production_events.order_by('-occurred_at').first()
        if latest and occurred_at<latest.occurred_at: raise ValidationError('Запоздавшее событие не откатывает этап. Нужна сверка.')
        order.status=kind
        if kind=='shipped': order.shipped_at=occurred_at
        if kind=='received':
            order.received_at=occurred_at
            day=timezone.localtime(occurred_at).date()
            try: order.warranty_until=day.replace(year=day.year+2)
            except ValueError: order.warranty_until=day.replace(year=day.year+2,day=28)
        order.save(update_fields=['status','shipped_at','received_at','warranty_until'])
        return _audit(order,kind,external_id,occurred_at,evidence,actor)


def resolve_payment_review(order,actor,evidence):
    """Explicit audit, never a silent re-date after corrections/refunds."""
    with transaction.atomic():
        order=ProductionOrder.objects.select_for_update(of=('self',)).select_related('calendar','contract').get(pk=order.pk)
        authorized(actor,order.manufacturer_id,payment=True)
        if order.status!='review' or not evidence.strip(): raise ValidationError('Нужны этап сверки и основание решения.')
        total=Decimal('0');full_at=None
        for payment in order.payments.order_by('received_at','recorded_at','pk'):
            total+=payment.amount
            if total>=order.contract.amount and full_at is None:full_at=payment.received_at
            if total<order.contract.amount:full_at=None
        if not full_at:raise ValidationError('Полная оплата не восстановлена. Производство остаётся на сверке.')
        old_date=order.full_paid_at;old_due=order.production_due
        previous=order.production_events.filter(kind__in=['making','ready','shipped','received']).order_by('-recorded_at').first()
        order.full_paid_at=full_at;order.production_due=working_due(full_at,order.production_days,order.calendar)
        order.status=previous.kind if previous else 'paid'
        order.save(update_fields=['full_paid_at','production_due','status'])
        _audit(order,'review','resolved:'+str(__import__('uuid').uuid4()),timezone.now(),
            f'Сверка завершена. Дата полной оплаты: {old_date} → {full_at}. Срок: {old_due} → {order.production_due}. Основание: {evidence}',actor)
        return order


def order_summary(inquiry):
    orders=list(inquiry.production_orders.all())
    if not orders:return None
    if len(orders)>1:return {'label':'Заказы у нескольких производителей','next':'Проверьте этап, оплату и срок каждого заказа ниже: они учитываются отдельно.','complete':all(o.status=='received' for o in orders)}
    order=orders[0]
    text={'contract':'Клуб организует оформление договора с производителем.',
        'payment':'После подписания договора внесите 100% предоплаты напрямую производителю. Поступление требует подтверждения.',
        'paid':'Полная оплата подтверждена. Передача производству будет зафиксирована отдельным событием.',
        'making':'Производитель изготавливает согласованное исполнение. Срок изготовления указан отдельно от доставки.',
        'ready':'Изделие готово. Клуб согласует отправку; получение ещё не подтверждено.',
        'shipped':'Изделие отправлено. Ожидаем подтверждения получения.',
        'received':'Получение подтверждено. Началась двухлетняя гарантия производителя; клуб остаётся на связи.',
        'review':'Клуб и производитель сверяют подтверждения оплаты. Исторические даты сохранены.'}[order.status]
    return {'label':order.get_status_display(),'next':text,'complete':order.status=='received'}
