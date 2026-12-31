import asyncio
import base64
import gc
import gzip
import json
import secrets
import tempfile
import threading
import tkinter as tk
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


class Window(unittest.TestCase):
    """L'interface réelle, avec des données fictives et sans rien enregistrer."""
    def setUp(self):
        self.root = tk.Tk()
        self.addCleanup(self.close_window)
        for target, name in ((core, 'save'), (core, 'private_browser'), (core, 'listen'), (core, 'unlisten'), (core, 'take_return')):
            p = patch.object(target, name)
            setattr(self, name, p.start())
            self.addCleanup(p.stop)

    def close_window(self):
        # Tk doit être libéré par le fil principal, jamais par un fil de travail encore actif.
        for thread in threading.enumerate():
            if thread is not threading.current_thread() and thread.daemon:
                thread.join(5)
        self.root.destroy()
        self.root = None
        gc.collect()

    def texts(self, widget):
        found = [widget.cget('text')] if isinstance(widget, (tk.Label, tk.Button)) else []
        return found + [t for child in widget.winfo_children() for t in self.texts(child)]

    def test_qr_status(self):
        data = dict(name='A', plan='', club='', visits=[], updated='2026-12-31T10:00:00', card='V0', device='J0')
        app = BasicEasy.App(self.root, [dict(label='Test', key='00' * 32, qr='pending', data=data)])
        self.assertNotIn('Prêt', self.texts(app.page))
        self.assertIn('Non confirmé par Basic-Fit', self.texts(app.page))
        app.current['qr'] = 'active'
        app.show()
        self.assertIn('Prêt', self.texts(app.page))
        self.root.update()
        self.assertGreaterEqual(app.page.winfo_height(), app.page.winfo_reqheight())

    def test_automatic_login(self):
        self.take_return.return_value = None
        app = BasicEasy.App(self.root, [])
        challenge = core.start_login()
        with patch.object(BasicEasy.simpledialog, 'askstring', return_value='Test'), \
                patch.object(core, 'start_login', return_value=challenge):
            app.add()
        browser = app.browser = Mock(**{'poll.return_value': None})
        with patch.object(app, 'run') as run:
            app.receive(core.REDIRECT_URI + '?code=abc&state=autre')
            run.assert_not_called()
            self.assertIsNotNone(app.receive)
            self.take_return.return_value = core.REDIRECT_URI + '?code=abc&state=' + challenge.state
            app.tick()
            run.assert_called_once_with('sync', ('abc', challenge.verifier))
        browser.terminate.assert_called_once()
        self.unlisten.assert_called()
        self.assertIsNone(app.receive)
        self.assertEqual([p['label'] for p in app.profiles], ['Test'])

    def test_friends_page_follows_the_list(self):
        data = dict(name='A', plan='', club='', visits=[], updated='2026-12-31T10:00:00', card='V0', device='J0')
        p = dict(label='Test', key='00' * 32, qr='active', data=data)
        app = BasicEasy.App(self.root, [p])

        async def fake(profile, persist, opened, stay, changed):
            profile.update(invite='https://member.basic-fit.com/friends/x', friends=[dict(id='1', name='Léa Test', link='')])
            changed()
            return True

        with patch.object(core, 'friends', fake):
            app.friends()
            app.events.get(timeout=5)()
            self.assertIn('Léa Test', self.texts(app.page))
            app.view = 'friends'
            app.events.get(timeout=5)()
        self.assertIsNone(app.watching)
        self.assertTrue(any('Liste d’amis à jour' in t for t in self.texts(app.page)))
        self.assertIn('Copier l’invitation', self.texts(app.page))

    def test_sync_survives_friends_failure(self):
        data = dict(name='A', plan='', club='', visits=[], updated='2026-12-31T10:00:00', card='V0', device='J0')
        p = dict(label='Test', key='00' * 32, qr='active', data=data, friends=[dict(id='1', name='Léa', link='')])
        app = BasicEasy.App(self.root, [p])
        with patch.object(core, 'sync', AsyncMock()), patch.object(core, 'friends', AsyncMock(side_effect=OSError)):
            app.run('sync')
            app.events.get(timeout=5)()
        self.assertFalse(app.busy)
        self.assertEqual(len(p['friends']), 1)
        self.assertTrue(any('sauf tes amis' in t for t in self.texts(app.page)))

    def test_friends_category(self):
        data = dict(name='A', plan='', club='', visits=[], updated='2026-12-31T10:00:00', card='V0', device='J0')
        p = dict(label='Test', key='00' * 32, qr='active', data=data, gist='a' * 32)
        app = BasicEasy.App(self.root, [p])

        async def fake(profile, persist):
            profile.update(invite='https://member.basic-fit.com/friends/x', friends=[
                dict(id='1', name='Léa Test', link='https://member.basic-fit.com/friends/v/1'), dict(id='2', name='Max', link='')])
            return True

        with patch.object(core, 'friends', fake), patch.object(core, 'publish') as publish:
            app.open_friends()  # premier passage : le lien est récupéré tout seul
            app.events.get(timeout=5)()
        publish.assert_not_called()
        texts = self.texts(app.page)
        self.assertEqual([texts.count(t) for t in ('Copier l’invitation', 'Copier son QR', 'Léa Test', 'Max')], [1, 1, 1, 1])
        self.root.update()
        self.assertGreaterEqual(app.page.winfo_height(), app.page.winfo_reqheight())
        app.select(p)
        self.assertNotIn('Copier l’invitation', self.texts(app.page))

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

    def test_cancelled_account_is_not_saved(self):
        app = BasicEasy.App(self.root, [])
        with patch.object(BasicEasy.simpledialog, 'askstring', return_value='Test'):
            app.add()
        app.cancel()
        self.assertEqual(app.profiles, [])
        self.assertIsNone(app.current)
        self.save.assert_not_called()


if __name__ == '__main__':
    unittest.main()
