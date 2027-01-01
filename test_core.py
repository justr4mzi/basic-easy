import ast
import asyncio
import base64
import gzip
import hashlib
import json
import re
import secrets
import tempfile
import threading
import time
import unittest
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch, AsyncMock, Mock

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

import BasicEasy
import core
import version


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

    def test_friends_url(self):
        p = {'tokens': {'refresh_token': 'x'}}
        with patch.object(core.BasicFitClient, 'create', return_value=mock_client()):
            url = asyncio.run(core.friends_url(p, lambda: None))
        self.assertEqual(url, 'https://my.basic-fit.com/sso?token=tok&returl=%2Ffriends%3Fapp%3Dtrue')

    def test_gm2_payload(self):
        """Le format GM2 attendu : GM2:<carte>:<guid>:<temps>:<hachage 8 caractères>."""
        import hashlib
        card, guid, moment = 'V012345678', 'QVV', 1762457893
        device = '3da383d35b560fbc4749f8e6a28d29cdac3d'
        digest = hashlib.sha256((card + guid + str(moment) + device).encode()).hexdigest()
        self.assertEqual(digest[-8:].upper(), 'A8B89BAA')

    def test_cache_version(self):
        """Sans nouveau nom de cache, les téléphones gardent l'ancienne page."""
        self.assertEqual(version.current(), version.expected(), 'Lance « python version.py ».')

    def test_manifest(self):
        data = json.loads((version.ROOT / 'manifest.webmanifest').read_text(encoding='utf-8'))
        self.assertRegex(data['theme_color'], '^#[0-9a-f]{6}$')
        for icon in data['icons']:
            self.assertTrue((version.ROOT / icon['src']).is_file())

    def test_visit_without_time(self):
        row = core.visit_row(SimpleNamespace(date='2026-03-01', start_time='2026-03-01', club='Lyon'))
        self.assertEqual(row, ['2026-03-01', '', 'Lyon'])


def gh(*answers):
    """Simule GitHub CLI : une réponse (code, sortie, erreur) par appel."""
    return patch.object(core, 'run_gh', side_effect=[
        SimpleNamespace(returncode=c, stdout=o, stderr=e) for c, o, e in answers])


MISSING, FOUND = (1, b'', b'gh: Not Found (HTTP 404)'), (0, b'', b'')


class LoginReturn(unittest.TestCase):
    """Utilise une clé de registre et un dossier de test, jamais les vrais."""
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for name, value in (('ROOT', Path(tmp.name)), ('SCHEME_KEY', 'Software\\Classes\\basiceasy-test')):
            p = patch.object(core, name, value)
            p.start()
            self.addCleanup(p.stop)

    def test_registration(self):
        self.assertTrue(core.listen())
        self.assertEqual(core.scheme_owner(), core.SCHEME_NAME)
        core.unlisten()
        self.assertIsNone(core.scheme_owner())

    def test_other_application_is_kept(self):
        core.winreg.SetValue(core.winreg.HKEY_CURRENT_USER, core.SCHEME_KEY, core.winreg.REG_SZ, 'Autre')
        try:
            self.assertFalse(core.listen())
            core.unlisten()
            self.assertEqual(core.scheme_owner(), 'Autre')
        finally:
            core.winreg.DeleteKey(core.winreg.HKEY_CURRENT_USER, core.SCHEME_KEY)

    def test_delivery(self):
        core.deliver('adresse-secrete')
        self.assertNotIn(b'adresse-secrete', (core.ROOT / 'retour.dat').read_bytes())
        self.assertEqual(core.take_return(), 'adresse-secrete')
        self.assertIsNone(core.take_return())


class GistChecks(unittest.TestCase):
    def profile(self):
        return {'key': '11' * 32, 'gist': 'f' * 32, 'data': {'visits': []}}

    def test_deleted_gist_can_be_cut(self):
        p = self.profile()
        with gh(MISSING, MISSING):
            core.revoke(p)
        self.assertNotIn('gist', p)
        self.assertNotEqual(p['key'], '11' * 32)

    def test_deleted_gist_is_not_recreated(self):
        p = self.profile()
        with gh(MISSING, MISSING) as calls, self.assertRaises(core.GistGone):
            core.publish(p)
        self.assertEqual(calls.call_count, 2)
        self.assertIn('#s.', core.link(p))

    def test_gist_of_another_account_is_kept(self):
        for action in (core.revoke, core.publish):
            p = self.profile()
            with gh(MISSING, FOUND), self.assertRaises(RuntimeError) as error:
                action(p)
            self.assertNotIsInstance(error.exception, core.GistGone)
            self.assertEqual(p['gist'], 'f' * 32)

    def test_network_error_keeps_gist(self):
        p = self.profile()
        with gh((1, b'', b'error connecting')), self.assertRaises(RuntimeError):
            core.revoke(p)
        self.assertEqual(p['gist'], 'f' * 32)


