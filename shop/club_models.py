"""Version 2 club records. Supplier facts are never inferred from catalog text."""
import uuid
from decimal import Decimal
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models


class Manufacturer(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    code = models.SlugField('Устойчивый код', unique=True)
    name = models.CharField('Наименование', max_length=200)
    legal_details = models.TextField('Реквизиты', blank=True)
    crm_site = models.SlugField('Код магазина RetailCRM (после проверки изоляции)', blank=True)
    active = models.BooleanField(default=True)
    class Meta:
        verbose_name = 'производитель'
        verbose_name_plural = 'производители'
    def __str__(self): return self.name


class ManufacturerAccess(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    manufacturer = models.ForeignKey(Manufacturer, on_delete=models.PROTECT)
    can_confirm_payment = models.BooleanField('Уполномочен подтверждать поступления', default=False)
    class Meta:
        verbose_name = 'полномочие сотрудника производства'
        verbose_name_plural = 'полномочия производств'


class ProductionCalendar(models.Model):
    code = models.SlugField(primary_key=True)
    title = models.CharField(max_length=200)
    holidays = models.JSONField('Нерабочие даты YYYY-MM-DD', default=list, blank=True)
    working_days = models.JSONField('Дополнительные рабочие даты YYYY-MM-DD', default=list, blank=True)
    confirmed = models.BooleanField('Календарь согласован с договором', default=False)
    basis = models.TextField('Основание и порядок отсчёта (со следующего дня)')
    class Meta:
        verbose_name = 'договорный рабочий календарь'
        verbose_name_plural = 'договорные календари'
    def clean(self):
        from datetime import date
        for dates in (self.holidays, self.working_days):
            if not isinstance(dates, list): raise ValidationError('Нужен список дат.')
            try:
                for value in dates: date.fromisoformat(value)
            except (ValueError, TypeError): raise ValidationError('Даты должны иметь формат YYYY-MM-DD.')
        if set(self.holidays) & set(self.working_days): raise ValidationError('Дата не может быть одновременно рабочей и выходной.')
    def save(self,*args,**kwargs):
        # Contract calendars are snapshots: a new calendar code is needed to change rules.
        if self.pk and type(self).objects.filter(pk=self.pk, productionorder__isnull=False).exists():
            raise ValidationError('Календарь уже закреплён в заказе. Создайте новый код календаря.')
        self.full_clean(); super().save(*args,**kwargs)
    def __str__(self): return self.title


class ProductionRequest(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    inquiry = models.ForeignKey('shop.Inquiry', on_delete=models.PROTECT, related_name='production_requests')
    manufacturer = models.ForeignKey(Manufacturer, on_delete=models.PROTECT)
    model_uids = models.JSONField('Коды моделей этого производителя', default=list)
    requirements = models.TextField('Параметры для расчёта')
    response = models.TextField('Ответ производства / источник', blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        verbose_name = 'запрос производству'
        verbose_name_plural = 'запросы производствам'
    def clean(self):
        from .models import Product
        if not self.inquiry_id or not self.manufacturer_id:return
        if not isinstance(self.model_uids,list) or not self.model_uids:
            raise ValidationError('Укажите модели производителя.')
        if self._state.adding and Product.objects.filter(uid__in=self.model_uids,manufacturer_id=self.manufacturer_id).count()!=len(set(self.model_uids)):
            raise ValidationError('Модель отсутствует или относится к другому производителю.')
        if not set(self.model_uids).issubset(set(self.inquiry.items.values_list('product_uid',flat=True))):
            raise ValidationError('Модель не относится к этому обращению.')
    def save(self,*args,actor=None,**kwargs):
        old=None
        if not self._state.adding:
            old=type(self).objects.get(pk=self.pk)
            if (old.inquiry_id,old.manufacturer_id,old.model_uids)!=(self.inquiry_id,self.manufacturer_id,self.model_uids):
                raise ValidationError('Состав и производитель отправленного запроса сохраняются. Создайте новый запрос.')
        self.full_clean()
        from django.db import transaction
        with transaction.atomic():
            super().save(*args,**kwargs)
            if old is None or old.response!=self.response:
                from .portal_services import event
                text=f'Запрос {self.pk} производителю {self.manufacturer.name}. Источник: ручная запись сотрудника. Параметры: {self.requirements}. Ответ / источник: {self.response or "Ожидается"}'
                event(self.inquiry,actor,'factory_response',text,visible=False)
    def __str__(self): return str(self.pk)[:8]


class ProductionOrder(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    inquiry = models.ForeignKey('shop.Inquiry', on_delete=models.PROTECT, related_name='production_orders')
    manufacturer = models.ForeignKey(Manufacturer, on_delete=models.PROTECT)
    offer = models.OneToOneField('shop.Offer', on_delete=models.PROTECT)
    calendar = models.ForeignKey(ProductionCalendar, on_delete=models.PROTECT)
    production_days = models.PositiveSmallIntegerField('Рабочих дней изготовления', default=30)
    status = models.CharField(max_length=20, default='contract', choices=[('contract','Оформление договора'),('payment','Ожидается предоплата'),('paid','Полностью оплачено'),('making','Передано в производство'),('ready','Готово'),('shipped','Отправлено'),('received','Получено'),('review','Нужна сверка')])
    full_paid_at = models.DateTimeField(null=True, blank=True, editable=False)
    production_due = models.DateField(null=True, blank=True, editable=False)
    shipped_at = models.DateTimeField(null=True, blank=True, editable=False)
    received_at = models.DateTimeField(null=True, blank=True, editable=False)
    warranty_until = models.DateField(null=True, blank=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        verbose_name = 'производственный заказ'
        verbose_name_plural = 'производственные заказы'
    def clean(self):
        if not self.offer_id or not self.calendar_id:return
        if self.production_days is None:raise ValidationError('Нужен срок согласованного предложения.')
        if self.production_days!=self.offer.production_days: raise ValidationError('Срок должен совпадать с согласованным предложением.')
        if not 1 <= self.production_days <= 30: raise ValidationError('Срок изготовления — от 1 до 30 рабочих дней.')
        if not self.calendar.confirmed: raise ValidationError('Нужен подтверждённый договорный календарь.')
        if self.offer.inquiry_id!=self.inquiry_id or self.offer.manufacturer_id!=self.manufacturer_id:
            raise ValidationError('Производитель и обращение должны совпадать с предложением.')
        decision=getattr(self.offer,'decision',None)
        if not self.offer.published or not decision or decision.action!='accept': raise ValidationError('Нужна согласованная опубликованная версия.')
        if not self.offer.technical_card: raise ValidationError('Нужна техническая карта согласованной версии.')
    def save(self,*args,**kwargs):
        if not self._state.adding:
            old=type(self).objects.get(pk=self.pk)
            if (old.inquiry_id,old.manufacturer_id,old.offer_id,old.calendar_id,old.production_days)!=(self.inquiry_id,self.manufacturer_id,self.offer_id,self.calendar_id,self.production_days):
                raise ValidationError('Производитель, согласованная версия, календарь и срок заказа сохраняются неизменными.')
        super().save(*args,**kwargs)
    def __str__(self): return f'{str(self.pk)[:8]} · {self.manufacturer}'


class Contract(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    order = models.OneToOneField(ProductionOrder, on_delete=models.PROTECT, related_name='contract')
    number = models.CharField('Номер и версия договора', max_length=120)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    currency = models.CharField(max_length=3, default='RUB')
    document = models.ForeignKey('shop.ClientDocument', on_delete=models.PROTECT)
    signed_at = models.DateTimeField('Фактическая дата подписания', null=True, blank=True)
    signing_source = models.TextField('Сервис / основание ручной проверки')
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, editable=False)
    recorded_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        verbose_name = 'подтверждение договора'
        verbose_name_plural = 'договоры производителей'
    def clean(self):
        if not self.order_id or not self.document_id or self.amount is None:return
        if self.amount<=Decimal('0') or self.amount!=self.order.offer.amount or self.currency!='RUB': raise ValidationError('Сумма и валюта должны совпадать с согласованным предложением (RUB). Изменения требуют нового согласования.')
        if self.document.inquiry_id!=self.order.inquiry_id or self.document.offer_id!=self.order.offer_id or self.document.production_order_id!=self.order_id:
            raise ValidationError('Документ должен относиться к заказу и точной версии предложения.')
        if self.signed_at and not self.signing_source.strip(): raise ValidationError('Нужно основание подтверждения подписания.')
    def save(self,*args,**kwargs):
        if not self._state.adding: raise ValidationError('Подтверждение неизменяемо. Исправление — отдельный согласованный процесс с журналом.')
        self.full_clean(); super().save(*args,**kwargs)


class Payment(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    order = models.ForeignKey(ProductionOrder, on_delete=models.PROTECT, related_name='payments')
    external_id = models.CharField('Устойчивый ID подтверждения', max_length=160, unique=True)
    amount = models.DecimalField('Поступление (+) / возврат (-), ₽', max_digits=12, decimal_places=2)
    currency = models.CharField(max_length=3, default='RUB')
    received_at = models.DateTimeField('Фактическая дата поступления / возврата')
    evidence = models.TextField('Источник подтверждения производителя')
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, editable=False)
    recorded_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        verbose_name = 'подтверждённое поступление / возврат'
        verbose_name_plural = 'подтверждения платежей'
    def clean(self):
        if not self.amount or self.currency!='RUB' or not self.evidence.strip(): raise ValidationError('Нужны ненулевая сумма, RUB и источник подтверждения.')
        from django.utils import timezone
        if self.received_at and self.received_at>timezone.now(): raise ValidationError('Поступление не может быть в будущем.')
    def save(self,*args,**kwargs):
        raise ValidationError('Используйте сервис подтверждения платежа: он проверяет права и пересчитывает срок.')


class ProductionEvent(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    order = models.ForeignKey(ProductionOrder, on_delete=models.PROTECT, related_name='production_events')
    external_id = models.CharField(max_length=160, unique=True)
    kind = models.CharField(max_length=30, choices=[('paid','Полная оплата'),('review','Сверка оплаты'),('making','Передача производству'),('ready','Готовность'),('shipped','Отправка'),('received','Получение')])
    occurred_at = models.DateTimeField('Фактическая дата события')
    evidence = models.TextField('Основание')
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    recorded_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        ordering = ['occurred_at','recorded_at']
        verbose_name = 'производственное событие'
        verbose_name_plural = 'производственные события'


class CRMJob(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    inquiry = models.OneToOneField('shop.Inquiry', on_delete=models.PROTECT, related_name='crm_job')
    state = models.CharField(max_length=20, default='pending', choices=[('pending','В очереди'),('sent','Передано'),('failed','Ошибка'),('blocked','Ожидает настройки')])
    attempts = models.PositiveIntegerField(default=0)
    retry_at = models.DateTimeField(null=True, blank=True)
    last_success_at = models.DateTimeField(null=True, blank=True)
    error_code = models.CharField(max_length=80, blank=True)
    remote_id = models.PositiveBigIntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        verbose_name = 'передача обращения в RetailCRM'
        verbose_name_plural = 'очередь RetailCRM'
