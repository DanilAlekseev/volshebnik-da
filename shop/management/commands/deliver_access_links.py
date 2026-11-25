from django.conf import settings
from django.core.management.base import BaseCommand,CommandError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from shop.models import AccessLink,InquiryEvent
from shop.notifications import dispatch,due_filter,allowed_test_emails,EVENT_TYPES

class Command(BaseCommand):
    help='Deliver one-time links and event notifications with durable attempt history.'
    def handle(self,*args,**options):
        if not settings.EMAIL_HOST or not settings.DEFAULT_FROM_EMAIL:raise CommandError('SMTP is not configured.')
        links=AccessLink.objects.filter(Q(client__synthetic=False)|Q(client__email__in=allowed_test_emails()),delivery='email',
            used_at__isnull=True,revoked_at__isnull=True,expires_at__gt=timezone.now(),email_status__in=['pending','failed']).filter(
            due_filter('next_attempt')).filter(Q(attempts__lt=8)|Q(email_status='pending'))
        events=InquiryEvent.objects.filter(Q(inquiry__synthetic=False)|Q(inquiry__email__in=allowed_test_emails()),event_type__in=EVENT_TYPES,
            client_visible=True,notification_sent=False,email_status__in=['pending','failed']).filter(due_filter('email_next_attempt')).filter(
            Q(email_attempts__lt=8)|Q(email_status='pending'))
        for model,pending in [(AccessLink,links),(InquiryEvent,events)]:
            for pk in list(pending.values_list('pk',flat=True)[:30]):
                with transaction.atomic():
                    obj=model.objects.select_for_update(skip_locked=True).filter(pk=pk).first()
                    if obj:
                        dispatch(obj);self.stdout.write(f'{model.__name__} {obj.pk}: {obj.email_status}.')
