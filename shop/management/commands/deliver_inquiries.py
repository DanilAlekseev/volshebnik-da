import uuid
from django.conf import settings
from django.core.mail import EmailMessage
from django.core.management import call_command
from django.core.management.base import BaseCommand,CommandError
from django.db import transaction
from django.db.models import Q
from shop.models import Inquiry
from shop.notifications import dispatch,due_filter,allowed_test_emails

class Command(BaseCommand):
    help='Deliver saved inquiry notifications; synthetic delivery requires an explicit test or configured controlled mailbox.'
    def add_arguments(self,parser):
        parser.add_argument('--test-inquiry',type=uuid.UUID)
    def handle(self,*args,**options):
        if not settings.EMAIL_HOST or not settings.DEFAULT_FROM_EMAIL:raise CommandError('SMTP is not configured. Requests remain stored.')
        test_id=options.get('test_inquiry')
        if test_id:
            if not Inquiry.objects.filter(pk=test_id,synthetic=True).exists():raise CommandError('Test inquiry not found.')
            pending=Inquiry.objects.filter(pk=test_id,synthetic=True)
        else:
            pending=Inquiry.objects.filter(Q(synthetic=False)|Q(email__in=allowed_test_emails()))
        pending=pending.filter(email_status__in=['pending','failed']).filter(due_filter('email_next_attempt'))
        if not test_id:pending=pending.filter(Q(email_attempts__lt=8)|Q(email_status='pending'))
        for pk in list(pending.values_list('pk',flat=True)[:30]):
            with transaction.atomic():
                obj=Inquiry.objects.select_for_update(skip_locked=True).filter(pk=pk).first()
                if obj:
                    dispatch(obj,force_test=bool(test_id));self.stdout.write(f'Inquiry {obj.pk}: {obj.email_status}.')
        call_command('deliver_access_links',verbosity=0)