class Renewal(unittest.TestCase):
    def renew(self, status):
        class Session(FakeSession):
            def __init__(self, **kwargs):
                super().__init__(status)

            async def __aenter__(self):
                return self

            async def __aexit__(self, *exc):
                return False
        p = dict(key='11' * 32, tokens={'refresh_token': 'x'}, qr='active',
                 device='J' + 'a' * 36, secure='X' + str(uuid.uuid4()))
        client = mock_client({'hasQrAccess': True, 'shouldSwap': False})
        with patch.object(core.BasicFitClient, 'create', return_value=client), \
                patch.object(core.aiohttp, 'ClientSession', Session):
            try:
                asyncio.run(core.renew(p, lambda: None))
            except RuntimeError:
                pass
        return p

    def test_success(self):
        p = self.renew(200)
        self.assertNotEqual(p['device'], 'J' + 'a' * 36)
        self.assertNotEqual(p['key'], '11' * 32)
        self.assertEqual(p['data']['device'], p['device'])

    def test_refused_keeps_old_device(self):
        p = self.renew(500)
        self.assertEqual(p['device'], 'J' + 'a' * 36)
        self.assertEqual(p['key'], '11' * 32)
        self.assertEqual(p['data']['device'], p['device'])


class FakeSocket:
    """Imite la fenêtre privée : une page Amis intégrée et ses deux adresses de liens."""
    def __init__(self, friends):
        self.queue, self.friends = asyncio.Queue(), friends

    def __aiter__(self):
        return self

    async def __anext__(self):
        return SimpleNamespace(data=json.dumps(await self.queue.get()))

    async def send_json(self, message):
        value, params = None, message['params']
        if message['method'] == 'Page.navigate':
            for number, origin in ((1, 'https://my.basic-fit.com'), (2, core.FRIENDS_SITE)):
                await self.queue.put({'method': 'Runtime.executionContextCreated', 'params': {
                    'context': {'id': number, 'origin': origin, 'auxData': {'isDefault': True}}}})
        elif message['method'] == 'Runtime.evaluate':
            assert params['contextId'] == 2
            if 'location.href' in params['expression']:
                value = friends_html(self.friends)
            elif 'link/member' in params['expression']:
                value = '{"url":"https://member.basic-fit.com/friends/fr-FR/register/ABCD1234"}'
            else:
                value = '{"url":"https://exemple.fr/piege"}' if '/b%2F2/' in params['expression'] else '{"url":"https://member.basic-fit.com/friends/v/1"}'
        await self.queue.put({'id': message['id'], 'result': {'result': {'value': value}}})


def friends_html(friends):
    text = '7:["$","$L1",null,{"initialFriends":' + json.dumps(friends) + ',"quota":{"maxVisits":-1}}]'
    half = len(text) // 2
    return ''.join(f'<script>self.__next_f.push({json.dumps([1, part])})</script>' for part in (text[:half], text[half:]))


