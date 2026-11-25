from django.conf import settings
from django.core.management.base import BaseCommand,CommandError
from django.db.models import Q
from django.utils import timezone
from shop.models import CRMJob,Inquiry
from shop.crm import deliver_job

class Command(BaseCommand):
    help='Pilot outbound queue. Dry run is default. No inbound statuses or partner access.'
    def add_arguments(self,parser):
        parser.add_argument('--send',action='store_true')
        parser.add_argument('--inquiry',help='Explicit UUID; mandatory for a first limited pilot')
    def handle(self,*args,**options):
        query=Inquiry.objects.all()
        if options['inquiry']:query=query.filter(pk=options['inquiry'])
        if options['send'] and (not options['inquiry'] or not settings.RETAILCRM_ENABLED or not settings.RETAILCRM_ACCOUNT_VERIFIED or not settings.RETAILCRM_INITIAL_STATUS):
            raise CommandError('Send requires one inquiry, enabled verified account, configured site and initial status. No data sent.')
        for inquiry in query.iterator(): CRMJob.objects.get_or_create(inquiry=inquiry)
        jobs=CRMJob.objects.filter(inquiry__in=query).filter(Q(retry_at__isnull=True)|Q(retry_at__lte=timezone.now()))
        if not options['send']:
            self.stdout.write(f'DRY RUN: eligible={jobs.exclude(state="sent").count()}, already sent={jobs.filter(state="sent").count()}; enabled={settings.RETAILCRM_ENABLED}, account verified={settings.RETAILCRM_ACCOUNT_VERIFIED}. No network calls.')
            return
        for pk in jobs.exclude(state='sent').values_list('pk',flat=True):
            self.stdout.write(f'{pk}: {deliver_job(pk)}')
