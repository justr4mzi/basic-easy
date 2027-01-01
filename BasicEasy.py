"""Fenêtre Windows de Basic Easy. L'affichage est dans desktop/, la logique Basic-Fit dans core.py."""
import asyncio
import base64
import ctypes
import itertools
import json
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import webbrowser
from pathlib import Path

import core

NAME = 'Basic Easy'
HERE = Path(__file__).resolve().parent
LOCK = []  # verrou « une seule fenêtre »
ENGLISH = json.loads((HERE / 'desktop/english.json').read_text(encoding='utf-8'))
LINKS = {'member': 'https://my.basic-fit.com/', 'release': core.RELEASES}
BACK = {False: '#f1f1f0', True: '#0e0e0f'}  # fond de la fenêtre, identique à --back dans style.css


class Stop(Exception):
    """Message à montrer tel quel."""


def explain(err):
    from basicfit import BasicFitAuthError, BasicFitNetworkError
    if isinstance(err, BasicFitAuthError):
        return 'Ta session Basic-Fit a expiré. Reconnecte-toi dans Réglages.'
    if isinstance(err, (TimeoutError, BasicFitNetworkError)):
        return 'Basic-Fit ne répond pas. Vérifie ta connexion et réessaie.'
    if isinstance(err, FileNotFoundError):
        return 'Installe GitHub CLI pour garder ton téléphone à jour.' if 'GitHub' in str(err) else \
            'Edge ou Chrome est nécessaire pour te connecter.'
    if type(err) in (RuntimeError, Stop, core.GistGone):
        return str(err)
    return 'Ça n’a pas marché. Vérifie ta connexion et réessaie.'


def initials(name):
    words = name.split()
    return (words[0][:1] + (words[-1][:1] if len(words) > 1 else '')).upper() if words else '?'


