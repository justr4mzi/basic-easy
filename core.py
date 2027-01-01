"""Basic Easy — comptes, visites et accès QR. Aucun secret OAuth dans les liens."""
import asyncio
import base64
import ctypes
import gzip
import hashlib
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import types
import uuid
import winreg
from contextlib import contextmanager
from ctypes import wintypes
from datetime import datetime, date, timedelta
from pathlib import Path
from urllib.parse import parse_qs, quote, urlencode, urlsplit

import aiohttp
import pywintypes
import win32clipboard
import win32crypt
# basicfit.portal ne sert qu'aux factures, jamais lues ici : l'écarter évite d'embarquer curl_cffi.
portal = types.ModuleType('basicfit.portal')
portal.BasicFitPortalClient = lambda auth: None
sys.modules.setdefault('basicfit.portal', portal)
from basicfit import (API_BASE, AuthManager, BasicFitClient, REDIRECT_URI,
                      TokenSet, parse_redirect, start_login)
from basicfit.constants import APP_HEADERS, PORTAL_URL
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

SITE = 'https://justr4mzi.github.io/basic-easy/'
ROOT = Path(os.environ['LOCALAPPDATA']) / 'BasicEasy'
OLD_ROOT = Path(os.environ['LOCALAPPDATA']) / 'FitCarnet'
FILE = ROOT / 'profils.dat'
CHOICES = ROOT / 'preferences.json'
VERSION = '1.0.1'
RELEASES = 'https://github.com/justr4mzi/basic-easy/releases'

DEVICE_RE = re.compile(r'J[0-9a-f]{36}')
FRIENDS_SITE = 'https://member.basic-fit.com'
INVITE_RE = re.compile(r'https://member\.basic-fit\.com/friends/[^\s"<>\\]{1,600}')
SECURE_RE = re.compile(r'X[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}')


class GistGone(RuntimeError):
    """Le Gist n'existe plus sur GitHub."""


def load():
    if not FILE.exists():
        old = OLD_ROOT / 'profils.dat'
        if old.is_file():
            ROOT.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(old, FILE)
    if not FILE.exists():
        return []
    data = win32crypt.CryptUnprotectData(FILE.read_bytes(), None, None, None, 1)[1]
    return json.loads(data)


def save(profiles):
    ROOT.mkdir(exist_ok=True, parents=True)
    encrypted = win32crypt.CryptProtectData(json.dumps(profiles).encode(), 'BasicEasy', None, None, None, 1)
    tmp = FILE.with_suffix('.tmp')
    tmp.write_bytes(encrypted)
    tmp.replace(FILE)


def load_choices():
    try:
        data = json.loads(CHOICES.read_text(encoding='utf-8'))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_choices(choices):
    ROOT.mkdir(exist_ok=True, parents=True)
    CHOICES.write_text(json.dumps(choices), encoding='utf-8')


def windows_is_dark():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            'Software\\Microsoft\\Windows\\CurrentVersion\\Themes\\Personalize') as key:
            return winreg.QueryValueEx(key, 'AppsUseLightTheme')[0] == 0
    except OSError:
        return False


def windows_language():
    return 'fr' if ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3ff == 0x0c else 'en'


async def newer_version():
    """Dernière version publiée, de test ou non, si elle est plus récente ; rien n'est téléchargé ici."""
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10)) as session:
        async with session.get('https://api.github.com/repos/justr4mzi/basic-easy/releases?per_page=10') as resp:
            rows = await resp.json() if resp.status == 200 else []
    best, info = tuple(map(int, VERSION.split('.'))), None
    for row in rows:
        found = re.fullmatch(r'v(\d+)\.(\d+)\.(\d+)', str(row.get('tag_name')))
        number = tuple(map(int, found.groups())) if found else ()
        if row.get('draft') or number <= best:
            continue
        file = next((x for x in row.get('assets') or [] if x.get('name') == 'BasicEasy.exe'), {})
        best, info = number, {'version': '.'.join(map(str, number)), 'pre': bool(row.get('prerelease')),
                              'url': str(file.get('browser_download_url') or ''), 'digest': str(file.get('digest') or '')}
    return info


