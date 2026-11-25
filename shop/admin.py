from django.contrib import admin
from django import forms
from django.db import connection
from django.utils import timezone
from django.core.exceptions import ValidationError
from django.shortcuts import redirect
from django.utils.html import format_html
from django.urls import reverse
from .models import Product, ProductImage, Inquiry, InquiryItem, InquiryEvent
from .portal_services import client_for_email, event, confirm_membership
from .notification_admin import retry_notifications

class ImageInline(admin.TabularInline):
    model = ProductImage
    extra = 0
    readonly_fields = ['original_url', 'path', 'sha256', 'width', 'height']
    can_delete = False
    def has_add_permission(self, request, obj=None):
        return False

@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ['title', 'uid', 'category_name', 'price_label', 'visible']
    list_filter = ['category_name', 'visible', 'price_mode']
    search_fields = ['title', 'uid', 'sku']
    readonly_fields = ['uid', 'updated_at', 'price_label']
    exclude = ['source_data', 'price_mode', 'price_amount']
    inlines = [ImageInline]
    def save_model(self,request,obj,form,change):
        obj.price_mode='on_request'; obj.price_amount=None
        super().save_model(request,obj,form,change)

class ItemInline(admin.TabularInline):
    model = InquiryItem
    extra = 0
    readonly_fields = ['product', 'product_uid', 'title', 'price_label', 'note']
    can_delete = False
    def has_add_permission(self, request, obj=None):
        return False


class EventInline(admin.TabularInline):
    model=InquiryEvent
    extra=0
    readonly_fields=['created_at','actor','event_type','text','client_visible','email_status','email_attempts','email_error','notification_sent']
    can_delete=False
    def has_add_permission(self,request,obj=None):
        return False

class InquiryForm(forms.ModelForm):
    expected_status=forms.CharField(required=False,widget=forms.HiddenInput)
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.fields['expected_status'].initial=self.instance.client_status
    client_update=forms.CharField(label='Сообщение клиенту / основание смены статуса',required=False,widget=forms.Textarea,
        help_text='Этот текст появится в кабинете. Внутренние заметки заполняйте отдельно.')
    class Meta:
        model=Inquiry
        fields='__all__'
    def clean(self):
        data=super().clean()
        if self.instance.pk:
            old=Inquiry.objects.get(pk=self.instance.pk)
            if data.get('expected_status') and data['expected_status']!=old.client_status:
                raise forms.ValidationError('Обращение изменилось. Обновите страницу перед сохранением.')
            status=data.get('client_status',old.client_status)
            if old.client_status!=status:
                if not data.get('client_update','').strip():
                    raise forms.ValidationError('Для смены статуса укажите понятное клиенту основание.')
                from django.conf import settings
                if settings.CLUB_V2_ENABLED and status in {'order_confirmed','making','ready','delivered'}:
                    raise forms.ValidationError('По ТЗ 2.0 оплата и этапы фиксируются отдельно в производственном заказе с подтверждением. Ручной статус обращения не заменяет эти события.')
                if status in {'offered','agreed','changes_requested'}:
                    raise forms.ValidationError('Эти статусы устанавливаются публикацией предложения и решением клиента.')
                permitted={
                    'received':{'clarification','preparing','closed'},
                    'clarification':{'preparing','closed'},
                    'preparing':{'clarification','closed'},
                    'offered':{'clarification','closed'},
                    'changes_requested':{'clarification','preparing','closed'},
                    'agreed':{'order_confirmed','clarification','closed'},
                    'order_confirmed':{'making','ready','closed'},
                    'making':{'ready','closed'},
                    'ready':{'delivered','closed'},
                    'delivered':{'closed'},'closed':set()}
                if status not in permitted.get(old.client_status,set()):
                    raise forms.ValidationError('Этот переход не соответствует текущему этапу заказа.')
                if status in {'order_confirmed','making','ready','delivered'}:
                    latest=old.offers.filter(published=True).first()
                    decision=getattr(latest,'decision',None) if latest else None
                    if not decision or decision.action!='accept':
                        raise forms.ValidationError('Сначала необходимо согласовать актуальную версию предложения.')
        return data

@admin.register(Inquiry)
class InquiryAdmin(admin.ModelAdmin):
    form=InquiryForm
    list_display = ['id', 'created_at', 'request_type', 'client_status', 'synthetic', 'email_status']
    list_filter = ['client_status', 'synthetic', 'email_status', 'request_type']
    search_fields = ['id', 'email', 'full_name']
    readonly_fields = ['id', 'created_at', 'mode', 'full_name', 'email', 'message', 'gift_context',
        'policy_version', 'confirmed_offer','confirmed_terms','order_confirmed_at','order_confirmed_by','consent_at', 'synthetic', 'email_status', 'email_attempts', 'email_sent_at', 'email_next_attempt','email_error','email_last_attempt']
    exclude = ['payload_hash', 'idempotency_key','status']
    inlines = [ItemInline,EventInline]
    actions=['create_client',retry_notifications]
    def get_readonly_fields(self,request,obj=None):
        return self.readonly_fields+['owner','request_type','source_path','portal_actions']
    @admin.display(description='Кабинет и предложение')
    def portal_actions(self,obj):
        if not obj:
            return ''
        offer=reverse('admin:shop_offer_add')+'?inquiry='+str(obj.pk)
        if obj.owner_id:
            return format_html('<a href="{}">Создать предложение</a> · <a href="{}">Ссылка входа клиента</a>',offer,reverse('admin:shop_clientaccount_access',args=[obj.owner_id]))
        return format_html('<a href="{}">Создать предложение</a>. Для ссылки входа выберите действие «Создать кабинет по email».',offer)
    def get_object(self,request,object_id,from_field=None):
        obj=super().get_object(request,object_id,from_field)
        if obj and request.method=='POST' and connection.in_atomic_block:
            obj=Inquiry.objects.select_for_update().get(pk=obj.pk)
        return obj
    def save_model(self,request,obj,form,change):
        old=Inquiry.objects.get(pk=obj.pk)
        if old.client_status!=obj.client_status and obj.client_status=='order_confirmed':
            offer=obj.offers.filter(published=True).first()
            obj.confirmed_offer=offer
            obj.confirmed_terms=offer.terms_revision
            obj.order_confirmed_at=timezone.now()
            obj.order_confirmed_by=request.user
        super().save_model(request,obj,form,change)
        update=form.cleaned_data.get('client_update','').strip()
        if update:
            text=(f'Статус: {obj.get_client_status_display()}. ' if old.client_status!=obj.client_status else '')+update
            event(obj,request.user,'manager_update',text)
        if old.client_status!=obj.client_status and obj.client_status=='order_confirmed':
            confirm_membership(obj,request.user)
    @admin.action(description='Создать кабинет по email для выбранных обращений')
    def create_client(self,request,queryset):
        for obj in queryset:
            client=client_for_email(obj.email,obj.full_name,synthetic=obj.synthetic)
            # The admin explicitly verified the intended association; it is logged.
            obj.owner=client;obj.save(update_fields=['owner'])
            self.log_change(request,obj,'Менеджер привязал обращение к кабинету по email.')
        self.message_user(request,'Кабинеты подготовлены. Ссылка входа доступна в карточке клиента или обращения.')
    def has_add_permission(self, request):
        return False

admin.site.site_header = 'DaVolshebnik · управление'
admin.site.site_title = 'DaVolshebnik'
admin.site.index_title = 'Украшения и обращения'
from . import portal_admin, terms_admin, club_admin
