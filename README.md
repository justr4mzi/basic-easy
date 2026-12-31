<div align="center">

<img src="icon-192.png" width="96" alt="">

# Basic Easy

**Tes visites Basic-Fit et ton QR d'entrée, sur ton téléphone, sans serveur intermédiaire.**

[Ouvrir la page web](https://justr4mzi.github.io/basic-easy/) · [Télécharger pour Windows](../../releases)

</div>

> [!NOTE]
> Projet indépendant, sans lien avec Basic-Fit. Version en test : le passage du QR au portique avec un vrai compte reste à confirmer.

## Fonctionnalités

| | |
|---|---|
| **QR d'entrée** | Calculé sur le téléphone, renouvelé toutes les 5 secondes, en plein écran, avec l'écran maintenu allumé |
| **Aperçu** | Nombre de visites, graphique des 7 derniers jours et dernières entrées |
| **Plusieurs comptes** | Un profil par compte sur le PC ; chaque compte garde sa propre liste d'amis |
| **Lien privé** | Transfère ton carnet chiffré du PC au téléphone |
| **Synchronisation** | Facultative, par un Gist GitHub chiffré : le lien reste le même après chaque mise à jour |
| **Mes amis** | Ton lien d'inscription et ta liste d'amis Basic-Fit sont récupérés tout seuls ; tu invites et tu renvoies leur QR depuis le téléphone |
| **Hors ligne** | Une fois installée, la page fonctionne avec les dernières données importées |

## Démarrage

### 1. Sur le PC

1. Télécharge `BasicEasy.exe` depuis les [Releases](../../releases) et ouvre-le. Il n'y a rien à installer, mais Edge ou Chrome est nécessaire.
2. Clique sur **Ajouter un compte** et connecte-toi sur `login.basic-fit.com`, dans la fenêtre privée qui s'ouvre.
3. Quand le navigateur demande d'ouvrir BasicEasy.exe, clique sur **Ouvrir** : tes données se chargent toutes seules.
4. Clique sur **Copier le lien** et envoie-le-toi.

### 2. Sur le téléphone

1. Ouvre le lien dans Safari (iPhone) ou Chrome (Android).
2. Touche **Installer** pour ajouter la page à l'écran d'accueil.
3. Ouvre l'icône : ton QR s'affiche directement, en grand.

Si le carnet est vide après l'installation, colle ton lien dans **Compte → Importer**.

> [!WARNING]
> Ton lien privé donne accès à ton carnet **et à ton QR d'entrée**. Ne le partage avec personne.

## En cas de problème

| Problème | Solution |
|---|---|
| Rien ne se passe après la connexion | Copie l'adresse de retour affichée par le navigateur, colle-la dans l'application et clique sur **Charger mes données** |
| Le portique refuse le QR | Mets l'heure du téléphone en automatique, puis clique sur **Actualiser** sur le PC |
| « QR d'entrée non confirmé » | Basic-Fit n'a pas validé l'appareil : clique sur **Actualiser** pour réessayer |
| L'application officielle a repris la main | Un seul appareil QR est actif par compte : clique sur **Actualiser** sur le PC |
| Le lien privé a fuité | Clique sur **Renouveler l'accès QR**, puis réimporte le nouveau lien |
| Le Gist a été supprimé sur GitHub | Actualise, puis copie le nouveau lien ou réactive la synchronisation |

Basic-Fit limite le nombre de changements d'appareil : n'utilise **Renouveler l'accès QR** qu'en cas de besoin.

## Inviter un ami

1. Sur le PC, connecte-toi ou clique sur **Actualiser** : une fenêtre privée s'ouvre et se referme toute seule, le temps de lire ton lien d'inscription et ta liste d'amis sur la page officielle.
2. Importe ton lien privé sur ton téléphone. Avec **Garder le même lien avec GitHub**, tu ne le fais qu'une fois.
3. Dans l'onglet **Inviter**, touche **Inviter un ami** et envoie le lien. Ton ami s'inscrit sur le site de Basic-Fit et reçoit son QR.
4. Après une nouvelle actualisation sur le PC, il apparaît dans **Mes amis**. **On y va** lui envoie son QR avec l'heure limite : il doit le scanner dans les 15 minutes après ton passage.

Sur le PC, **Mes amis** ouvre la page officielle pour ajouter ou supprimer un ami. Sans PC, tu peux coller le lien d'inscription à la main dans l'onglet **Inviter**.

Ultimate : un ami à chaque séance. Premium : un ami par semaine, ou à chaque séance si tu t'es inscrit avant le 17 décembre 2024. À partir de 16 ans, avec l'accord des parents au club jusqu'à 18 ans. Vérifie les conditions de ton contrat.

## Confidentialité

- **Mot de passe** : saisi uniquement sur le site de Basic-Fit, jamais dans l'application.
- **Retour de connexion** : pendant la connexion seulement, Windows associe l'adresse `com.basicfit.trainingapp:` à Basic Easy. L'association est retirée juste après.
- **Sur le PC** : les jetons de connexion et les profils sont chiffrés avec ton compte Windows (DPAPI), dans `%LOCALAPPDATA%\BasicEasy`.
- **Dans le lien** : prénom, formule, club, date d'abonnement, numéro de carte, identifiant d'appareil, lien d'inscription, liste d'amis (nom et lien de leur QR) et visites, chiffrés en AES-GCM. Aucun jeton de connexion.
- **La clé** se trouve après le `#` du lien : le navigateur ne l'envoie pas au serveur.
- **Sur le téléphone** : les données restent dans le stockage du navigateur. **Effacer sur cet appareil** les supprime, sans révoquer les liens déjà envoyés.
- **Couper le lien synchronisé** supprime le Gist. Une copie déjà téléchargée reste lisible et son QR utilisable ; **Renouveler l'accès QR** sert à le bloquer.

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
| `BasicEasy.py` | Interface Windows (tkinter) |
| `core.py` | Profils chiffrés, connexion, visites, liens, Gist et activation du QR |
| `index.html`, `app.css`, `app.js` | Page web, servie par GitHub Pages |
| `sw.js`, `version.py` | Cache hors ligne et son numéro de version |
| `qr.js` | Générateur de QR |
| `test_core.py`, `test_app.mjs` | Tests de l'application Windows et de la page web |

## Licences

Le client API [`basicfit`](LICENSE-basicfit.txt) et le générateur [`qrcode-generator`](LICENSE-QR.txt) de Kazuhiko Arase gardent leurs licences respectives. Aucune licence n'est encore définie pour le reste du code.
