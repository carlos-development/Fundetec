import os
import tempfile
from pathlib import Path

from django.conf import settings
from django.core.files.storage import FileSystemStorage
from django.utils.module_loading import import_string


class PrivateFileSystemStorage(FileSystemStorage):
    """Publicar una versión completa sin sobrescribir otra ni ofrecer URL pública."""

    @property
    def base_location(self):
        return settings.FINANCIACION_EDUCATIVA_PRIVATE_ROOT

    @property
    def location(self):
        return os.path.abspath(self.base_location)

    def _save(self, name, content):
        # TemporaryUploadedFile puede proceder de otro dispositivo. Crear siempre
        # el temporal en destino para heredar sus ACL y hacer la publicación local.
        dest = Path(self.path(name))
        dest.parent.mkdir(parents=True, exist_ok=True)
        root = Path(self.location)
        if dest.parent.resolve(strict=True) != dest.parent:
            raise ValueError('Directorio privado no admitido.')
        fd, tmp_name = tempfile.mkstemp(dir=dest.parent)
        try:
            with os.fdopen(fd, 'wb') as stream:
                for chunk in content.chunks():
                    stream.write(chunk)
                stream.flush()
                # Habilita la máscara de lectura heredada por la identidad de copia.
                os.chmod(tmp_name, 0o640)
                os.fsync(stream.fileno())
            # link no reemplaza un nombre existente, incluso en una carrera.
            os.link(tmp_name, dest)
        finally:
            os.unlink(tmp_name)
        if os.name == 'posix':
            parent = dest.parent
            while True:
                fd = os.open(parent, os.O_RDONLY | os.O_DIRECTORY)
                try:
                    os.fsync(fd)
                finally:
                    os.close(fd)
                if parent == root:
                    break
                parent = parent.parent
        return dest.relative_to(root).as_posix()

    def delete(self, name):
        if os.name != 'posix' or not os.path.isdir(self.location):
            return super().delete(name)
        import fcntl

        # El lector sólo retiene el bloqueo mientras abre los descriptores del
        # corte. Después puede continuar leyendo aunque desaparezca el nombre.
        fd = os.open(self.location, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            return super().delete(name)
        finally:
            os.close(fd)

    def url(self, name):
        raise ValueError('Los documentos privados no tienen una URL publica.')


def private_document_storage():
    backend_class = import_string(settings.FINANCIACION_EDUCATIVA_PRIVATE_STORAGE_BACKEND)
    return backend_class()
