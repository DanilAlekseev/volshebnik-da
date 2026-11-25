from django.conf import settings

class SiteHeaders:
    def __init__(self, get_response):
        self.get_response = get_response
    def __call__(self, request):
        # Supplier CRM users must never gain access to the club's shared admin.
        from .models import ManufacturerAccess
        from django.http import HttpResponseNotFound
        if request.path.startswith('/admin/') and request.user.is_authenticated and ManufacturerAccess.objects.filter(user=request.user).exists():
            return HttpResponseNotFound()
        response = self.get_response(request)
        if not settings.PUBLIC_RELEASE:
            response['X-Robots-Tag'] = 'noindex, nofollow'
        if request.path.startswith(('/admin/', '/api/', '/account/')):
            response['Cache-Control'] = 'no-store'
        response['Referrer-Policy'] = 'strict-origin-when-cross-origin'
        if request.path.startswith(('/account/','/admin/shop/clientaccount/')):
            response['Referrer-Policy'] = 'same-origin'
            response['X-Robots-Tag'] = 'noindex, nofollow'
        response['Permissions-Policy'] = 'camera=(), microphone=(), geolocation=()'
        response['Content-Security-Policy'] = "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; script-src 'self'; font-src 'self'; connect-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'self'"
        return response
