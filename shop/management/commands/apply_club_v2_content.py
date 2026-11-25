from pathlib import Path
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand,CommandError
from django.db import transaction
from django.utils import timezone
from shop.models import TermsRevision,EditorialMaterial

class Command(BaseCommand):
    help='Publish approved v2 business copy as a NEW terms revision; prepare unpublished owner story.'
    def add_arguments(self,parser):parser.add_argument('--actor',required=True)
    @transaction.atomic
    def handle(self,*args,**options):
        actor=get_user_model().objects.filter(username=options['actor'],is_active=True,is_superuser=True).first()
        if not actor:raise CommandError('An active club superuser is required.')
        body=(Path(settings.BASE_DIR)/'docs/project/PUBLIC_TERMS_V2.html').read_text()
        existing=TermsRevision.objects.filter(published=True,body=body).first()
        if existing:self.stdout.write(f'Terms revision already published: {existing.number}')
        else:
            revision=TermsRevision(body=body,effective_at=timezone.now(),published=True)
            revision.save(actor=actor);self.stdout.write(f'Published terms revision: {revision.number}')
        story,created=EditorialMaterial.objects.get_or_create(kind='story',title='Два карата — одна история',defaults={
            'body':'Для предложения руки и сердца клиент выбрал помолвочное кольцо с лабораторно выращенным бриллиантом массой два карата. В его замысле один карат символизировал мужское начало, второй — женское, соединённые в одном камне. На кольце лазером нанесли слова “Ты моя навек”. Она ответила согласием.',
            'published':False,'confirmed':False,'rights_confirmed':False})
        self.stdout.write(f'Story draft prepared: {story.pk}; missing photo, model UID and final engraving verification. No public story published.')
