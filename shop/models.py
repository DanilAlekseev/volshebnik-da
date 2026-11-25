import uuid
from django.db import models
from django.urls import reverse


class Product(models.Model):
    uid = models.CharField('Исходный UID Tilda', max_length=32, unique=True)
    slug = models.SlugField('Адрес', max_length=180, unique=True)
    title = models.CharField('Название', max_length=300)
    category = models.CharField('Категория', max_length=40)
    category_name = models.CharField('Название категории', max_length=40)
    manufacturer = models.ForeignKey('shop.Manufacturer', null=True, blank=True, on_delete=models.PROTECT, verbose_name='Производитель')
    sku = models.CharField('Артикул производителя', max_length=100, blank=True)
    visible = models.BooleanField('Опубликовано', default=True)
    order = models.IntegerField('Порядок', default=0)
    price_mode = models.CharField('Способ расчёта', max_length=20, choices=[('from', 'Цена от'), ('on_request', 'Индивидуальный расчёт')])
    price_amount = models.DecimalField('Ориентир стоимости, ₽', max_digits=12, decimal_places=2, null=True, blank=True)
    description = models.TextField('Описание (обычный текст)')
    characteristics = models.JSONField('Характеристики (упорядоченный массив)', default=list)
    tabs = models.JSONField('Дополнительные сведения', default=list)
    source_data = models.JSONField('Исходная запись', default=dict, editable=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['order', 'id']
        verbose_name = 'украшение'
        verbose_name_plural = 'украшения'
        constraints = [models.CheckConstraint(condition=(models.Q(price_mode='from', price_amount__gt=0) | models.Q(price_mode='on_request', price_amount__isnull=True)), name='honest_price')]

    def __str__(self):
        return f'{self.title} · {self.uid}'

    def get_absolute_url(self):
        return reverse('product', args=[self.slug])

    @property
    def short_title(self):
        return self.title.replace(' из белого золота', '')

    @property
    def display_title(self):
        return self.short_title.partition(' · ')[0]

    @property
    def display_detail(self):
        return self.short_title.partition(' · ')[2]

    @property
    def catalogue_name(self):
        from .catalog_presentation import catalogue_name
        return catalogue_name(self)

    @property
    def catalogue_description(self):
        from .catalog_presentation import catalogue_description
        return catalogue_description(self)

    @property
    def material_label(self):
        for field in self.characteristics:
            if field.get('title') == 'Металл':
                return field.get('value', 'Золото')
        return 'Золото'

    @property
    def price_label(self):
        return 'Индивидуальный расчёт'

    @property
    def cover(self):
        return self.images.first()

    @property
    def card_alternate(self):
        photos = list(self.images.all())
        return next((photo for photo in photos if photo.is_worn_photo), photos[1] if len(photos) > 1 else None)


class ProductImage(models.Model):
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name='images')
    order = models.PositiveIntegerField(default=0)
    original_url = models.URLField(max_length=1000)
    path = models.CharField(max_length=300)
    sha256 = models.CharField(max_length=64)
    width = models.PositiveIntegerField('Ширина изображения', default=0)
    height = models.PositiveIntegerField('Высота изображения', default=0)
    caption = models.CharField('Подпись к фотографии', max_length=200, blank=True)
    class Meta:
        ordering = ['order']
        constraints = [models.UniqueConstraint(fields=['product', 'order'], name='product_image_position')]

    @property
    def url(self):
        return '/media/' + self.path

    @property
    def is_worn_photo(self):
        return '#styled-from=' in self.original_url

    @property
    def thumbnail_url(self):
        return self.url.replace('.webp', '-480.webp')

    @property
    def srcset(self):
        if not self.width or not self.height:
            return f'{self.thumbnail_url} 480w, {self.url.replace(".webp", "-900.webp")} 900w, {self.url} 2000w'
        candidates = {}
        for size in (480, 900, 1440):
            width = max(1, round(self.width * min(1, size / max(self.width, self.height))))
            candidates[width] = self.url.replace('.webp', f'-{size}.webp')
        candidates[self.width] = self.url
        return ', '.join(f'{url} {width}w' for width, url in sorted(candidates.items()))

    @property
    def limited_resolution(self):
        # Retouching does not turn a small source into an original studio photograph.
        return '#retouched-from=' in self.original_url or bool(self.width and max(self.width, self.height) < 1200)


