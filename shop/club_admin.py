from django import forms
from django.contrib import admin,messages
from django.core.exceptions import PermissionDenied,ValidationError
from django.db import transaction
from django.utils import timezone
from .models import (Manufacturer,ManufacturerAccess,ProductionCalendar,ProductionRequest,ProductionOrder,Contract,Payment,ProductionEvent,CRMJob)
from .club_services import create_order,record_contract,record_payment,advance_order,resolve_payment_review

class ClubAdmin(admin.ModelAdmin):
    """Manual pilot is limited to club superusers, never supplier admin accounts."""
    def has_module_permission(self,request): return request.user.is_active and request.user.is_superuser
    def has_view_permission(self,request,obj=None): return self.has_module_permission(request)
    def has_add_permission(self,request): return self.has_module_permission(request)
    def has_change_permission(self,request,obj=None): return self.has_module_permission(request)
    def has_delete_permission(self,request,obj=None): return False
    def get_form(self,request,obj=None,**kwargs):
        form=super().get_form(request,obj,**kwargs)
        return type('Authorized'+form.__name__,(form,),{'workflow_actor':request.user})

@admin.register(Manufacturer)
class ManufacturerAdmin(ClubAdmin):
    list_display=['name','code','active','crm_site']
    search_fields=['name','code']

@admin.register(ManufacturerAccess)
class ManufacturerAccessAdmin(ClubAdmin):
    list_display=['user','manufacturer','can_confirm_payment']

@admin.register(ProductionCalendar)
class CalendarAdmin(ClubAdmin):
    list_display=['code','title','confirmed']

@admin.register(ProductionRequest)
class RequestAdmin(ClubAdmin):
    def save_model(self,request,obj,form,change): obj.save(actor=request.user)
    list_display=['id','inquiry','manufacturer','created_at']
    readonly_fields=['id','created_at']
    def get_readonly_fields(self,request,obj=None):
        return self.readonly_fields+(['inquiry','manufacturer','model_uids','requirements'] if obj else [])

class OrderForm(forms.ModelForm):
    review_reason=forms.CharField(label='Завершить сверку оплаты: основание',required=False,widget=forms.Textarea,help_text='Заполняйте только для явной сверки после исправления/возврата. Будут сохранены прежние и новые даты.')
    class Meta:
        model=ProductionOrder
        fields=['offer','calendar']
    def clean(self):
        data=super().clean();offer=data.get('offer')
        if offer:
            self.instance.inquiry=offer.inquiry
            self.instance.manufacturer=offer.manufacturer
            self.instance.production_days=offer.production_days
        return data

@admin.register(ProductionOrder)
class OrderAdmin(ClubAdmin):
    form=OrderForm
    list_display=['id','manufacturer','status','full_paid_at','production_due','received_at']
    list_filter=['manufacturer','status']
    readonly_fields=['id','inquiry','manufacturer','status','full_paid_at','production_due','shipped_at','received_at','warranty_until','created_at','production_days']
    def get_readonly_fields(self,request,obj=None):
        return self.readonly_fields+(['offer','calendar'] if obj else [])
    def save_model(self,request,obj,form,change):
        if not change:
            saved=create_order(obj.offer,obj.calendar,request.user)
            obj.__dict__.update(saved.__dict__)
        elif form.cleaned_data.get('review_reason','').strip():
            saved=resolve_payment_review(obj,request.user,form.cleaned_data['review_reason'].strip())
            obj.__dict__.update(saved.__dict__)

class WorkflowForm(forms.ModelForm):
    # Reuse the service validation in a rolled-back savepoint. Services perform only
    # database writes; delivery happens later in workers. Invalid input stays in the form.
    def clean(self):
        data=super().clean()
        if self.errors or not self.instance._state.adding:return data
        try:
            with transaction.atomic():
                if self._meta.model is Contract:
                    record_contract(data['order'],data['document'],data['number'],data['amount'],data['signed_at'],data['signing_source'],self.workflow_actor)
                elif self._meta.model is Payment:
                    record_payment(data['order'],data['external_id'],data['amount'],data['received_at'],data['evidence'],self.workflow_actor)
                elif self._meta.model is ProductionEvent:
                    advance_order(data['order'],data['kind'],data['external_id'],data['occurred_at'],data['evidence'],self.workflow_actor)
                transaction.set_rollback(True)
        except ValidationError as exc:
            raise forms.ValidationError(exc.messages)
        return data
    class Meta:
        fields='__all__'

@admin.register(Contract)
class ContractAdmin(ClubAdmin):
    form=WorkflowForm
    list_display=['number','order','amount','signed_at','recorded_by']
    readonly_fields=['id','recorded_at','recorded_by']
    def get_readonly_fields(self,request,obj=None):
        return [f.name for f in self.model._meta.fields] if obj else self.readonly_fields
    def save_model(self,request,obj,form,change):
        if not change:
            saved=record_contract(obj.order,obj.document,obj.number,obj.amount,obj.signed_at,obj.signing_source,request.user)
            obj.__dict__.update(saved.__dict__)

@admin.register(Payment)
class PaymentAdmin(ClubAdmin):
    form=WorkflowForm
    list_display=['id','order','amount','received_at','recorded_by']
    readonly_fields=['id','recorded_at','recorded_by']
    def get_readonly_fields(self,request,obj=None):
        return [f.name for f in self.model._meta.fields] if obj else self.readonly_fields
    def save_model(self,request,obj,form,change):
        if not change:
            saved=record_payment(obj.order,obj.external_id,obj.amount,obj.received_at,obj.evidence,request.user)
            obj.__dict__.update(saved.__dict__)

@admin.register(ProductionEvent)
class ProductionEventAdmin(ClubAdmin):
    form=WorkflowForm
    list_display=['order','kind','occurred_at','recorded_at','actor']
    readonly_fields=['id','recorded_at','actor']
    def get_readonly_fields(self,request,obj=None):
        return [f.name for f in self.model._meta.fields] if obj else self.readonly_fields
    def save_model(self,request,obj,form,change):
        if not change:
            saved=advance_order(obj.order,obj.kind,obj.external_id,obj.occurred_at,obj.evidence,request.user)
            obj.__dict__.update(saved.__dict__)

@admin.register(CRMJob)
class CRMJobAdmin(ClubAdmin):
    list_display=['inquiry','state','attempts','last_success_at','error_code']
    list_filter=['state']
    readonly_fields=[f.name for f in CRMJob._meta.fields]
    actions=['retry']
    def has_add_permission(self,request): return False
    @admin.action(description='Повторить после настройки CRM (без немедленной отправки)')
    def retry(self,request,queryset):
        count=queryset.exclude(state='sent').update(state='pending',retry_at=None,error_code='')
        self.message_user(request,f'В очередь возвращено: {count}. Отправка — отдельной командой проверенного пилота.',messages.SUCCESS)
