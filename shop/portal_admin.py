import uuid
from django import forms
from django.conf import settings
from django.contrib import admin, messages
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.shortcuts import get_object_or_404, render, redirect
from django.urls import path, reverse
from django.utils import timezone
from django.utils.html import format_html
from .models import ClientAccount, AccessLink, Offer, OfferDecision, InquiryEvent, ClientDocument, Membership, EditorialMaterial
from .portal_services import issue_link, event
from .notification_admin import retry_notifications

class LinkForm(forms.Form):
    delivery=forms.ChoiceField(label='Как передать ссылку',choices=[('manual','Скопировать и передать клиенту'),('email','Поставить отправку на email в очередь')])

@admin.register(ClientAccount)
class ClientAccountAdmin(admin.ModelAdmin):
    list_display=['email','full_name','verified_at','synthetic','access_button']
    search_fields=['email','full_name']
    readonly_fields=['user','verified_at','registered_at','registration_source','registration_migrated_at','created_at','access_button']
    actions=['revoke_links']
    def get_readonly_fields(self,request,obj=None):
        return self.readonly_fields+(['email'] if obj else [])
    def save_model(self,request,obj,form,change):
        if not obj.user_id:
            obj.user=get_user_model().objects.create_user(username='client_'+uuid.uuid4().hex,email=obj.email.casefold())
        obj.email=obj.email.strip().casefold()
        super().save_model(request,obj,form,change)
    @admin.display(description='Вход клиента')
    def access_button(self,obj):
        if not obj or not obj.pk:
            return 'Сначала сохраните кабинет.'
        return format_html('<a href="{}">Создать одноразовую ссылку</a>',reverse('admin:shop_clientaccount_access',args=[obj.pk]))
    def get_urls(self):
        return [path('<uuid:client_id>/access/',self.admin_site.admin_view(self.access_view),name='shop_clientaccount_access')]+super().get_urls()
    def access_view(self,request,client_id):
        obj=get_object_or_404(ClientAccount,pk=client_id)
        if not self.has_change_permission(request,obj):
            raise PermissionDenied
        form=LinkForm(request.POST or None)
        link=None
        if request.method=='POST' and form.is_valid():
            if not obj.user.is_active:
                form.add_error(None,'Кабинет отключён.')
            else:
                link=issue_link(obj,actor=request.user,delivery=form.cleaned_data['delivery'])
                self.log_change(request,obj,'Создана одноразовая ссылка входа. Секрет ссылки не журналируется.')
        response=render(request,'admin/shop/client_link.html',{**self.admin_site.each_context(request),
            'title':'Одноразовая ссылка входа','client':obj,'form':form,'link':link,'opts':self.model._meta})
        response['Cache-Control']='no-store'
        response['Referrer-Policy']='same-origin'
        return response
    @admin.action(description='Отозвать все неиспользованные ссылки выбранных клиентов')
    def revoke_links(self,request,queryset):
        if not self.has_change_permission(request):
            raise PermissionDenied
        count=AccessLink.objects.filter(client__in=queryset,used_at__isnull=True,revoked_at__isnull=True).update(revoked_at=timezone.now())
        self.message_user(request,f'Отозвано ссылок: {count}.',messages.SUCCESS)

@admin.register(AccessLink)
class AccessLinkAdmin(admin.ModelAdmin):
    list_display=['id','client','delivery','created_at','expires_at','used_at','revoked_at','email_status']
    readonly_fields=['id','client','created_at','expires_at','used_at','revoked_at','delivery','issued_by','email_status','attempts','next_attempt','email_error','email_sent_at','email_last_attempt']
    actions=[retry_notifications]
    exclude=['token_hash']
    def has_add_permission(self,request):
        return False
    def has_delete_permission(self,request,obj=None):
        return False

