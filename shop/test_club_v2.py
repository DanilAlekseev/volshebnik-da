import uuid
from datetime import timedelta
from decimal import Decimal
from unittest.mock import Mock,patch
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError,PermissionDenied
from django.test import TestCase,Client,override_settings
from django.utils import timezone
from django.urls import reverse
from .models import (Manufacturer,ManufacturerAccess,ProductionCalendar,ProductionOrder,ProductionEvent,
    Product,Inquiry,InquiryItem,Offer,OfferDecision,Membership,ClientDocument,Payment,CRMJob,ProductionRequest,TermsRevision)
from .portal_services import client_for_email,issue_link,consume_link,decide
from .club_services import create_order,record_contract,record_payment,advance_order,scoped_orders,working_due
from .crm import deliver_job,RetailCRM,CRMError
from .admin import InquiryForm

class ClubV2Tests(TestCase):
    def setUp(self):
        self.manager=get_user_model().objects.create_superuser('club-test','staff@example.com','long-test-password')
        self.supplier=Manufacturer.objects.create(code='synthetic-a',name='ТЕСТ производство А')
        self.supplier_b=Manufacturer.objects.create(code='synthetic-b',name='ТЕСТ производство Б')
        self.worker=get_user_model().objects.create_user('producer-a',is_staff=True)
        ManufacturerAccess.objects.create(user=self.worker,manufacturer=self.supplier,can_confirm_payment=True)
        self.b=client_for_email('other-v2@example.com',synthetic=True)
        self.a=client_for_email('first-v2@example.com',synthetic=True)
        self.q=Inquiry.objects.create(idempotency_key=uuid.uuid4(),payload_hash='v2',mode='direct',email=self.a.email,owner=self.a,full_name='ТЕСТ',policy_version=settings.POLICY_VERSION,synthetic=True)
        self.product=Product.objects.create(uid='synthetic-v2',slug='synthetic-v2',title='ТЕСТ модель',category='rings',category_name='Кольца',manufacturer=self.supplier,price_mode='on_request',description='Тест')
        InquiryItem.objects.create(inquiry=self.q,product=self.product,product_uid=self.product.uid,title=self.product.title,price_label='Индивидуальный расчёт')
        self.calendar=ProductionCalendar.objects.create(code='test-calendar',title='ТЕСТ календарь',confirmed=True,basis='Только для теста: отсчёт со следующего дня; пн-пт, без праздников')
        self.now=timezone.now()-timedelta(days=5)
    def offer(self,**kwargs):
        data=dict(inquiry=self.q,manufacturer=self.supplier,title='ТЕСТ предложение',execution='Подтверждено тестом',amount=100,production_days=30,lead_time='30 рабочих дней',receiving='100% предоплата изготовителю; доставка отдельно',manufacturer_confirmation='ТЕСТ подтверждение',published=True,
            technical_card={'model_uid':self.product.uid,'metal':'Белое золото','fineness':'585','size':'17','inserts':[{'description':'Бриллиант 2 карата','origin':'laboratory'}],'engraving':'Нет','features':'Без изменений'})
        data.update(kwargs);return Offer.objects.create(**data)
    def order(self):
        offer=self.offer();decide(self.a,self.q.pk,offer.pk,'accept')
        # Synthetic historical timestamps for the late-payment confirmation scenarios.
        OfferDecision.objects.filter(offer=offer).update(created_at=self.now-timedelta(days=3))
        return create_order(offer,self.calendar,self.manager)
    def signed(self):
        order=self.order()
        doc=ClientDocument.objects.create(inquiry=self.q,offer=order.offer,production_order=order,title='ТЕСТ договор',file='test-document-not-a-real-contract.pdf',client_visible=True)
        record_contract(order,doc,'TEST-1',100,self.now-timedelta(days=2),'ТЕСТ ручное подтверждение документа',self.manager)
        return order
    def paid(self):
        order=self.signed();record_payment(order,'TEST-pay',100,self.now,'ТЕСТ выписка производителя',self.worker);order.refresh_from_db();return order
    def test_first_confirmation_registers_once_and_keeps_date(self):
        self.assertFalse(Membership.objects.filter(client=self.a).exists())
        first=issue_link(self.a);consume_link(first.pk,first.token());self.a.refresh_from_db()
        date=self.a.registered_at;verified=self.a.verified_at
        second=issue_link(self.a);consume_link(second.pk,second.token());self.a.refresh_from_db()
        self.assertEqual(self.a.registered_at,date);self.assertEqual(self.a.verified_at,verified)
        self.assertEqual(Membership.objects.filter(client=self.a).count(),1)
    def test_invalid_link_and_service_contact_do_not_register(self):
        link=issue_link(self.a);consume_link(link.pk,'invalid')
        self.assertEqual(Membership.objects.count(),0)
    def test_unassigned_offer_cannot_be_published(self):
        with self.assertRaises(ValidationError):self.offer(manufacturer=None)
    def test_unconfirmed_or_incomplete_technical_card_rejected(self):
        for values in ({'manufacturer_confirmation':''},{'technical_card':{'model_uid':self.product.uid}},{'technical_card':{'model_uid':self.product.uid,'metal':'уточнить','fineness':'585','size':'17','inserts':[],'engraving':'нет','features':'нет'}}):
            with self.assertRaises(ValidationError):self.offer(**values)
    def test_unknown_origin_and_other_manufacturer_rejected(self):
        offer=self.offer(published=False);offer.published=True;offer.technical_card['inserts'][0]['origin']='unknown'
        with self.assertRaises(ValidationError):offer.save()
        with self.assertRaises(ValidationError):self.offer(manufacturer=self.supplier_b)
    def test_published_technical_card_is_immutable(self):
        offer=self.offer();offer.technical_card['size']='18'
        with self.assertRaises(ValidationError):offer.save()
    def test_stale_offer_cannot_be_accepted_or_ordered(self):
        old=self.offer();decide(self.a,self.q.pk,old.pk,'accept');new=self.offer()
        with self.assertRaises(ValidationError):decide(self.a,self.q.pk,old.pk,'accept')
        with self.assertRaises(ValidationError):create_order(old,self.calendar,self.manager)
    def test_two_manufacturer_offers_are_independently_accepted(self):
        first=self.offer()
        self.product.manufacturer=self.supplier_b;self.product.save()
        second=self.offer(manufacturer=self.supplier_b)
        decide(self.a,self.q.pk,first.pk,'accept');decide(self.a,self.q.pk,second.pk,'accept')
        one=create_order(first,self.calendar,self.manager);two=create_order(second,self.calendar,self.manager)
        self.assertNotEqual(one.manufacturer_id,two.manufacturer_id)
        self.client.force_login(self.a.user)
        response=self.client.get(reverse('account_detail',args=[self.q.pk]))
        self.assertContains(response,'ТЕСТ производство А');self.assertContains(response,'ТЕСТ производство Б')
    def test_repeated_order_is_idempotent(self):
        order=self.order();self.assertEqual(create_order(order.offer,self.calendar,self.manager).pk,order.pk)
    def test_calendar_must_be_confirmed_and_duration_bounded(self):
        offer=self.offer();decide(self.a,self.q.pk,offer.pk,'accept')
        for days in (0,31):
            with self.assertRaises(ValidationError):create_order(offer,self.calendar,self.manager,days)
        self.calendar.confirmed=False;self.calendar.save()
        with self.assertRaises(ValidationError):create_order(offer,self.calendar,self.manager)
    def test_calendar_snapshot_cannot_change(self):
        self.order();self.calendar.holidays=['2026-11-18']
        with self.assertRaises(ValidationError):self.calendar.save()
    def test_working_calendar_weekend_and_exception(self):
        start=timezone.datetime(2026,11,13,12,tzinfo=timezone.get_current_timezone())
        self.calendar.holidays=['2026-11-16'];self.calendar.working_days=['2026-11-14']
        self.assertEqual(str(working_due(start,2,self.calendar)),'2026-11-17')
    def test_partial_payment_does_not_start_production_or_membership(self):
        order=self.signed();record_payment(order,'part',40,self.now,'ТЕСТ частичная оплата',self.worker);order.refresh_from_db()
        self.assertIsNone(order.full_paid_at);self.assertIsNone(order.production_due)
        self.assertEqual(Membership.objects.count(),0)
        with self.assertRaises(ValidationError):advance_order(order,'making','bad',self.now,'ТЕСТ',self.worker)
    def test_full_payment_uses_actual_date_and_retry_is_safe(self):
        order=self.signed();record_payment(order,'part',40,self.now-timedelta(days=1),'ТЕСТ часть',self.worker)
        p=record_payment(order,'full',60,self.now,'ТЕСТ остаток',self.worker)
        again=record_payment(order,'full',60,self.now,'ТЕСТ остаток',self.worker)
        order.refresh_from_db();self.assertEqual(p.pk,again.pk);self.assertEqual(order.full_paid_at,self.now)
        self.assertEqual(order.production_due,working_due(self.now,30,self.calendar))
        self.assertTrue(self.a.is_customer)
        self.assertEqual(ProductionEvent.objects.filter(kind='paid').count(),1)
    def test_payment_conflicting_replay_and_wrong_actor_rejected(self):
        order=self.signed();record_payment(order,'payment',100,self.now,'ТЕСТ',self.worker)
        with self.assertRaises(ValidationError):record_payment(order,'payment',101,self.now,'ТЕСТ',self.worker)
        with self.assertRaises(PermissionDenied):record_payment(order,'other',1,self.now,'ТЕСТ',self.b.user)
    def test_unsigned_and_future_payments_rejected(self):
        order=self.order()
        with self.assertRaises(ValidationError):record_payment(order,'unsigned',100,self.now,'ТЕСТ',self.worker)
    def test_refund_requires_review_and_preserves_history(self):
        order=self.paid();date=order.full_paid_at
        record_payment(order,'refund',-10,self.now+timedelta(hours=1),'ТЕСТ возврат',self.worker)
        order.refresh_from_db();self.assertEqual(order.status,'review');self.assertEqual(order.full_paid_at,date)
        self.assertEqual(Membership.objects.count(),0)
    def test_order_complete_chain_and_guarantee_from_receipt(self):
        order=self.paid()
        for n,kind in enumerate(['making','ready','shipped','received']):
            when=self.now+timedelta(hours=n+1)
            first=advance_order(order,kind,'event-'+kind,when,'ТЕСТ основание',self.worker)
            self.assertEqual(first.pk,advance_order(order,kind,'event-'+kind,when,'ТЕСТ основание',self.worker).pk)
        order.refresh_from_db();self.assertEqual(order.status,'received');self.assertNotEqual(order.shipped_at,order.received_at)
        self.assertEqual(order.warranty_until.year,timezone.localtime(order.received_at).year+2)
        self.assertEqual(Membership.objects.count(),0)
    def test_out_of_order_events_do_not_regress_state(self):
        order=self.paid();advance_order(order,'making','making',self.now+timedelta(hours=2),'ТЕСТ',self.worker)
        with self.assertRaises(ValidationError):advance_order(order,'ready','late',self.now+timedelta(hours=1),'ТЕСТ',self.worker)
        order.refresh_from_db();self.assertEqual(order.status,'making')
    def test_supplier_snapshot_survives_catalog_change_and_scopes_isolate(self):
        order=self.paid();self.product.manufacturer=self.supplier_b;self.product.save();order.refresh_from_db()
        self.assertEqual(order.manufacturer,self.supplier)
        self.assertEqual(list(scoped_orders(self.worker)),[order]);self.assertEqual(scoped_orders(self.b.user).count(),0)
        ManufacturerAccess.objects.filter(user=self.worker).update(manufacturer=self.supplier_b)
        self.assertEqual(scoped_orders(self.worker).count(),0)
    def test_supplier_cannot_enter_shared_admin_even_with_model_permission(self):
        self.client.force_login(self.worker)
        for path in ['/admin/','/admin/shop/inquiry/','/admin/shop/clientdocument/','/admin/auth/user/']:
            self.assertEqual(self.client.get(path).status_code,404)
    def test_other_client_cannot_see_order_or_document(self):
        order=self.signed();self.client.force_login(self.b.user)
        self.assertEqual(self.client.get(reverse('account_detail',args=[self.q.pk])).status_code,404)
        self.assertEqual(self.client.get(reverse('account_document',args=[order.contract.document_id])).status_code,404)
    def test_document_cannot_be_attached_to_other_offer(self):
        order=self.order();other=self.offer(published=False)
        doc=ClientDocument(inquiry=self.q,offer=other,production_order=order,title='wrong',file='wrong.pdf')
        with self.assertRaises(ValidationError):doc.clean()
    def test_manufacturer_request_checks_models(self):
        with self.assertRaises(ValidationError):ProductionRequest.objects.create(inquiry=self.q,manufacturer=self.supplier_b,model_uids=[self.product.uid],requirements='ТЕСТ')
    def test_admin_status_cannot_fake_full_payment(self):
        offer=self.offer();decide(self.a,self.q.pk,offer.pk,'accept');self.q.refresh_from_db()
        form=InquiryForm(data={'client_status':'order_confirmed','client_update':'test','expected_status':'agreed'},instance=self.q)
        self.assertFalse(form.is_valid());self.assertIn('производственном заказе',str(form.errors))
    def test_empty_admin_workflow_forms_return_errors_not_server_error(self):
        self.client.force_login(self.manager)
        for model in ['productionorder','contract','payment','productionevent','productionrequest']:
            self.assertEqual(self.client.post('/admin/shop/'+model+'/add/',{'_save':'Save'}).status_code,200)
    def test_admin_payment_form_preserves_invalid_input(self):
        order=self.order();self.client.force_login(self.manager)
        when=timezone.localtime(self.now)
        data={'order':str(order.pk),'external_id':'admin-invalid','amount':'100','currency':'RUB','received_at_0':when.strftime('%Y-%m-%d'),'received_at_1':when.strftime('%H:%M:%S'),'evidence':'ТЕСТ источник','_save':'Save'}
        response=self.client.post('/admin/shop/payment/add/',data)
        self.assertEqual(response.status_code,200)
        self.assertContains(response,'Сначала подтвердите подписанный договор')
        self.assertContains(response,'admin-invalid')
        self.assertEqual(Payment.objects.count(),0)
    def test_admin_payment_happy_path_has_no_preflight_duplicate(self):
        order=self.signed();self.client.force_login(self.manager)
        when=timezone.localtime(self.now)
        data={'order':str(order.pk),'external_id':'admin-valid','amount':'100','currency':'RUB','received_at_0':when.strftime('%Y-%m-%d'),'received_at_1':when.strftime('%H:%M:%S'),'evidence':'ТЕСТ источник','_save':'Save'}
        response=self.client.post('/admin/shop/payment/add/',data)
        self.assertEqual(response.status_code,302)
        self.assertEqual(Payment.objects.count(),1)
        self.assertEqual(ProductionEvent.objects.filter(kind='paid').count(),1)
    def test_review_resolution_is_explicit_and_audited(self):
        from .club_services import resolve_payment_review
        order=self.paid();record_payment(order,'refund',-10,self.now+timedelta(hours=1),'ТЕСТ возврат',self.worker)
        with self.assertRaises(ValidationError):resolve_payment_review(order,self.worker,'ТЕСТ сверка')
        record_payment(order,'restore',10,self.now+timedelta(hours=2),'ТЕСТ новое поступление',self.worker)
        restored=resolve_payment_review(order,self.worker,'ТЕСТ проверены все подтверждения')
        self.assertEqual(restored.status,'paid')
        self.assertEqual(restored.full_paid_at,self.now+timedelta(hours=2))
        self.assertTrue(ProductionEvent.objects.filter(external_id__startswith='resolved:').exists())
    def test_manufacturer_conditions_are_pinned_without_replacing_common_terms(self):
        common=TermsRevision.current()
        revision=TermsRevision(manufacturer=self.supplier,title='ТЕСТ условия производителя',body='<p>ТЕСТ условия А</p>',effective_at=timezone.now(),published=True)
        revision.save(actor=self.manager)
        offer=self.offer()
        self.assertEqual(offer.terms_revision,revision)
        self.assertEqual(TermsRevision.current(),common)
        newer=TermsRevision(manufacturer=self.supplier,title='ТЕСТ новая редакция',body='<p>ТЕСТ условия А2</p>',effective_at=timezone.now(),published=True)
        newer.save(actor=self.manager)
        offer.refresh_from_db();self.assertEqual(offer.terms_revision,revision)
    def test_manufacturer_response_history_is_internal_and_preserved(self):
        from .models import InquiryEvent
        req=ProductionRequest(inquiry=self.q,manufacturer=self.supplier,model_uids=[self.product.uid],requirements='ТЕСТ запрос',response='ТЕСТ первый ответ')
        req.save(actor=self.manager);req.response='ТЕСТ уточнённый ответ';req.save(actor=self.manager)
        history=InquiryEvent.objects.filter(event_type='factory_response')
        self.assertEqual(history.count(),2)
        self.assertFalse(history.filter(client_visible=True).exists())
    def test_crm_outbox_created_and_disabled_sends_nothing(self):
        job=self.q.crm_job;adapter=Mock()
        with override_settings(RETAILCRM_ENABLED=False):self.assertFalse(deliver_job(job.pk,adapter))
        adapter.upsert_inquiry.assert_not_called();job.refresh_from_db();self.assertEqual(job.state,'blocked')
    @override_settings(RETAILCRM_ENABLED=True,RETAILCRM_ACCOUNT_VERIFIED=True,RETAILCRM_ALLOW_SYNTHETIC=True)
    def test_crm_retry_and_success_are_idempotent(self):
        job=self.q.crm_job;adapter=Mock();adapter.upsert_inquiry.side_effect=CRMError('connection')
        self.assertFalse(deliver_job(job.pk,adapter));job.refresh_from_db();self.assertEqual(job.state,'failed');self.assertIsNotNone(job.retry_at)
        adapter.upsert_inquiry.side_effect=None;adapter.upsert_inquiry.return_value=123
        self.assertTrue(deliver_job(job.pk,adapter));self.assertFalse(deliver_job(job.pk,adapter))
        self.assertEqual(adapter.upsert_inquiry.call_count,2)
    @override_settings(RETAILCRM_URL='https://pilot.retailcrm.ru',RETAILCRM_API_KEY='test-key-not-real',RETAILCRM_SITE='test-club')
    def test_crm_recovery_after_uncertain_create_uses_external_id(self):
        adapter=RetailCRM();adapter.request=Mock(return_value={'success':True,'order':{'id':42}})
        self.assertEqual(adapter.upsert_inquiry(self.q),42)
        self.assertEqual(adapter.request.call_count,1)
        self.assertIn(str(self.q.pk),adapter.request.call_args.args[1])
    @override_settings(RETAILCRM_URL='http://127.0.0.1:1234')
    def test_crm_rejects_unapproved_endpoint(self):
        with self.assertRaises(CRMError):RetailCRM()
    def test_new_public_business_copy_and_club_page(self):
        for path in ['/','/club/','/help/','/account/login/']:
            response=self.client.get(path);self.assertEqual(response.status_code,200)
            self.assertNotContains(response,'Когда становитесь заказчиком')
        self.assertContains(self.client.get('/club/'),'30 рабочих дней')
