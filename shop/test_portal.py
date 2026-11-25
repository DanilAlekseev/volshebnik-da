import hashlib
import json
import tempfile
import uuid
from datetime import timedelta
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core import mail
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase, Client, override_settings
from django.urls import reverse
from django.utils import timezone
from .models import ClientAccount, AccessLink, Inquiry, Offer, OfferDecision, InquiryEvent, ClientDocument, Membership, EditorialMaterial
from .portal_services import client_for_email, issue_link, consume_link, decide, confirm_membership, event
from .private_storage import validate_document
from .admin import InquiryForm

@override_settings(CLUB_V2_ENABLED=False)
class PortalTests(TestCase):
    def setUp(self):
        self.a=client_for_email('a@example.com','Первый клиент',True)
        self.b=client_for_email('b@example.com','Второй клиент',True)
        self.q=Inquiry.objects.create(idempotency_key=uuid.uuid4(),payload_hash='x',mode='general',full_name='Первый клиент',email=self.a.email,message='Подарок',policy_version=settings.POLICY_VERSION,owner=self.a,synthetic=True)
        self.other=Inquiry.objects.create(idempotency_key=uuid.uuid4(),payload_hash='y',mode='general',full_name='Второй клиент',email=self.b.email,policy_version=settings.POLICY_VERSION,owner=self.b,synthetic=True)
        self.client.force_login(self.a.user)
    def offer(self,**kw):
        data=dict(inquiry=self.q,title='Исполнение',execution='Подтверждённые параметры',amount=12345,lead_time='30 дней после оформления',receiving='Оплата и получение по согласованным условиям',published=True)
        data.update(kw)
        return Offer.objects.create(**data)
    def test_get_never_consumes_secret_and_invalid_post_fails(self):
        link=issue_link(self.a)
        anon=Client()
        response=anon.get(reverse('account_access',args=[link.pk]))
        self.assertEqual(response.status_code,200)
        link.refresh_from_db();self.assertIsNone(link.used_at)
        self.assertNotContains(response,link.token())
        self.assertEqual(anon.post(reverse('account_access',args=[link.pk]),{'key':'wrong'}).status_code,400)
        self.assertEqual(anon.post(reverse('account_access',args=[link.pk]),{'key':link.token()}).status_code,302)
        self.assertEqual(anon.get('/account/').status_code,200)
        self.assertIsNone(consume_link(link.pk,link.token()))
    def test_expired_revoked_inactive_links_are_rejected(self):
        for state in ['expired','revoked','inactive']:
            link=issue_link(self.a)
            if state=='expired':link.expires_at=timezone.now()-timedelta(seconds=1)
            if state=='revoked':link.revoked_at=timezone.now()
            if state=='inactive':self.a.user.is_active=False;self.a.user.save()
            link.save()
            self.assertIsNone(consume_link(link.pk,link.token()))
    def test_link_csrf_is_required(self):
        anon=Client(enforce_csrf_checks=True);link=issue_link(self.a)
        self.assertEqual(anon.post(reverse('account_access',args=[link.pk]),{'key':link.token()}).status_code,403)
    def test_owner_is_checked_for_page_decision_and_document(self):
        offer=self.offer(inquiry=self.other)
        url=reverse('account_detail',args=[self.other.pk])
        self.assertEqual(self.client.get(url).status_code,404)
        self.assertEqual(self.client.post(url,{'action':'accept','offer':str(offer.pk)}).status_code,404)
        document=ClientDocument.objects.create(inquiry=self.other,title='Чужой документ',file='documents/missing.pdf',client_visible=True)
        self.assertEqual(self.client.get(reverse('account_document',args=[document.pk])).status_code,404)
        self.assertEqual(Client().get(reverse('account_document',args=[document.pk])).status_code,404)
        self.assertEqual(OfferDecision.objects.count(),0)
    def test_documents_are_private_even_if_path_is_known(self):
        self.assertEqual(self.client.get('/media/documents/missing.pdf').status_code,404)
        obj=ClientDocument.objects.create(inquiry=self.q,title='Скрыт',file='documents/missing.pdf',client_visible=False)
        self.assertEqual(self.client.get(reverse('account_document',args=[obj.pk])).status_code,404)
    def test_own_document_download_and_draft_offer_hidden(self):
        from django.core.files.storage import FileSystemStorage
        with tempfile.TemporaryDirectory() as folder:
            field=ClientDocument._meta.get_field('file');old=field.storage;field.storage=FileSystemStorage(location=folder)
            try:
                obj=ClientDocument.objects.create(inquiry=self.q,title='Подтверждённый документ',file=SimpleUploadedFile('terms.pdf',b'%PDF-1.4\n%%EOF'),client_visible=True)
                self.assertEqual(self.client.get(reverse('account_document',args=[obj.pk])).status_code,200)
                obj.offer=self.offer(published=False);obj.save()
                self.assertEqual(self.client.get(reverse('account_document',args=[obj.pk])).status_code,404)
            finally:field.storage=old
    def test_guest_records_attach_only_after_valid_link(self):
        self.q.owner=None;self.q.email='A@example.com';self.q.save()
        link=issue_link(self.a)
        self.q.refresh_from_db();self.assertIsNone(self.q.owner)
        self.assertIsNone(consume_link(link.pk,'bad'))
        consume_link(link.pk,link.token())
        self.q.refresh_from_db();self.assertEqual(self.q.owner,self.a)
        self.other.refresh_from_db();self.assertEqual(self.other.owner,self.b)
    def test_email_identity_does_not_strip_dots_or_plus_or_reuse_staff(self):
        staff=get_user_model().objects.create_user(username='staff',email='staff@example.com',is_staff=True)
        portal=client_for_email('STAFF@example.com')
        self.assertNotEqual(portal.user,staff)
        self.assertFalse(portal.user.is_staff)
        self.assertFalse(portal.user.has_usable_password())
        self.assertNotEqual(client_for_email('a.b@example.com'),client_for_email('ab@example.com'))
        self.assertNotEqual(client_for_email('a+gift@example.com'),self.a)
    def test_immutable_version_and_stale_decision(self):
        first=self.offer();second=self.offer(title='Новая версия')
        self.assertEqual(second.version,2)
        first.amount=1
        with self.assertRaises(ValidationError):first.save()
        with self.assertRaises(ValidationError):decide(self.a,self.q.id,first.id,'accept')
        response=self.client.post(reverse('account_detail',args=[self.q.id]),{'action':'accept','offer':first.id})
        self.assertEqual(response.status_code,409)
        self.assertContains(response,'Новая версия',status_code=409)
        self.assertEqual(OfferDecision.objects.count(),0)
    def test_repeated_accept_creates_one_decision_event_and_no_membership(self):
        offer=self.offer()
        self.assertTrue(decide(self.a,self.q.id,offer.id,'accept'))
        self.assertFalse(decide(self.a,self.q.id,offer.id,'accept'))
        self.assertEqual(OfferDecision.objects.count(),1)
        self.assertEqual(InquiryEvent.objects.filter(event_type='client_decision').count(),1)
        self.q.refresh_from_db();self.assertEqual(self.q.client_status,'agreed')
        self.assertEqual(Membership.objects.count(),0)
    def test_changes_require_comment_and_new_version_allows_new_decision(self):
        offer=self.offer()
        with self.assertRaises(ValidationError):decide(self.a,self.q.id,offer.id,'change')
        decide(self.a,self.q.id,offer.id,'change','Уточнить срок')
        self.q.refresh_from_db();self.assertEqual(self.q.client_status,'changes_requested')
        second=self.offer();decide(self.a,self.q.id,second.id,'accept')
        self.assertEqual(OfferDecision.objects.count(),2)
    def test_internal_notes_drafts_and_hidden_events_do_not_leak(self):
        self.q.internal_note='СЕКРЕТ-МЕНЕДЖЕРА';self.q.save()
        event(self.q,None,'internal','СКРЫТОЕ-СОБЫТИЕ',visible=False)
        self.offer(published=False,title='ЧЕРНОВИК-ПРЕДЛОЖЕНИЯ')
        response=self.client.get(reverse('account_detail',args=[self.q.pk]))
        for value in ['СЕКРЕТ-МЕНЕДЖЕРА','СКРЫТОЕ-СОБЫТИЕ','ЧЕРНОВИК-ПРЕДЛОЖЕНИЯ']:self.assertNotContains(response,value)
    def test_comment_replay_is_idempotent(self):
        url=reverse('account_detail',args=[self.q.pk]);data={'action':'comment','comment':'Уточнение','key':str(uuid.uuid4())}
        self.assertEqual(self.client.post(url,data).status_code,302)
        self.assertEqual(self.client.post(url,data).status_code,302)
        self.assertEqual(InquiryEvent.objects.filter(event_type='client_message').count(),1)
    def test_order_confirmation_does_not_register_a_guest(self):
        self.q.client_status='order_confirmed';self.q.save()
        self.assertIsNone(confirm_membership(self.q,None))
        self.assertEqual(Membership.objects.count(),0)
        link=issue_link(self.a);consume_link(link.pk,link.token())
        one=confirm_membership(self.q,None);two=confirm_membership(self.q,None)
        self.assertEqual(one,two);self.assertEqual(Membership.objects.count(),1)
    def test_no_unconfirmed_publication_or_invalid_uploads(self):
        for filename,body in [('bad.html',b'<html>'),('video.mp4',b'xx'),('fake.pdf',b'not pdf'),('fake.png',b'%PDF-')]:
            with self.assertRaises(ValidationError):validate_document(SimpleUploadedFile(filename,body))
        obj=EditorialMaterial(kind='personalization',title='Черновик',published=True)
        with self.assertRaises(ValidationError):obj.full_clean()
        self.assertEqual(self.client.get('/stories/').status_code,404)
    def test_admin_links_are_not_accessible_to_clients(self):
        url=reverse('admin:shop_clientaccount_access',args=[self.a.pk])
        self.assertEqual(self.client.post(url,{'delivery':'manual'}).status_code,302)
        self.assertEqual(AccessLink.objects.count(),0)
    @override_settings(EMAIL_HOST='smtp.example.com',DEFAULT_FROM_EMAIL='sender@example.com',EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
    def test_login_delivery_and_notifications_avoid_synthetic_clients(self):
        self.a.synthetic=False;self.a.save()
        link=issue_link(self.a,delivery='email');issue_link(self.b,delivery='email')
        call_command('deliver_access_links',verbosity=0)
        self.assertEqual(len(mail.outbox),1);self.assertIn(link.access_url(),mail.outbox[0].body)
        call_command('deliver_access_links',verbosity=0);self.assertEqual(len(mail.outbox),1)
    def test_portal_headers_and_logout(self):
        response=self.client.get('/account/')
        self.assertIn('no-store',response['Cache-Control']);self.assertEqual(response['Referrer-Policy'],'same-origin')
        self.assertIn('noindex',response['X-Robots-Tag'])
        self.assertEqual(self.client.get('/account/logout/').status_code,405)
        self.assertEqual(self.client.post('/account/logout/').status_code,302)
    def test_order_cannot_jump_to_manufacturing_or_publish_after_confirmed(self):
        form=InquiryForm(instance=self.q,data={'client_status':'making','client_update':'Проверка'})
        self.assertFalse(form.is_valid())
        self.assertIn('Этот переход',str(form.non_field_errors()))
        self.q.client_status='order_confirmed';self.q.save()
        with self.assertRaises(ValidationError):self.offer()

    def test_both_product_intents_and_source_are_preserved(self):
        from django.core.management import call_command
        call_command('import_catalog',verbosity=0)
        payload={'idempotency_key':str(uuid.uuid4()),'mode':'direct','request_type':'discuss_gift',
            'source_path':'/jewelry/rings-836580342752/','items':[{'uid':'836580342752','note':'Нужна помощь с размером'}],
            'full_name':'Проверка связи','email':self.a.email,'message':'Личный подарок','consent':True,
            'policy_version':settings.POLICY_VERSION,'synthetic':True,'gift_context':{'occasion':'Годовщина'}}
        self.a.verified_at=timezone.now();self.a.save()
        response=self.client.post('/api/inquiries/',json.dumps(payload),content_type='application/json')
        self.assertEqual(response.status_code,201)
        obj=Inquiry.objects.get(idempotency_key=payload['idempotency_key'])
        self.assertEqual(obj.owner,self.a);self.assertEqual(obj.request_type,'discuss_gift');self.assertEqual(obj.source_path,payload['source_path'])
        self.assertEqual(obj.items.get().note,'Нужна помощь с размером');self.assertEqual(obj.gift_context['occasion'],'Годовщина')
        payload['idempotency_key']=str(uuid.uuid4());payload['source_path']='/?email=private@example.com'
        self.assertEqual(self.client.post('/api/inquiries/',json.dumps(payload),content_type='application/json').status_code,400)

    def test_editorial_draft_image_preview_requires_staff_permission(self):
        import io
        from PIL import Image
        from django.core.files.storage import FileSystemStorage
        data=io.BytesIO();Image.new('RGB',(4,4),'white').save(data,format='PNG')
        with tempfile.TemporaryDirectory() as folder:
            field=EditorialMaterial._meta.get_field('image');old=field.storage;field.storage=FileSystemStorage(location=folder)
            try:
                obj=EditorialMaterial.objects.create(kind='story',title='Скрытый черновик',image=SimpleUploadedFile('photo.png',data.getvalue(),content_type='image/png'))
                url=reverse('editorial_image',args=[obj.pk])
                self.assertEqual(Client().get(url).status_code,404)
                self.assertEqual(self.client.get(url).status_code,404)
                staff=get_user_model().objects.create_user(username='editorial-reviewer',is_staff=True,is_superuser=True)
                self.client.force_login(staff)
                response=self.client.get(url);self.assertEqual(response.status_code,200)
                self.assertIn('no-store',response['Cache-Control'])
            finally:field.storage=old