async def download_update(info, target):
    """Télécharge le nouvel exécutable et vérifie son empreinte publiée par GitHub."""
    if not info['url'].startswith(RELEASES + '/download/') or not re.fullmatch('sha256:[0-9a-f]{64}', info['digest']):
        raise RuntimeError('Cette version doit être téléchargée depuis GitHub.')
    digest = hashlib.sha256()
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=600, sock_read=30)) as session:
            async with session.get(info['url']) as resp:
                resp.raise_for_status()
                with open(target, 'wb') as file:
                    async for part in resp.content.iter_chunked(1 << 16):
                        digest.update(part)
                        file.write(part)
        if 'sha256:' + digest.hexdigest() != info['digest']:
            raise RuntimeError('Le fichier reçu est abîmé. Réessaie.')
    except BaseException:
        Path(target).unlink(missing_ok=True)
        raise


def swap(exe, new):
    """Met la nouvelle version à la place de l'ancienne ; Windows permet de renommer un programme ouvert."""
    old = exe.with_name(exe.name + '.old')
    old.unlink(missing_ok=True)
    exe.replace(old)
    try:
        Path(new).replace(exe)
    except OSError:
        old.replace(exe)
        raise


def device_ids(profile, persist):
    """Identifiants d'appareil auto-générés, comme l'application officielle."""
    if not DEVICE_RE.fullmatch(profile.get('device') or ''):
        profile['device'] = 'J' + secrets.token_hex(18)
    if not SECURE_RE.fullmatch(profile.get('secure') or ''):
        profile['secure'] = 'X' + str(uuid.uuid4())
    persist()
    return {'Device-Id': profile['device'], 'Secure-Device-Id': profile['secure']}


@contextmanager
def private_folder():
    """Dossier du navigateur privé, effacé dès que celui-ci a fini de se fermer."""
    folder = tempfile.mkdtemp(prefix='BasicEasy-')
    try:
        yield folder
    finally:
        for _ in range(40):
            shutil.rmtree(folder, ignore_errors=True)
            if not os.path.exists(folder):
                break
            time.sleep(.25)


def clean_temp():
    """Efface les dossiers de navigation privée laissés par une fermeture brutale."""
    for folder in Path(tempfile.gettempdir()).glob('BasicEasy-*'):
        try:
            if folder.is_dir() and time.time() - folder.stat().st_mtime > 900:
                shutil.rmtree(folder, ignore_errors=True)
        except OSError:
            pass


# -- Retour de connexion : pendant la connexion seulement, Windows confie l'adresse
#    com.basicfit.trainingapp:/… à Basic Easy, qui la transmet à la fenêtre déjà ouverte.
SCHEME = REDIRECT_URI.split(':', 1)[0]
SCHEME_KEY = 'Software\\Classes\\' + SCHEME
SCHEME_NAME = 'URL:Basic Easy'


def launch_command():
    if getattr(sys, 'frozen', False):
        return f'"{sys.executable}" "%1"'
    return f'"{sys.executable}" "{Path(__file__).with_name("BasicEasy.py")}" "%1"'


def scheme_owner():
    try:
        return winreg.QueryValue(winreg.HKEY_CURRENT_USER, SCHEME_KEY)
    except OSError:
        return None


def listen():
    """Prépare la réception automatique. Renvoie False si une autre application l'assure déjà."""
    take_return()
    if scheme_owner() not in (None, SCHEME_NAME):
        return False
    try:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, SCHEME_KEY) as key:
            winreg.SetValueEx(key, '', 0, winreg.REG_SZ, SCHEME_NAME)
            winreg.SetValueEx(key, 'URL Protocol', 0, winreg.REG_SZ, '')
            with winreg.CreateKey(key, 'shell\\open\\command') as command:
                winreg.SetValueEx(command, '', 0, winreg.REG_SZ, launch_command())
        return True
    except OSError:
        return False


def unlisten():
    if scheme_owner() == SCHEME_NAME:
        for tail in ('\\shell\\open\\command', '\\shell\\open', '\\shell', ''):
            try:
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, SCHEME_KEY + tail)
            except OSError:
                pass
    take_return()


def deliver(address):
    """Appelé par l'instance que Windows lance avec l'adresse de retour."""
    ROOT.mkdir(exist_ok=True, parents=True)
    tmp = ROOT / 'retour.tmp'
    tmp.write_bytes(win32crypt.CryptProtectData(address.encode(), 'BasicEasy', None, None, None, 1))
    tmp.replace(ROOT / 'retour.dat')


def take_return():
    """Lit puis efface l'adresse reçue ; renvoie None s'il n'y en a pas."""
    path = ROOT / 'retour.dat'
    try:
        data = path.read_bytes()
        path.unlink()
        return win32crypt.CryptUnprotectData(data, None, None, None, 1)[1].decode()
    except Exception:
        return None


