"""Serve the separate password-protected homepage preview."""
import base64
import binascii
import hashlib
import hmac

from django.conf import settings
from django.http import FileResponse, HttpResponse, HttpResponseNotFound
from django.views.decorators.http import require_safe

PREVIEW_ROOT = settings.RUNTIME / 'wow-site-preview'
ASSETS = PREVIEW_ROOT / 'dist'


def authorized(request):
    scheme, _, credentials = request.headers.get('Authorization', '').partition(' ')
    if scheme.lower() != 'basic' or len(credentials) > 512:
        return False
    try:
        supplied = base64.b64decode(credentials, validate=True)
        expected = (PREVIEW_ROOT / 'credential.sha256').read_text().strip()
    except (OSError, binascii.Error):
        return False
    return hmac.compare_digest(hashlib.sha256(supplied).hexdigest(), expected)


@require_safe
def wow_preview(request, asset=''):
    if not authorized(request):
        response = HttpResponse('Требуется пароль для просмотра.', status=401)
        response['WWW-Authenticate'] = 'Basic realm="DAVOLSHEBNIK preview", charset="UTF-8"'
    else:
        filename = (ASSETS / (asset or 'index.html')).resolve()
        if not filename.is_relative_to(ASSETS) or not filename.is_file():
            response = HttpResponseNotFound()
        else:
            response = FileResponse(filename.open('rb'))
    response['Cache-Control'] = 'private, no-store'
    response['X-Robots-Tag'] = 'noindex, nofollow, noarchive'
    response['Vary'] = 'Authorization'
    return response
