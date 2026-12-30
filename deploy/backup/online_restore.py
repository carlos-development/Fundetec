"""Verificación estricta. Usar únicamente en un destino aislado nuevo."""
import json
import tarfile
from pathlib import Path

from fundetec_backup import sha256
from reader import require


def extract(stream, dest, expected_sha):
    require(dest.is_absolute() and dest.resolve() == dest, 'Destino inseguro')
    dest.mkdir(mode=0o700)
    seen = set()
    with tarfile.open(fileobj=stream, mode='r|gz') as tar:
        for item in tar:
            path = Path(item.name)
            require(item.isfile() and not path.is_absolute() and '..' not in path.parts
                    and path.as_posix() == item.name and item.name not in seen
                    and (item.name in ('metadata.json', 'database.dump', 'SHA256SUMS.json')
                         or path.parts[0] == 'private'), 'Entrada insegura o repetida')
            seen.add(item.name)
            tar.extract(item, dest, filter='data')
    require(not stream.read().strip(b'\0'), 'Datos inesperados tras el archivo')
    manifest = json.loads((dest/'SHA256SUMS.json').read_bytes())
    require(seen == set(manifest) | {'SHA256SUMS.json'}
            and all(sha256(dest/name) == digest for name, digest in manifest.items()),
            'Manifiesto inválido')
    metadata = json.loads((dest/'metadata.json').read_bytes())
    require(metadata['format'] == 1 and metadata['release'] == expected_sha
            and int(metadata['postgres_server_version_num']) // 10000 == 16, 'Versión distinta')
    refs = metadata['objects']
    require(set(manifest) == {'metadata.json', 'database.dump'} | {'private/' + key for key in refs},
            'Inventario privado distinto')
    for key, (digest, size) in refs.items():
        require(manifest['private/' + key] == digest and (dest/'private'/key).stat().st_size == size,
                'Documento distinto')
    return metadata
