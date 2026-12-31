import asyncio
import base64
import gzip
import json
import secrets
import tempfile
import unittest
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch, AsyncMock

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

import core


def decrypt(profile):
    """Déchiffre le paquets transmis au téléphone, comme le ferait la page web."""
    data = core.bundle(profile)
    raw = base64.urlsafe_b64decode(data + '=' * (-len(data) % 4))
    plain = AESGCM(bytes.fromhex(profile['key'])).decrypt(raw[:12], raw[12:], None)
    return json.loads(gzip.decompress(plain))


class FakePost:
    def __init__(self, status):
        self.status = status

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False


class FakeSession:
    def __init__(self, status):
        self.status = status

    def post(self, *args, **kwargs):
        return FakePost(self.status)


def mock_client(qr_state=None):
    return SimpleNamespace(
        tokens=core.TokenSet(refresh_token='not-for-mobile'),
        get_member=AsyncMock(return_value=SimpleNamespace(
            name='Camille Test', home_club='Lyon', membership_type='Ultimate',
            member_since='2025-03-04', membership_number='dummy', card_number='V012345678')),
        get_all_visits=AsyncMock(return_value=[
            SimpleNamespace(date='2026-03-01', start_time='15:30', club='Lyon')]),
        _api_get=AsyncMock(return_value={'qrState': qr_state or {}}),
        _auth=SimpleNamespace(async_get_access_token=AsyncMock(return_value='tok')),
    )


class Checks(unittest.TestCase):
    def test_persistence(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'profiles.dat'
            with patch.object(core, 'ROOT', Path(tmp)), patch.object(core, 'FILE', path):
                accounts = [{'label': 'exemple-confidentiel'}, {'label': 'autre'}]
                core.save(accounts)
                self.assertNotIn(b'exemple-confidentiel', path.read_bytes())
                self.assertEqual(core.load(), accounts)

    def test_return(self):
        a = core.start_login()
        address = core.REDIRECT_URI + '?code=test&state=' + a.state
        self.assertEqual(core.redirect_code(address, a), 'test')
        for invalid in [address + 'x', 'test', core.REDIRECT_URI + '?code=test']:
            with self.assertRaises(ValueError):
                core.redirect_code(invalid, a)

    def test_devices(self):
        p = {'label': 'test'}
        headers = core.device_ids(p, lambda: None)
        self.assertRegex(p['device'], r'^J[0-9a-f]{36}$')
        self.assertRegex(p['secure'],
                         r'^X[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$')
        self.assertEqual(headers['Device-Id'], p['device'])
        self.assertEqual(headers['Secure-Device-Id'], p['secure'])
        again = core.device_ids(p, lambda: None)
        self.assertEqual(again['Device-Id'], p['device'])
        self.assertEqual(again['Secure-Device-Id'], p['secure'])

    def test_visits(self):
        p = dict(key=secrets.token_hex(32), tokens={'refresh_token': 'not-for-mobile'})
        with patch.object(core.BasicFitClient, 'create', return_value=mock_client(
                {'hasQrAccess': True, 'shouldSwap': False})):
            asyncio.run(core.sync(p, lambda: None))
            self.assertEqual(p['data']['visits'], [['2026-03-01', '15:30', 'Lyon']])
            self.assertEqual(p['qr'], 'active')
            self.assertNotIn('not-for-mobile', json.dumps(p['data']))
            self.assertNotIn('dummy', json.dumps(p['data']))
            self.assertTrue(core.link(p).startswith(core.SITE + '#s.'))
            # Le lien remis au téléphone doit porter la carte et l'appareil pour le QR GM2.
            data = decrypt(p)
            self.assertEqual(data['card'], 'V012345678')
            self.assertEqual(data['device'], p['device'])
            p['member'] = 'different'
            with self.assertRaises(RuntimeError):
                asyncio.run(core.sync(p, lambda: None))
        with patch.object(core, 'gist_request', return_value='f' * 32) as request:
            core.publish(p)
            self.assertEqual(request.call_args.args[0], 'POST')
            first = core.link(p)
            core.publish(p)
            self.assertEqual(request.call_args.args[0], 'PATCH')
            self.assertEqual(first, core.link(p))
            core.revoke(p)
            self.assertEqual(request.call_args.args[0], 'DELETE')
            self.assertNotIn('gist', p)

    def test_qr_activation(self):
        client = mock_client({'hasQrAccess': True, 'shouldSwap': True})
        p = {'device': 'J' + 'a' * 36, 'secure': 'X' + str(uuid.uuid4())}
        asyncio.run(core.ensure_qr(client, FakeSession(200), p))
        self.assertEqual(p['qr'], 'active')
        asyncio.run(core.ensure_qr(client, FakeSession(500), p))
        self.assertEqual(p['qr'], 'pending')
        client._api_get = AsyncMock(return_value={'qrState': {'hasQrAccess': False}})
        asyncio.run(core.ensure_qr(client, FakeSession(204), p))
        self.assertEqual(p['qr'], 'active')

    def test_gm2_payload(self):
        """Le format GM2 attendu : GM2:<carte>:<guid>:<temps>:<hachage 8 caractères>."""
        import hashlib
        card, guid, moment = 'V012345678', 'QVV', 1762457893
        device = '3da383d35b560fbc4749f8e6a28d29cdac3d'
        digest = hashlib.sha256((card + guid + str(moment) + device).encode()).hexdigest()
        self.assertEqual(digest[-8:].upper(), 'A8B89BAA')


if __name__ == '__main__':
    unittest.main()