def find_browser():
    for path, flag in (('Microsoft/Edge/Application/msedge.exe', '--inprivate'),
                       ('Google/Chrome/Application/chrome.exe', '--incognito')):
        for root in ('ProgramFiles(x86)', 'ProgramFiles', 'LOCALAPPDATA'):
            exe = Path(os.environ.get(root, '')) / path
            if exe.is_absolute() and exe.is_file():
                return str(exe), flag
    raise FileNotFoundError('Navigateur')


def has_webview():
    """Moteur d'affichage fourni avec Windows 11 et Edge."""
    tail = 'Microsoft\\EdgeUpdate\\Clients\\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}'
    for root, path in ((winreg.HKEY_LOCAL_MACHINE, 'SOFTWARE\\WOW6432Node\\' + tail),
                       (winreg.HKEY_LOCAL_MACHINE, 'SOFTWARE\\' + tail), (winreg.HKEY_CURRENT_USER, 'Software\\' + tail)):
        try:
            with winreg.OpenKey(root, path) as key:
                if winreg.QueryValueEx(key, 'pv')[0] not in ('', '0.0.0.0'):
                    return True
        except OSError:
            pass
    return False


def copy_text(text):
    for attempt in range(10):  # le presse-papiers peut être tenu un instant par un autre programme
        try:
            win32clipboard.OpenClipboard()
            break
        except pywintypes.error:
            if attempt == 9:
                raise RuntimeError('Le presse-papiers est occupé. Réessaie.') from None
            time.sleep(.05)
    try:
        win32clipboard.EmptyClipboard()
        win32clipboard.SetClipboardText(text, win32clipboard.CF_UNICODETEXT)
    finally:
        win32clipboard.CloseClipboard()


def start_browser(folder, *args, small=False):
    exe, flag = find_browser()
    # Lancé depuis Téléchargements, Windows ajoute une « couche de compatibilité » dont Edge se défait
    # en se relançant : on perdrait sa trace. On la retire donc d'avance.
    env = {name: value for name, value in os.environ.items() if name.upper() != '__COMPAT_LAYER'}
    process = subprocess.Popen([exe, flag, '--user-data-dir='+folder, '--no-first-run', '--no-default-browser-check',
                             '--disable-sync', '--edge-skip-compat-layer-relaunch', '--new-window', *args],
                            creationflags=subprocess.CREATE_NO_WINDOW, env=env)
    if small:
        threading.Thread(target=minimize, args=(process,), daemon=True).start()
    return process


def minimize(process):
    """Réduit la fenêtre dès qu'elle apparaît : Edge ignore l'option prévue pour cela."""
    user32, owner = ctypes.windll.user32, wintypes.DWORD()

    def visit(window, _):
        user32.GetWindowThreadProcessId(wintypes.HWND(window), ctypes.byref(owner))
        if owner.value == process.pid and user32.IsWindowVisible(wintypes.HWND(window)) and not user32.IsIconic(wintypes.HWND(window)):
            user32.ShowWindowAsync(wintypes.HWND(window), 7)  # réduite, sans prendre la main
        return True

    callback = ctypes.WINFUNCTYPE(wintypes.BOOL, ctypes.c_void_p, ctypes.c_void_p)(visit)
    end = time.monotonic() + 4
    while time.monotonic() < end and process.poll() is None:
        user32.EnumWindows(callback, None)
        time.sleep(.01)


def browser_open(process, folder):
    """Vrai tant que la fenêtre vit, même si le navigateur s'est relancé sous un autre processus."""
    return process.poll() is None or (Path(folder) / 'lockfile').exists()


def private_browser(url, opened=lambda process: None):
    with private_folder() as tmp:
        process = start_browser(tmp, url)
        opened(process)
        process.wait()
        time.sleep(1)
        while browser_open(process, tmp):
            time.sleep(.5)


def redirect_code(value, challenge):
    address = value.strip()
    parsed = urlsplit(address)
    params = parse_qs(parsed.query)
    if (address.split('?', 1)[0] != REDIRECT_URI or parsed.fragment
            or params.get('state') != [challenge.state] or len(params.get('code', [])) != 1):
        raise ValueError('Adresse de retour invalide ou expirée.')
    return parse_redirect(address, expected_state=challenge.state)


