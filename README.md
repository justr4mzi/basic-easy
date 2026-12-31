# Basic Easy

Un carnet Basic-Fit maison : tes visites, tes informations de membre et surtout ton **QR d'entrée au club**, recalculé sur ton téléphone sans serveur. Une application Windows (`BasicEasy.exe`) pour te connecter et créer ton lien privé, une page web installable pour tout afficher et partager.

Outil indépendant de Basic-Fit. Rien n'est envoyé à un serveur intermédiaire : le lien privé contient des données chiffrées, et le QR est calculé localement.

## Ce que ça fait

- **Connexion officielle** : une fenêtre privée Edge/Chrome s'ouvre sur `login.basic-fit.com`. Tu tapes ton e-mail et ton mot de passe sur le site de Basic-Fit, jamais dans l'application. La session (jetons OAuth) est stockée chiffrée avec ton compte Windows (DPAPI). Plusieurs comptes sur le même PC.
- **Lien privé** : un lien `https://justr4mzi.github.io/basic-easy/#s.<clé>.<données>` qui, ouvert sur n'importe quel téléphone, affiche ton carnet et ton QR. La clé AES est dans le fragment de l'URL : elle ne passe jamais par un serveur.
- **QR d'entrée** : même format que l'application officielle (`GM2:<carte>:<guid>:<temps>:<hachage>`), généré côté téléphone toutes les 5 secondes à partir de ton numéro de carte et de l'identifiant d'appareil contenus dans le lien. Plein écran disponible, écran maintenu allumé.
- **Visites** : historique complet, filtres, graphique des 7 derniers jours, ajout manuel de visites.
- **Inviter un ami** : rappel du flux officiel Basic-Fit (Mon Basic-Fit → « S'entraîner ensemble »), conversion du lien d'inscription en QR à partager, et explication du QR personnel que Basic-Fit fournit à ton ami.
- **Synchronisation facultative** : au lieu d'un lien unique, un Gist GitHub chiffré non répertorié. Le même lien reste valable après chaque mise à jour ; tu peux le couper à tout moment.

## Installer l'application Windows

1. Télécharge `BasicEasy.exe` sur la page [Releases](../../releases).
2. Double-clique. C'est tout — pas d'installation, pas de Python requis sur le PC.
3. Clique sur « Ajouter un compte », connecte-toi sur le site de Basic-Fit dans la fenêtre privée, puis recharge la page de connexion si on te demande de coller l'adresse de retour.
4. Clique sur « Copier le lien » et envoie-le-toi à toi-même (SMS, mail, notes) pour l'ouvrir sur ton téléphone.

L'application reste locale : tes profils sont dans `%LOCALAPPDATA%\BasicEasy`, chiffrés avec ton compte Windows.

### Construire depuis les sources

```powershell
.\build.ps1
```

Le script crée un venv local, installe les dépendances, lance les tests, puis produit `release\BasicEasy.exe` (PyInstaller, un seul fichier). Python 3.11+ et un navigateur Edge ou Chrome sont nécessaires.

## Utiliser la page web

- Ouvre ton lien privé dans Safari (iPhone) ou Chrome (Android).
- Installe la page sur ton écran d'accueil (bouton « Installer ») : elle fonctionne ensuite hors ligne, avec les dernières données importées.
- L'onglet **Accès** affiche le QR d'entrée. Présente-le au portique comme le QR de l'application officielle.
- L'onglet **Compte** permet de réimporter un lien, d'actualiser, ou d'effacer les données locales.

## Le QR d'entrée, en détail

Basic-Fit accepte le QR généré par l'application officielle. L'application elle-même ne fait que recombiner quelques valeurs ; c'est ce que fait Basic Easy, sur ton téléphone :

1. À la connexion, l'application Windows génère un identifiant d'appareil (`J` + 36 caractères hexadécimaux, comme l'app officielle) et un identifiant « sécurisé », puis les envoie à Basic-Fit comme en-têtes `Device-Id` et `Secure-Device-Id` sur chaque appel.
2. L'état `qrState` du compte est vérifié via `/member/info`. Si l'accès QR n'est pas actif, l'application l'active via `/member/deviceInfo`.
3. Le lien privé contient ton numéro de carte et ton identifiant d'appareil, chiffrés.
4. La page web calcule `GM2:<carte>:<guid>:<temps>:<hachage>` — `hachage` = 8 derniers caractères en majuscules du SHA-256 de `carte+guid+temps+appareil`, `temps` = heure actuelle moins 3 secondes, `guid` = 3 lettres fixes par session.

Deux points à connaître :

- **Un seul appareil actif à la fois.** Basic-Fit ne garde qu'un appareil QR actif par compte (quelques échanges possibles par semestre). Si tu utilises le QR de l'application officielle, actualise depuis le PC pour reprendre la main, ou inverse.
- **L'heure du téléphone doit être automatique.** Un décalage horaire casse la validité du code.

## Inviter un ami (flux officiel)

L'invitation passe par Basic-Fit, pas par Basic Easy :

1. Ouvre **Mon Basic-Fit** (bouton dans l'onglet « Inviter ») et connecte-toi.
2. Rubrique « S'entraîner ensemble » → « Ajouter un ami à votre liste ».
3. Basic-Fit te donne un lien d'inscription (`https://member.basic-fit.com/friends/...`). Colle-le dans Basic Easy pour obtenir un QR à faire scanner, ou envoie le lien tel quel.
4. Ton ami remplit le formulaire une fois (nom, date de naissance, e-mail) et confirme depuis son adresse.
5. Basic-Fit fournit alors à ton ami son **QR personnel** : il ne change pas tant qu'il figure dans ta liste d'amis. Au club, tu entres d'abord, puis ton ami scanne son QR dans les **15 minutes** qui suivent ton passage.

Premium : un ami par semaine. Ultimate : à chaque séance. À partir de 16 ans (16-18 ans : accord des parents au club).

## Confidentialité

- Les jetons de connexion restent sur le PC, chiffrés par DPAPI.
- Le lien privé ne contient aucun secret OAuth : prénom, formule, club, carte, appareil et visites, chiffrés AES-GCM.
- La synchronisation par Gist est facultative : un Gist non répertorié, accessible par son adresse, chiffré comme le lien. Le bouton « Couper le lien synchronisé » le supprime.
- Côté téléphone, les données sont dans le stockage local du navigateur. « Effacer sur cet appareil » ne révoque pas les copies déjà envoyées.

## Limites assumées

- API non officielle : Basic-Fit peut changer quoi que ce soit du jour au lendemain.
- Le QR d'entrée dépend de l'activation du compte côté Basic-Fit ; en cas de refus au portique, actualise depuis le PC (réactivation de l'appareil) et vérifie l'heure du téléphone.
- Les conditions de membership restent celles de Basic-Fit : QR personnel et non transférable, forfait jour + 5 € de frais en cas d'oubli, caméra aux portiques, limites de scans quotidiennes.

## Structure du dépôt

```
BasicEasy.py      interface Windows (tkinter)
core.py           profils chiffrés, connexion, sync, lien, Gist, activation QR
index.html        page web installable, servie à la racine par GitHub Pages
app.js            logique de la page : import du lien, QR GM2, visites, invitation
qr.js             générateur QR (qrcode-generator de Kazuhiko Arase)
sw.js             cache hors ligne
manifest.webmanifest, icon-*.png, app.css, .nojekyll
build.ps1         tests + construction de l'exécutable
test_core.py      tests unitaires (profils, liens, appareils, QR)
```

## Licence

Code sous licence à préciser ; la bibliothèque `basicfit` (client API) et le générateur QR (`qrcode-generator`, Kazuhiko Arase) conservent leurs licences respectives (`LICENSE-basicfit.txt`, `LICENSE-QR.txt`).