class App:
    """État et actions, sans rien savoir de la fenêtre : `show` reçoit l'état, `read_friends` lit la page Amis."""

    def __init__(self, profiles, show=lambda state: None, read_friends=None, choices=None):
        self.profiles, self.show, self.read_friends = profiles, show, read_friends
        self.choices = choices or {}
        self.current = profiles[0] if profiles else None
        self.busy = ''          # texte de l'action en cours
        self.login = None       # connexion en attente
        self.managing = None    # fenêtre Amis officielle ouverte
        self.browser = None
        self.update = None      # version plus récente trouvée sur GitHub
        self.quit = lambda: None
        self.toast = None
        self.friends_state = {}  # par compte : (état, heure)
        self.work = threading.Lock()  # une seule action Basic-Fit à la fois : les jetons changent à chaque usage
        self.guard = threading.RLock()
        self.focus = lambda: None
        self.exit_code = 0

    # -- Langue

    def lang(self):
        return self.choices.get('lang') or core.windows_language()

    def t(self, text, *values):
        if self.lang() == 'en':
            text = ENGLISH.get(text, text)
        for number, value in enumerate(values):
            text = text.replace('{%d}' % number, str(value))
        return text

    # -- État envoyé à l'affichage

    def dark(self):
        return bool(self.choices.get('dark', core.windows_is_dark()))

    def state(self):
        p, login = self.current, self.login
        return {
            'version': core.VERSION, 'dark': self.dark(), 'lang': self.lang(), 'busy': self.t(self.busy),
            'update': self.update and {'version': self.update['version'], 'pre': self.update['pre']},
            'managing': bool(self.managing), 'toast': self.toast,
            'login': login and {'automatic': login['automatic'], 'app': 'BasicEasy.exe' if getattr(sys, 'frozen', False) else 'Python'},
            'accounts': [{'id': str(id(x)), 'name': x['label'], 'initials': initials(x['label']),
                          'plan': (x.get('data') or {}).get('plan', ''), 'added': x.get('added', ''), 'current': x is p} for x in self.profiles],
            'account': self.account(p) if p else None}

    def account(self, p):
        d = p.get('data')
        state, when = self.friends_state.get(id(p), ('', 0))
        view = {'id': str(id(p)), 'label': p['label'], 'connected': bool(p.get('tokens')), 'added': p.get('added', ''), 'ready': 'none', 'visits': []}
        if d:
            ready = bool(d.get('card') and d.get('device'))
            view.update(name=d['name'], plan=d['plan'], club=d['club'], card=d['card'][-4:], updated=d['updated'],
                        since=d.get('since', ''), visits=d['visits'], gist=bool(p.get('gist')),
                        pause=p.get('pause', 180),
                        ready={'active': 'ok', 'lost': 'lost'}.get(p.get('qr'), 'pending') if ready else 'none',
                        scan=self.scan(p) if ready else '')
        view['friends'] = {'state': state, 'at': when, 'invite': bool(p.get('invite')), 'list': [
            {'id': f['id'], 'name': f['name'], 'initials': initials(f['name']), 'qr': bool(f.get('link'))} for f in p.get('friends', [])]}
        return view

    def scan(self, p):
        """Le lien est chiffré avec un nombre aléatoire : on garde le même tant que rien ne change."""
        mark = p['key'], p.get('gist'), p['data']['updated'], p['data']['device'], p.get('added')
        if getattr(self, 'scanned', (None,))[0] != mark:
            self.scanned = mark, core.scan_link(p)
        return self.scanned[1]

    def push(self):
        self.show(self.state())

    def say(self, text, good=True):
        self.toast = {'text': self.t(text), 'good': good, 'id': secrets.token_hex(4)}
        self.push()

    # -- Actions demandées par l'affichage

    def run(self, action, value=None):
        """Point d'entrée unique de l'affichage."""
        names = ('ready', 'theme', 'lang', 'upgrade', 'select', 'add', 'reconnect', 'paste', 'cancel', 'sync', 'friends', 'manage', 'manage_end',
                 'copy_link', 'copy_invite', 'copy_friend', 'rename', 'added', 'remove', 'renew', 'publish', 'revoke', 'open')
        if action not in names:
            return
        try:
            getattr(self, 'do_' + action)(value)
        except Exception as err:
            self.say(explain(err), False)

    def free(self):
        if self.busy or self.login or self.managing:
            raise Stop('Ferme d’abord la fenêtre Basic-Fit.' if self.managing else 'Attends la fin de l’action en cours.')

    def need(self):
        if not self.current:
            raise Stop('Ajoute d’abord un compte.')
        return self.current

    def save(self):
        with self.guard:
            core.save(self.profiles)

    def do_ready(self, _):
        self.push()
        if self.current and self.current.get('data'):
            self.check_qr()
            self.do_friends('auto')

    def do_theme(self, dark):
        self.choices['dark'] = bool(dark)
        core.save_choices(self.choices)
        self.push()

    def do_lang(self, lang):
        self.choices['lang'] = 'en' if lang == 'en' else 'fr'
        core.save_choices(self.choices)
        self.push()

    def do_upgrade(self, _):
        """Remplace l'application par la nouvelle version, puis la rouvre."""
        info = self.update
        if not info:
            return
        if not getattr(sys, 'frozen', False) or not info['url'] or not info['digest']:
            return self.do_open('release')
        exe = Path(sys.executable)
        new = exe.with_name(exe.name + '.new')

        def action():
            try:
                asyncio.run(core.download_update(info, new))
                core.swap(exe, new)
            except PermissionError:
                self.do_open('release')
                raise Stop('Windows protège ce dossier. Télécharge la nouvelle version depuis la page ouverte.') from None

        def restart():
            unlock()
            # La nouvelle version doit déballer ses propres fichiers, pas reprendre ceux de l'ancienne.
            subprocess.Popen([str(exe)], env=dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT='1'), cwd=str(exe.parent))
            self.quit()
        self.job('Installation de la nouvelle version', action, restart)

    def do_select(self, ident):
        self.free()
        for p in self.profiles:
            if str(id(p)) == ident and p is not self.current:
                self.current = p
                self.push()
                if p.get('data'):
                    self.check_qr()
                    self.do_friends('auto')

    def do_open(self, name):
        webbrowser.open(LINKS[name])

    def do_copy_link(self, _):
        core.copy_text(core.link(self.need()))
        self.say('Lien copié. Ouvre-le sur ton téléphone, et garde-le pour toi.')

    def do_copy_invite(self, _):
        if not self.need().get('invite'):
            raise Stop('Ton lien d’invitation arrive, réessaie dans quelques secondes.')
        core.copy_text(self.t('Inscris-toi avec ce lien pour venir t’entraîner avec moi à Basic-Fit : {0}', self.current['invite']))
        self.say('Invitation copiée. Colle-la dans un message.')

    def do_copy_friend(self, ident):
        for f in self.need().get('friends', []):
            if f['id'] == ident and f.get('link'):
                core.copy_text(self.t('{0}, voici ton QR pour entrer avec moi à Basic-Fit : {1}', f['name'], f['link']))
                return self.say(self.t('QR de {0} copié. Envoie-le-lui.', f['name']))
        raise Stop('Le QR de cet ami n’est pas encore disponible.')

    def do_rename(self, name):
        name = ' '.join(str(name or '').split())[:20]
        p = self.need()
        if not name or name == p['label']:
            return
        if any(x is not p and x['label'].casefold() == name.casefold() for x in self.profiles):
            raise Stop('Un autre compte porte déjà ce nom.')
        p['label'] = name
        self.save()
        self.push()

    def do_added(self, day):
        """Change la date d'ajout, donc la fin des 4 semaines ; sans date, on repart d'aujourd'hui."""
        p, today = self.need(), core.date.today()
        try:
            chosen = core.date.fromisoformat(str(day)) if day else today
        except ValueError:
            raise Stop('Cette date n’est pas valable.') from None
        if chosen > today:
            raise Stop('Choisis aujourd’hui ou une date passée.')
        p['added'] = chosen.isoformat()
        self.save()
        self.push()

    def do_remove(self, _):
        self.free()
        p = self.need()
        if p.get('gist'):
            raise Stop('Coupe d’abord la mise à jour automatique du téléphone.')
        if not self.work.acquire(blocking=False):
            raise Stop('La liste d’amis se met à jour. Réessaie dans quelques secondes.')
        try:
            self.profiles[:] = [x for x in self.profiles if x is not p]
            self.save()
            self.friends_state.pop(id(p), None)  # Python peut redonner ce numéro au prochain compte ajouté
            self.current = self.profiles[0] if self.profiles else None
        finally:
            self.work.release()
        self.say(self.t('Compte {0} supprimé de ce PC.', p['label']))

    def job(self, text, action, after=lambda: None):
        """Lance une action longue ; `action` renvoie le message de fin."""
        self.free()
        self.busy = text
        self.push()

        def work():
            good, message = True, ''
            try:
                with self.work:
                    message = action()
            except core.GistGone as err:
                self.save()
                good, message = False, str(err)
            except Exception as err:
                good, message = False, explain(err)
            self.busy = ''
            if message:
                self.say(message, good)
            else:
                self.push()
            if good:
                after()
        threading.Thread(target=work, daemon=True).start()

    def do_sync(self, _):
        p = self.need()

        def action():
            asyncio.run(asyncio.wait_for(core.sync(p, self.save), timeout=80))
            if p.get('gist'):
                core.publish(p)
                self.save()
            return 'Tout est à jour.' if p.get('qr') == 'active' else 'Données à jour, mais Basic-Fit n’a pas confirmé ton QR.'
        self.job('Mise à jour', action, lambda: self.do_friends('auto'))

    def do_renew(self, _):
        p = self.need()

        def action():
            asyncio.run(asyncio.wait_for(core.renew(p, self.save), timeout=80))
            if p.get('gist'):
                core.publish(p)
                self.save()
            return 'Accès renouvelé. Scanne le nouveau code avec ton téléphone.'
        self.job('Renouvellement de ton accès', action)

    def do_publish(self, _):
        p = self.need()

        def action():
            core.publish(p)
            self.save()
            return 'C’est activé. Scanne le nouveau code une dernière fois avec ton téléphone.'
        self.job('Activation', action)

    def do_revoke(self, _):
        p = self.need()

        def action():
            core.revoke(p)
            self.save()
            return 'Mise à jour automatique coupée.'
        self.job('Désactivation', action)

    # -- Amis

    def do_friends(self, value=None):
        """Relit la liste en silence. 'auto' : seulement si la dernière lecture date un peu."""
        p, automatic = self.need(), value == 'auto'
        state, when = self.friends_state.get(id(p), ('', 0))
        if state == 'loading' or self.managing or self.login or not p.get('tokens') or not self.read_friends:
            return
        if automatic and time.time() - when < 45:
            return
        before = {f['id'] for f in p['friends']} if 'friends' in p else None
        self.friends_state[id(p)] = 'loading', when
        self.push()

        def work():
            from basicfit import BasicFitAuthError
            result = 'error'
            try:
                with self.work:
                    if any(x is p for x in self.profiles):
                        result = 'ok' if self.read_friends(p, self.save) else 'error'
            except BasicFitAuthError:
                result = 'expired'
            except Exception:
                pass
            self.friends_state[id(p)] = result, time.time()
            new = [f['name'] for f in p.get('friends', []) if before is not None and f['id'] not in before]
            if new and result == 'ok':
                self.say(self.t('{0} a rejoint ta liste d’amis.' if len(new) == 1 else '{0} ont rejoint ta liste d’amis.', ', '.join(new)))
            elif result != 'ok' and not automatic:
                self.say('Ta session Basic-Fit a expiré. Reconnecte-toi dans Réglages.' if result == 'expired'
                         else 'Liste d’amis indisponible. Réessaie dans un moment.', False)
            else:
                self.push()
        threading.Thread(target=work, daemon=True).start()

    def do_manage(self, _):
        """Ouvre la page Amis officielle ; la liste suit jusqu'à la fermeture de la fenêtre."""
        self.free()
        p, token = self.need(), object()
        self.managing = token
        self.push()

        def opened(process):
            if self.managing is token:
                self.browser = process
            else:
                process.terminate()

        def work():
            error = ''
            try:
                with self.work:
                    if self.managing is token:
                        asyncio.run(core.friends(p, self.save, opened, stay=True, changed=self.push))
                        self.friends_state[id(p)] = 'ok', time.time()
            except Exception as err:
                error = explain(err)
            if self.managing is token:
                self.managing = self.browser = None
            self.say(error, False) if error else self.push()
        threading.Thread(target=work, daemon=True).start()

    def do_manage_end(self, _=None):
        browser, self.managing, self.browser = self.browser, None, None
        if browser and browser.poll() is None:
            browser.terminate()
        self.push()

    # -- Connexion

    def do_add(self, _):
        self.start_login(None)

    def do_reconnect(self, _):
        self.start_login(self.need())

    def start_login(self, p):
        self.free()
        challenge = core.start_login()
        login = {'account': p, 'challenge': challenge, 'automatic': core.listen(), 'started': time.monotonic(), 'browser': None}
        self.login = login
        self.push()

        def opened(process):
            login['browser'] = process
            if self.login is not login:
                process.terminate()

        def open_window():
            try:
                core.private_browser(challenge.authorize_url, opened)
            except OSError as err:
                if self.login is login:
                    self.end_login()
                    self.say(explain(err), False)

        def wait():
            while self.login is login:
                address = core.take_return() if login['automatic'] else None
                if address:
                    self.receive(address, login)
                elif time.monotonic() - login['started'] > 600:
                    self.end_login()
                    self.say('La connexion a expiré. Recommence quand tu veux.', False)
                time.sleep(.1)
        threading.Thread(target=open_window, daemon=True).start()
        threading.Thread(target=wait, daemon=True).start()

    def end_login(self):
        login, self.login = self.login, None
        if login:
            core.unlisten()
            if login['browser'] and login['browser'].poll() is None:
                login['browser'].terminate()

    def do_cancel(self, _):
        self.end_login()
        self.push()

    def do_paste(self, address):
        if self.login:
            try:
                core.redirect_code(str(address), self.login['challenge'])
            except ValueError:
                raise Stop('Cette adresse n’est pas complète. Copie-la en entier.') from None
            self.receive(str(address), self.login)

    def receive(self, address, login):
        try:
            code = core.redirect_code(address, login['challenge'])
        except ValueError:
            return  # retour d'une autre connexion : on continue d'attendre
        with self.guard:
            if self.login is not login:
                return
            self.end_login()
        self.focus()
        known = login['account']
        p = known or {'label': self.t('Mon compte'), 'key': secrets.token_hex(32), 'added': core.date.today().isoformat()}

        def persist():
            """Un nouveau compte n'est gardé qu'une fois reconnu par Basic-Fit."""
            if p.get('member') and not any(x is p for x in self.profiles):
                self.profiles.append(p)
                self.current = p
            self.save()

        def action():
            taken = {x.get('member') for x in self.profiles if x is not p}
            asyncio.run(asyncio.wait_for(core.sync(p, persist, (code, login['challenge'].verifier), taken=taken), timeout=80))
            if not known:
                p['label'] = self.free_name(p['data']['name'] or self.t('Mon compte'))
                self.save()
            if p.get('gist'):
                core.publish(p)
                self.save()
            return 'Compte connecté.' if known else self.t('Bienvenue {0}, ton compte est prêt.', p['label'])
        self.job('Chargement de ton compte', action, lambda: self.do_friends('auto'))

    def free_name(self, name):
        used, base, count = {x['label'].casefold() for x in self.profiles}, name[:16].title(), 1
        name = base
        while name.casefold() in used:
            count += 1
            name = f'{base} {count}'
        return name

    def check_qr(self):
        """Vérifie en silence le QR et les nouveaux passages, sans rien changer chez Basic-Fit."""
        p = self.current
        if not p or not p.get('tokens') or not p.get('data'):
            return

        def work():
            try:
                with self.work:
                    if not any(x is p for x in self.profiles):
                        return
                    if asyncio.run(asyncio.wait_for(core.check_qr(p, self.save), timeout=25)) and p.get('gist'):
                        core.publish(p)  # le téléphone suit
                        self.save()
            except core.GistGone as err:
                self.save()
                return self.say(str(err), False)
            except Exception:
                return  # hors ligne ou session expirée : le dernier état connu reste affiché
            self.push()
        threading.Thread(target=work, daemon=True).start()

    def check_update(self):
        try:
            found = asyncio.run(core.newer_version())
        except Exception:
            return
        if found and found != self.update:
            self.update = found
            self.push()

    def close(self):
        """Renvoie False si la fenêtre doit rester ouverte."""
        if self.busy:
            self.say('Attends la fin de l’action en cours avant de fermer.', False)
            return False
        self.end_login()
        browser, self.managing = self.browser, None
        if browser and browser.poll() is None:
            browser.terminate()
        return True


