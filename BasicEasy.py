import asyncio
import ctypes
import os
import queue
import secrets
import sys
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, simpledialog, ttk

from basicfit import BasicFitAuthError, BasicFitNetworkError
import core

INK, MUTE, LINE = '#1c211f', '#66706b', '#dfe3e0'
PAPER, SIDE, PICKED = '#ffffff', '#f4f5f4', '#e4e9e6'
GREEN, GREEN_DARK, WARN, RED = '#1b5545', '#123d32', '#a45b00', '#a5372c'
NAME = 'Basic Easy'


def label(parent, text, size=10, color=INK, bold=False, **kw):
    return tk.Label(parent, text=text, bg=parent['bg'], fg=color, justify='left', anchor='w', padx=0,
                    font=('Segoe UI', size, 'bold' if bold else 'normal'), **kw)


def button(parent, text, action, kind='plain'):
    """kind : main (action principale), plain (bordure) ou text (simple texte)."""
    bg, fg, hover, border = {
        'main': (GREEN, 'white', GREEN_DARK, GREEN),
        'plain': (PAPER, INK, SIDE, '#c9cfcb'),
        'text': (parent['bg'], GREEN, PICKED, parent['bg']),
        'danger': (parent['bg'], RED, '#f8eae8', parent['bg'])}[kind]
    frame = tk.Frame(parent, bg=border, padx=1, pady=1)
    inner = tk.Button(frame, text=text, command=action, bg=bg, fg=fg, bd=0, padx=2 if kind in ('text', 'danger') else 12, pady=5, relief='flat',
                      activebackground=hover, activeforeground=fg, cursor='hand2', font=('Segoe UI', 10))
    inner.pack(fill='both', expand=True)
    inner.bind('<Enter>', lambda e: inner.config(bg=hover))
    inner.bind('<Leave>', lambda e: inner.config(bg=bg))
    inner.bind('<FocusIn>', lambda e: frame.config(bg=INK))
    inner.bind('<FocusOut>', lambda e: frame.config(bg=border))
    frame.set_text = lambda value: inner.config(text=value)
    return frame


