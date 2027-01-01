<div align="center">

<img src="icon-192.png" width="96" alt="">

# Basic Easy

**Tes visites Basic-Fit et ton QR d'entrée, sur ton téléphone, sans serveur intermédiaire.**

[Télécharger pour Windows et iPhone](../../releases/latest) · [Ouvrir la page web](https://justr4mzi.github.io/basic-easy/)

</div>

> [!NOTE]
> Projet indépendant, sans lien avec Basic-Fit. Le passage du QR au portique avec un vrai compte reste à confirmer.

## Fonctionnalités

| | |
|---|---|
| **QR d'entrée** | Calculé sur le téléphone, renouvelé toutes les 5 secondes, en plein écran, avec l'écran maintenu allumé |
| **Aperçu** | Nombre de visites, graphique des 7 derniers jours et dernières entrées |
| **Plusieurs comptes** | Sur le PC et dans l'application iPhone ; chaque compte garde sa propre connexion, son QR et sa liste d'amis |
| **4 semaines par compte** | Le nombre de jours restants, avec un rappel sur l'iPhone 3 jours avant la fin |
| **Code à scanner** | Ton iPhone scanne l'écran du PC et ton compte s'ouvre ; ou copie le lien privé |
| **Synchronisation** | Facultative, par un Gist GitHub chiffré : le lien reste le même après chaque mise à jour |
| **Amis** | Dans les applications Windows et iPhone : ton invitation prête à envoyer et ta liste d'amis, mise à jour toute seule |
| **Mode sombre** | Un interrupteur dans l'application Windows ; la page web suit le téléphone |
| **Alerte QR** | À l'ouverture, l'application Windows vérifie auprès de Basic-Fit que ton QR est toujours actif, sans rien modifier |
| **Rappels** | L'heure de ta prochaine entrée (3 heures) et de ta prochaine gourde (15 minutes). L'entrée est détectée seule tant que l'application Windows est ouverte ; sinon, un bouton sur le téléphone |
| **Français et anglais** | L'application suit la langue du PC, la page web celle du téléphone ; modifiable dans les deux |
| **Mises à jour** | Proposées à l'ouverture, installées en un clic, versions de test comprises |
| **Hors ligne** | Une fois installée, la page fonctionne avec les dernières données importées |

## Démarrage

### 1. Sur le PC

1. Télécharge `BasicEasy.exe` depuis les [Releases](../../releases) et ouvre-le. Il n'y a rien à installer sur Windows 11 ; Windows 10 doit avoir Edge à jour.
2. Clique sur **Connecter mon compte** et connecte-toi sur `login.basic-fit.com`, dans la fenêtre privée qui s'ouvre.
3. Quand le navigateur demande d'ouvrir BasicEasy.exe, clique sur **Ouvrir** : tes données se chargent toutes seules.

Si tu fais un test antivirus, il peut y avoir quelques faux positifs : l'exécutable est récent et n'est pas signé. Le code source est public.

### 2. Sur l'iPhone, avec l'application

Il faut [SideStore](https://sidestore.io) et iOS 17 ou plus récent.

1. Télécharge `BasicEasy.ipa` depuis les [Releases](../../releases/latest), puis dans SideStore : **My Apps**, **+**, et choisis le fichier.
2. Touche **Ajouter un compte**, puis **Scanner le code du PC** (onglet **Téléphone** sur le PC), ou connecte-toi directement à Basic-Fit.
3. Garde le doigt appuyé sur un compte pour le renommer ou le supprimer.

Avec un identifiant Apple gratuit, SideStore doit renouveler l'application tous les 7 jours. Les comptes restent enregistrés.

### 3. Sans application, avec la page web

1. Sur le PC, ouvre **Téléphone** et scanne le code avec l'appareil photo. Tu peux aussi copier le lien et te l'envoyer.
2. Une fois ton QR affiché, touche **Installer** et ajoute la page à l'écran d'accueil : ton compte passe dans l'icône.
3. Ouvre l'icône : ton QR s'affiche directement, en grand.

Si le carnet est vide après l'installation, colle ton lien dans **Compte → Importer**.

> [!WARNING]
> Ton lien privé donne accès à ton carnet **et à ton QR d'entrée**. Ne le partage avec personne.

## En cas de problème

| Problème | Solution |
|---|---|
| Rien ne se passe après la connexion | Copie l'adresse de retour affichée par le navigateur et colle-la dans l'application sous **Rien ne se passe après la connexion ?** |
| Le portique refuse le QR | Mets l'heure du téléphone en automatique, puis clique sur **Actualiser** sur le PC |
| « QR non confirmé » | Basic-Fit n'a pas validé l'appareil : clique sur **Actualiser** pour réessayer |
| « QR inactif » : l'application officielle a repris la main | Un seul appareil QR est actif par compte : clique sur **Réactiver** sur le PC |
| Le lien privé a fuité | Dans **Réglages**, clique sur **Renouveler**, puis scanne le nouveau code |
| Le Gist a été supprimé sur GitHub | Actualise, puis copie le nouveau lien ou réactive la synchronisation |

Basic-Fit limite le nombre de changements d'appareil : n'utilise **Renouveler l'accès QR** qu'en cas de besoin.

## Inviter un ami

Tout se passe dans l'application Windows, onglet **Amis** :

1. **Copier l'invitation**, puis colle-la dans un message.
2. Ton ami s'inscrit chez Basic-Fit et reçoit son propre QR. Il le scanne dans les 15 minutes après ton entrée.
3. Il apparaît tout seul dans ta liste, avec **Copier son QR** pour le lui renvoyer. La page officielle s'ouvre en bas de l'écran, pour supprimer un ami par exemple.

Ultimate : un ami à chaque séance. Premium : un ami par semaine, ou à chaque séance si tu t'es inscrit avant le 17 décembre 2024. À partir de 16 ans, avec l'accord des parents au club jusqu'à 18 ans. Vérifie les conditions de ton contrat.

## Confidentialité

- **Mot de passe** : saisi uniquement sur le site de Basic-Fit, jamais dans l'application.
- **Retour de connexion** : pendant la connexion seulement, Windows associe l'adresse `com.basicfit.trainingapp:` à Basic Easy. L'association est retirée juste après.
- **Sur le PC** : les jetons de connexion et les profils sont chiffrés avec ton compte Windows (DPAPI), dans `%LOCALAPPDATA%\BasicEasy`.
- **Application iPhone** : les comptes sont dans un fichier protégé par iOS, les jetons de connexion dans le trousseau. Elle parle directement à Basic-Fit, et à GitHub seulement si un compte suit le PC.
- **Dans le lien** : prénom, formule, club, date d'abonnement, numéro de carte, identifiant d'appareil et visites, chiffrés en AES-GCM. Aucun jeton de connexion.
- **La clé** se trouve après le `#` du lien : le navigateur ne l'envoie pas au serveur.
- **Sur le téléphone** : les données restent dans le stockage du navigateur. **Effacer sur cet appareil** les supprime, sans révoquer les liens déjà envoyés.
- **Page Amis** : lue dans l'application, sans fenêtre visible ; ses cookies sont effacés juste après.
- **Vérification du QR** : à l'ouverture puis toutes les 15 minutes, l'application lit chez Basic-Fit l'état de ton QR et tes nouveaux passages.
- **Nouvelle version** : à l'ouverture puis toutes les 3 heures, l'application demande à GitHub le numéro de la dernière version. Rien n'est téléchargé sans ton accord, et l'empreinte du fichier est vérifiée avant l'installation.
- **Couper la mise à jour automatique** supprime le Gist. Une copie déjà téléchargée reste lisible et son QR utilisable ; **Renouveler l'accès QR** sert à le bloquer.

<details>
<summary><b>Fonctionnement du QR</b></summary>

<br>

Format : `GM2:<carte>:<guid>:<temps>:<hachage>`

- `guid` : 3 lettres, fixes pendant la session.
- `temps` : heure actuelle en secondes, moins 3.
- `hachage` : 8 derniers caractères, en majuscules, du SHA-256 de `carte + guid + temps + appareil`.

L'application Windows crée un identifiant d'appareil (`J` suivi de 36 caractères hexadécimaux) et un identifiant sécurisé, envoyés dans les en-têtes `Device-Id` et `Secure-Device-Id`. Elle lit `qrState` via `/member/info`, puis active l'appareil via `/member/deviceInfo` si nécessaire.

</details>

## Limites

- L'API utilisée n'est pas officielle : Basic-Fit peut la modifier à tout moment.
- Le QR est personnel et les conditions de ton abonnement Basic-Fit continuent de s'appliquer.

## Développement

Il faut Python 3.11 ou plus récent. Node.js 20 ou plus récent est facultatif et sert aux tests de la page web.

```powershell
.\build.ps1
```

Le script installe les dépendances, lance les tests et crée `release\BasicEasy.exe`.

Après toute modification de la page web, lance `python version.py` avant de publier. Sans cela, les téléphones gardent l'ancienne version en cache ; un test le vérifie.

| Fichier | Rôle |
|---|---|
| `BasicEasy.py` | Application Windows : fenêtre et actions |
| `desktop/` | Affichage de l'application Windows, traduction anglaise et police |
| `ios/` | Application iPhone ; l'IPA est fabriquée par GitHub Actions |
| `core.py` | Profils chiffrés, connexion, visites, liens, Gist et activation du QR |
| `index.html`, `app.css`, `app.js` | Page web, servie par GitHub Pages |
| `sw.js`, `version.py` | Cache hors ligne et son numéro de version |
| `qr.js` | Générateur de QR |
| `mark.svg`, `wide.svg` | Logo court et logo complet de la page |
| `english.js` | Traduction anglaise de la page web |
| `test_core.py`, `test_app.mjs` | Tests de l'application Windows et de la page web |

## Licences

La police [Archivo](LICENSE-Archivo.txt) est sous licence SIL Open Font. Le client API [`basicfit`](LICENSE-basicfit.txt) et le générateur [`qrcode-generator`](LICENSE-QR.txt) de Kazuhiko Arase gardent leurs licences respectives. Aucune licence n'est encore définie pour le reste du code.