class Friends(unittest.TestCase):
    def test_read_friends(self):
        self.assertEqual(core.read_friends(friends_html([])), [])
        self.assertEqual(core.read_friends(friends_html([{'id': 1, 'name': 'LÉA TEST', 'email': 'x'}, {'id': 2}, 'x'])),
                         [{'id': '1', 'name': 'Léa Test'}])
        for page in ('', '<html>Accès refusé</html>', '<script>self.__next_f.push([1,"{\\"initialFriends\\":oups"])</script>'):
            self.assertIsNone(core.read_friends(page))

    def test_friends_are_stored(self):
        socket, process = FakeSocket([{'id': 'a1', 'name': 'léa test'}, {'id': 'b/2', 'name': 'max'}]), Mock(**{'poll.return_value': None})
        profile, saved = {'data': {}}, Mock()

        class Session:
            async def __aenter__(self): return self
            async def __aexit__(self, *a): pass
            def ws_connect(self, *a, **k):
                context = AsyncMock()
                context.__aenter__.return_value = socket
                return context

        with patch.object(core, 'friends_url', AsyncMock(return_value='https://my.basic-fit.com/sso?token=secret')), \
                patch.object(core, 'start_browser', return_value=process) as start, \
                patch.object(core, 'debug_page', AsyncMock(return_value='ws')), \
                patch.object(core.aiohttp, 'ClientSession', Session):
            self.assertTrue(asyncio.run(core.friends(profile, saved)))
        self.assertNotIn('secret', str(start.call_args))  # le jeton ne passe pas par la ligne de commande
        process.terminate.assert_called_once()
        self.assertEqual(profile['friends'], [
            {'id': 'a1', 'name': 'Léa Test', 'link': 'https://member.basic-fit.com/friends/v/1'},
            {'id': 'b/2', 'name': 'Max', 'link': ''}])
        self.assertTrue(profile['invite'].endswith('/register/ABCD1234'))
        self.assertEqual(profile['data'], {})
        saved.assert_called_once()


def account(label='Test', **more):
    data = dict(name=label, plan='Ultimate', club='Lyon', visits=[], updated='2026-12-31T10:00:00+01:00', card='V012345', device='J0')
    return dict(label=label, key='00' * 32, qr='active', data=data, tokens={'refresh_token': 'secret'}, member=label, **more)


CHECK_QR = core.check_qr  # la vraie fonction : les tests de la fenêtre la remplacent


def settle():
    """Attend toutes les actions de fond, y compris celles qu'elles lancent."""
    end = time.monotonic() + 8
    while time.monotonic() < end:
        running = [x for x in threading.enumerate() if x is not threading.current_thread() and x.daemon]
        if not running:
            return
        running[0].join(.2)


