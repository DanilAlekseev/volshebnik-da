from django.contrib import admin,messages
from django.core.exceptions import ValidationError
from django.urls import reverse
from django.utils.html import format_html
from .models import DeliveryAttempt,InquiryEvent
from .notifications import retry,ERRORS

@admin.action(description='Повторить доставку неотправленных уведомлений',permissions=['change'])
def retry_notifications(modeladmin,request,queryset):
    queued=0;skipped=0
    for obj in queryset:
        try:
            retry(obj,request.user);queued+=1
            modeladmin.log_change(request,obj,'Запрошен повтор доставки исходного уведомления.')
        except ValidationError:
            skipped+=1
    modeladmin.message_user(request,f'Поставлено в очередь: {queued}. Пропущено отправленных, недействительных или непочтовых записей: {skipped}.',messages.INFO)

@admin.register(InquiryEvent)
class InquiryEventAdmin(admin.ModelAdmin):
    list_display=['inquiry','event_type','created_at','email_status','email_attempts','email_sent_at','delivery_error']
    list_filter=['email_status','event_type']
    search_fields=['inquiry__id']
    readonly_fields=['inquiry','actor','event_type','text','created_at','client_visible','notification_sent','email_status','email_attempts','email_next_attempt','email_sent_at','email_last_attempt','email_error']
    actions=[retry_notifications]
    def delivery_error(self,obj):return ERRORS.get(obj.email_error,obj.email_error)
    delivery_error.short_description='Ошибка'
    def has_add_permission(self,request):return False
    def has_delete_permission(self,request,obj=None):return False

@admin.register(DeliveryAttempt)
class DeliveryAttemptAdmin(admin.ModelAdmin):
    list_display=['created_at','source','status','error_text','actor']
    list_filter=['status']
    readonly_fields=['inquiry','access_link','event','status','error','actor','created_at']
    def source(self,obj):
        target=obj.inquiry or obj.access_link or obj.event
        model='inquiry' if obj.inquiry_id else 'accesslink' if obj.access_link_id else 'inquiryevent'
        return format_html('<a href="{}">{} · {}</a>',reverse('admin:shop_'+model+'_change',args=[target.pk]),model,str(target.pk)[:8])
    source.short_description='Исходное уведомление'
    def error_text(self,obj):return ERRORS.get(obj.error,obj.error)
    error_text.short_description='Ошибка'
    def has_add_permission(self,request):return False
    def has_change_permission(self,request,obj=None):return False
    def has_delete_permission(self,request,obj=None):return False