def date_accounts(profiles):
    """Un compte dure 4 semaines dès son ajout. Ceux d'une ancienne version, sans date, partent d'aujourd'hui."""
    missing = [p for p in profiles if not p.get('added')]
    for p in missing:
        p['added'] = date.today().isoformat()
    return bool(missing)


def iso_day(text):
    try:
        return date.fromisoformat(str(text)[:10]).isoformat()
    except ValueError:
        return ''


def visit_row(v):
    start = str(v.start_time or '')
    day = iso_day(v.date)
    hour = ''
    try:
        dt = datetime.fromisoformat(start)
        if dt.tzinfo:
            dt = dt.astimezone()
        day = dt.date().isoformat()
        if len(start) > 10:  # une date seule ne donne pas d'heure
            hour = dt.strftime('%H:%M')
    except ValueError:
        if re.match(r'^([01]\d|2[0-3]):[0-5]\d', start):
            hour = start[:5]
    return [day, hour, str(v.club or '')[:120]]


async def ensure_qr(client, session, profile, force=False):
    """Vérifie l'accès QR et active l'appareil si Basic-Fit le demande (ou si force)."""
    raw = await client._api_get('/member/info')
    state = raw.get('qrState') if isinstance(raw, dict) else None
    state = state if isinstance(state, dict) else {}
    if not force and state.get('hasQrAccess') is True and state.get('shouldSwap') is False:
        profile['qr'] = 'active'
        return
    token = await client._auth.async_get_access_token()
    async with session.post(
        API_BASE + '/member/deviceInfo',
        headers={**APP_HEADERS, 'Authorization': 'Bearer ' + token},
        json={'deviceId': profile['device'], 'deviceDescription': 'Basic Easy'},
        timeout=aiohttp.ClientTimeout(total=20),
    ) as resp:
        if resp.status in (200, 204, 424):
            profile['qr'] = 'active'
        else:
            profile['qr'] = 'pending'


async def check_qr(profile, persist):
    """Demande à Basic-Fit si le QR est toujours actif et s'il y a de nouveaux passages.

    Lecture seule : aucun appareil n'est activé. Renvoie True s'il y a un nouveau passage.
    """
    async with aiohttp.ClientSession(headers=device_ids(profile, persist)) as session:
        def remember(t):
            profile['tokens'] = t.to_dict()
            persist()

        client = BasicFitClient.create(TokenSet.from_dict(profile['tokens']), session=session,
                                       token_updated=remember, locale='fr')
        raw = await client._api_get('/member/info')
        state, member = raw.get('qrState'), raw.get('member')
        if not isinstance(state, dict) or not isinstance(state.get('hasQrAccess'), bool):
            return False  # réponse inattendue : on ne déclenche pas de fausse alerte
        profile['qr'] = 'active' if state['hasQrAccess'] and state.get('shouldSwap') is not True else 'lost'
        pause = member.get('restrictedEntryTime') if isinstance(member, dict) else None
        if isinstance(pause, int) and 0 <= pause <= 1440:
            profile['pause'] = pause  # minutes entre deux entrées
        persist()
        # Les nouveaux passages arrivent tout seuls : l'heure de la prochaine entrée en dépend.
        visits = await client.get_visits(from_date=date.today() - timedelta(days=7))
        rows = [row for row in map(visit_row, visits) if row[0]]
        known = {(v[0], v[1]) for v in profile['data']['visits']}
        new = [row for row in rows if (row[0], row[1]) not in known]
        if new:
            profile['data'].update(visits=sorted(profile['data']['visits'] + new, reverse=True),
                                   updated=datetime.now().astimezone().isoformat())
            persist()
        return bool(new)


