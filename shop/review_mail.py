"""File-only mail interceptor. No SMTP client, no network operations."""
import uuid
from pathlib import Path
from django.conf import settings
from django.core.mail.backends.base import BaseEmailBackend

class Backend(BaseEmailBackend):
    def send_messages(self, email_messages):
        if not getattr(settings,'REVIEW_COPY',False):
            raise RuntimeError('Mail interceptor is restricted to review copies')
        folder=Path(settings.EMAIL_FILE_PATH)
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        count=0
        for message in email_messages:
            if not all(address.casefold().endswith('@example.com') for address in message.recipients()):
                raise ValueError('Only fictional example.com recipients are allowed')
            (folder/(uuid.uuid4().hex+'.eml')).write_bytes(message.message().as_bytes())
            count+=1
        return count