def page():
    """Assemble l'affichage en un seul document : aucun serveur local, aucun fichier distant."""
    read = lambda name: (HERE / name).read_text(encoding='utf-8')
    font = base64.b64encode((HERE / 'desktop/archivo.woff2').read_bytes()).decode()
    return (read('desktop/window.html').replace('/*STYLE*/', read('desktop/style.css').replace('FONT', font))
            .replace('/*QR*/', read('qr.js')).replace('/*APP*/', read('desktop/window.js').replace('/*ENGLISH*/', read('desktop/english.json'))))


class HiddenPage:
    """Page Amis officielle chargée dans l'application, sans fenêtre visible."""

    def __init__(self, webview):
        self.webview, self.window = webview, None

    def wait(self, test, seconds):
        limit = time.monotonic() + seconds
        while time.monotonic() < limit:
            if test((self.window.get_current_url() or '').split('?')[0]):
                return True
            time.sleep(.2)
        return False

    async def fetch(self, path):
        mark = 'be' + secrets.token_hex(6)
        self.window.run_js(f"fetch({json.dumps(path)}).then(r=>r.ok?r.text():'').catch(()=>'').then(t=>{{window.{mark}=t}})")
        for _ in range(200):
            await asyncio.sleep(.1)
            text = self.window.run_js(f'window.{mark}===undefined?null:window.{mark}')
            if text is not None:
                return text
        return ''

    async def link(self, path):
        return core.invite_url(await self.fetch(path))

    async def read(self, profile, persist):
        url = await core.friends_url(profile, persist)
        self.window = self.webview.create_window('Basic Easy - amis', url=url, hidden=True, focus=False, width=520, height=760)
        try:
            if not self.wait(lambda at: at.endswith('/friends'), 25):
                return False
            await asyncio.sleep(1)
            address = core.FRIENDS_SITE + '/friends/fr-FR/manage'
            self.window.load_url(address)
            if not self.wait(lambda at: at.startswith(core.FRIENDS_SITE), 15):
                return False
            for _ in range(5):
                rows = core.read_friends(await self.fetch(address))
                if rows is not None:
                    await core.store_friends(profile, persist, self, rows, lambda: None, first=True)
                    return True
                await asyncio.sleep(1)
            return False
        finally:
            try:
                self.window.clear_cookies()  # aucun compte ne doit déborder sur un autre
            finally:
                self.window.destroy()


