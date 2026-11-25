import hashlib
import uuid
from decimal import Decimal
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.utils import timezone
from django.utils.crypto import salted_hmac
from .private_storage import PrivateStorage, private_path, validate_document

class ClientAccount(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='client_account', editable=False)
    email = models.EmailField('Email клиента', unique=True)
    full_name = models.CharField('Имя', max_length=120, blank=True)
    verified_at = models.DateTimeField('Подтверждён входом', null=True, blank=True, editable=False)
    registered_at = models.DateTimeField('Регистрация (если дата известна)', null=True, blank=True, editable=False)
    registration_source = models.CharField(max_length=60, blank=True, editable=False)
    registration_migrated_at = models.DateTimeField(null=True, blank=True, editable=False)
    synthetic = models.BooleanField('Тестовый кабинет', default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        verbose_name = 'клиентский кабинет'
        verbose_name_plural = 'клиентские кабинеты'
    @property
    def is_customer(self):
        from .club_models import ProductionOrder
        return ProductionOrder.objects.filter(inquiry__owner_id=self.pk,full_paid_at__isnull=False).exists()
    def __str__(self):
        return self.full_name or self.email
    def clean(self):
        self.email = self.email.strip().casefold()
        super().clean()

class AccessLink(models.Model):
    quote_draft = models.ForeignKey('shop.QuoteDraft',null=True,blank=True,on_delete=models.SET_NULL,related_name='access_links')
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    client = models.ForeignKey(ClientAccount, on_delete=models.CASCADE, related_name='access_links')
    token_hash = models.CharField(max_length=64, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    issued_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    delivery = models.CharField(max_length=10, choices=[('manual','Передать вручную'),('email','Отправить по email')], default='manual')
    email_status = models.CharField(max_length=20, default='pending',db_default='pending',choices=[('pending','Ожидает'),('sent','Принято почтовым сервером'),('failed','Ошибка'),('manual','Передать вручную')])
    attempts = models.PositiveIntegerField(default=0)
    next_attempt = models.DateTimeField(null=True, blank=True)
    email_error = models.CharField(max_length=80,blank=True,default='',db_default='')
    email_sent_at = models.DateTimeField(null=True,blank=True)
    email_last_attempt = models.DateTimeField(null=True,blank=True)
    def token(self):
        return salted_hmac('davolshebnik.portal.access.v1', str(self.id), secret=settings.SECRET_KEY, algorithm='sha256').hexdigest()
    def access_url(self):
        return settings.SITE_URL + f'/account/access/{self.id}/#key=' + self.token()
    class Meta:
        verbose_name = 'ссылка входа'
        verbose_name_plural = 'ссылки входа'

class Offer(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    inquiry = models.ForeignKey('shop.Inquiry', on_delete=models.CASCADE, related_name='offers', verbose_name='Обращение')
    manufacturer = models.ForeignKey('shop.Manufacturer', null=True, blank=True, on_delete=models.PROTECT, verbose_name='Производитель')
    technical_card = models.JSONField('Техническая карта', default=dict, blank=True)
    manufacturer_confirmation = models.TextField('Основание подтверждения исполнения производством', blank=True)
    version = models.PositiveIntegerField('Версия', default=1, editable=False)
    title = models.CharField('Название предложения', max_length=200)
    execution = models.TextField('Согласуемое исполнение')
    amount = models.DecimalField('Стоимость, ₽', max_digits=12, decimal_places=2, null=True, blank=True)
    production_days = models.PositiveSmallIntegerField('Изготовление, рабочих дней (1–30)', null=True, blank=True)
    lead_time = models.CharField('Сроки', max_length=250, blank=True)
    receiving = models.TextField('Оплата и получение', blank=True)
    terms_revision = models.ForeignKey('shop.TermsRevision',null=True,blank=True,on_delete=models.PROTECT,editable=False,verbose_name='Закреплённые условия')
    published = models.BooleanField('Опубликовать в кабинете', default=False)
    published_at = models.DateTimeField(null=True, blank=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, editable=False)
    class Meta:
        ordering = ['-version']
        constraints = [models.UniqueConstraint(fields=['inquiry','version'], name='offer_version_unique')]
        verbose_name = 'версия предложения'
        verbose_name_plural = 'предложения клиентам'
    def __str__(self):
        return f'{self.title} · версия {self.version}'
    def clean(self):
        super().clean()
        if self.published and settings.CLUB_V2_ENABLED and (self.production_days is None or not 1<=self.production_days<=30):
            raise ValidationError('Для нового предложения укажите срок изготовления от 1 до 30 рабочих дней.')
        if self.published and settings.CLUB_V2_ENABLED and not self.manufacturer_id:
            raise ValidationError('Для нового предложения укажите подтверждённого производителя и техническую карту.')
        if self.published and settings.CLUB_V2_ENABLED and self.manufacturer_id and self.inquiry_id:
            from .club_models import ProductionOrder
            if ProductionOrder.objects.filter(inquiry_id=self.inquiry_id,manufacturer_id=self.manufacturer_id).exists():
                raise ValidationError('По этому производителю уже оформлен производственный заказ. Изменение подписанного заказа требует отдельного процесса дополнений; новую версию здесь не публикуйте.')
        if self.published and self.manufacturer_id and self.inquiry_id:
            from .club_services import validate_technical_card
            validate_technical_card(self)
        if self.published and (not self.amount or self.amount <= Decimal('0') or not self.execution.strip() or not self.lead_time.strip() or not self.receiving.strip()):
            raise ValidationError('Перед публикацией заполните исполнение, положительную стоимость, сроки, оплату и получение.')
    def save(self, *args, **kwargs):
        from .models import Inquiry
        with transaction.atomic():
            Inquiry.objects.select_for_update().get(pk=self.inquiry_id)
            old = Offer.objects.filter(pk=self.pk).first() if not self._state.adding else None
            if old and old.published:
                raise ValidationError('Опубликованная версия неизменяема. Создайте новую версию предложения.')
            if self.published and Inquiry.objects.get(pk=self.inquiry_id).client_status in {'order_confirmed','making','ready','delivered','closed'}:
                raise ValidationError('Заказ уже подтверждён или закрыт. Новое исполнение оформляется отдельным обращением.')
            if self._state.adding:
                latest = Offer.objects.filter(inquiry_id=self.inquiry_id).aggregate(v=models.Max('version'))['v'] or 0
                self.version = latest + 1
            if self.published:
                from .terms_models import TermsRevision,TermsDocument
                TermsDocument.objects.select_for_update().get(pk='order')
                self.terms_revision=TermsRevision.current(self.manufacturer_id)
                if not self.terms_revision:
                    raise ValidationError('Сначала опубликуйте действующую редакцию условий заказа.')
            self.full_clean()
            if self.published:
                self.published_at = timezone.now()
            super().save(*args, **kwargs)

class OfferDecision(models.Model):
    offer = models.OneToOneField(Offer, on_delete=models.CASCADE, related_name='decision')
    client = models.ForeignKey(ClientAccount, on_delete=models.PROTECT)
    terms_revision = models.ForeignKey('shop.TermsRevision',null=True,blank=True,on_delete=models.PROTECT,editable=False)
    action = models.CharField(max_length=20, choices=[('accept','Согласовано'),('change','Запрошено изменение')])
    comment = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        verbose_name = 'решение по предложению'
        verbose_name_plural = 'решения по предложениям'

class InquiryEvent(models.Model):
    inquiry = models.ForeignKey('shop.Inquiry', on_delete=models.CASCADE, related_name='events')
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    event_type = models.CharField(max_length=40)
    text = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)
    client_visible = models.BooleanField(default=True)
    notification_sent = models.BooleanField(default=False)
    email_status = models.CharField(max_length=20,default='pending',db_default='pending',choices=[('pending','Ожидает'),('sent','Принято почтовым сервером'),('failed','Ошибка'),('not_required','Отправка не требуется')])
    email_attempts = models.PositiveIntegerField(default=0,db_default=0)
    email_next_attempt = models.DateTimeField(null=True,blank=True)
    email_sent_at = models.DateTimeField(null=True,blank=True)
    email_last_attempt = models.DateTimeField(null=True,blank=True)
    email_error = models.CharField(max_length=80,blank=True,default='',db_default='')
    class Meta:
        ordering = ['created_at','id']
        verbose_name='событие обращения'
        verbose_name_plural='события и уведомления'

class ClientDocument(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    inquiry = models.ForeignKey('shop.Inquiry', on_delete=models.CASCADE, related_name='documents', verbose_name='Обращение')
    offer = models.ForeignKey(Offer, null=True, blank=True, on_delete=models.SET_NULL, verbose_name='Версия предложения')
    production_order = models.ForeignKey('shop.ProductionOrder', null=True, blank=True, on_delete=models.PROTECT, verbose_name='Производственный заказ')
    title = models.CharField('Название документа', max_length=200)
    file = models.FileField('Файл', storage=PrivateStorage(), upload_to=private_path, validators=[validate_document])
    client_visible = models.BooleanField('Доступен клиенту', default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        verbose_name = 'документ обращения'
        verbose_name_plural = 'документы обращений'
    def clean(self):
        super().clean()
        if self.production_order_id and (self.production_order.inquiry_id != self.inquiry_id or self.production_order.offer_id != self.offer_id):
            raise ValidationError('Документ должен относиться к обращению и предложению этого производственного заказа.')
        if self.offer_id and self.offer.inquiry_id != self.inquiry_id:
            raise ValidationError('Предложение и документ должны относиться к одному обращению.')
    def __str__(self):
        return self.title

class Membership(models.Model):
    client = models.OneToOneField(ClientAccount, on_delete=models.PROTECT, related_name='membership')
    basis = models.ForeignKey('shop.Inquiry', null=True, blank=True, on_delete=models.PROTECT, verbose_name='Историческое основание (до версии 2)')
    registration_at = models.DateTimeField('Дата регистрации (если известна)', null=True, blank=True, editable=False)
    source = models.CharField('Основание участия', max_length=60, default='email_registration')
    activated_at = models.DateTimeField(auto_now_add=True)
    activated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    class Meta:
        verbose_name = 'подтверждённое участие'
        verbose_name_plural = 'участие в клубе'

class EditorialMaterial(models.Model):
    kind = models.CharField('Раздел',max_length=20,choices=[('personalization','Пример персонализации'),('story','История подарка'),('production','Материал о производстве')])
    title = models.CharField('Заголовок',max_length=200)
    body = models.TextField('Подтверждённый текст',blank=True)
    product = models.ForeignKey('shop.Product',null=True,blank=True,on_delete=models.SET_NULL,verbose_name='Модель')
    image = models.ImageField('Фотография / первое исполнение',storage=PrivateStorage(),upload_to=private_path,validators=[validate_document],blank=True)
    second_image = models.ImageField('Второе исполнение',storage=PrivateStorage(),upload_to=private_path,validators=[validate_document],blank=True)
    caption = models.CharField('Подпись первого фото',max_length=250,blank=True)
    second_caption = models.CharField('Подпись второго фото',max_length=250,blank=True)
    confirmed = models.BooleanField('Факты и доступность исполнений подтверждены',default=False)
    rights_confirmed = models.BooleanField('Права на тексты и фото подтверждены',default=False)
    published = models.BooleanField('Опубликовано',default=False)
    updated_at = models.DateTimeField(auto_now=True)
    def clean(self):
        super().clean()
        if self.published and (not self.confirmed or not self.rights_confirmed or not self.body.strip() or not self.image):
            raise ValidationError('Для публикации нужны текст, фотография и подтверждения фактов и прав.')
        if self.published and self.kind=='personalization' and (not self.product_id or not self.second_image or not self.caption or not self.second_caption):
            raise ValidationError('Для примера персонализации нужны модель, два фото и подписи различий.')
    class Meta:
        verbose_name='редакционный материал'
        verbose_name_plural='истории, производство и персонализация'
    def __str__(self):
        return self.title
