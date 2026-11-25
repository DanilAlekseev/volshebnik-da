from django.contrib import admin,messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.html import format_html
from django.utils import timezone
from .models import TermsRevision,TermsChange

class ChangeInline(admin.TabularInline):
    model=TermsChange
    extra=0
    readonly_fields=['created_at','actor','action','manufacturer','title','body_snapshot','effective_at']
    verbose_name_plural='История редакции'
    @admin.display(description='Сохранённый текст')
    def body_snapshot(self,obj):
        return format_html('<details><summary>Посмотреть сохранённый текст</summary><pre style="max-height:240px;max-width:620px;overflow:auto;white-space:pre-wrap">{}</pre></details>',obj.body)
    can_delete=False
    def has_add_permission(self,request,obj=None):
        return False

@admin.register(TermsRevision)
class TermsRevisionAdmin(admin.ModelAdmin):
    list_display=['number','title','manufacturer','state','effective_at','published_at','published_by','preview_link']
    list_filter=['published']
    readonly_fields=['number','published_at','published_by','created_at','updated_at','preview_link']
    inlines=[ChangeInline]
    actions=['new_draft']
    def get_readonly_fields(self,request,obj=None):
        return self.readonly_fields+(['manufacturer','title','body','effective_at','published'] if obj and obj.published else [])
    @admin.display(description='Состояние')
    def state(self,obj):
        if not obj.published:return 'Черновик'
        if obj.effective_at>timezone.now():return 'Запланирована'
        current=TermsRevision.current(obj.manufacturer_id)
        return 'Действует' if current and current.pk==obj.pk else 'Архив'
    @admin.display(description='Предпросмотр')
    def preview_link(self,obj):
        if not obj or not obj.pk or not obj.number:return 'Сначала сохраните черновик.'
        return format_html('<a href="{}" target="_blank" rel="noopener">Посмотреть редакцию № {}</a>',reverse('terms_preview',args=[obj.pk]),obj.number)
    def save_model(self,request,obj,form,change):
        if change and TermsRevision.objects.get(pk=obj.pk).published:return
        obj.save(actor=request.user)
    @admin.action(description='Создать новый черновик из выбранной редакции')
    def new_draft(self,request,queryset):
        if not self.has_add_permission(request):raise PermissionDenied
        if queryset.count()!=1:
            self.message_user(request,'Выберите одну редакцию.',messages.ERROR);return
        old=queryset.first()
        obj=TermsRevision(title=old.title,body=old.body,effective_at=timezone.now(),manufacturer=old.manufacturer);obj.save(actor=request.user)
        self.log_addition(request,obj,'Создан черновик на основе редакции '+str(old.number))
        return redirect('admin:shop_termsrevision_change',obj.pk)
    def has_delete_permission(self,request,obj=None):return False
