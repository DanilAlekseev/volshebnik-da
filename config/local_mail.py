"""Local file capture. It never opens an SMTP connection."""
import uuid
from pathlib import Path
from email.utils import parseaddr
from django.conf import settings
from django.core.mail.backends.base import BaseEmailBackend
class Backend(BaseEmailBackend):
    def send_messages(self, messages):
        if not getattr(settings,'LOCAL_DEVELOPMENT',False):
            raise RuntimeError('Local mail backend outside development')
        folder=Path(settings.EMAIL_FILE_PATH)
        folder.mkdir(mode=0o700,parents=True,exist_ok=True)
        for message in messages:
            if not all(parseaddr(a)[1].casefold().endswith('@example.com') for a in message.recipients()):
                raise ValueError('Use fictional example.com addresses locally')
            (folder/(uuid.uuid4().hex+'.eml')).write_bytes(message.message().as_bytes())
        return len(messages)
