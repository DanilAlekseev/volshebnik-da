import hashlib
import json
import tempfile
import uuid
from datetime import timedelta
from pathlib import Path
from django.conf import settings
from django.core import mail
from django.core.mail import EmailMessage
from django.core.management import call_command
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from .models import AccessLink, ClientAccount, Inquiry, Membership, Product, QuoteDraft
from .portal_services import client_for_email
from .club_services import register_member


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class ApprovedHomeFlowTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command('loaddata',str(settings.RUNTIME/'catalog-fixture.json'),verbosity=0)

    def draft(self,client=None,note='Размер 17; гравировка: Вместе',key=None):
        browser=client or self.client
        product=Product.objects.get(uid='moroz-497e5a1342fca06f0a11')
        response=browser.post('/api/quote-drafts/',json.dumps({'intent_key':str(key or uuid.uuid4()),'source_path':product.get_absolute_url(),'items':[{'uid':product.uid,'note':note}]}),content_type='application/json')
        self.assertEqual(response.status_code,200)
        return QuoteDraft.objects.get(pk=response.json()['draft'])

    def issue(self,email='buyer@example.com',draft=None,browser=None):
        browser=browser or self.client
        url='/account/login/'+('?draft='+str(draft.pk) if draft else '')
        response=browser.post(url,{'email':email})
        self.assertEqual(response.status_code,200)
        return AccessLink.objects.order_by('-created_at').first()

    def confirm(self,link,browser=None):
        browser=browser or self.client
        response=browser.post(reverse('account_access',args=[link.pk]),{'key':link.token()})
        self.assertEqual(response.status_code,302)
        return response

    def form(self,draft,note=None):
        data={'full_name':'Тестовый участник','message':'Вымышленный тест','consent':'on','policy_version':settings.POLICY_VERSION}
        for item in draft.items:data['note_'+item['uid']]=item['note'] if note is None else note
        return data

    def test_registration_without_product_creates_membership_not_inquiry(self):
        link=self.issue()
        self.assertEqual(Membership.objects.count(),0)
        self.assertEqual(Inquiry.objects.count(),0)
        self.confirm(link)
        self.assertEqual(Membership.objects.count(),1)
        self.assertEqual(Inquiry.objects.count(),0)

    def test_scanner_get_never_consumes_or_authenticates(self):
        draft=self.draft();link=self.issue(draft=draft)
        scanner=Client()
        for _ in range(3):self.assertEqual(scanner.get(reverse('account_access',args=[link.pk])).status_code,200)
        link.refresh_from_db()
        self.assertIsNone(link.used_at)
        self.assertEqual(Membership.objects.count(),0)
        self.assertEqual(Inquiry.objects.count(),0)
        self.assertNotIn('_auth_user_id',scanner.session)

    def test_confirm_new_browser_restores_exact_uid_and_wishes(self):
        draft=self.draft();link=self.issue(draft=draft)
        second=Client();response=self.confirm(link,second)
        self.assertEqual(response.url,reverse('quote_review',args=[draft.pk]))
        page=second.get(response.url)
        self.assertContains(page,'К153БКБ23')
        self.assertContains(page,'Размер 17; гравировка: Вместе')
        self.assertEqual(Inquiry.objects.count(),0)

    def test_only_explicit_submit_creates_one_and_retries_are_safe(self):
        draft=self.draft();self.confirm(self.issue(draft=draft))
        url=reverse('quote_review',args=[draft.pk]);payload=self.form(draft)
        self.assertEqual(Inquiry.objects.count(),0)
        first=self.client.post(url,payload)
        self.assertEqual(first.status_code,302)
        self.client.get(url);self.client.post(url,payload);self.client.get(url)
        self.assertEqual(Inquiry.objects.count(),1)
        obj=Inquiry.objects.get();self.assertEqual(obj.items.get().product_uid,draft.items[0]['uid'])
        self.assertEqual(obj.items.get().note,draft.items[0]['note'])
        self.assertTrue(obj.synthetic)

    def test_changed_wishes_before_submit_are_stored(self):
        draft=self.draft();self.confirm(self.issue(draft=draft))
        self.client.post(reverse('quote_review',args=[draft.pk]),self.form(draft,note='Размер 18, помогите с выбором'))
        self.assertEqual(Inquiry.objects.get().items.get().note,'Размер 18, помогите с выбором')

    def test_changed_replay_is_rejected_but_new_intent_is_independent(self):
        draft=self.draft();self.confirm(self.issue(draft=draft));url=reverse('quote_review',args=[draft.pk])
        self.client.post(url,self.form(draft))
        response=self.client.post(url,self.form(draft,note='Другая просьба'),HTTP_ACCEPT='application/json')
        self.assertEqual(response.status_code,409);self.assertEqual(Inquiry.objects.count(),1)
        other=self.draft(note='Другая просьба')
        self.client.post(reverse('quote_review',args=[other.pk]),self.form(other))
        self.assertEqual(Inquiry.objects.count(),2)

    def test_expired_link_resend_preserves_draft_without_authorizing(self):
        draft=self.draft();old=self.issue(draft=draft)
        AccessLink.objects.filter(pk=old.pk).update(expires_at=timezone.now()-timedelta(minutes=1))
        second=Client()
        self.assertEqual(second.post(reverse('account_access',args=[old.pk]),{'key':old.token()}).status_code,400)
        self.assertEqual(Inquiry.objects.count(),0);self.assertEqual(Membership.objects.count(),0)
        response=second.post(reverse('account_access_resend',args=[old.pk]),{'key':old.token()})
        self.assertEqual(response.status_code,200)
        new=AccessLink.objects.exclude(pk=old.pk).get();self.assertEqual(new.quote_draft_id,draft.pk)
        self.confirm(new,second)
        page=second.get(reverse('quote_review',args=[draft.pk]));self.assertContains(page,draft.items[0]['note'])
        self.assertEqual(Inquiry.objects.count(),0)

    def test_used_link_cannot_authorize_second_browser(self):
        link=self.issue();self.confirm(link)
        other=Client();response=other.post(reverse('account_access',args=[link.pk]),{'key':link.token()})
        self.assertEqual(response.status_code,400)
        self.assertNotIn('_auth_user_id',other.session)
        self.assertEqual(Membership.objects.count(),1)

    def test_repeat_login_preserves_original_registration_and_membership(self):
        link=self.issue();self.confirm(link);client=ClientAccount.objects.get(email='buyer@example.com')
        first=client.registered_at;member_id=client.membership.pk
        self.client.logout();self.confirm(self.issue())
        client.refresh_from_db();self.assertEqual(client.registered_at,first);self.assertEqual(client.membership.pk,member_id)
        self.assertEqual(Membership.objects.count(),1)

    def test_old_guest_contact_is_not_a_member_and_is_not_duplicated(self):
        old=client_for_email('guest@example.com',synthetic=True)
        inquiry=Inquiry.objects.create(idempotency_key=uuid.uuid4(),payload_hash='a'*64,mode='general',request_type='discuss_gift',email=old.email,full_name='Тестовый гость',message='Прежняя консультация',synthetic=True,policy_version=settings.POLICY_VERSION)
        self.assertFalse(Membership.objects.filter(client=old).exists())
        self.confirm(self.issue(email=old.email))
        self.assertEqual(ClientAccount.objects.filter(email=old.email).count(),1)
        self.assertEqual(Membership.objects.filter(client=old).count(),1)
        inquiry.refresh_from_db();self.assertEqual(inquiry.owner_id,old.pk);self.assertEqual(inquiry.request_type,'discuss_gift')

    def test_old_member_date_and_history_remain(self):
        old=client_for_email('old@example.com',synthetic=True);known=timezone.now()-timedelta(days=200)
        old.verified_at=known;old.registered_at=known;old.registration_source='legacy_confirmed';old.save();register_member(old)
        obj=Inquiry.objects.create(idempotency_key=uuid.uuid4(),payload_hash='a'*64,mode='general',request_type='discuss_gift',email=old.email,full_name='Тестовый участник',message='Прежняя история',owner=old,synthetic=True,policy_version=settings.POLICY_VERSION)
        self.confirm(self.issue(email=old.email));old.refresh_from_db()
        self.assertEqual(old.registered_at,known);self.assertEqual(old.membership.registration_at,known)
        self.assertContains(self.client.get('/account/'),str(obj.pk)[:8])

    def test_anonymous_api_cannot_bypass_quote_confirmation(self):
        data={'mode':'direct','request_type':'quote_request','source_path':'/catalog/','items':[{'uid':'836580342752','note':'Размер 17'}],'full_name':'Тестовый гость','email':'guest@example.com','message':'Тест','consent':True,'policy_version':settings.POLICY_VERSION,'synthetic':True,'idempotency_key':str(uuid.uuid4())}
        response=self.client.post('/api/inquiries/',json.dumps(data),content_type='application/json')
        self.assertEqual(response.status_code,403);self.assertEqual(Inquiry.objects.count(),0)

    def test_general_help_does_not_register_or_attach_product(self):
        data={'mode':'general','request_type':'discuss_gift','source_path':'/','items':[],'full_name':'Тестовый гость','email':'guest@example.com','message':'Выбираю подарок','gift_context':{'occasion':'Годовщина'},'consent':True,'policy_version':settings.POLICY_VERSION,'synthetic':True,'idempotency_key':str(uuid.uuid4())}
        response=self.client.post('/api/inquiries/',json.dumps(data),content_type='application/json')
        self.assertEqual(response.status_code,201)
        self.assertEqual(Inquiry.objects.get().items.count(),0)
        self.assertEqual(ClientAccount.objects.count(),0);self.assertEqual(Membership.objects.count(),0)

    def test_other_client_cannot_open_or_send_foreign_draft(self):
        draft=self.draft();self.confirm(self.issue(draft=draft))
        other=Client();self.confirm(self.issue(email='other@example.com',browser=other),other)
        self.assertEqual(other.get(reverse('quote_review',args=[draft.pk])).status_code,404)
        self.assertEqual(other.post(reverse('quote_review',args=[draft.pk]),self.form(draft)).status_code,404)
        self.assertEqual(Inquiry.objects.count(),0)

    def test_invalid_uid_and_wrong_key_do_not_create_business_records(self):
        response=self.client.post('/api/quote-drafts/',json.dumps({'intent_key':str(uuid.uuid4()),'items':[{'uid':'not-a-model'}]}),content_type='application/json')
        self.assertEqual(response.status_code,400);self.assertEqual(QuoteDraft.objects.count(),0)
        link=self.issue();self.client.post(reverse('account_access',args=[link.pk]),{'key':'f'*64})
        self.assertEqual(Membership.objects.count(),0);self.assertEqual(Inquiry.objects.count(),0)

    def test_legacy_product_url_and_catalogue_ids_are_preserved(self):
        obj=Product.objects.get(uid='836580342752')
        response=self.client.get('/?item='+obj.uid)
        self.assertEqual(response.status_code,301);self.assertEqual(response.url,obj.get_absolute_url())
        self.assertEqual(self.client.get(obj.get_absolute_url()).status_code,200)

    def test_approved_cover_bytes_and_seven_home_sections(self):
        self.assertEqual(hashlib.sha256((settings.BASE_DIR/'static/home-cover-approved.png').read_bytes()).hexdigest(),'50414906b14616c7c04c6bccdc84997472ea77a73302f7ba88b7281d25d36780')
        response=self.client.get('/')
        for identifier in ['home-cover','living-showcase','club-values','home-catalog','how-it-works','guest-help','home-footer']:
            self.assertContains(response,'id="'+identifier+'"')
        self.assertNotContains(response,'Мой опыт');self.assertNotContains(response,'Для производителей')

    def test_capture_backend_cannot_send_to_real_addresses(self):
        with tempfile.TemporaryDirectory() as folder, override_settings(EMAIL_BACKEND='shop.review_mail.Backend',EMAIL_FILE_PATH=folder):
            with self.assertRaises(ValueError):EmailMessage('Test','Test','review@example.com',['blocked@invalid.test']).send()
            self.assertEqual(list(Path(folder).iterdir()),[])