class Bridge:
    """Seul objet visible depuis l'affichage."""

    def __init__(self, app):
        self._app = app

    def run(self, action, value=None):
        self._app.run(action, value)


def paint_title(window, dark):
    """Barre de titre Windows de la même couleur que l'application (Windows 11)."""
    try:
        handle = ctypes.c_void_p(window.native.Handle.ToInt64())
        color = lambda text: int(text[5:7] + text[3:5] + text[1:3], 16)
        for option, value in ((20, int(dark)), (35, color(BACK[dark])), (36, color('#ededec' if dark else '#1a1a1a')),
                              (33, 2)):  # 33 : coins arrondis
            ctypes.windll.dwmapi.DwmSetWindowAttribute(handle, option, ctypes.byref(ctypes.c_int(value)), 4)
    except Exception:
        pass


def find_window():
    """Fenêtre de Basic Easy déjà ouverte : titre exact et type de fenêtre, car d'autres logiciels peuvent porter ce nom."""
    user32, found = ctypes.windll.user32, []

    def visit(handle, _):
        title, kind = ctypes.create_unicode_buffer(64), ctypes.create_unicode_buffer(64)
        user32.GetWindowTextW(ctypes.c_void_p(handle), title, 64)
        user32.GetClassNameW(ctypes.c_void_p(handle), kind, 64)
        if title.value == NAME and kind.value.startswith('WindowsForms'):
            found.append(handle)
        return True
    user32.EnumWindows(ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p)(visit), None)
    return found[0] if found else None