class Inquiry(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    idempotency_key = models.UUIDField(unique=True)
    payload_hash = models.CharField(max_length=64, editable=False)
    mode = models.CharField('Сценарий', max_length=20)
    full_name = models.CharField('Имя', max_length=120)
    email = models.EmailField('Email')
    owner = models.ForeignKey('shop.ClientAccount', null=True, blank=True, on_delete=models.SET_NULL, related_name='inquiries', verbose_name='Владелец кабинета')
    request_type = models.CharField('Тип обращения', max_length=30, default='quote_request', db_default='quote_request', choices=[('quote_request','Запрос расчёта'),('discuss_gift','Обсудить подарок')])
    source_path = models.CharField('Источник перехода', max_length=300, blank=True, default='', db_default='')
    client_status = models.CharField('Статус для клиента', max_length=30, default='received', db_default='received', choices=[('received','Получено'),('clarification','Нужно уточнение'),('preparing','Готовим предложение'),('offered','Предложение подготовлено'),('changes_requested','Запрошено изменение'),('agreed','Предложение согласовано'),('order_confirmed','Заказ подтверждён'),('making','Изготавливается'),('ready','Готово к получению'),('delivered','Передано'),('closed','Закрыто')])
    confirmed_offer = models.ForeignKey('shop.Offer',null=True,blank=True,on_delete=models.PROTECT,related_name='+',editable=False)
    confirmed_terms = models.ForeignKey('shop.TermsRevision',null=True,blank=True,on_delete=models.PROTECT,related_name='+',editable=False)
    order_confirmed_at = models.DateTimeField(null=True,blank=True,editable=False)
    order_confirmed_by = models.ForeignKey('auth.User',null=True,blank=True,on_delete=models.SET_NULL,related_name='+',editable=False)
    email_error = models.CharField(max_length=80,blank=True,default='',db_default='')
    email_last_attempt = models.DateTimeField(null=True,blank=True)
    internal_note = models.TextField('Внутренние заметки (клиенту не видны)', blank=True, default='', db_default='')
    message = models.TextField('Пожелания', blank=True)
    gift_context = models.JSONField('Контекст подарка', default=dict)
    policy_version = models.CharField('Версия согласия', max_length=60)
    consent_at = models.DateTimeField(auto_now_add=True)
    created_at = models.DateTimeField('Дата', auto_now_add=True)
    status = models.CharField('Обработка', max_length=20, default='new', choices=[('new', 'Новое'), ('contacted', 'Связались'), ('closed', 'Закрыто')])
    synthetic = models.BooleanField('Тестовая заявка', default=False)
    email_status = models.CharField('Письмо', max_length=20, default='pending', choices=[('pending', 'Ожидает'), ('sent', 'Отправлено'), ('failed', 'Ошибка')])
    email_attempts = models.PositiveIntegerField(default=0)
    email_next_attempt = models.DateTimeField(null=True, blank=True)
    email_sent_at = models.DateTimeField(null=True, blank=True)
    class Meta:
        ordering = ['-created_at']
        verbose_name = 'обращение'
        verbose_name_plural = 'обращения'
    def __str__(self):
        return f'{str(self.id)[:8]} · {self.created_at:%d.%m.%Y}'


class InquiryItem(models.Model):
    inquiry = models.ForeignKey(Inquiry, on_delete=models.CASCADE, related_name='items')
    product = models.ForeignKey(Product, null=True, on_delete=models.SET_NULL)
    product_uid = models.CharField(max_length=32)
    title = models.CharField(max_length=300)
    price_label = models.CharField(max_length=100)
    note = models.CharField('Пожелания к модели', max_length=500, blank=True)
    class Meta:
        constraints = [models.UniqueConstraint(fields=['inquiry', 'product_uid'], name='inquiry_product_unique')]


class SubmissionWindow(models.Model):
    key = models.CharField(max_length=64, unique=True)
    count = models.PositiveIntegerField(default=0)

# Register portal models in the same Django app, keeping the original catalog module small.
from .portal_models import ClientAccount, AccessLink, Offer, OfferDecision, InquiryEvent, ClientDocument, Membership, EditorialMaterial

from .terms_models import TermsDocument, TermsRevision, TermsChange
from .notification_models import DeliveryAttempt

from .club_models import Manufacturer, ManufacturerAccess, ProductionCalendar, ProductionRequest, ProductionOrder, Contract, Payment, ProductionEvent, CRMJob

from .quote_models import QuoteDraft