@admin.register(Offer)
class OfferAdmin(admin.ModelAdmin):
    list_display=['title','inquiry','version','amount','published','published_at']
    list_filter=['published']
    search_fields=['title','inquiry__id']
    readonly_fields=['version','created_at','created_by','published_at','terms_info']
    actions=['new_version']
    def get_readonly_fields(self,request,obj=None):
        if obj and obj.published:
            return self.readonly_fields+['inquiry','manufacturer','technical_card','manufacturer_confirmation','title','execution','amount','production_days','lead_time','receiving','published']
        return self.readonly_fields+(['inquiry'] if obj else [])
    @admin.display(description='Условия предложения')
    def terms_info(self,obj):
        from .models import TermsRevision
        revision=obj.terms_revision if obj and obj.terms_revision_id else TermsRevision.current(obj.manufacturer_id if obj else None)
        if obj and obj.published and not obj.terms_revision_id:return 'Историческое предложение: редакция не была закреплена. Для нового согласования создайте новую версию.'
        if not revision:return 'Нет действующей редакции. Сначала опубликуйте условия.'
        return format_html('{} <a href="{}">Редакция № {}</a>', 'Закреплена:' if obj and obj.published else 'При публикации будет закреплена действующая редакция:',revision.get_absolute_url(),revision.number)
    def save_model(self,request,obj,form,change):
        if change and Offer.objects.get(pk=obj.pk).published:
            return
        if not obj.created_by_id:
            obj.created_by=request.user
        obj.save()
        if obj.published:
            inquiry=obj.inquiry
            inquiry.client_status='offered'
            inquiry.save(update_fields=['client_status'])
            event(inquiry,request.user,'offer_published',f'Подготовлено предложение версии {obj.version}. Ознакомьтесь с исполнением и условиями.')
    @admin.action(description='Создать черновик следующей версии')
    def new_version(self,request,queryset):
        if not self.has_change_permission(request):
            raise PermissionDenied
        if queryset.count()!=1:
            self.message_user(request,'Выберите одно предложение.',messages.ERROR)
            return
        old=queryset.first()
        obj=Offer.objects.create(inquiry=old.inquiry,title=old.title,execution=old.execution,amount=old.amount,
            production_days=old.production_days,lead_time=old.lead_time,receiving=old.receiving,manufacturer=old.manufacturer,technical_card=old.technical_card,manufacturer_confirmation=old.manufacturer_confirmation,created_by=request.user)
        return redirect('admin:shop_offer_change',obj.pk)
    def has_delete_permission(self,request,obj=None):
        return False

@admin.register(ClientDocument)
class ClientDocumentAdmin(admin.ModelAdmin):
    list_display=['title','inquiry','client_visible','created_at']
    readonly_fields=['created_at','download']
    def get_exclude(self,request,obj=None):
        return ['file'] if obj else []
    def get_readonly_fields(self,request,obj=None):
        return self.readonly_fields+(['inquiry','offer','production_order'] if obj else [])
    @admin.display(description='Защищённое скачивание')
    def download(self,obj):
        if not obj or not obj.pk:
            return 'Сначала сохраните документ.'
        return format_html('<a href="{}">Скачать документ</a>',reverse('account_document',args=[obj.pk]))

@admin.register(OfferDecision)
class OfferDecisionAdmin(admin.ModelAdmin):
    list_display=['offer','client','action','created_at']
    readonly_fields=['offer','client','action','comment','created_at','terms_revision']
    def has_add_permission(self,request):
        return False
    def has_change_permission(self,request,obj=None):
        return False
    def has_delete_permission(self,request,obj=None):
        return False

@admin.register(Membership)
class MembershipAdmin(admin.ModelAdmin):
    list_display=['client','source','registration_at','activated_at']
    readonly_fields=['client','basis','source','registration_at','activated_at','activated_by']
    def has_add_permission(self,request):
        return False
    def has_change_permission(self,request,obj=None):
        return False
    def has_delete_permission(self,request,obj=None):
        return False


@admin.register(EditorialMaterial)
class EditorialMaterialAdmin(admin.ModelAdmin):
    list_display=["title","kind","published","confirmed","rights_confirmed"]
    list_filter=["kind","published"]
    readonly_fields=["updated_at","preview"]
    @admin.display(description='Предпросмотр фотографий')
    def preview(self,obj):
        if not obj or not obj.pk or not obj.image:
            return 'Сначала загрузите и сохраните фото. Черновик останется скрытым от посетителей.'
        if obj.second_image:
            return format_html('<img src="{}" width="260" alt="Первое фото"> <img src="{}" width="260" alt="Второе фото">',reverse('editorial_image',args=[obj.pk]),reverse('editorial_second',args=[obj.pk]))
        return format_html('<img src="{}" width="260" alt="Фото материала">',reverse('editorial_image',args=[obj.pk]))