class App:
    def __init__(self, root, profiles):
        self.root, self.profiles = root, profiles
        self.current = profiles[0] if profiles else None
        self.busy = False
        self.receive = self.browser = self.collect = None  # connexion ou page Amis en cours
        self.events = queue.Queue()
        root.title(f'{NAME} {core.VERSION}')
        root.configure(bg=PAPER)
        root.iconbitmap(str(Path(__file__).with_name('app.ico')))
        # Les textes suivent l'échelle de Windows (125 %, 150 %…) : la fenêtre aussi.
        self.scale = max(1, float(root.tk.call('tk', 'scaling')) * 72 / 96)
        self.fit(860, 590)
        self.side = tk.Frame(root, bg=SIDE, width=int(210 * self.scale))
        self.side.pack(side='left', fill='y')
        self.side.pack_propagate(False)
        tk.Frame(root, bg=LINE, width=1).pack(side='left', fill='y')
        self.page = tk.Frame(root, bg=PAPER)
        self.page.pack(fill='both', expand=True, padx=32, pady=24)
        root.protocol('WM_DELETE_WINDOW', self.close)
        self.show()
        self.tick()

    def fit(self, width, height):
        """Donne au moins cette taille à la fenêtre, sans dépasser l'écran."""
        width = min(int(width * self.scale), self.root.winfo_screenwidth() - 40)
        height = min(int(height * self.scale), self.root.winfo_screenheight() - 90)
        self.root.minsize(width, height)
        if self.root.winfo_width() < width or self.root.winfo_height() < height:
            self.root.geometry(f'{max(width, self.root.winfo_width())}x{max(height, self.root.winfo_height())}')

    def fit_page(self):
        """Agrandit la fenêtre si la page affichée est plus haute qu'elle."""
        self.root.update_idletasks()
        self.fit(max(860, (self.page.winfo_reqwidth() + self.side.winfo_reqwidth() + 66) / self.scale),
                 max(590, (self.page.winfo_reqheight() + 48) / self.scale))

    def close(self):
        if self.busy:
            messagebox.showinfo(NAME, 'Attends la fin de la mise à jour.')
        else:
            self.end_login()
            self.root.destroy()

    def tick(self):
        try:
            while not self.events.empty():
                self.events.get()()
            address = core.take_return() if self.receive else None
            if address:
                self.receive(address)
            if self.collect:
                self.collect()
        finally:  # une erreur ne doit pas figer l'interface
            self.root.after(100, self.tick)

    def end_login(self):
        """Arrête d'attendre le retour et ferme la fenêtre privée ouverte par l'application."""
        if self.receive:
            core.unlisten()
        browser, self.receive, self.browser, self.collect = self.browser, None, None, None
        if browser and browser.poll() is None:
            browser.terminate()

    def save(self):
        core.save(self.profiles)

    def select(self, p):
        if not self.busy:
            self.current = p
            self.show()

    def add(self):
        if self.busy:
            return
        name = simpledialog.askstring('Ajouter un compte', 'Nom du profil sur ce PC', parent=self.root)
        if not name or not name.strip():
            return
        name = name.strip()[:20]
        if any(p['label'].casefold() == name.casefold() for p in self.profiles):
            return messagebox.showwarning(NAME, 'Ce nom existe déjà.')
        self.current = {'label': name, 'key': secrets.token_hex(32)}
        self.login()  # enregistré seulement quand la connexion est validée

    def cancel(self, note=''):
        """Quitte la connexion ; un compte jamais connecté n'est pas conservé."""
        if not any(p is self.current for p in self.profiles):
            self.current = self.profiles[0] if self.profiles else None
        self.show(note)

    def remove(self):
        p = self.current
        if p.get('gist'):
            return messagebox.showinfo(NAME, 'Coupe le lien synchronisé avant de supprimer ce profil.')
        if messagebox.askyesno('Supprimer', 'Effacer ce profil du PC ? Les copies précédentes restent lisibles.'):
            self.profiles.remove(p)
            self.save()
            self.select(self.profiles[0] if self.profiles else None)

    def show(self, note=''):
        self.end_login()
        for panel in [self.side, self.page]:
            for widget in panel.winfo_children():
                widget.destroy()
        label(self.side, NAME, 13, INK, True).pack(anchor='w', padx=18, pady=(20, 18))
        button(self.side, 'Ajouter un compte', self.add, 'text').pack(side='bottom', anchor='w', padx=15, pady=12)
        if self.profiles:
            label(self.side, 'Comptes', 9, MUTE).pack(anchor='w', padx=18, pady=(0, 4))
        self.names = tk.Listbox(self.side, bg=SIDE, fg=INK, font=('Segoe UI', 11), bd=0, highlightthickness=0,
                                selectbackground=PICKED, selectforeground=INK, activestyle='none', exportselection=False)
        self.names.pack(fill='both', expand=True, padx=8)
        for i, p in enumerate(self.profiles):
            self.names.insert('end', '  '+p['label'])
            if p is self.current:
                self.names.selection_set(i)
                self.names.see(i)
        self.names.bind('<<ListboxSelect>>', lambda e: self.select(self.profiles[self.names.curselection()[0]]) if self.names.curselection() and not self.busy else None)
        p = self.current
        self.line(p['label'] if p else 'Bienvenue', 20, INK, True)
        if note:
            self.line(note, 10, GREEN, True)
        if not p:
            self.line('Ajoute ton compte Basic-Fit pour retrouver tes visites et ton QR d’entrée sur ton téléphone.')
            self.line('Tu te connectes sur le site de Basic-Fit, dans une fenêtre privée. L’application ne voit jamais ton mot de passe.')
            button(self.page, 'Ajouter mon compte', self.add, 'main').pack(anchor='w', pady=14)
        elif 'data' in p:
            self.account(p)
        else:
            self.line('Connecte-toi pour importer ton abonnement, tes visites et ton accès QR.')
            button(self.page, 'Se connecter à Basic-Fit', self.login, 'main').pack(anchor='w', pady=(12, 24))
            button(self.page, 'Supprimer le profil', self.remove, 'danger').pack(anchor='w')
        self.fit_page()

    def account(self, p):
        d = p['data']
        self.line(', '.join(x for x in (d['name'], d['plan'], d['club']) if x), 11)
        ready = d.get('card') and d.get('device')
        table = tk.Frame(self.page, bg=PAPER)
        table.pack(fill='x', pady=(14, 0))
        when = d['updated']
        if ready and p.get('qr') == 'active':
            state = 'Prêt', GREEN
        elif ready:
            state = 'Non confirmé par Basic-Fit', WARN
        else:
            state = 'Indisponible', RED
        self.fact(table, 'QR d’entrée', *state)
        self.fact(table, 'Visites', str(len(d['visits'])))
        self.fact(table, 'Dernière mise à jour', f'{when[8:10]}/{when[5:7]}/{when[:4]} à {when[11:16]}')
        if state[0] != 'Prêt':
            self.line('Le portique peut refuser ton QR. Actualise pour réessayer l’activation.', 10, state[1])
        actions = self.row(14)
        button(actions, 'Actualiser', lambda: self.run('sync'), 'main').pack(side='left', padx=(0, 8))
        button(actions, 'Mes amis', self.friends).pack(side='left', padx=(0, 8))
        button(actions, 'Se reconnecter', self.login).pack(side='left')

        self.line('Lien pour ton téléphone', 12, INK, True)
        url = core.link(p)
        share = self.row(4)
        field = tk.Entry(share, font=('Segoe UI', 10), relief='flat', readonlybackground=SIDE, fg=MUTE,
                         highlightthickness=1, highlightbackground=LINE, highlightcolor=GREEN)
        field.insert(0, url)
        field.configure(state='readonly')

        def copy():
            self.root.clipboard_clear()
            self.root.clipboard_append(url)
            copy_btn.set_text('Copié')

        copy_btn = button(share, 'Copier le lien', copy)
        copy_btn.pack(side='right', padx=(8, 0))
        field.pack(side='left', fill='both', expand=True)
        self.line('Il donne accès à ton carnet et à ton QR : garde-le pour toi. '
                  + ('Il reste le même après chaque mise à jour.' if p.get('gist')
                     else 'Après une mise à jour, recopie le nouveau lien.'))
        tools = self.row(2)
        if p.get('gist'):
            button(tools, 'Couper le lien synchronisé', self.stop, 'text').pack(side='left')
        else:
            button(tools, 'Garder le même lien avec GitHub', self.enable, 'text').pack(side='left')
        button(tools, 'Renouveler l’accès QR', self.renew, 'text').pack(side='left', padx=20)
        tk.Frame(self.page, bg=LINE, height=1).pack(fill='x', pady=(14, 8))
        button(self.page, 'Supprimer le profil', self.remove, 'danger').pack(anchor='w')

    def fact(self, table, name, value, color=INK):
        row = tk.Frame(table, bg=PAPER)
        row.pack(fill='x')
        label(row, name, 10, MUTE).pack(side='left', pady=7)
        label(row, value, 10, color, True).pack(side='right', pady=7)
        tk.Frame(table, bg=LINE, height=1).pack(fill='x')

    def row(self, space=8):
        frame = tk.Frame(self.page, bg=PAPER)
        frame.pack(fill='x', pady=space)
        return frame

    def line(self, text, size=10, color=MUTE, bold=False):
        label(self.page, text, size, color, bold, wraplength=int(540 * self.scale)).pack(anchor='w', pady=3)

    def wait(self, text):
        self.line(text, 11, GREEN, True)
        style = ttk.Style(self.root)
        style.theme_use('clam')
        style.configure('Wait.Horizontal.TProgressbar', background=GREEN, troughcolor=PICKED, borderwidth=0,
                        lightcolor=GREEN, darkcolor=GREEN, bordercolor=PICKED, thickness=4)
        holder = tk.Frame(self.page, bg=PICKED, height=4)
        holder.pack(fill='x', pady=(6, 18))
        holder.pack_propagate(False)
        bar = ttk.Progressbar(holder, mode='indeterminate', style='Wait.Horizontal.TProgressbar')
        bar.pack(fill='both', expand=True)
        bar.start(15)

    def enable(self):
        if messagebox.askyesno('Synchronisation facultative',
            'Envoyer le prénom, la formule, le club, le numéro de carte, l’identifiant d’appareil (qui sert à créer ton QR), ton lien d’inscription d’amis et les visites, chiffrés, à un Gist GitHub non répertorié ? '
            'Le Gist reste accessible par son adresse. La clé de lecture est dans le lien privé. '
            'Les identifiants de connexion restent sur ce PC. GitHub CLI doit être connecté.'):
            self.run('publish')

    def stop(self):
        if messagebox.askyesno('Couper la synchronisation', 'Supprimer le Gist créé pour ce profil ? Les copies déjà téléchargées resteront lisibles et leur QR restera utilisable : '
                               'pour le bloquer aussi, utilise « Renouveler l’accès QR ».'):
            self.run('revoke')

    def renew(self):
        if messagebox.askyesno('Renouveler l’accès QR',
            'À utiliser si ton lien privé est tombé entre de mauvaises mains.\n\n'
            'Un nouvel identifiant d’appareil remplace l’ancien auprès de Basic-Fit et le lien change : '
            'tu devras réimporter le nouveau sur ton téléphone.\n\n'
            'Basic-Fit limite le nombre de changements d’appareil. Continuer ?', icon='warning', default='no'):
            self.run('renew')

    def login(self):
        self.show()
        for w in self.page.winfo_children():
            w.destroy()
        challenge = core.start_login()
        automatic = core.listen()
        started = time.monotonic()
        self.line('Connexion à Basic-Fit', 20, INK, True)
        self.line('Une fenêtre privée s’ouvre sur login.basic-fit.com. Connecte-toi avec ton e-mail et ton mot de passe.', 11)
        if automatic:
            self.line('Quand le navigateur demande d’ouvrir '+('BasicEasy.exe' if getattr(sys, 'frozen', False) else 'Python')+', clique sur « Ouvrir ». Le reste est automatique.', 11)
            self.wait('En attente de ta connexion')
            self.line('Rien ne se passe ?', 11, INK, True)
        self.line('Copie l’adresse affichée par le navigateur après la connexion et colle-la ici. Elle commence par '+core.REDIRECT_URI+'. Ne la partage jamais.')
        box = tk.Entry(self.page, show='•', font=('Segoe UI', 11), relief='flat', bg=SIDE,
                       highlightthickness=1, highlightbackground=LINE, highlightcolor=GREEN)
        box.pack(fill='x', ipady=6, pady=8)

        def finish(address=None):
            try:
                if time.monotonic()-started > 600:
                    return self.cancel('Session expirée. Relance la connexion.')
                code = core.redirect_code(address or box.get(), challenge)
            except ValueError:
                if address:  # retour d'une autre connexion : on continue d'attendre
                    return
                return messagebox.showwarning('Connexion', 'Retour incomplet ou lié à une autre connexion. Vérifie l’adresse.')
            box.delete(0, 'end')
            self.end_login()
            self.root.deiconify()
            self.root.lift()
            self.root.focus_force()
            if not any(p is self.current for p in self.profiles):
                self.profiles.append(self.current)
                self.save()
            self.run('sync', (code, challenge.verifier))

        actions = self.row()
        button(actions, 'Charger mes données', finish, 'plain' if automatic else 'main').pack(side='left')
        button(actions, 'Annuler', self.cancel, 'text').pack(side='left', padx=16)
        self.fit_page()
        self.receive = finish

        def opened(process):
            def keep():
                if self.receive is finish:
                    self.browser = process
                else:  # connexion annulée pendant l'ouverture
                    process.terminate()
            self.events.put(keep)

        def open_window():
            try:
                core.private_browser(challenge.authorize_url, opened)
            except OSError:
                self.events.put(lambda: messagebox.showerror(NAME, 'Edge ou Chrome est requis pour la fenêtre privée.'))
        threading.Thread(target=open_window, daemon=True).start()

    def friends(self):
        """Ouvre la page Amis officielle et enregistre le lien d'inscription dès qu'il est copié."""
        if self.busy:
            return
        self.show()
        for w in self.page.winfo_children():
            w.destroy()
        p = self.current
        self.line('Mes amis', 20, INK, True)
        self.line('Mon Basic-Fit s’ouvre dans une fenêtre privée, avec ta session. Tu peux y voir et gérer ta liste d’amis.', 11)
        self.line('Pour inviter depuis ton téléphone, choisis « Ajouter un ami à votre liste », puis copie le lien d’inscription. '
                  'Il est enregistré ici automatiquement.', 11)
        self.wait('En attente du lien d’inscription')
        if p.get('invite'):
            self.line('Un lien est déjà enregistré. En copier un nouveau le remplace.')
        button(self.page, 'Fermer', self.show).pack(anchor='w', pady=8)
        self.fit_page()
        before = self.clipboard()

        def collect():
            text = self.clipboard()
            if text == before or not core.set_invite(p, text):
                return
            self.save()
            self.show('Lien d’inscription enregistré.' if p.get('gist')
                      else 'Lien d’inscription enregistré. Recopie le lien ci-dessous sur ton téléphone.')
            self.root.lift()
            self.root.focus_force()
            if p.get('gist'):
                self.run('publish')
        self.collect = collect

        def opened(process):
            def keep():
                if self.collect is collect:
                    self.browser = process
                else:
                    process.terminate()
            self.events.put(keep)

        def failed(text):
            if self.collect is collect:
                self.show(text)

        def work():
            try:
                url = asyncio.run(asyncio.wait_for(core.friends_url(p, self.save), timeout=40))
                if self.collect is collect:
                    core.private_browser(url, opened, secret=True)
            except BasicFitAuthError:
                self.events.put(lambda: failed('Session expirée. Utilise « Se reconnecter », puis réessaie.'))
            except OSError:
                self.events.put(lambda: failed('Ouverture impossible. Vérifie ta connexion et qu’Edge ou Chrome est installé.'))
            except Exception:
                self.events.put(lambda: failed('Page Amis indisponible. Réessaie plus tard.'))
        threading.Thread(target=work, daemon=True).start()

    def clipboard(self):
        try:
            return self.root.clipboard_get()
        except tk.TclError:
            return ''

    def run(self, action, grant=None):
        if self.busy:
            return
        self.busy = True
        p = self.current
        self.names.config(state='disabled')
        for w in self.page.winfo_children():
            w.destroy()
        self.line(p['label'], 20, INK, True)
        self.wait('Mise à jour en cours')

        def work():
            result = 'Mise à jour terminée.'
            try:
                if action == 'sync':
                    asyncio.run(asyncio.wait_for(core.sync(p, self.save, grant), timeout=80))
                if action == 'renew':
                    asyncio.run(asyncio.wait_for(core.renew(p, self.save), timeout=80))
                if action == 'revoke':
                    core.revoke(p)
                elif action == 'publish' or p.get('gist'):
                    core.publish(p)
                self.save()
            except BasicFitAuthError:
                result = 'Connexion refusée ou expirée. Relance la connexion privée.'
            except (TimeoutError, BasicFitNetworkError):
                result = 'Délai dépassé ou réseau indisponible. Réessaie plus tard.'
            except FileNotFoundError:
                result = 'GitHub CLI est requis pour le lien synchronisé.'
            except core.GistGone as err:
                self.save()
                result = str(err)
            except RuntimeError as err:
                result = str(err) if type(err) is RuntimeError else 'Service indisponible.'
            except Exception:
                result = 'Mise à jour impossible. Vérifie la connexion et les droits du compte.'
            self.events.put(lambda: done(result))

        def done(result):
            self.busy = False
            self.show(result)
        threading.Thread(target=work, daemon=True).start()


if __name__ == '__main__':
    if len(sys.argv) > 1 and sys.argv[1].startswith(core.REDIRECT_URI):
        core.deliver(sys.argv[1])  # lancé par le navigateur à la fin de la connexion
        sys.exit(0)
    ctypes.windll.user32.SetProcessDPIAware()
    if '--self-test' in sys.argv:  # avant le verrou : le test doit tourner même si l'application est ouverte
        root = tk.Tk()
        App(root, [])
        root.update()
        assert core.start_login().authorize_url.startswith('https://login.basic-fit.com/')
        root.destroy()
        sys.exit(0)
    handle = ctypes.windll.kernel32.CreateMutexW(None, False, 'Local\\BasicEasy-Profiles')
    if ctypes.windll.kernel32.GetLastError() == 183:
        sys.exit(0)
    root = tk.Tk()
    core.unlisten()  # reste éventuel d'une fermeture brutale
    threading.Thread(target=core.clean_temp, daemon=True).start()
    try:
        profiles = core.load()
    except Exception:
        messagebox.showerror(NAME, 'Profils illisibles. Les données existantes sont conservées.')
        sys.exit(1)
    app = App(root, profiles)
    root.mainloop()