async def sync(profile, persist, grant=None, force=False, taken=()):
    headers = device_ids(profile, persist)
    async with aiohttp.ClientSession(headers=headers) as session:
        if grant:
            code, verifier = grant
            tokens = await AuthManager.async_exchange_code(session, code, verifier)
        else:
            tokens = TokenSet.from_dict(profile['tokens'])

        verified = not grant

        def remember(t):
            # Avec une nouvelle connexion, on attend de savoir que c'est le bon compte.
            if verified:
                profile['tokens'] = t.to_dict()
                persist()

        client = BasicFitClient.create(tokens, session=session, token_updated=remember, locale='fr')
        member = await client.get_member()
        if not member.membership_number:
            raise RuntimeError('Données de membre indisponibles.')
        if profile.get('member') and profile['member'] != member.membership_number:
            raise RuntimeError('Ce n’est pas le même compte Basic-Fit. Utilise « Ajouter un compte ».')
        if member.membership_number in taken:  # avant toute activation d'appareil : elles sont limitées
            raise RuntimeError('Ce compte est déjà dans l’application.')
        profile.update(member=member.membership_number, tokens=client.tokens.to_dict())
        verified = True
        persist()
        try:
            await ensure_qr(client, session, profile, force)
        except Exception:
            profile['qr'] = 'pending'
        visits = await client.get_all_visits()
        items = [row for row in map(visit_row, visits) if row[0]]
        profile['tokens'] = client.tokens.to_dict()
        profile['data'] = dict(name=(member.name or '').split(' ')[0][:50],
                               plan=str(member.membership_type or ''), club=str(member.home_club or ''),
                               card=str(member.card_number or ''), device=profile['device'],
                               since=iso_day(member.member_since), updated=datetime.now().astimezone().isoformat(),
                               visits=sorted(items, reverse=True))
        persist()


async def friends_url(profile, persist):
    """Page Amis de Mon Basic-Fit, ouverte avec la session, comme le fait l'application officielle."""
    async with aiohttp.ClientSession(headers=device_ids(profile, persist)) as session:
        def remember(t):
            profile['tokens'] = t.to_dict()
            persist()

        client = BasicFitClient.create(TokenSet.from_dict(profile['tokens']), session=session,
                                       token_updated=remember, locale='fr')
        token = await client._auth.async_get_access_token()
    return PORTAL_URL + '/sso?' + urlencode({'token': token, 'returl': '/friends?app=true'})


def read_friends(page):
    """Extrait la liste d'amis des données intégrées à la page Amis ; None si elles sont introuvables."""
    parts = []
    for raw in re.findall(r'self\.__next_f\.push\((\[1,.*?\])\)</script>', page, re.S):
        try:
            parts.append(str(json.loads(raw)[1]))
        except ValueError:
            pass
    text = ''.join(parts)
    start = text.find('"initialFriends":')
    if start < 0:
        return None
    try:
        rows = json.JSONDecoder().raw_decode(text, start + len('"initialFriends":'))[0]
    except ValueError:
        return None
    if not isinstance(rows, list):
        return None
    return [{'id': str(row['id'])[:80], 'name': row['name'].strip().title()[:60]} for row in rows[:50]
            if isinstance(row, dict) and row.get('id') and isinstance(row.get('name'), str)]


def invite_url(answer):
    try:
        url = str(json.loads(answer or '{}').get('url') or '')
    except (ValueError, AttributeError):
        return ''
    return url if INVITE_RE.fullmatch(url) else ''


class Page:
    """Lit la page Amis dans la fenêtre privée que Basic Easy vient d'ouvrir."""

    def __init__(self, socket):
        self.socket, self.count, self.waiting, self.frames = socket, 0, {}, {}
        self.reader = asyncio.create_task(self.read())

    async def read(self):
        try:
            async for message in self.socket:
                data = json.loads(message.data)
                method, params = data.get('method'), data.get('params', {})
                if 'id' in data:
                    future = self.waiting.pop(data['id'], None)
                    if future and not future.done():
                        future.set_result(data.get('result', {}))
                elif method == 'Runtime.executionContextCreated':
                    if params['context'].get('auxData', {}).get('isDefault'):
                        self.frames[params['context']['id']] = params['context']['origin']
                elif method == 'Runtime.executionContextDestroyed':
                    self.frames.pop(params.get('executionContextId'), None)
                elif method == 'Runtime.executionContextsCleared':
                    self.frames.clear()
        finally:  # fenêtre fermée : personne ne doit attendre une réponse
            for future in self.waiting.values():
                if not future.done():
                    future.set_exception(ConnectionError('Fenêtre fermée'))

    async def call(self, method, **params):
        if self.reader.done():
            raise ConnectionError('Fenêtre fermée')
        self.count += 1
        future = self.waiting[self.count] = asyncio.get_running_loop().create_future()
        await self.socket.send_json({'id': self.count, 'method': method, 'params': params})
        return await asyncio.wait_for(future, 20)

    async def fetch(self, path=None):
        """Demande une adresse depuis la page Amis elle-même ; None si elle n'est pas prête ou refuse."""
        frame = next((i for i, origin in self.frames.items() if origin == FRIENDS_SITE), None)
        if frame is None:
            return None
        target = json.dumps(path) if path else 'location.href'
        answer = await self.call('Runtime.evaluate', contextId=frame, awaitPromise=True, returnByValue=True,
                                 expression=f'fetch({target}).then(r=>r.ok?r.text():null).catch(()=>null)')
        return answer.get('result', {}).get('value')

    async def link(self, path):
        return invite_url(await self.fetch(path))


