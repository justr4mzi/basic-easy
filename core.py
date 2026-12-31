"""Basic Easy — comptes, visites et accès QR. Aucun secret OAuth dans les liens."""
import asyncio
import base64
import gzip
import html
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
import winreg
from datetime import datetime, date
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

import aiohttp
import win32crypt
from basicfit import (API_BASE, AuthManager, BasicFitClient, REDIRECT_URI,
                      TokenSet, parse_redirect, start_login)
from basicfit.constants import APP_HEADERS, PORTAL_URL
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

SITE = 'https://justr4mzi.github.io/basic-easy/'
ROOT = Path(os.environ['LOCALAPPDATA']) / 'BasicEasy'
OLD_ROOT = Path(os.environ['LOCALAPPDATA']) / 'FitCarnet'
FILE = ROOT / 'profils.dat'
VERSION = '0.4.0'

DEVICE_RE = re.compile(r'J[0-9a-f]{36}')
INVITE_RE = re.compile(r'https://member\.basic-fit\.com/friends/[\w./?=&%-]{1,300}')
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


def device_ids(profile, persist):
    """Identifiants d'appareil auto-générés, comme l'application officielle."""
    if not DEVICE_RE.fullmatch(profile.get('device') or ''):
        profile['device'] = 'J' + secrets.token_hex(18)
    if not SECURE_RE.fullmatch(profile.get('secure') or ''):
        profile['secure'] = 'X' + str(uuid.uuid4())
    persist()
    return {'Device-Id': profile['device'], 'Secure-Device-Id': profile['secure']}


def clean_temp():
    """Efface les dossiers de navigation privée laissés par une fermeture brutale."""
    for folder in Path(tempfile.gettempdir()).glob('BasicEasy-*'):
        try:
            if folder.is_dir() and time.time() - folder.stat().st_mtime > 86400:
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


def private_browser(url, opened=lambda process: None, secret=False):
    """secret : l'adresse passe par une page locale, pour ne pas figurer dans la liste des processus."""
    choices = [('Microsoft/Edge/Application/msedge.exe', '--inprivate'),
               ('Google/Chrome/Application/chrome.exe', '--incognito')]
    for path, flag in choices:
        for root in ('ProgramFiles(x86)', 'ProgramFiles', 'LOCALAPPDATA'):
            exe = Path(os.environ.get(root, '')) / path
            if exe.is_absolute() and exe.is_file():
                with tempfile.TemporaryDirectory(prefix='BasicEasy-', ignore_cleanup_errors=True) as tmp:
                    if secret:
                        page = Path(tmp) / 'ouvrir.html'
                        page.write_text('<meta charset="utf-8"><meta name="referrer" content="no-referrer">'
                                        f'<meta http-equiv="refresh" content="0;url={html.escape(url)}">Ouverture de Mon Basic-Fit…',
                                        encoding='utf-8')
                        url = page.as_uri()
                    process = subprocess.Popen([str(exe), flag, '--user-data-dir='+tmp, '--no-first-run',
                                                '--no-default-browser-check', '--disable-sync', '--new-window', url],
                                               creationflags=subprocess.CREATE_NO_WINDOW)
                    opened(process)
                    process.wait()
                    time.sleep(1)  # laisse le navigateur libérer ses fichiers
                return
    raise FileNotFoundError('Navigateur')


def redirect_code(value, challenge):
    address = value.strip()
    parsed = urlsplit(address)
    params = parse_qs(parsed.query)
    if (address.split('?', 1)[0] != REDIRECT_URI or parsed.fragment
            or params.get('state') != [challenge.state] or len(params.get('code', [])) != 1):
        raise ValueError('Adresse de retour invalide ou expirée.')
    return parse_redirect(address, expected_state=challenge.state)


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


async def sync(profile, persist, grant=None, force=False):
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
            raise RuntimeError('Compte différent. Utilise « Ajouter » pour créer un autre profil.')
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
                               invite=profile.get('invite', ''),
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


def set_invite(profile, text):
    """Enregistre le lien d'inscription s'il en est un ; renvoie False sinon."""
    if not INVITE_RE.fullmatch(text.strip()):
        return False
    profile['invite'] = profile['data']['invite'] = text.strip()
    return True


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


def bundle(profile):
    key = bytes.fromhex(profile['key'])
    nonce = secrets.token_bytes(12)
    packed = gzip.compress(json.dumps(profile['data'], separators=(',', ':'), ensure_ascii=False).encode())
    return b64(nonce + AESGCM(key).encrypt(nonce, packed, None))


def link(profile):
    key = b64(bytes.fromhex(profile['key']))
    if profile.get('gist'):
        return SITE + '#g.' + key + '.' + profile['gist']
    return SITE + '#s.' + key + '.' + bundle(profile)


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