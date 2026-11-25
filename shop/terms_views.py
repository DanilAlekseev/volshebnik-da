from django.http import Http404
from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from .models import TermsRevision
from .views import common

def terms(request):
    revision=TermsRevision.current()
    if not revision:
        raise Http404
    return render(request,'shop/terms_revision.html',{**common(request),'title':revision.title+' — DaVolshebnik','revision':revision,'current':True})

def revision(request,revision_id):
    obj=get_object_or_404(TermsRevision,pk=revision_id,published=True)
    return render(request,'shop/terms_revision.html',{**common(request),'title':obj.title+' — редакция '+str(obj.number),'revision':obj,'future':obj.effective_at>timezone.now()})

@never_cache
def preview(request,revision_id):
    if not request.user.is_authenticated or not request.user.has_perm('shop.view_termsrevision'):
        raise Http404
    from .models import ManufacturerAccess
    if ManufacturerAccess.objects.filter(user=request.user).exists():raise Http404
    obj=get_object_or_404(TermsRevision,pk=revision_id)
    response=render(request,'shop/terms_revision.html',{**common(request),'title':'Предпросмотр условий','revision':obj,'is_draft_preview':True})
    response['X-Robots-Tag']='noindex, nofollow'
    return response
