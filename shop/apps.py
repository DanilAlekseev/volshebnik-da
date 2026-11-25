from django.apps import AppConfig
from django.db.models.signals import post_save

class ShopConfig(AppConfig):
    name='shop'
    default_auto_field='django.db.models.BigAutoField'
    def ready(self):
        from .models import Inquiry,CRMJob
        def queue(sender,instance,created,raw=False,**kwargs):
            if created and not raw: CRMJob.objects.get_or_create(inquiry=instance)
        post_save.connect(queue,sender=Inquiry,weak=False,dispatch_uid='club.crm.outbox.v2')
