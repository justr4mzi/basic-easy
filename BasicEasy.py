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
from tkinter import messagebox, simpledialog

from basicfit import BasicFitAuthError, BasicFitNetworkError
import core

DARK, GREEN, PAPER, MUTE, LIME = '#142b29', '#1b5545', '#f4f6f1', '#526862', '#c0fa77'
NAME = 'Basic Easy'


def label(parent, text, size=11, color=DARK, bold=False, **kw):
    return tk.Label(parent, text=text, bg=parent['bg'], fg=color, justify='left', anchor='w',
                    font=('Segoe UI', size, 'bold' if bold else 'normal'), **kw)


def button(parent, text, action, bg=GREEN, fg='white'):
    return tk.Button(parent, text=text, command=action, bg=bg, fg=fg, bd=0, padx=14, pady=9,
                     activebackground=LIME, activeforeground=DARK, cursor='hand2',
                     font=('Segoe UI', 10, 'bold'), relief='flat')


class App:
    def __init__(self, root, profiles):
        self.root, self.profiles = root, profiles
        self.current = profiles[0] if profiles else None
        self.busy = False
        self.events = queue.Queue()
        root.title(f'{NAME} {core.VERSION}')
        root.configure(bg=PAPER)
        root.iconbitmap(str(Path(__file__).with_name('app.ico')))
        # Les textes suivent l'échelle de Windows (125 %, 150 %…) : la fenêtre aussi.
        self.scale = max(1, float(root.tk.call('tk', 'scaling')) * 72 / 96)
        self.fit(860, 590)
        self.side = tk.Frame(root, bg=DARK, width=int(224 * self.scale))
        self.side.pack(side='left', fill='y')
        self.side.pack_propagate(False)
        self.page = tk.Frame(root, bg=PAPER)
        self.page.pack(fill='both', expand=True, padx=30, pady=18)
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
        self.fit(max(860, (self.page.winfo_reqwidth() + self.side.winfo_reqwidth() + 60) / self.scale),
                 max(590, (self.page.winfo_reqheight() + 36) / self.scale))

    def close(self):
        if self.busy:
            messagebox.showinfo(NAME, 'Attends la fin de la mise à jour.')
        else:
            self.root.destroy()

    def tick(self):
        try:
            while not self.events.empty():
                self.events.get()()
        finally:  # une erreur ne doit pas figer l'interface
            self.root.after(100, self.tick)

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
        for panel in [self.side, self.page]:
            for widget in panel.winfo_children():
                widget.destroy()
        label(self.side, NAME, 21, LIME, True).pack(anchor='w', padx=20, pady=24)
        button(self.side, '+  Ajouter un compte', self.add, LIME, DARK).pack(fill='x', padx=14)
        label(self.side, 'MES PROFILS', 9, '#bed1c9', True).pack(anchor='w', padx=20, pady=(28, 8))
        label(self.side, 'Données locales chiffrées\navec ton compte Windows', 9, '#bed1c9').pack(side='bottom', padx=10, pady=19)
        self.names = tk.Listbox(self.side, bg=DARK, fg='white', font=('Segoe UI', 13),
                                bd=0, highlightthickness=0, selectbackground=GREEN, activestyle='none', exportselection=False)
        self.names.pack(fill='both', expand=True, padx=18)
        for i, p in enumerate(self.profiles):
            self.names.insert('end', '  '+p['label'])
            if p is self.current:
                self.names.selection_set(i)
                self.names.see(i)
        self.names.bind('<<ListboxSelect>>', lambda e: self.select(self.profiles[self.names.curselection()[0]]) if self.names.curselection() and not self.busy else None)
        p = self.current
        self.line('CARNET ET ACCÈS QR    /    WINDOWS', 9, GREEN, True)
        self.line(p['label'] if p else 'Bienvenue dans '+NAME, 21, DARK, True)
        if note:
            self.line(note, 10, GREEN, True)
        if not p:
            self.line('Retrouve tes visites et ton QR d’entrée au club sur ton téléphone. Ajoute un profil par compte Basic-Fit, puis ouvre ton lien privé dans Safari.')
            self.line('La connexion se fait sur le site de Basic-Fit dans une fenêtre privée dédiée. Ton mot de passe reste dans le navigateur.')
            button(self.page, 'Ajouter mon premier compte', self.add).pack(anchor='w', pady=14)
        elif 'data' in p:
            d = p['data']
            self.line('  ·  '.join(x for x in (d['name'], d['plan'], d['club']) if x), 12, GREEN, True)
            self.line(f"{len(d['visits'])} visites  ·  Dernier relevé le {d['updated'][8:10]}/{d['updated'][5:7]}/{d['updated'][:4]} à {d['updated'][11:16]}")
            ready = d.get('card') and d.get('device')
            if ready and p.get('qr') == 'active':
                self.line('Accès QR prêt : le lien privé affiche ton QR d’entrée, renouvelé toutes les 5 secondes.', 13, DARK, True)
            elif ready:
                self.line('QR d’entrée non confirmé par Basic-Fit : le portique peut le refuser. Actualise pour réessayer l’activation.', 13, '#99423a', True)
            else:
                self.line('QR d’entrée indisponible pour l’instant. Actualise pour réessayer l’activation.', 13, '#99423a', True)
            self.line('Lien privé synchronisé' if p.get('gist') else 'Lien privé · copie ponctuelle', 13, DARK, True)
            url = core.link(p)
            field = tk.Entry(self.page, font=('Segoe UI', 11), relief='flat', readonlybackground='white', fg=DARK)
            field.insert(0, url)
            field.configure(state='readonly')
            field.pack(fill='x', ipady=9, pady=5)

            def copy():
                self.root.clipboard_clear()
                self.root.clipboard_append(url)
                copy_btn.config(text='Copié')

            actions = self.row()
            copy_btn = button(actions, 'Copier le lien', copy)
            copy_btn.pack(side='left', padx=(0, 8))
            button(actions, 'Actualiser', lambda: self.run('sync')).pack(side='left')
            button(actions, 'Reconnecter', self.login, '#e1e9df', DARK).pack(side='left', padx=8)
            self.line('Ce lien donne accès à ton carnet et à ton QR. Garde-le privé. '+('Actualise sur le PC pour mettre à jour le même lien.' if p.get('gist') else 'Après une mise à jour, recopie le nouveau lien.'))
            tools = self.row()
            if p.get('gist'):
                button(tools, 'Couper le lien synchronisé', self.stop, '#e1e9df', DARK).pack(side='left', padx=(0, 8))
            else:
                button(tools, 'Garder le même lien avec GitHub', self.enable, '#e1e9df', DARK).pack(side='left', padx=(0, 8))
            button(tools, 'Renouveler l’accès QR', self.renew, '#e1e9df', DARK).pack(side='left')
        else:
            self.line('Connecte-toi pour importer ton abonnement, ton historique et activer l’accès QR.')
            button(self.page, 'Connexion privée à Basic-Fit', self.login).pack(anchor='w', pady=12)
        if p:
            button(self.page, 'Supprimer le profil', self.remove, PAPER, '#99423a').pack(anchor='w')
        self.line('Application indépendante de Basic-Fit. Le QR d’entrée est généré sur ton téléphone, à partir de ton lien privé.', 9)
        self.fit_page()

    def row(self):
        frame = tk.Frame(self.page, bg=PAPER)
        frame.pack(fill='x', pady=6)
        return frame

    def line(self, text, size=11, color=MUTE, bold=False):
        label(self.page, text, size, color, bold, wraplength=int(540 * self.scale)).pack(anchor='w', pady=5)

    def enable(self):
        if messagebox.askyesno('Synchronisation facultative',
            'Envoyer le prénom, la formule, le club, le numéro de carte, l’identifiant d’appareil (qui sert à créer ton QR) et les visites, chiffrés, à un Gist GitHub non répertorié ? '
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
        started = time.monotonic()
        self.line('CONNEXION PRIVÉE', 9, GREEN, True)
        self.line(self.current['label'], 22, DARK, True)
        self.line('1. Dans la fenêtre privée, vérifie le domaine login.basic-fit.com puis connecte-toi. Ne saisis jamais ton mot de passe dans '+NAME+'.')
        self.line('2. Si le navigateur affiche l’adresse de retour après validation, copie-la entièrement. Elle doit commencer par '+core.REDIRECT_URI+'.')
        self.line('3. Colle cette adresse ici uniquement. Ferme ensuite la fenêtre privée. Ne partage jamais cette adresse.')
        box = tk.Entry(self.page, show='•', font=('Segoe UI', 12), relief='flat')
        box.pack(fill='x', ipady=10, pady=10)

        def finish():
            try:
                if time.monotonic()-started > 600:
                    return self.cancel('Session expirée. Relance la connexion.')
                code = core.redirect_code(box.get(), challenge)
            except ValueError:
                return messagebox.showwarning('Connexion', 'Retour incomplet ou lié à une autre connexion. Vérifie l’adresse.')
            box.delete(0, 'end')
            if not any(p is self.current for p in self.profiles):
                self.profiles.append(self.current)
                self.save()
            self.run('sync', (code, challenge.verifier))

        actions = self.row()
        button(actions, 'Charger mes données', finish).pack(side='left')
        button(actions, 'Annuler', self.cancel, '#e1e9df', DARK).pack(side='left', padx=10)
        self.line('Si le navigateur ne montre aucune adresse de retour, l’import est indisponible dans cette session. Le carnet manuel reste utilisable.', 10)
        self.fit_page()

        def open_window():
            try:
                core.private_browser(challenge.authorize_url)
            except OSError:
                self.events.put(lambda: messagebox.showerror(NAME, 'Edge ou Chrome est requis pour la fenêtre privée.'))
        threading.Thread(target=open_window, daemon=True).start()

    def run(self, action, grant=None):
        if self.busy:
            return
        self.busy = True
        p = self.current
        self.names.config(state='disabled')
        for w in self.page.winfo_children():
            w.destroy()
        self.line('Mise à jour en cours…', 20, DARK, True)
        self.line(p['label'])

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
    threading.Thread(target=core.clean_temp, daemon=True).start()
    try:
        profiles = core.load()
    except Exception:
        messagebox.showerror(NAME, 'Profils illisibles. Les données existantes sont conservées.')
        sys.exit(1)
    app = App(root, profiles)
    root.mainloop()