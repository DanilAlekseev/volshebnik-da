import uuid
from datetime import timedelta
from django.db import models
from django.utils import timezone

def draft_expiry():
    return timezone.now()+timedelta(days=2)

class QuoteDraft(models.Model):
    id=models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    intent_key=models.UUIDField(unique=True,default=uuid.uuid4)
    session_digest=models.CharField(max_length=64)
    owner=models.ForeignKey('shop.ClientAccount',null=True,blank=True,on_delete=models.SET_NULL,related_name='quote_drafts')
    contact_email=models.EmailField(blank=True)
    items=models.JSONField(default=list)
    source_path=models.CharField(max_length=300,default='/catalog/')
    created_at=models.DateTimeField(auto_now_add=True)
    updated_at=models.DateTimeField(auto_now=True)
    expires_at=models.DateTimeField(default=draft_expiry)
    submission_key=models.UUIDField(default=uuid.uuid4,unique=True,editable=False)
    inquiry=models.OneToOneField('shop.Inquiry',null=True,blank=True,on_delete=models.PROTECT,related_name='quote_draft')
    submission_hash=models.CharField(max_length=64,blank=True)
