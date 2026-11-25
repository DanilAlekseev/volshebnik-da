import os
import secrets
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
RUNTIME = BASE_DIR / '.runtime'
RUNTIME.mkdir(mode=0o700, exist_ok=True)
key_path = RUNTIME / 'secret-key'
if not key_path.exists():
    fd = os.open(key_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(fd, 'w') as stream:
        stream.write(secrets.token_urlsafe(64))
SECRET_KEY = os.environ.get('DJANGO_SECRET_KEY') or key_path.read_text().strip()
DEBUG = False
ALLOWED_HOSTS = os.environ.get('ALLOWED_HOSTS', '127.0.0.1,localhost,testserver,davolshebnik.ru,www.davolshebnik.ru').split(',')
INSTALLED_APPS = ['django.contrib.admin', 'django.contrib.auth', 'django.contrib.contenttypes',
    'django.contrib.sessions', 'django.contrib.messages', 'django.contrib.staticfiles', 'shop']
MIDDLEWARE = ['django.middleware.security.SecurityMiddleware', 'whitenoise.middleware.WhiteNoiseMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware', 'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware', 'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware', 'django.middleware.clickjacking.XFrameOptionsMiddleware',
    'shop.middleware.SiteHeaders']
ROOT_URLCONF = 'config.urls'
TEMPLATES = [{'BACKEND': 'django.template.backends.django.DjangoTemplates', 'DIRS': [BASE_DIR / 'templates'],
    'APP_DIRS': True, 'OPTIONS': {'context_processors': ['django.template.context_processors.request',
        'django.contrib.auth.context_processors.auth', 'django.contrib.messages.context_processors.messages']}}]
WSGI_APPLICATION = 'config.wsgi.application'
DATABASES = {'default': {'ENGINE': 'django.db.backends.postgresql',
    'NAME': os.environ.get('PGDATABASE', 'volshebnik'), 'USER': os.environ.get('PGUSER', 'danil'),
    'PASSWORD': os.environ.get('PGPASSWORD', ''), 'HOST': os.environ.get('PGHOST', str(RUNTIME / 'pg-socket')),
    'PORT': os.environ.get('PGPORT', '18436'), 'CONN_MAX_AGE': 60}}
AUTH_PASSWORD_VALIDATORS = [{'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator', 'OPTIONS': {'min_length': 12}},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'}]
LANGUAGE_CODE = 'ru-ru'
TIME_ZONE = 'Europe/Moscow'
USE_I18N = True
USE_TZ = True
STATIC_URL = '/static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'
STATICFILES_DIRS = [BASE_DIR / 'static']
STORAGES = {'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    'staticfiles': {'BACKEND': 'whitenoise.storage.CompressedManifestStaticFilesStorage'}}
MEDIA_ROOT = BASE_DIR / 'media'
MEDIA_URL = '/media/'
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = 'Lax'
SESSION_COOKIE_AGE = 3600
PUBLIC_RELEASE = os.environ.get('PUBLIC_RELEASE') == '1'
TRUST_PROXY = os.environ.get('TRUST_PROXY') == '1'
REAL_INQUIRIES_ENABLED = os.environ.get('REAL_INQUIRIES_ENABLED') == '1'
SESSION_COOKIE_SECURE = PUBLIC_RELEASE
CSRF_COOKIE_SECURE = PUBLIC_RELEASE
SECURE_SSL_REDIRECT = PUBLIC_RELEASE
SECURE_HSTS_SECONDS = 3600 if PUBLIC_RELEASE else 0
SECURE_HSTS_INCLUDE_SUBDOMAINS = PUBLIC_RELEASE
SECURE_HSTS_PRELOAD = False
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
CSRF_TRUSTED_ORIGINS = ['https://davolshebnik.ru', 'https://www.davolshebnik.ru']
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = 'DENY'
DATA_UPLOAD_MAX_MEMORY_SIZE = 32768
EMAIL_BACKEND = 'django.core.mail.backends.smtp.EmailBackend'
EMAIL_HOST = os.environ.get('EMAIL_HOST', '')
EMAIL_PORT = int(os.environ.get('EMAIL_PORT', '587'))
EMAIL_USE_TLS = os.environ.get('EMAIL_USE_TLS', '1') == '1'
EMAIL_USE_SSL = os.environ.get('EMAIL_USE_SSL', '0') == '1'
EMAIL_HOST_USER = os.environ.get('EMAIL_HOST_USER', '')
EMAIL_HOST_PASSWORD = os.environ.get('EMAIL_HOST_PASSWORD', '')
EMAIL_TIMEOUT = 15
DEFAULT_FROM_EMAIL = os.environ.get('DEFAULT_FROM_EMAIL', '')
INQUIRY_RECIPIENT = 'davakov75@gmail.com'
POLICY_VERSION = os.environ.get('POLICY_VERSION', '2026-11-17')
SITE_URL = os.environ.get('SITE_URL', 'https://davolshebnik.ru').rstrip('/')
# Exact controlled plus-addresses; empty outside a deliberate acceptance run.
ACCEPTANCE_EMAILS = [value.strip().casefold() for value in os.environ.get('ACCEPTANCE_EMAILS','').split(',') if value.strip()]

# V2 business rules. Historical offers remain readable; new publication needs a supplier.
CLUB_V2_ENABLED = os.environ.get('CLUB_V2_ENABLED', '1') == '1'
RETAILCRM_ENABLED = os.environ.get('RETAILCRM_ENABLED') == '1'
RETAILCRM_ACCOUNT_VERIFIED = os.environ.get('RETAILCRM_ACCOUNT_VERIFIED') == '1'
RETAILCRM_ALLOW_SYNTHETIC = os.environ.get('RETAILCRM_ALLOW_SYNTHETIC') == '1'
RETAILCRM_URL = os.environ.get('RETAILCRM_URL','')
RETAILCRM_API_KEY = os.environ.get('RETAILCRM_API_KEY','')
RETAILCRM_SITE = os.environ.get('RETAILCRM_SITE','')
RETAILCRM_INITIAL_STATUS = os.environ.get('RETAILCRM_INITIAL_STATUS','')
RETAILCRM_ORDER_METHOD = os.environ.get('RETAILCRM_ORDER_METHOD','')
