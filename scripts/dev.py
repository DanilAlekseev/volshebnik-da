"""python scripts/dev.py setup | mail. No production data is imported."""
import os,sys,shutil
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
os.chdir(ROOT)
os.environ['DJANGO_SETTINGS_MODULE']='config.local'
import django
django.setup()
from django.conf import settings
from django.core.management import call_command
if not settings.LOCAL_DEVELOPMENT or not settings.DATABASES['default']['NAME'].startswith('volshebnik_dev'):
    raise SystemExit('Only the local development database is allowed')
command=sys.argv[1] if len(sys.argv)>1 else ''
if command=='setup':
    call_command('migrate',interactive=False)
    from shop.models import Product
    if not Product.objects.exists():
        call_command('loaddata',str(ROOT/'development/catalog-fixture.json'))
    else:
        print('Catalogue exists: local edits preserved')
    shutil.copytree(ROOT/'development/media',ROOT/'media',dirs_exist_ok=True)
    shutil.copy2(ROOT/'development/catalog-fixture.json',settings.RUNTIME/'catalog-fixture.json')
    shutil.copy2(ROOT/'development/media-manifest.json',settings.RUNTIME/'media-manifest.json')
    call_command('collectstatic',interactive=False,verbosity=0)
    print('Ready: python manage.py runserver 127.0.0.1:8000')
elif command=='mail':
    call_command('deliver_inquiries')
    print('Captured mail: .runtime/mail-capture (no real delivery)')
else:
    raise SystemExit('Usage: python scripts/dev.py setup | mail')