async def debug_page(session, process, folder):
    """Adresse de pilotage de la fenêtre ouverte (locale à ce PC, port tiré au hasard)."""
    file = Path(folder) / 'DevToolsActivePort'
    for step in range(200):
        if step > 50 and not browser_open(process, folder):
            break
        try:
            port = int(file.read_text().split()[0])
            async with session.get(f'http://127.0.0.1:{port}/json') as resp:
                for target in await resp.json(content_type=None):
                    if target.get('type') == 'page':
                        return target['webSocketDebuggerUrl']
        except (OSError, ValueError, IndexError, aiohttp.ClientError):
            pass
        await asyncio.sleep(.1)
    raise ConnectionError('Fenêtre indisponible')


async def friends(profile, persist, opened=lambda process: None, stay=False, changed=lambda: None):
    """Récupère le lien d'inscription et la liste d'amis sur la page officielle.

    stay : la fenêtre reste ouverte pour gérer ses amis, et la liste est relue jusqu'à sa fermeture.
    """
    url = await friends_url(profile, persist)
    with private_folder() as tmp:
        process = start_browser(tmp, '--remote-debugging-port=0', '--window-size=520,760',
                                'about:blank', small=not stay)
        found = False
        try:
            opened(process)
            async with aiohttp.ClientSession() as session:
                async with session.ws_connect(await debug_page(session, process, tmp), max_msg_size=0) as socket:
                    page = Page(socket)
                    await page.call('Runtime.enable')
                    await page.call('Page.navigate', url=url)
                    limit = time.monotonic() + 35
                    while True:
                        rows = read_friends(await page.fetch() or '')
                        if rows is not None:
                            await store_friends(profile, persist, page, rows, changed, first=not found)
                            found = True
                            if not stay:
                                break
                        elif not found and not stay and time.monotonic() > limit:
                            break
                        await asyncio.sleep(8 if found else .7)
                    await page.call('Browser.close')
        except (ConnectionError, aiohttp.ClientError):
            pass  # fenêtre fermée : on garde ce qui a été lu
        finally:
            for _ in range(20):  # la fenêtre se ferme d'elle-même ; sinon on l'arrête
                if stay or not browser_open(process, tmp):
                    break
                await asyncio.sleep(.1)
            if process.poll() is None:
                process.terminate()
    return found


async def store_friends(profile, persist, page, rows, changed, first):
    invite = profile.get('invite', '')
    if first or not invite:
        invite = await page.link('/friends/api/manage/link/member') or invite
    known = {f['id']: f.get('link') for f in profile.get('friends', [])}
    for row in rows:
        row['link'] = known.get(row['id']) or await page.link(f"/friends/api/manage/friends/{quote(row['id'], safe='')}/link")
    if (invite, rows) == (profile.get('invite', ''), profile.get('friends')):
        return
    profile.update(invite=invite, friends=rows)
    persist()
    changed()


async def renew(profile, persist):
    """Change l'identifiant d'appareil et la clé : les anciens liens ne servent plus.

    Si Basic-Fit ne confirme pas le nouvel appareil, l'ancien est conservé.
    """
    old = {name: profile[name] for name in ('device', 'secure') if name in profile}
    for name in ('device', 'secure'):
        profile.pop(name, None)
    profile['qr'] = 'pending'
    try:
        await sync(profile, persist, force=True)
    finally:
        if profile.get('qr') == 'active':
            profile['key'] = secrets.token_hex(32)
        else:
            profile.update(old)
        if 'data' in profile and profile.get('device'):
            profile['data']['device'] = profile['device']
        persist()
    if profile['qr'] != 'active':
        raise RuntimeError('Basic-Fit n’a pas confirmé le nouvel appareil. L’ancien est conservé.')


def b64(data):
    return base64.urlsafe_b64encode(data).decode().rstrip('=')


