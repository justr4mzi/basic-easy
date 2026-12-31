"""Écrit la fiche d'identité de BasicEasy.exe (nom, version, éditeur), lue par PyInstaller."""
import sys
from pathlib import Path

import core

numbers = tuple(int(n) for n in (core.VERSION.split('-')[0] + '.0').split('.'))
fields = {
    'CompanyName': 'justr4mzi',
    'FileDescription': 'Basic Easy',
    'FileVersion': core.VERSION,
    'InternalName': 'BasicEasy',
    'OriginalFilename': 'BasicEasy.exe',
    'ProductName': 'Basic Easy',
    'ProductVersion': core.VERSION,
    'Comments': 'https://github.com/justr4mzi/basic-easy',
}
strings = ', '.join(f'StringStruct({k!r}, {v!r})' for k, v in fields.items())
target = Path(sys.argv[1])
target.parent.mkdir(exist_ok=True)
target.write_text(
    f"VSVersionInfo(ffi=FixedFileInfo(filevers={numbers}, prodvers={numbers}), "
    f"kids=[StringFileInfo([StringTable('040C04B0', [{strings}])]), "
    "VarFileInfo([VarStruct('Translation', [0x040C, 1200])])])\n", encoding='utf-8')