class Window(unittest.TestCase):
    """Les actions de l'application, avec des données fictives et sans rien enregistrer."""
    def setUp(self):
        for name in ('save', 'save_choices', 'private_browser', 'listen', 'unlisten', 'take_return', 'copy_text'):
            p = patch.object(core, name)
            setattr(self, name, p.start())
            self.addCleanup(p.stop)
        self.take_return.return_value = None
        self.states = []
        self.check_qr = AsyncMock(return_value=False)  # jamais de vraie connexion pendant les tests
        p = patch.object(core, 'check_qr', self.check_qr)
        p.start()
        self.addCleanup(p.stop)

    def app(self, *profiles, read=None, lang=True):
        return BasicEasy.App(list(profiles), self.states.append, read or Mock(return_value=True), {'dark': False, 'lang': 'fr'} if lang else {'dark': False})

    def toast(self):
        return self.states[-1]['toast']['text']

    def test_state_has_no_secret(self):
        app = self.app(account(invite='https://member.basic-fit.com/friends/x', friends=[dict(id='1', name='Léa Test', link='https://member.basic-fit.com/friends/v/1')]))
        text = json.dumps(app.state())
        for secret in ('secret', 'V012345', 'friends/x', 'friends/v/1'):
            self.assertNotIn(secret, text)
        self.assertEqual(app.state()['account']['friends']['list'], [{'id': '1', 'name': 'Léa Test', 'initials': 'LT', 'qr': True}])

    def test_qr_status(self):
        app = self.app(account())
        self.assertEqual(app.state()['account']['ready'], 'ok')
        app.current['qr'] = 'pending'
        self.assertEqual(app.state()['account']['ready'], 'pending')
        app.current['data']['card'] = ''
        self.assertEqual((app.state()['account']['ready'], app.state()['account']['scan']), ('none', ''))

    def test_removed_account_leaves_nothing_to_the_next(self):
        first, second = account(label='Un'), account(label='Deux')
        app = self.app(first, second)
        app.friends_state[id(first)] = 'expired', 1
        app.run('remove')
        self.assertEqual([p['label'] for p in app.profiles], ['Deux'])
        self.assertNotIn(id(first), app.friends_state)
        self.assertIs(app.current, second)

    def test_scan_link(self):
        p = account()
        p['data']['visits'] = [[f'20{y}-{m:02}-{d:02}', f'1{d % 10}:{m + 20}', f'Club {d * m * y}'] for y in (24, 25, 26) for m in range(1, 13) for d in range(1, 28)]
        url = core.scan_link(p)
        self.assertLessEqual(len(url), 1000)
        raw = url.split('.')[-1]
        raw = base64.urlsafe_b64decode(raw + '=' * (-len(raw) % 4))
        read = json.loads(gzip.decompress(AESGCM(bytes.fromhex(p['key'])).decrypt(raw[:12], raw[12:], None)))
        self.assertEqual((read['card'], read['device']), ('V012345', 'J0'))
        self.assertGreater(len(p['data']['visits']), len(read['visits']))
        app = self.app(p)
        self.assertEqual(app.state()['account']['scan'], app.state()['account']['scan'])  # le code ne clignote pas

    def test_unknown_action_is_ignored(self):
        app = self.app(account())
        for name in ('save', 'job', 'close', '__init__', 'do_remove'):
            app.run(name)
        self.assertEqual((len(app.profiles), self.states), (1, []))

    def test_automatic_login(self):
        app, challenge = self.app(), core.start_login()
        with patch.object(core, 'start_login', return_value=challenge):
            app.run('add')
        browser = app.login['browser'] = Mock(**{'poll.return_value': None})
        app.receive(core.REDIRECT_URI + '?code=abc&state=autre', app.login)
        self.assertIsNotNone(app.login)

        async def sync(p, persist, grant=None, force=False, taken=()):
            self.assertEqual(grant, ('abc', challenge.verifier))
            persist()
            self.assertEqual(app.profiles, [])  # pas encore reconnu par Basic-Fit
            p.update(member='1', **{k: account('CAMILLE')[k] for k in ('data', 'tokens', 'qr')})
            persist()

        with patch.object(core, 'sync', sync):
            self.take_return.return_value = core.REDIRECT_URI + '?code=abc&state=' + challenge.state
            settle()
        browser.terminate.assert_called_once()
        self.unlisten.assert_called()
        self.assertIsNone(app.login)
        self.assertEqual([p['label'] for p in app.profiles], ['Camille'])
        self.assertIs(app.current, app.profiles[0])

    def test_cancelled_or_failed_login_saves_nothing(self):
        app = self.app()
        app.run('add')
        app.run('paste', 'n’importe quoi')
        self.assertIn('pas complète', self.toast())
        app.run('cancel')
        self.assertEqual((app.profiles, app.login), ([], None))
        challenge = core.start_login()
        with patch.object(core, 'start_login', return_value=challenge), patch.object(core, 'sync', AsyncMock(side_effect=OSError)):
            app.run('add')
            app.run('paste', core.REDIRECT_URI + '?code=abc&state=' + challenge.state)
            settle()
        self.assertEqual((app.profiles, app.busy), ([], ''))
        self.save.assert_not_called()

    def test_same_account_is_refused_before_activation(self):
        client = Mock(get_member=AsyncMock(return_value=SimpleNamespace(membership_number='7')))
        client.tokens.to_dict.return_value = {}
        p = {'tokens': {}}
        with patch.object(core.TokenSet, 'from_dict'), patch.object(core.BasicFitClient, 'create', return_value=client), \
                patch.object(core, 'ensure_qr', AsyncMock()) as activate:
            with self.assertRaisesRegex(RuntimeError, 'déjà dans'):
                asyncio.run(core.sync(p, Mock(), taken={'7'}))
        activate.assert_not_called()
        self.assertNotIn('member', p)

    def test_friends_refresh_alone(self):
        def read(p, persist):
            p.update(invite='https://member.basic-fit.com/friends/x', friends=[dict(id='1', name='Léa Test', link='')] + p.get('friends', []))
            return True
        reader = Mock(side_effect=read)
        app = self.app(account(gist='a' * 32, friends=[dict(id='0', name='Max', link='')]), read=reader)
        with patch.object(core, 'publish') as publish:
            app.run('ready')
            settle()
            app.run('friends', 'auto')  # vient d'être lue
            settle()
        reader.assert_called_once()
        publish.assert_not_called()
        self.assertIn('Léa Test a rejoint', self.toast())
        self.assertEqual(self.states[-1]['account']['friends']['state'], 'ok')
        app.run('copy_invite')
        self.assertIn('https://member.basic-fit.com/friends/x', self.copy_text.call_args.args[0])

    def test_friends_failure_keeps_the_list(self):
        app = self.app(account(friends=[dict(id='1', name='Léa', link='')]), read=Mock(side_effect=OSError))
        with patch.object(core, 'sync', AsyncMock()):
            app.run('sync')
            settle()
        self.assertEqual((app.busy, len(app.current['friends'])), ('', 1))
        self.assertEqual(self.toast(), 'Tout est à jour.')
        self.assertEqual(self.states[-1]['account']['friends']['state'], 'error')

    def test_manage_follows_the_list(self):
        app = self.app(account())

        async def fake(profile, persist, opened, stay, changed):
            profile['friends'] = [dict(id='1', name='Léa Test', link='')]
            changed()
            return True

        with patch.object(core, 'friends', fake):
            app.run('manage')
            settle()
        self.assertIsNone(app.managing)
        self.assertTrue(any(s['managing'] and s['account']['friends']['list'] for s in self.states))

    def test_one_action_at_a_time(self):
        app = self.app(account(), account('Autre'))
        app.busy = 'Mise à jour'
        for action in ('sync', 'renew', 'remove', 'add', 'manage'):
            app.run(action)
            self.assertIn('Attends la fin', self.toast())
        self.assertFalse(app.close())
        self.assertEqual(len(app.profiles), 2)

    def test_accounts(self):
        app = self.app(account(), account('Autre', gist='a' * 32))
        app.run('select', app.state()['accounts'][1]['id'])
        settle()
        self.assertEqual(app.current['label'], 'Autre')
        app.run('rename', '  test ')
        self.assertIn('porte déjà ce nom', self.toast())
        app.run('rename', ' Salle   du soir ')
        self.assertEqual(app.current['label'], 'Salle du soir')
        app.run('remove')
        self.assertIn('Coupe d’abord', self.toast())
        app.current.pop('gist')
        app.run('remove')
        self.assertEqual([p['label'] for p in app.profiles], ['Test'])
        self.assertEqual(app.free_name('TEST'), 'Test 2')

    def test_four_weeks(self):
        today = core.date.today().isoformat()
        old, dated = account(), account('Autre', added='2026-01-02')
        self.assertTrue(core.date_accounts([old, dated]))
        self.assertEqual((old['added'], dated['added']), (today, '2026-01-02'))
        self.assertFalse(core.date_accounts([old, dated]))
        app = self.app(dated)
        self.assertEqual(app.state()['account']['added'], '2026-01-02')
        before = app.state()['account']['scan']
        app.run('added', '2026-02-03')
        self.assertEqual(app.current['added'], '2026-02-03')
        self.assertNotEqual(app.state()['account']['scan'], before)  # le téléphone reçoit la nouvelle date
        for wrong in ('n’importe quoi', '2999-01-01'):
            app.run('added', wrong)
            self.assertEqual(app.current['added'], '2026-02-03')
        app.run('added')
        self.assertEqual(app.current['added'], today)

    def test_link_carries_the_date(self):
        p = account(added='2026-01-02')
        raw = core.scan_link(p).split('.')[-1]
        raw = base64.urlsafe_b64decode(raw + '=' * (-len(raw) % 4))
        read = json.loads(gzip.decompress(AESGCM(bytes.fromhex(p['key'])).decrypt(raw[:12], raw[12:], None)))
        self.assertEqual(read['added'], '2026-01-02')

    def test_theme_is_remembered(self):
        app = self.app()
        app.run('theme', True)
        self.save_choices.assert_called_once_with({'dark': True, 'lang': 'fr'})
        self.assertTrue(self.states[-1]['dark'])

    def test_page_is_self_contained(self):
        page = BasicEasy.page()
        for mark in ('/*STYLE*/', '/*QR*/', '/*APP*/', '/*ENGLISH*/', 'base64,FONT', 'base64,ICON', '<script src', '<link'):
            self.assertNotIn(mark, page)
        self.assertLess(len(page.encode('utf-16-le')), 2_000_000)  # limite de la fenêtre Windows

    def web(self, **answer):
        """Remplace le réseau par une seule réponse."""
        class Session:
            def __init__(self, **k): pass
            async def __aenter__(self): return self
            async def __aexit__(self, *a): pass
            def get(self, url):
                context = AsyncMock()
                context.__aenter__.return_value = Mock(status=200, **answer)
                return context
        return patch.object(core.aiohttp, 'ClientSession', Session)

    def test_newer_version(self):
        def answer(*rows):
            data = [{'tag_name': tag, 'prerelease': pre, 'draft': draft, 'assets': [{'name': 'BasicEasy.exe', 'browser_download_url': tag, 'digest': 'sha256:0'}]}
                    for tag, pre, draft in rows]
            with self.web(json=AsyncMock(return_value=data)), patch.object(core, 'VERSION', '0.9.0'):
                return asyncio.run(core.newer_version())
        found = answer(('v0.9.0', False, False), ('v0.10.0', True, False), ('v0.9.5', False, False), ('v2.0.0', False, True), ('essai', False, False))
        self.assertEqual((found['version'], found['pre'], found['url']), ('0.10.0', True, 'v0.10.0'))
        self.assertFalse(answer(('v1.0.0', False, False))['pre'])
        self.assertIsNone(answer(('v0.9.0', False, False), ('v0.8.9', True, False)))

    def test_update_is_verified_then_swapped(self):
        async def parts(size):
            yield b'nouvelle '
            yield b'version'
        content, good = SimpleNamespace(iter_chunked=parts), 'sha256:' + hashlib.sha256(b'nouvelle version').hexdigest()
        with tempfile.TemporaryDirectory() as folder, self.web(content=content):
            exe, new = Path(folder) / 'BasicEasy (1).exe', Path(folder) / 'nouveau'
            exe.write_bytes(b'ancienne')
            url = core.RELEASES + '/download/v9.0.0/BasicEasy.exe'
            for bad in ({'url': url, 'digest': 'sha256:' + '0' * 64}, {'url': 'https://exemple.fr/BasicEasy.exe', 'digest': good}, {'url': url, 'digest': ''}):
                with self.assertRaises(RuntimeError):
                    asyncio.run(core.download_update(bad, new))
                self.assertFalse(new.exists())
            asyncio.run(core.download_update({'url': url, 'digest': good}, new))
            core.swap(exe, new)
            self.assertEqual(exe.read_bytes(), b'nouvelle version')
            with self.assertRaises(OSError):  # fichier absent : l'ancienne version reste en place
                core.swap(exe, new)
            self.assertEqual(exe.read_bytes(), b'nouvelle version')

    def test_qr_check_never_activates(self):
        """La vérification lit l'état du QR ; elle ne doit jamais activer un appareil."""
        for state, before, after in (({'hasQrAccess': True, 'shouldSwap': False}, 'pending', 'active'), ({'hasQrAccess': True, 'shouldSwap': True}, 'active', 'lost'),
                                     ({'hasQrAccess': False, 'shouldSwap': False}, 'active', 'lost'), (None, 'active', 'active')):
            p = dict(account(), qr=before, tokens={})
            client = Mock(_api_get=AsyncMock(return_value={'qrState': state, 'member': {'restrictedEntryTime': 120}}), get_visits=AsyncMock(return_value=[]))
            with patch.object(core.TokenSet, 'from_dict'), patch.object(core.BasicFitClient, 'create', return_value=client), \
                    patch.object(core.aiohttp.ClientSession, 'post') as post, patch.object(core, 'ensure_qr') as ensure:
                asyncio.run(CHECK_QR(p, lambda: None))
            self.assertEqual((p['qr'], p.get('pause')), (after, 120 if state else None))
            client._api_get.assert_awaited_once_with('/member/info')
            post.assert_not_called()
            ensure.assert_not_called()

    def test_new_visit_arrives_alone(self):
        p = account()
        p['data']['visits'] = [['2026-12-30', '18:00', 'Lyon']]
        found = [SimpleNamespace(start_time=t, date=t[:10], club='Lyon') for t in ('2026-12-31T09:30:00', '2026-12-30T18:00:00')]
        client = Mock(_api_get=AsyncMock(return_value={'qrState': {'hasQrAccess': True, 'shouldSwap': False}}), get_visits=AsyncMock(return_value=found))
        with patch.object(core.TokenSet, 'from_dict'), patch.object(core.BasicFitClient, 'create', return_value=client):
            self.assertIs(asyncio.run(CHECK_QR(p, lambda: None)), True)
            self.assertEqual(p['data']['visits'], [['2026-12-31', '09:30', 'Lyon'], ['2026-12-30', '18:00', 'Lyon']])
            self.assertIs(asyncio.run(CHECK_QR(p, lambda: None)), False)  # déjà connu : rien ne change
        app = self.app(dict(p, gist='a' * 32))
        for new, count in ((False, 0), (True, 1)):  # le téléphone n'est mis à jour que s'il y a du nouveau
            self.check_qr.return_value = new
            with patch.object(core, 'publish') as publish:
                app.check_qr()
                settle()
            self.assertEqual(publish.call_count, count)

    def test_lost_qr_is_shown(self):
        app = self.app(dict(account(), qr='lost'))
        app.run('ready')
        settle()
        self.check_qr.assert_awaited_once()  # vérifié à l'ouverture
        app.run('rename', '')
        self.assertEqual(app.state()['account']['ready'], 'lost')
        self.assertEqual(app.state()['account']['pause'], 180)

    def test_language(self):
        app = self.app(account(), lang=False)
        with patch.object(core, 'windows_language', return_value='en'):
            app.run('rename', '')
            app.run('copy_invite')
            self.assertEqual((app.state()['lang'], self.toast()), ('en', 'Your invitation link is on its way, try again in a few seconds.'))
            app.run('lang', 'fr')  # le choix fait à la main l'emporte
            self.assertEqual(app.state()['lang'], 'fr')

    def test_everything_is_translated(self):
        """Tout texte montré doit avoir sa traduction dans english.json."""
        script = (version.ROOT / 'desktop/window.js').read_text(encoding='utf-8')
        script = re.sub(r'^\s*//.*$|\s// .*$', '', script, flags=re.M)
        texts = {x for x in re.findall(r"'([^'\\\n]*)'", script) if re.search('[à-ÿÀ-Ý’«]|^[A-Z][a-z]+( |$)', x)} - {'Enter', 'Escape', 'Français', 'English', 'Version '}
        self.assertGreater(len(texts), 100)
        for name in ('BasicEasy.py', 'core.py'):
            tree = ast.parse((version.ROOT / name).read_text(encoding='utf-8'))
            for node in ast.walk(tree):
                called = isinstance(node, ast.Call) and (getattr(node.func, 'id', '') or getattr(node.func, 'attr', ''))
                shown = node.args[:1] if called in ('Stop', 'RuntimeError', 'GistGone', 't', 'say', 'job', 'alert') else []
                if isinstance(node, ast.FunctionDef) and node.name in ('explain', 'action'):
                    shown = [x.value for x in ast.walk(node) if isinstance(x, ast.Return) and x.value]
                for part in shown:
                    parts = [part.body, part.orelse] if isinstance(part, ast.IfExp) else [part]
                    parts = [y for x in parts for y in ([x.body, x.orelse] if isinstance(x, ast.IfExp) else [x])]
                    texts |= {x.value for x in parts if isinstance(x, ast.Constant) and isinstance(x.value, str)}
        self.assertEqual({x for x in texts if x and x not in BasicEasy.ENGLISH}, set())
        for french, english in BasicEasy.ENGLISH.items():
            self.assertEqual(sorted(re.findall(r'{\d}', french)), sorted(re.findall(r'{\d}', english)), french)

    def test_friends_stay_out_of_the_link(self):
        p = dict(key='11' * 32, data=dict(card='V0', invite='secret', friends=[dict(name='Léa')]))
        raw = base64.urlsafe_b64decode(core.bundle(p) + '==')
        clear = json.loads(gzip.decompress(AESGCM(bytes.fromhex(p['key'])).decrypt(raw[:12], raw[12:], None)))
        self.assertEqual(clear, {'card': 'V0'})

    def test_browser_is_followed(self):
        with patch.dict(core.os.environ, {'__COMPAT_LAYER': 'DetectorsAppHealth'}), \
                patch.object(core, 'find_browser', return_value=('edge', '--inprivate')), \
                patch.object(core.subprocess, 'Popen') as popen:
            core.start_browser('dossier', 'about:blank')
        self.assertNotIn('__COMPAT_LAYER', popen.call_args.kwargs['env'])  # sinon Edge se relance et on le perd
        self.assertIn('--edge-skip-compat-layer-relaunch', popen.call_args.args[0])
        with tempfile.TemporaryDirectory() as folder:
            gone = Mock(**{'poll.return_value': 0})
            self.assertFalse(core.browser_open(gone, folder))
            (Path(folder) / 'lockfile').touch()
            self.assertTrue(core.browser_open(gone, folder))

    def test_private_folder_is_removed(self):
        with core.private_folder() as folder:
            held = open(Path(folder) / 'verrou', 'w')
            threading.Timer(.6, held.close).start()  # le navigateur garde un fichier ouvert un instant
        self.assertFalse(Path(folder).exists())


if __name__ == '__main__':
    unittest.main()
