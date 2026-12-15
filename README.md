# Mon administratif

Toute la paperasse au même endroit : fiches de paie, factures d'énergie, assurances, impôts,
contrats et leurs échéances, rapports revenus / dépenses, et **gestion locative** avec la liste
des pièces à réunir chaque année pour un bien en LMNP ou en Pinel. Tourne dans Docker, pensé
pour un NAS Synology. Tes données ne quittent jamais le NAS.

## Sommaire

- [Installer sur un Synology](#installer-sur-un-synology)
- [Exposer sur Internet](#exposer-sur-internet)
- [Mettre à jour](#mettre-à-jour)
- [Brancher ton dossier de documents](#brancher-ton-dossier-de-documents)
- [Migrer depuis la 1.2](#migrer-depuis-la-12)
- [Migrer depuis la 1.1](#migrer-depuis-la-11)
- [Utiliser l'appli](#utiliser-lappli)
- [Lecture automatique des documents](#lecture-automatique-des-documents)
- [Sauvegarder](#sauvegarder)
- [Développer](#développer)
- [Publier une nouvelle version](#publier-une-nouvelle-version)

## Installer sur un Synology

Prérequis : DSM 7.2 ou plus, paquet **Container Manager**.

1. **File Station** → dossier partagé `docker` → crée le dossier `mon-administratif`, et dedans
   un dossier `data`.
2. Dans `docker-compose.yml`, remplace `/volume1/TON-PARTAGE/GoogleDrive` par le chemin de ton
   dossier de documents (voir [Brancher ton dossier de documents](#brancher-ton-dossier-de-documents)).
   Dépose dans `docker/mon-administratif` les fichiers `docker-compose.yml`,
   `admin.env.example` et `watchtower.env.example` de ce dépôt, puis renomme-les en
   **`admin.env`** et **`watchtower.env`**. Mets dans les deux la **même** longue chaîne
   aléatoire pour `WATCHTOWER_HTTP_API_TOKEN`. Chaque conteneur ne reçoit que ses propres
   secrets : Watchtower, qui pilote Docker, ne voit pas ceux de l'appli, et inversement.
   Pour le premier essai en réseau local, remplace dans `docker-compose.yml`
   `"127.0.0.1:8502:8000"` par `"8502:8000"` (tu le remettras à l'étape HTTPS).
3. **Container Manager** → **Projet** → **Créer** :
   - Nom : `mon-administratif`
   - Chemin : `/docker/mon-administratif`
   - Source : *Utiliser le docker-compose.yml existant*
   - Passe l'écran « Portail web » → **Terminé**.

   Container Manager télécharge `ghcr.io/jgondellier/mon-administratif` et démarre deux
   conteneurs : `mon-administratif` (l'appli) et `admin-watchtower` (les mises à jour).
4. Ouvre `http://IP-DU-NAS:8502`. Si le pare-feu DSM est actif, autorise le port 8502 pour ton
   réseau local.

Si le téléchargement de l'image échoue (« denied »), l'image n'est pas encore publique : sur
GitHub, profil → **Packages** → `mon-administratif` → **Package settings** → **Change
visibility** → *Public*. À faire une seule fois.

Sans connexion configurée, l'appli est ouverte à quiconque atteint le port : réseau local
uniquement tant que l'étape suivante n'est pas faite.

## Exposer sur Internet

Même principe que pea-tracker, quatre couches **dans cet ordre** :

| Couche | Protège contre |
|---|---|
| 1. Connexion dans l'appli (Google ou mot de passe + code) | accès par quelqu'un d'autre |
| 2. HTTPS via le proxy inversé du Synology | interception du mot de passe et des documents |
| 3. Pare-feu DSM limité à la France | la plupart des robots qui scannent Internet |
| 4. Seul le port 443 ouvert sur la box | exposition du reste du NAS |

### 1. Activer la connexion

Dans les deux cas, ajoute dans `admin.env` une ligne `AUTH_COOKIE_SECRET=` suivie d'au moins
32 caractères aléatoires (l'option B la génère pour toi).

**Option A, compte Google (recommandée)** : pas de mot de passe à gérer, la double
authentification de ton compte Google s'applique, session de 30 jours.

1. [console.cloud.google.com](https://console.cloud.google.com) → tu peux réutiliser le projet
   de pea-tracker ou en créer un.
2. **Identifiants → Créer des identifiants → ID client OAuth** : type *Application Web*, URI de
   redirection autorisé : `https://admin.TONNOM.synology.me/oauth2callback`.
3. Dans `admin.env` :
   ```
   AUTH_MODE=google
   AUTH_REDIRECT_URI=https://admin.TONNOM.synology.me/oauth2callback
   AUTH_COOKIE_SECRET=<au moins 32 caractères aléatoires>
   GOOGLE_CLIENT_ID=<ID client>
   GOOGLE_CLIENT_SECRET=<code secret du client>
   AUTH_ALLOWED_EMAILS=ton.adresse@gmail.com
   ```
   Seules les adresses de `AUTH_ALLOWED_EMAILS` entrent ; une liste vide ne laisse entrer personne.

**Option B, mot de passe + code à 6 chiffres** : onglet **Réglages** de l'appli (visible tant
qu'aucune connexion n'est configurée, donc en réseau local). Choisis un mot de passe de 12
caractères ou plus, scanne le QR code avec ton appli d'authentification (Google
Authenticator, Microsoft Authenticator, Bitwarden…) et copie les quatre lignes affichées dans
`admin.env`. En ligne de commande : `docker exec -it mon-administratif python auth.py`.
Protections : hachage Argon2, blocage d'une adresse 15 min après 5 échecs, blocage général après
20 échecs en une heure depuis Internet (le réseau local n'est jamais concerné : un attaquant ne
peut pas t'empêcher de te connecter depuis chez toi), déconnexion après 1 h d'inactivité. Une fois le HTTPS en place, ajoute
`AUTH_COOKIE_SECURE=1`.

Puis Container Manager → Projet → **Arrêter** → **Démarrer**, et vérifie en réseau local que
l'écran de connexion apparaît.

### 2. HTTPS avec le proxy inversé du Synology

1. **Nom de domaine** : si `TONNOM.synology.me` existe déjà pour pea-tracker, son certificat
   couvre aussi `admin.TONNOM.synology.me`. Sinon : Panneau de configuration → **Accès externe
   → DDNS → Ajouter** → *Synology* → coche le certificat Let's Encrypt.
2. **Proxy inversé** : Panneau de configuration → **Portail de connexion → Avancé → Proxy
   inversé → Créer** :
   - Source : **HTTPS**, nom d'hôte `admin.TONNOM.synology.me`, port **443**, **Activer HSTS** ;
   - Destination : **HTTP**, `localhost`, port **8502**.

   (Pas besoin de l'en-tête WebSocket, contrairement à pea-tracker.)
3. **Certificat** : **Sécurité → Certificat → Paramètres** → associe le certificat
   `TONNOM.synology.me` à `admin.TONNOM.synology.me`.
4. Dans `docker-compose.yml`, remets `"127.0.0.1:8502:8000"` (valeur par défaut) : l'appli n'est
   alors joignable qu'à travers le proxy HTTPS, plus directement par le port 8502. Ajoute aussi
   `AUTH_COOKIE_SECURE=1` dans `admin.env`.

### 3 et 4. Pare-feu et box

Identiques à pea-tracker : pare-feu DSM (réseau local autorisé, port 443 depuis la France,
le reste refusé) et seul le port 443 redirigé sur la box. N'ouvre jamais 8502.

### Vérifier

Depuis le téléphone en 4G : `https://admin.TONNOM.synology.me` affiche le cadenas puis l'écran de
connexion, et `http://TON-IP-PUBLIQUE:8502` ne répond pas.

## Mettre à jour

L'appli vérifie GitHub toutes les 6 heures (10 minutes après un échec) et affiche un bandeau quand
une version sort. Pour ne pas attendre : **Réglages → Vérifier maintenant**.

- **Sur demande** (par défaut) : bouton **Mettre à jour** du bandeau (ou onglet **Réglages**).
  Watchtower télécharge l'image et redémarre l'appli ; recharge la page au bout d'une minute.
  Rien ne s'installe sans ton clic : tu lis d'abord les nouveautés.
- **Automatique chaque nuit**, si tu préfères : ajoute à la commande de `admin-watchtower` dans
  `docker-compose.yml` : `--http-api-periodic-polls --schedule "0 30 4 * * *"`.
- **À la main** : Container Manager → **Projet** → `mon-administratif` → **Arrêter** → onglet
  **Image** → `ghcr.io/jgondellier/mon-administratif` → **Mettre à jour** → relance le projet.

Ce Watchtower ne touche qu'aux conteneurs de ce projet (étiquette `scope=mon-administratif`) ;
celui de pea-tracker continue de gérer pea-tracker.

## Brancher ton dossier de documents

Depuis la 1.3, l'appli ne reçoit plus de fichiers : elle **lit ton arborescence existante**, par
exemple ton Google Drive synchronisé sur le NAS par **Cloud Sync**. Pour ajouter un document, tu le
déposes dans le bon dossier de Google Drive (depuis le téléphone, le PC ou le scanner) ; l'appli
le trouve à l'analyse suivante.

1. **Trouve le chemin du dossier sur le NAS** : Cloud Sync → ta connexion Google Drive →
   **Paramètres** → *Chemin local*, par exemple `/CloudSync/GoogleDrive` dans File Station, soit
   `/volume1/CloudSync/GoogleDrive` pour Docker (clic droit → **Propriétés** dans File Station
   affiche l'emplacement complet). Tu peux viser un sous-dossier, par exemple ton dossier personnel.
2. Dans `docker-compose.yml`, mets ce chemin à gauche de `:/srv/documents:ro`. Le `:ro` (lecture
   seule) garantit que l'appli ne peut **rien créer, modifier ni supprimer** dans ton Drive.
3. Container Manager → **Projet** → **Action → Construire** (ou Arrêter puis Démarrer).
4. Onglet **Dossier** de l'appli → **Analyser le dossier maintenant**. Ensuite l'analyse repasse
   toute seule toutes les heures (`ADMIN_SCAN_MINUTES` dans `admin.env` pour changer).

Ce que fait l'analyse :

- **Inventaire** (quelques secondes, même pour des milliers de fichiers) : chaque PDF ou image
  reçoit une fiche **À classer**, pré-remplie d'après **son chemin** :
  - le **bien** : le dossier réglé dans la fiche du bien (Locatif → Modifier → *Dossier du bien*,
    par exemple `Appartements/Pinel`), ou à défaut un dossier qui porte le nom du bien. Régler ou
    changer ce dossier met aussi à jour les fiches **déjà à classer** (les fiches validées ne
    bougent pas) ;
  - la **catégorie** d'après le nom des dossiers : `Feuille de paie` → salaire, `Syndic` ou `AG`
    → charges de copropriété, `Assurance Proprietaire` → PNO, `pret` → prêt, `Locataire` → bail,
    `Impots` → impôt sur le revenu, ou taxe foncière sous le dossier d'un bien… (liste
    `CHEMIN_CATEGORIES` dans `app/dossier.py`) ;
  - la **date** d'après le nom du fichier (`2024-03-15`, `15-03-2024`, `2024-03`), sinon l'année
    d'un dossier (`Impots/2023`), sinon la date de modification ;
  - le **libellé** : le nom du fichier.
- **Lecture** (plus long la première fois) : texte des PDF, reconnaissance des caractères pour
  les scans, puis les fiches encore à classer sont complétées (émetteur, montant, date, n° de
  contrat…, voir [Lecture automatique](#lecture-automatique-des-documents)). Compte quelques
  secondes par scan sur un DS718+ : pour un gros Drive, la première lecture peut prendre des heures ;
  l'appli reste utilisable pendant ce temps.

Dans l'onglet **Dossier**, les fiches à classer sont **regroupées par dossier** : ouvre-en une
pour la corriger, ou **Valider tel quel** tout un dossier bien rangé d'un coup.

- **Fichier déplacé ou renommé** dans Drive : reconnu à son empreinte, il garde sa fiche (et sa
  validation).
- **Fichier supprimé** (ou sorti des dossiers synchronisés) :
  - fiche **encore à classer** : supprimée. Si le fichier revient, il repart en « À classer » ;
  - fiche **validée** : conservée (elle compte toujours dans les totaux) et marquée **fichier
    introuvable** (accueil et onglet Dossier). S'il revient, il est rattaché de nouveau. Sinon,
    rattache la fiche à un autre fichier ou supprime-la.
- **Supprimer une fiche** ne touche jamais au fichier, et la fiche ne revient pas.
- **Dossiers exclus** (photos, modèles, billets…) : bouton **Exclure ce dossier** sur un groupe
  « À classer », ou carte **Dossiers exclus** de l'onglet Dossier pour exclure un dossier plus haut
  (par exemple `Animaux`). Aucune fiche n'est créée dans ces dossiers et leurs sous-dossiers ; les
  fiches à classer qui s'y trouvent sont supprimées, les fiches validées conservées. Un fichier
  validé déplacé dans un dossier exclu garde sa fiche. **Ne plus exclure** : les fichiers repartent
  en « À classer » à l'analyse suivante.
- Ignorés : fichiers et dossiers cachés, `@eaDir` (vignettes Synology), `#recycle`, et tout ce
  qui n'est ni PDF ni image (les Google Docs, Sheets et fichiers Word ne sont pas lus).

Une fiche sans fichier (loyer payé en espèces…) se crée toujours avec **+ Ajouter**. Pour
rattacher un fichier à une fiche ou à un contrat, tape quelques mots de son nom ou de son dossier
dans le champ **Chercher un fichier du dossier**.

## Migrer depuis la 1.2

1. Remplace `docker-compose.yml` par celui du dépôt, en y gardant tes réglages (port) et en mettant
   le chemin de ton dossier de documents (voir ci-dessus).
2. Projet → **Action → Construire**.

Tes fiches ne bougent pas. Les fichiers déjà envoyés avec les versions précédentes restent dans
`data/fichiers` et s'ouvrent toujours. S'ils sont aussi dans ton Drive, les deux coexistent : tu
peux supprimer les anciennes fiches en double.

## Migrer depuis la 1.1

La 1.2 sépare les secrets et change `docker-compose.yml` ; Watchtower ne met à jour que
l'image, donc ces étapes sont à faire une fois, à la main :

1. Container Manager → **Projet** → `mon-administratif` → **Arrêter**.
2. Dans `docker/mon-administratif`, crée `watchtower.env` avec une seule ligne : la ligne
   `WATCHTOWER_HTTP_API_TOKEN=…` de ton `admin.env` (garde-la aussi dans `admin.env`).
3. Remplace `docker-compose.yml` par celui du dépôt. Si l'appli n'est pas encore derrière le
   proxy HTTPS, remets `"8502:8000"` à la place de `"127.0.0.1:8502:8000"`.
4. Projet → **Action → Construire** (ou Nettoyer puis Démarrer) pour appliquer le nouveau fichier.

Les données (`data/`) ne bougent pas.

## Utiliser l'appli

1. **Locatif → + Bien** pour chaque appartement. La liste des pièces attendues se remplit selon
   le régime (LMNP : 12 loyers, taxe foncière, CFE, PNO, 4 appels de charges, intérêts
   d'emprunt, assurance emprunteur, honoraires comptable) : adapte-la à ton cas. Pour un Pinel,
   indique la date de fin d'engagement : l'accueil t'alerte un an avant.
2. **Contrats** : assurances, énergie, box, prêts, avec n° de contrat et date d'échéance.
3. Dépose tes documents dans ton dossier Google Drive au fil de l'eau ; valide-les dans l'onglet
   **Dossier**. Dans la fiche de chaque bien, indique son dossier (par exemple `Appartements/Pinel`).
4. En début d'année, **Locatif → Dossier comptable (.zip)** : toutes les pièces du bien,
   renommées « 01 2026-01-10 Charges de copropriete Syndic.pdf », et un récapitulatif CSV avec
   la liste des pièces reçues / attendues, à envoyer au cabinet.

La recherche de l'accueil couvre tout : « assureur logement », « EDF », « fiche de paie mars ».

## Lecture automatique des documents

Sans IA et sans rien envoyer hors du NAS :

1. **PDF « texte »** (factures téléchargées, fiches de paie, avis d'impôt) : le texte est extrait
   directement (poppler), instantanément.
2. **PDF scanné ou photo** : la page est convertie en image puis lue par **Tesseract** (OCR, en
   français). Compte quelques secondes par page sur un DS718+ ; seules les 3 premières pages sont lues.
3. Des règles devinent l'**émetteur** (TotalEnergies, EDF, Suez, Veolia, BNP Paribas, assureurs,
   impôts…), le **type** (fiche de paie, taxe foncière, appel de charges, quittance, tableau
   d'amortissement…), le **montant** (« Net payé » sur une fiche de paie, « Total à payer » /
   « Montant TTC » sur une facture), la **date**, la **période**, les **n° de contrat / client /
   PDL** et le **bien** (son adresse ou son nom apparaît dans le document).

Le texte lu est conservé : la recherche de l'accueil trouve aussi un mot présent *dans* le
document (un n° de contrat, un nom de rue…).

Les fichiers sont lus là où ils sont rangés : voir [Brancher ton dossier de documents](#brancher-ton-dossier-de-documents).
Le texte lu complète les indices tirés du chemin : le chemin décide du bien et de la catégorie
(c'est toi qui as rangé le fichier), sauf si le texte reconnaît un type précis (fiche de paie,
taxe foncière, appel de charges…) ; le texte décide de l'émetteur, du montant et de la date.

Pour ajouter un fournisseur ou corriger une facture mal lue : listes `FOURNISSEURS`, `TYPES` et
`MONTANTS` dans `app/lecture.py`, puis une nouvelle version.

## Sauvegarder

Les fiches sont dans `/docker/mon-administratif/data` (`admin.db`, et `fichiers/` pour les
documents envoyés avant la 1.3). Les documents eux-mêmes restent dans ton dossier Cloud Sync, qui
est aussi dans Google Drive. Ajoute les deux à **Hyper Backup** : une synchronisation n'est pas une
sauvegarde (un fichier supprimé dans Drive l'est aussi sur le NAS).

## Développer

```bash
pip install --require-hashes -r requirements.lock && pip install pytest reportlab pillow
# + paquets système poppler-utils, tesseract-ocr et tesseract-ocr-fra pour la lecture des documents
python -m pytest                                   # tests
cd app && ADMIN_DATA_DIR=../data ADMIN_SOURCE_DIR=/chemin/vers/des/documents uvicorn main:app --reload
# ou avec Docker, à partir du code local :
docker compose -f docker-compose.yml -f docker-compose.build.yml up -d --build
```

| Fichier | Rôle |
|---|---|
| `app/main.py` | serveur FastAPI : API, fichiers, connexion, mise à jour |
| `app/store.py` | base SQLite, fichiers de l'arborescence |
| `app/dossier.py` | analyse du dossier de documents, indices tirés des chemins |
| `app/referentiel.py` | catégories, types de contrats, pièces attendues par régime |
| `app/export.py` | dossier comptable zip |
| `app/lecture.py` | lecture des PDF et photos (texte, OCR) et règles par fournisseur |
| `app/auth.py` | connexion Google ou mot de passe + code |
| `app/maj.py` | détection des versions GitHub, appel à Watchtower |
| `app/static/` | interface (HTML + JavaScript, sans dépendance) |

## Publier une nouvelle version

1. Modifie le code, ajoute une section `## X.Y.Z` en haut de `CHANGELOG.md`.
2. Si tu as changé `requirements.txt`, régénère le fichier verrouillé :
   `uv pip compile requirements.txt --universal --python-version 3.12 --generate-hashes -o requirements.lock`.
3. Mets le même numéro dans `VERSION` et pousse sur `main`.

Le workflow *Publier une version* lance les tests, construit l'image (amd64 et arm64), la publie
sur `ghcr.io/jgondellier/mon-administratif` (`X.Y.Z` et `latest`) et crée la release GitHub. Les
applis installées la détectent dans les 6 heures et affichent le bouton « Mettre à jour ».

**Chaîne de construction figée** : les actions GitHub sont référencées par leur empreinte (et non
par une étiquette modifiable), les bibliothèques Python ont des versions exactes et des
empreintes vérifiées à l'installation (`requirements.lock`). Dependabot propose chaque mois,
sans rien installer, les mises à jour des actions et de l'image Python de base.