def bundle(profile, visits=None):
    key = bytes.fromhex(profile['key'])
    nonce = secrets.token_bytes(12)
    # Les amis restent sur ce PC, même si le profil vient d'une version qui les mettait dans le lien.
    data = {name: value for name, value in profile['data'].items() if name not in ('invite', 'friends')}
    if profile.get('added'):
        data['added'] = profile['added']  # l'application iPhone reprend le même compte à rebours
    if visits is not None:
        data['visits'] = data['visits'][:visits]
    packed = gzip.compress(json.dumps(data, separators=(',', ':'), ensure_ascii=False).encode())
    return b64(nonce + AESGCM(key).encrypt(nonce, packed, None))


def link(profile, visits=None):
    key = b64(bytes.fromhex(profile['key']))
    if profile.get('gist'):
        return SITE + '#g.' + key + '.' + profile['gist']
    return SITE + '#s.' + key + '.' + bundle(profile, visits)


def scan_link(profile):
    """Le même lien, avec assez peu de visites anciennes pour tenir dans un QR facile à scanner."""
    count = len(profile['data']['visits'])
    url = link(profile)
    while len(url) > 1000 and count:
        count = count * 2 // 3
        url = link(profile, count)
    return url


def find_gh():
    """Cherche GitHub CLI aux emplacements habituels, puis dans le PATH."""
    env = os.environ.get
    places = [Path(env(root, '')) / tail for root, tail in (
        ('ProgramFiles', 'GitHub CLI/gh.exe'), ('ProgramFiles(x86)', 'GitHub CLI/gh.exe'),
        ('LOCALAPPDATA', 'Programs/GitHub CLI/gh.exe'), ('LOCALAPPDATA', 'Microsoft/WinGet/Links/gh.exe'),
        ('USERPROFILE', 'scoop/shims/gh.exe'))]
    places += [Path(folder.strip('"')) / 'gh.exe' for folder in env('PATH', '').split(os.pathsep) if folder]
    for exe in places:
        if exe.is_absolute() and exe.is_file():
            return str(exe)
    raise FileNotFoundError('GitHub CLI')


def run_gh(args, body=None):
    return subprocess.run([find_gh(), 'api', '--hostname', 'github.com', *args], input=body,
                          capture_output=True, timeout=30, creationflags=subprocess.CREATE_NO_WINDOW)


def gist_request(method, gist='', content=None):
    if gist and not re.fullmatch('[a-f0-9]{32}', gist):
        raise ValueError('Identifiant incorrect.')
    args = ['-X', method, 'gists'+('/'+gist if gist else '')]
    body = None
    if content:
        payload = {'files': {'carnet.enc': {'content': content}}}
        if not gist:
            payload.update(public=False, description='Basic Easy · archive chiffrée')
        body = json.dumps(payload).encode()
        args += ['--input', '-', '--jq', '.id']
    p = run_gh(args, body)
    if p.returncode:
        if gist and b'HTTP 404' in p.stderr:
            # GitHub répond aussi 404 quand le compte connecté n'a pas les droits :
            # seule une lecture en 404 prouve que le Gist a disparu.
            check = run_gh(['--silent', 'gists/' + gist])
            if check.returncode and b'HTTP 404' in check.stderr:
                raise GistGone('Ce Gist n’existe plus sur GitHub.')
            if not check.returncode:
                raise RuntimeError('Le Gist existe encore, mais GitHub CLI n’a pas le droit de le modifier. '
                                   'Reconnecte le compte GitHub qui l’a créé, avec le droit « gist ».')
        raise RuntimeError('GitHub indisponible. Vérifie la connexion de GitHub CLI et le droit « gist ».')
    if content:
        result = p.stdout.decode().strip()
        if not re.fullmatch('[a-f0-9]{32}', result):
            raise RuntimeError('Réponse GitHub inattendue.')
        return result


def forget_gist(profile):
    profile.pop('gist', None)
    profile['key'] = secrets.token_hex(32)


def publish(profile):
    try:
        profile['gist'] = gist_request('PATCH' if profile.get('gist') else 'POST',
                                       profile.get('gist', ''), bundle(profile))
    except GistGone:
        # Supprimé volontairement sur GitHub : on ne le recrée pas sans demander.
        forget_gist(profile)
        raise GistGone('Le Gist a été supprimé sur GitHub. Tes données sont à jour : '
                       'copie le nouveau lien ou réactive la synchronisation.') from None


def revoke(profile):
    try:
        gist_request('DELETE', profile['gist'])
    except GistGone:
        pass  # déjà supprimé : c'est le résultat voulu
    forget_gist(profile)