def bring_front(handle=None):
    handle = handle or find_window()
    if handle:
        ctypes.windll.user32.ShowWindow(ctypes.c_void_p(handle), 9)
        ctypes.windll.user32.SetForegroundWindow(ctypes.c_void_p(handle))


def unlock():
    if LOCK:
        ctypes.windll.kernel32.CloseHandle(ctypes.c_void_p(LOCK.pop()))


def alert(text):
    text = ENGLISH.get(text, text) if core.windows_language() == 'en' else text
    ctypes.windll.user32.MessageBoxW(None, text, NAME, 0x10)


def remove_old():
    """Efface l'ancienne version après une mise à jour, dès qu'elle a fini de se fermer."""
    if getattr(sys, 'frozen', False):
        old = Path(sys.executable + '.old')
        for _ in range(40):
            try:
                return old.unlink(missing_ok=True)
            except OSError:
                time.sleep(.5)


def main(profiles, script=None):
    import webview
    app = App(profiles, choices=core.load_choices())
    dark = app.dark()
    folder = tempfile.mkdtemp(prefix='BasicEasy-')
    height = max(620, min(800, webview.screens[0].height - 80))  # tient aussi sur un petit écran
    window = webview.create_window(NAME, html=page(), js_api=Bridge(app), width=1100, height=height, min_size=(900, 620),
                                   background_color=BACK[dark], text_select=False)
    painted, sending = [None], threading.Lock()

    def show(state):
        with sending:
            if painted[0] != state['dark']:
                painted[0] = state['dark']
                paint_title(window, state['dark'])
            window.run_js('receive(' + json.dumps(state) + ')')

    app.show = show
    app.read_friends = lambda p, persist: asyncio.run(asyncio.wait_for(HiddenPage(webview).read(p, persist), 70))
    app.focus = lambda: bring_front(window.native.Handle.ToInt64())
    app.quit = window.destroy
    window.events.before_show += lambda *_: paint_title(window, dark)
    window.events.closing += app.close

    def leave():
        for _ in range(100):  # le moteur d'affichage met un instant à rendre ses fichiers
            shutil.rmtree(folder, ignore_errors=True)
            if not os.path.exists(folder):
                break
            time.sleep(.1)
        os._exit(app.exit_code)  # une lecture d'amis en cours ne doit pas retenir l'application

    def closed():
        core.unlisten()
        unlock()  # l'application peut déjà être rouverte
        threading.Thread(target=leave, daemon=False).start()
    window.events.closed += closed

    def started():
        core.clean_temp()
        if script:
            script(app, window)
            return
        remove_old()
        for turn in itertools.count(1):
            if turn % 12 == 1:  # toutes les 3 heures
                app.check_update()
            time.sleep(15 * 60)
            app.check_qr()
    # Dossier à nous plutôt que celui de la bibliothèque, qui n'est jamais effacé.
    webview.start(started, gui='edgechromium', icon=str(HERE / 'app.ico'), private_mode=False, storage_path=folder)
    leave()


