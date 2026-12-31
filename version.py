"""Met à jour le nom du cache de sw.js d'après le contenu des fichiers de la page web."""
import hashlib
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FILES = ['index.html', 'app.css', 'app.js', 'english.js', 'qr.js', 'manifest.webmanifest', 'mark.svg', 'wide.svg', 'icon-192.png', 'icon-512.png',
         'desktop/archivo.woff2']


def expected():
    digest = hashlib.sha256()
    for name in FILES:
        data = (ROOT / name).read_bytes()
        if not name.endswith(('.png', '.woff2')):
            data = data.replace(b'\r\n', b'\n')
        digest.update(name.encode() + b'\0' + data + b'\0')
    return 'basiceasy-' + digest.hexdigest()[:12]


def current():
    return re.search(r"CACHE='([^']+)'", (ROOT / 'sw.js').read_text(encoding='utf-8')).group(1)


if __name__ == '__main__':
    text = (ROOT / 'sw.js').read_text(encoding='utf-8')
    (ROOT / 'sw.js').write_text(text.replace(current(), expected()), encoding='utf-8', newline='\n')
    print(expected())
