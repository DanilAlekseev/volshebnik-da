import json
import uuid
from datetime import timedelta
from unittest.mock import patch
from django.conf import settings
from django.contrib import admin
from django.contrib.auth import get_user_model
from django.core import mail
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.db import transaction
from django.test import TestCase,Client,override_settings,RequestFactory
from django.urls import reverse
from django.utils import timezone
from .models import Inquiry,Offer,OfferDecision,TermsRevision,TermsChange,InquiryEvent,DeliveryAttempt,AccessLink
from .portal_services import client_for_email,issue_link,decide,event
from .notifications import retry,dispatch,allowed_test_emails
from .admin import InquiryForm

@override_settings(CLUB_V2_ENABLED=False)
class AcceptanceTests(TestCase):
    def setUp(self):
        self.manager=get_user_model().objects.create_superuser('acceptance-manager','manager@example.com','a-long-test-password')
        self.a=client_for_email('first@example.com','Первый',True)
        self.b=client_for_email('second@example.com','Второй',True)
        self.q=Inquiry.objects.create(idempotency_key=uuid.uuid4(),payload_hash='acceptance',mode='direct',full_name='Первый',email=self.a.email,owner=self.a,synthetic=True,policy_version=settings.POLICY_VERSION)
    def offer(self,**kw):
        data=dict(inquiry=self.q,title='Тестовое предложение',execution='Параметры',amount=12345,lead_time='Срок',receiving='Получение',published=True)
        data.update(kw);return Offer.objects.create(**data)
    def revision(self,**kw):
        data=dict(title='Новые условия',body='<h2>Условия</h2><p>Тестовый текст</p>',effective_at=timezone.now(),published=True)
        data.update(kw);obj=TermsRevision(**data);obj.save(actor=self.manager);return obj
    def test_draft_hidden_preview_requires_permission_and_has_history(self):
        obj=self.revision(published=False)
        self.assertEqual(Client().get(obj.get_absolute_url()).status_code,404)
        self.assertEqual(Client().get(reverse('terms_preview',args=[obj.pk])).status_code,404)
        self.client.force_login(self.a.user)
        self.assertEqual(self.client.get(reverse('terms_preview',args=[obj.pk])).status_code,404)
        self.client.force_login(self.manager)
        response=self.client.get(reverse('terms_preview',args=[obj.pk]))
        self.assertEqual(response.status_code,200);self.assertIn('no-store',response['Cache-Control'])
        obj.body='<p>Правка</p>';obj.save(actor=self.manager)
        self.assertEqual(obj.changes.count(),2)
        self.assertEqual(obj.changes.first().actor,self.manager)
        self.assertIn('Тестовый текст',obj.changes.last().body)
    def test_scheduled_revision_does_not_replace_current_before_effective_time(self):
        previous=TermsRevision.current()
        future=self.revision(effective_at=timezone.now()+timedelta(days=1))
        self.assertEqual(TermsRevision.current(),previous)
        self.assertContains(self.client.get(future.get_absolute_url()),'вступит в действие')
        with patch('shop.terms_models.timezone.now',return_value=timezone.now()+timedelta(days=2)):
            self.assertEqual(TermsRevision.current(),future)
    def test_published_revision_immutable_and_sanitized(self):
        obj=self.revision(body='<h2 id="x" onclick="alert(1)">Текст</h2><script>alert(1)</script><a href="javascript:alert(1)">Ссылка</a>')
        self.assertNotIn('onclick',obj.body);self.assertNotIn('<script',obj.body);self.assertNotIn('javascript:',obj.body)
        obj.body='<p>Подмена</p>'
        with self.assertRaises(ValidationError):obj.save(actor=self.manager)
        obj.refresh_from_db();self.assertNotIn('Подмена',obj.body)
    def test_offer_and_decision_keep_exact_terms_when_site_updates(self):
        old=TermsRevision.current();offer=self.offer()
        self.assertEqual(offer.terms_revision,old)
        new=self.revision()
        decide(self.a,self.q.pk,offer.pk,'accept')
        self.assertEqual(OfferDecision.objects.get().terms_revision,old)
        offer.refresh_from_db();self.assertEqual(offer.terms_revision,old)
        self.assertEqual(TermsRevision.current(),new)
        self.assertNotEqual(self.offer().terms_revision,old)
    def test_legacy_offer_is_not_silently_bound_to_new_terms(self):
        offer=self.offer();Offer.objects.filter(pk=offer.pk).update(terms_revision=None)
        with self.assertRaises(ValidationError):decide(self.a,self.q.pk,offer.pk,'accept')
        self.assertFalse(OfferDecision.objects.exists())
    def test_order_keeps_accepted_offer_and_terms_through_statuses(self):
        offer=self.offer();decide(self.a,self.q.pk,offer.pk,'accept')
        self.q.refresh_from_db();request=RequestFactory().post('/admin/');request.user=self.manager
        modeladmin=admin.site._registry[Inquiry]
        for status in ['order_confirmed','making','ready','delivered']:
            form=InquiryForm(instance=self.q,data={'client_status':status,'client_update':'Тестовый переход','expected_status':self.q.client_status,'internal_note':''})
            # Admin readonly fields are excluded from the real ModelForm; check business validation explicitly.
            form.full_clean();self.assertFalse(form.non_field_errors())
            obj=Inquiry.objects.get(pk=self.q.pk);obj.client_status=status
            with transaction.atomic():modeladmin.save_model(request,obj,form,True)
            self.q.refresh_from_db()
            self.assertEqual(self.q.confirmed_offer,offer);self.assertEqual(self.q.confirmed_terms,offer.terms_revision)
        self.assertIsNotNone(self.q.order_confirmed_at)
    def test_stale_manager_form_rejected(self):
        form=InquiryForm(instance=self.q,data={'client_status':'preparing','client_update':'Старт','expected_status':'agreed'})
        form.is_valid();self.assertIn('Обращение изменилось',str(form.non_field_errors()))
    def test_new_draft_copies_previous_revision_without_editing_it(self):
        previous=TermsRevision.current();self.client.force_login(self.manager)
        response=self.client.post('/admin/shop/termsrevision/',{'action':'new_draft','_selected_action':[str(previous.pk)]})
        self.assertEqual(response.status_code,302)
        draft=TermsRevision.objects.first();self.assertFalse(draft.published);self.assertEqual(draft.body,previous.body)
        self.assertEqual(draft.number,previous.number+1)
    @override_settings(EMAIL_HOST='smtp.example.com',DEFAULT_FROM_EMAIL='sender@example.com',EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
    def test_failure_records_safe_error_retry_preserves_source_and_sent_is_not_repeated(self):
        self.q.synthetic=False;self.q.save()
        with patch('shop.notifications.EmailMultiAlternatives.send',side_effect=OSError('SECRET-CONTACT-DO-NOT-STORE')):
            dispatch(self.q)
        self.q.refresh_from_db();self.assertEqual(self.q.email_status,'failed');self.assertEqual(self.q.email_error,'connection')
        self.assertNotIn('SECRET',DeliveryAttempt.objects.get().error)
        retry(self.q,self.manager);self.q.refresh_from_db();dispatch(self.q)
        self.q.refresh_from_db();self.assertEqual(self.q.email_status,'sent');self.assertEqual(self.q.email_attempts,2)
        self.assertEqual(DeliveryAttempt.objects.filter(inquiry=self.q).count(),3)
        self.assertEqual(len(mail.outbox),1)
        with self.assertRaises(ValidationError):retry(self.q,self.manager)
        dispatch(self.q);self.assertEqual(len(mail.outbox),1)
    @override_settings(EMAIL_HOST='smtp.example.com',DEFAULT_FROM_EMAIL='sender@example.com',EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
    def test_event_failure_is_visible_and_retry_does_not_duplicate_event(self):
        self.q.synthetic=False;self.q.save();entry=event(self.q,self.manager,'manager_update','Уточнение')
        with patch('shop.notifications.EmailMultiAlternatives.send',side_effect=TimeoutError):dispatch(entry)
        entry.refresh_from_db();self.assertEqual(entry.email_error,'timeout')
        retry(entry,self.manager);entry.refresh_from_db();dispatch(entry)
        entry.refresh_from_db();self.assertTrue(entry.notification_sent);self.assertEqual(entry.email_attempts,2)
        self.assertEqual(InquiryEvent.objects.count(),1)
        self.assertEqual(mail.outbox[0].to,[self.q.email])
    def test_expired_or_used_access_link_cannot_be_requeued(self):
        for state in ['expired','used','revoked']:
            link=issue_link(self.a,delivery='email')
            if state=='expired':link.expires_at=timezone.now()-timedelta(seconds=1)
            if state=='used':link.used_at=timezone.now()
            if state=='revoked':link.revoked_at=timezone.now()
            link.save()
            with self.assertRaises(ValidationError):retry(link,self.manager)
    @override_settings(ACCEPTANCE_EMAILS=['davakov75+acceptance@gmail.com','outsider@example.com'])
    def test_acceptance_mail_is_restricted_to_exact_controlled_plus_addresses(self):
        self.assertEqual(allowed_test_emails(),['davakov75+acceptance@gmail.com'])
        client=client_for_email('davakov75+acceptance@gmail.com')
        self.assertTrue(client.synthetic)
        self.assertFalse(client_for_email('davakov75+other@gmail.com').synthetic)
    def test_legacy_records_are_not_backfilled_with_false_acceptance(self):
        self.assertIsNone(self.q.confirmed_terms)
        self.assertIsNone(self.q.confirmed_offer)

    def test_manual_link_is_not_presented_as_email_retry(self):
        link=issue_link(self.a,delivery='manual')
        with self.assertRaises(ValidationError):retry(link,self.manager)
        link.refresh_from_db();self.assertEqual(link.email_status,'manual')
        self.assertFalse(DeliveryAttempt.objects.filter(access_link=link).exists())
    def test_non_notification_event_is_marked_not_required(self):
        entry=event(self.q,None,'received','Заявка получена')
        self.assertEqual(entry.email_status,'not_required')
        with self.assertRaises(ValidationError):retry(entry,self.manager)

    def test_published_terms_author_history_survives_account_removal_attempt(self):
        from django.db.models.deletion import ProtectedError
        revision=self.revision()
        with self.assertRaises(ProtectedError):self.manager.delete()
        revision.refresh_from_db();self.assertEqual(revision.published_by,self.manager)

    @override_settings(EMAIL_HOST='smtp.example.com',DEFAULT_FROM_EMAIL='sender@example.com',EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
    def test_email_button_and_copyable_url_survive_mime_encoding(self):
        from email import message_from_bytes
        from html.parser import HTMLParser
        self.a.synthetic=False;self.a.save()
        link=issue_link(self.a,delivery='email');dispatch(link)
        message=message_from_bytes(mail.outbox[-1].message().as_bytes())
        part=next(p for p in message.walk() if p.get_content_type()=='text/html')
        html=part.get_payload(decode=True).decode(part.get_content_charset())
        class Links(HTMLParser):
            def __init__(self):super().__init__();self.links=[]
            def handle_starttag(self,tag,attrs):
                if tag=='a':self.links.append(dict(attrs))
        parser=Links();parser.feed(html)
        links=[a for a in parser.links if a.get('href')==link.access_url()]
        self.assertEqual(len(links),2)
        self.assertTrue(all(a.get('target')=='_blank' for a in links))
        self.assertIn(link.access_url(),mail.outbox[-1].body)
        self.assertIn('скопируйте адрес',html)
        self.assertIn('#key=',links[0]['href'])
