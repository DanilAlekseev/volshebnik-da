from django.conf import settings
from django.db import models

class DeliveryAttempt(models.Model):
    inquiry=models.ForeignKey('shop.Inquiry',null=True,blank=True,on_delete=models.PROTECT,related_name='deliveries')
    access_link=models.ForeignKey('shop.AccessLink',null=True,blank=True,on_delete=models.PROTECT,related_name='deliveries')
    event=models.ForeignKey('shop.InquiryEvent',null=True,blank=True,on_delete=models.PROTECT,related_name='deliveries')
    status=models.CharField('Результат',max_length=20,choices=[('sent','Принято почтовым сервером'),('failed','Ошибка'),('queued','Повтор запрошен')])
    error=models.CharField('Причина',max_length=80,blank=True)
    actor=models.ForeignKey(settings.AUTH_USER_MODEL,null=True,blank=True,on_delete=models.SET_NULL)
    created_at=models.DateTimeField('Время',auto_now_add=True)
    class Meta:
        ordering=['-created_at','-id']
        constraints=[models.CheckConstraint(condition=(models.Q(inquiry__isnull=False,access_link__isnull=True,event__isnull=True)|models.Q(inquiry__isnull=True,access_link__isnull=False,event__isnull=True)|models.Q(inquiry__isnull=True,access_link__isnull=True,event__isnull=False)),name='delivery_one_source')]
        verbose_name='попытка доставки'
        verbose_name_plural='журнал доставки уведомлений'
