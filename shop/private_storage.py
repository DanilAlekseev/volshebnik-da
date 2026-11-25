import uuid
from pathlib import Path
from django.conf import settings
from django.core.files.storage import FileSystemStorage
from django.core.exceptions import ValidationError
from django.utils.deconstruct import deconstructible

@deconstructible
class PrivateStorage(FileSystemStorage):
    def __init__(self):
        super().__init__(location=settings.RUNTIME / 'private', base_url=None)

def private_path(instance, filename):
    return 'documents/' + uuid.uuid4().hex + Path(filename).suffix.lower()

def validate_document(file):
    ext = Path(file.name).suffix.lower()
    if ext not in {'.pdf','.png','.jpg','.jpeg','.webp'} or file.size > 10 * 1024 * 1024:
        raise ValidationError('Разрешены PDF, PNG, JPEG, WebP до 10 МБ. Видео не принимается.')
    prefix = file.read(16)
    file.seek(0)
    if ext == '.pdf':
        if not prefix.startswith(b'%PDF-'):
            raise ValidationError('Содержимое файла не соответствует PDF.')
    else:
        from PIL import Image
        try:
            image = Image.open(file)
            expected = {'.png':'PNG','.jpg':'JPEG','.jpeg':'JPEG','.webp':'WEBP'}[ext]
            if image.format != expected:
                raise ValueError
            image.verify()
        except Exception:
            raise ValidationError('Не удалось проверить изображение.')
        finally:
            file.seek(0)
