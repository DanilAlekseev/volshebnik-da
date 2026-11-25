"""Portable development only: separate PostgreSQL, file mail, no external integrations."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# A minimal literal env-file parser: no shell evaluation or variable expansion.
for raw in (ROOT / '.env').read_text().splitlines() if (ROOT / '.env').exists() else []:
    line = raw.strip()
    if not line or line.startswith('#') or '=' not in line:
        continue
    name, value = line.split('=', 1)
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ('"', "'"):
        value = value[1:-1]
    os.environ.setdefault(name.strip(), value)

from .settings import *

LOCAL_DEVELOPMENT = True
DEBUG = True
PUBLIC_RELEASE = False
TRUST_PROXY = False
REAL_INQUIRIES_ENABLED = True
REQUIRE_VERIFIED_QUOTES = False
ALLOWED_HOSTS = ['127.0.0.1', 'localhost', 'testserver']
SITE_URL = os.environ.get('SITE_URL', 'http://127.0.0.1:8000').rstrip('/')
if SITE_URL not in ['http://127.0.0.1:8000', 'http://localhost:8000']:
    raise RuntimeError('Local SITE_URL must use localhost:8000')
DATABASES = {'default': {'ENGINE':'django.db.backends.postgresql',
    'NAME':os.environ.get('PGDATABASE','volshebnik_dev'),
    'USER':os.environ.get('PGUSER','volshebnik_dev'),
    'PASSWORD':os.environ.get('PGPASSWORD','local-development-only'),
    'HOST':os.environ.get('PGHOST','127.0.0.1'),
    'PORT':os.environ.get('PGPORT','54329'),'CONN_MAX_AGE':0}}
if not DATABASES['default']['NAME'].startswith('volshebnik_dev'):
    raise RuntimeError('Local database name must start with volshebnik_dev')
CSRF_TRUSTED_ORIGINS = ['http://127.0.0.1:8000','http://localhost:8000']
SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = False
SECURE_SSL_REDIRECT = SECURE_HSTS_INCLUDE_SUBDOMAINS = SECURE_HSTS_PRELOAD = False
SECURE_HSTS_SECONDS = 0
SECURE_PROXY_SSL_HEADER = None
SESSION_COOKIE_NAME = 'davolshebnik_local_session'
CSRF_COOKIE_NAME = 'davolshebnik_local_csrf'
STORAGES['staticfiles'] = {'BACKEND':'django.contrib.staticfiles.storage.StaticFilesStorage'}
EMAIL_BACKEND = 'config.local_mail.Backend'
EMAIL_FILE_PATH = RUNTIME / 'mail-capture'
# This placeholder satisfies old queue command validation. No SMTP backend is used.
EMAIL_HOST = 'file-capture.invalid'
EMAIL_HOST_USER = EMAIL_HOST_PASSWORD = ''
DEFAULT_FROM_EMAIL = 'DAVOLSHEBNIK local <review@example.com>'
INQUIRY_RECIPIENT = 'manager@example.com'
ACCEPTANCE_EMAILS = ['manager+client1@example.com','manager+client2@example.com']
RETAILCRM_ENABLED = RETAILCRM_ACCOUNT_VERIFIED = RETAILCRM_ALLOW_SYNTHETIC = False
RETAILCRM_URL = RETAILCRM_API_KEY = RETAILCRM_SITE = ''

# Approved-home development branch.
REVIEW_COPY = True
REQUIRE_VERIFIED_QUOTES = True