if __name__ == '__main__':
    if len(sys.argv) > 1 and sys.argv[1].startswith(core.REDIRECT_URI):
        core.deliver(sys.argv[1])  # lancé par le navigateur à la fin de la connexion
        sys.exit(0)
    os.environ.pop('__COMPAT_LAYER', None)  # ajoutée par Windows aux fichiers téléchargés ; elle gêne Edge
    if '--self-test' in sys.argv or '--test-amis' in sys.argv:  # avant le verrou : doit tourner même si l'application est ouverte
        def script(app, window):
            code = 1
            try:
                for _ in range(150):
                    if window.run_js("document.body.dataset.ready&&document.querySelector('#main h1')?'1':''") == '1':
                        break
                    time.sleep(.1)
                else:
                    raise TimeoutError('Affichage')
                if '--test-amis' in sys.argv:  # lecture réelle de la page Amis, sans rien enregistrer
                    p = next(p for p in core.load() if p.get('tokens'))
                    p.pop('invite', None)
                    assert app.read_friends(p, lambda: None) and p.get('invite')
                else:  # chaque écran s'affiche, avec un compte fictif jamais enregistré
                    assert core.start_login().authorize_url.startswith('https://login.basic-fit.com/')
                    for index, title in enumerate(('', 'Amis', 'Téléphone', 'Réglages')):
                        window.run_js(f"document.querySelectorAll('#nav button')[{index}].click()")
                        found = window.run_js("document.querySelector('#main h1').textContent")
                        assert found and title in found
                    assert window.run_js("document.fonts.check('14px Archivo')") is True
                code = 0
            finally:
                app.exit_code = code
                window.destroy()
        main([{'label': 'Essai', 'key': '00' * 32, 'qr': 'active', 'data': dict(
            name='Essai', plan='', club='', card='V000', device='J0', since='', visits=[], updated='2026-01-01T10:00:00+01:00')}], script)
        sys.exit(1)
    kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    LOCK.append(kernel32.CreateMutexW(None, False, 'Local\\BasicEasy-Profiles'))
    if ctypes.get_last_error() == 183:
        bring_front()
        sys.exit(0)
    if not core.has_webview():
        alert('Il manque « Microsoft Edge WebView2 » sur ce PC. Installe-le depuis le site de Microsoft, puis rouvre Basic Easy.')
        sys.exit(1)
    core.unlisten()  # reste éventuel d'une fermeture brutale
    try:
        saved = core.load()
        if core.date_accounts(saved):
            core.save(saved)
    except Exception:
        alert('Tes comptes sont illisibles. Les données existantes sont conservées.')
        sys.exit(1)
    main(saved)
