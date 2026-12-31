"""Basic Easy — comptes, visites et accès QR. Aucun secret OAuth dans les liens."""
import asyncio
import base64
import gzip
import json
import os
import re
import secrets
import shutil
import subprocess
import tempfile
import uuid
from datetime import datetime, date
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import aiohttp
import win32crypt
from basicfit import (API_BASE, AuthManager, BasicFitClient, REDIRECT_URI,
                      TokenSet, parse_redirect, start_login)
from basicfit.constants import APP_HEADERS
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

SITE = 'https://justr4mzi.github.io/basic-easy/'
ROOT = Path(os.environ['LOCALAPPDATA']) / 'BasicEasy'
OLD_ROOT = Path(os.environ['LOCALAPPDATA']) / 'FitCarnet'
FILE = ROOT / 'profils.dat'
GH = Path(os.environ['ProgramFiles']) / 'GitHub CLI/gh.exe'

DEVICE_RE = re.compile(r'J[0-9a-f]{36}')
SECURE_RE = re.compile(r'X[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}')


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


def private_browser(url):
    choices = [('Microsoft/Edge/Application/msedge.exe', '--inprivate'),
               ('Google/Chrome/Application/chrome.exe', '--incognito')]
    for path, flag in choices:
        for root in ('ProgramFiles(x86)', 'ProgramFiles', 'LOCALAPPDATA'):
            exe = Path(os.environ[root]) / path
            if exe.is_file():
                with tempfile.TemporaryDirectory(prefix='BasicEasy-', ignore_cleanup_errors=True) as tmp:
                    subprocess.run([str(exe), flag, '--user-data-dir='+tmp, '--no-first-run',
                                    '--no-default-browser-check', '--disable-sync', '--new-window', url],
                                   creationflags=subprocess.CREATE_NO_WINDOW)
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
        day, hour = dt.date().isoformat(), dt.strftime('%H:%M')
    except ValueError:
        if re.match(r'^([01]\d|2[0-3]):[0-5]\d', start):
            hour = start[:5]
    return [day, hour, str(v.club or '')[:120]]


async def ensure_qr(client, session, profile):
    """Vérifie l'accès QR et active l'appareil si Basic-Fit le demande."""
    raw = await client._api_get('/member/info')
    state = raw.get('qrState') if isinstance(raw, dict) else None
    state = state if isinstance(state, dict) else {}
    if state.get('hasQrAccess') is True and state.get('shouldSwap') is False:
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


async def sync(profile, persist, grant=None):
    headers = device_ids(profile, persist)
    async with aiohttp.ClientSession(headers=headers) as session:
        if grant:
            code, verifier = grant
            tokens = await AuthManager.async_exchange_code(session, code, verifier)
        else:
            tokens = TokenSet.from_dict(profile['tokens'])

        def remember(t):
            if not grant:
                profile['tokens'] = t.to_dict()
                persist()

        client = BasicFitClient.create(tokens, session=session, token_updated=remember, locale='fr')
        member = await client.get_member()
        if not member.membership_number:
            raise RuntimeError('Données de membre indisponibles.')
        if profile.get('member') and profile['member'] != member.membership_number:
            raise RuntimeError('Compte différent. Utilise « Ajouter » pour créer un autre profil.')
        profile.update(member=member.membership_number, tokens=client.tokens.to_dict())
        persist()
        try:
            await ensure_qr(client, session, profile)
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


def gist_request(method, gist='', content=None):
    if gist and not re.fullmatch('[a-f0-9]{32}', gist):
        raise ValueError('Identifiant incorrect.')
    args = [str(GH), 'api', '--hostname', 'github.com', '-X', method, 'gists'+('/'+gist if gist else '')]
    body = None
    if content:
        payload = {'files': {'carnet.enc': {'content': content}}}
        if not gist:
            payload.update(public=False, description='Basic Easy · archive chiffrée')
        body = json.dumps(payload).encode()
        args += ['--input', '-', '--jq', '.id']
    p = subprocess.run(args, input=body, capture_output=True, timeout=30, creationflags=subprocess.CREATE_NO_WINDOW)
    if p.returncode:
        raise RuntimeError('GitHub indisponible. Vérifie la connexion de GitHub CLI et le droit « gist ».')
    if content:
        result = p.stdout.decode().strip()
        if not re.fullmatch('[a-f0-9]{32}', result):
            raise RuntimeError('Réponse GitHub inattendue.')
        return result


def publish(profile):
    profile['gist'] = gist_request('PATCH' if profile.get('gist') else 'POST',
                                    profile.get('gist', ''), bundle(profile))


def revoke(profile):
    gist_request('DELETE', profile['gist'])
    profile.pop('gist')
    profile['key'] = secrets.token_hex(32)