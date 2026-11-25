import uuid
import bleach
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.urls import reverse
from django.utils import timezone

ALLOWED_TAGS=['p','br','strong','em','h2','h3','ul','ol','li','a','section','div','blockquote','dl','dt','dd']
def clean_body(body):
    return bleach.clean(body,tags=ALLOWED_TAGS,attributes={'a':['href','title'],'section':['id']},protocols=['https','http','mailto'],strip=True)

class TermsDocument(models.Model):
    code=models.CharField(max_length=30,primary_key=True,default='order')
    title=models.CharField(max_length=200,default='Условия заказа')

class TermsRevision(models.Model):
    id=models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    manufacturer=models.ForeignKey('shop.Manufacturer',null=True,blank=True,on_delete=models.PROTECT,verbose_name='Производитель (пусто — общие условия клуба)')
    document=models.ForeignKey(TermsDocument,on_delete=models.PROTECT,default='order',editable=False)
    number=models.PositiveIntegerField('Номер редакции',default=0,editable=False)
    title=models.CharField('Заголовок',max_length=200,default='Оплата, доставка и гарантия')
    body=models.TextField('Текст условий',help_text='Допустимы HTML: h2/h3, p, списки, ссылки, section с id. Скрипты и стили удаляются.')
    effective_at=models.DateTimeField('Вступает в действие',default=timezone.now)
    published=models.BooleanField('Опубликовать',default=False)
    published_at=models.DateTimeField('Опубликовано',null=True,blank=True,editable=False)
    published_by=models.ForeignKey(settings.AUTH_USER_MODEL,verbose_name='Опубликовал',null=True,blank=True,on_delete=models.PROTECT,related_name='+',editable=False)
    created_at=models.DateTimeField('Создано',auto_now_add=True)
    updated_at=models.DateTimeField('Изменено',auto_now=True)
    class Meta:
        ordering=['-number']
        constraints=[models.UniqueConstraint(fields=['document','number'],name='terms_revision_number')]
        verbose_name='редакция публичных условий'
        verbose_name_plural='публичные условия'
    def __str__(self):
        return f'{self.title} · редакция {self.number}'
    def get_absolute_url(self):
        return reverse('terms_revision',args=[self.pk])
    @classmethod
    def current(cls,manufacturer_id=None):
        eligible=cls.objects.filter(document_id='order',published=True,effective_at__lte=timezone.now())
        if manufacturer_id:
            specific=eligible.filter(manufacturer_id=manufacturer_id).order_by('-effective_at','-number').first()
            if specific:return specific
        return eligible.filter(manufacturer__isnull=True).order_by('-effective_at','-number').first()
    def clean(self):
        super().clean()
        self.body=clean_body(self.body)
        if not bleach.clean(self.body,tags=[],strip=True).strip():
            raise ValidationError({'body':'Добавьте текст условий.'})
    def save(self,*args,actor=None,**kwargs):
        with transaction.atomic():
            TermsDocument.objects.select_for_update().get(pk=self.document_id)
            old=TermsRevision.objects.filter(pk=self.pk).first() if not self._state.adding else None
            if old and old.published:
                raise ValidationError('Опубликованная редакция сохраняется неизменной. Создайте новый черновик.')
            adding=self._state.adding
            if adding:
                self.number=(TermsRevision.objects.filter(document_id=self.document_id).aggregate(n=models.Max('number'))['n'] or 0)+1
            self.body=clean_body(self.body)
            if not bleach.clean(self.body,tags=[],strip=True).strip():
                raise ValidationError('Добавьте текст условий.')
            if self.published:
                self.published_at=timezone.now();self.published_by=actor
            self.full_clean()
            if kwargs.get('update_fields'):
                kwargs['update_fields']=set(kwargs['update_fields'])|{'body','published_at','published_by','updated_at'}
            super().save(*args,**kwargs)
            TermsChange.objects.create(revision=self,manufacturer=self.manufacturer,actor=actor,action='published' if self.published else 'created' if adding else 'edited',
                title=self.title,body=self.body,effective_at=self.effective_at)

class TermsChange(models.Model):
    manufacturer=models.ForeignKey('shop.Manufacturer',null=True,blank=True,on_delete=models.PROTECT,editable=False)
    revision=models.ForeignKey(TermsRevision,on_delete=models.PROTECT,related_name='changes')
    actor=models.ForeignKey(settings.AUTH_USER_MODEL,verbose_name='Автор',null=True,blank=True,on_delete=models.PROTECT)
    action=models.CharField('Действие',max_length=20,choices=[('created','Черновик создан'),('edited','Черновик изменён'),('published','Опубликовано')])
    title=models.CharField('Заголовок',max_length=200)
    body=models.TextField('Сохранённый текст')
    effective_at=models.DateTimeField('Вступает в действие')
    created_at=models.DateTimeField('Создано',auto_now_add=True)
    class Meta:
        ordering=['-created_at','-id']
