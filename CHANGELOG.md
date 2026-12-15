# Nouveautés

## 1.4.2

- Régler (ou changer) le **dossier d'un bien** rattache aussitôt à ce bien les fiches **déjà à
  classer** rangées dessous, avec la catégorie locative (taxe foncière, assurance PNO…). Les fiches
  validées ne changent pas. Supprimer un bien ou changer son dossier détache ses fiches à classer.

## 1.4.1

- **Réglages → Vérifier maintenant** : cherche tout de suite une nouvelle version sur GitHub, sans
  attendre la vérification des 6 heures, et indique la date de la dernière vérification.
- Si GitHub est injoignable, nouvel essai au bout de 10 minutes (au lieu de 6 heures), et la
  dernière version connue reste affichée.

## 1.4.0 — dossiers exclus

- **Exclure des dossiers** de l'arborescence (photos, modèles, billets…) : bouton « Exclure ce
  dossier » sur chaque groupe à classer, et carte « Dossiers exclus » dans l'onglet Dossier.
  Aucune fiche n'y est créée ; les fiches à classer existantes sont supprimées, les fiches validées
  conservées. Les fichiers ne sont jamais touchés.

## 1.3.1

- Un fichier supprimé du dossier dont la fiche est **encore à classer** : la fiche est supprimée
  (au lieu d'être marquée « introuvable »). Les fiches validées restent conservées et marquées
  « fichier introuvable ». Les fiches à classer déjà introuvables sont nettoyées à la première analyse.

## 1.3.0 — ton arborescence de documents

⚠️ Change `docker-compose.yml` : suis « Migrer depuis la 1.2 » dans le README.

- **L'appli lit ton arborescence existante** (par exemple Google Drive synchronisé par Cloud Sync),
  montée en **lecture seule** : rien n'est jamais copié, modifié ni supprimé dans tes dossiers.
- **Plus d'envoi de fichiers depuis l'appli** : pour ajouter un document, dépose-le dans le bon
  dossier de Drive. L'onglet **Importer** devient **Dossier**.
- Analyse automatique toutes les heures (et bouton « Analyser le dossier maintenant ») : chaque
  nouveau fichier reçoit une fiche **à classer**, pré-remplie d'après son **chemin** (bien,
  catégorie, date) puis d'après son contenu.
- Fiches à classer **regroupées par dossier**, avec validation d'un dossier entier d'un coup.
- **Fichier déplacé ou renommé** : reconnu à son empreinte, il garde sa fiche. **Fichier
  supprimé** : la fiche est conservée et marquée « fichier introuvable ».
- Fiche d'un bien : nouveau champ **Dossier du bien** (par exemple `Appartements/Pinel`).
- Rattacher un fichier à une fiche ou à un contrat : recherche par nom ou par dossier.

## 1.2.0 — sécurité

⚠️ Change la configuration : suis « Migrer depuis la 1.1 » dans le README.

Mêmes protections que pea-tracker 2.5.1 :

- **Un fichier de secrets par conteneur** (`admin.env`, `watchtower.env`) : Watchtower, qui
  pilote Docker, ne voit plus les secrets de connexion de l'appli.
- **Mise à jour sur demande** : Watchtower n'installe plus rien seul la nuit, seulement au clic
  sur « Mettre à jour ».
- **Chaîne de construction figée** : actions GitHub par empreinte, bibliothèques Python
  verrouillées avec empreintes vérifiées à l'installation, Dependabot pour les mises à jour.
- Appli liée à `127.0.0.1` (accès par le proxy HTTPS), `no-new-privileges` sur les conteneurs.
- Le réseau local n'est plus compté dans le blocage général après 20 échecs : un attaquant ne
  peut plus t'empêcher de te connecter depuis chez toi.

## 1.1.0

- **Lecture automatique des documents, sans IA** : le texte des PDF est extrait sur le NAS, et
  les PDF scannés ou photos passent par la reconnaissance de caractères (Tesseract, français).
  Émetteur, catégorie, montant, date, période, n° de contrat / client et bien concerné sont
  pré-remplis ; règles dédiées pour TotalEnergies, EDF, Suez, Veolia, fiches de paie, taxe
  foncière, appels de charges, quittances, assurances, prêts.
- **Onglet Importer** : dépose des dizaines de documents d'un coup (par exemple tes scans
  Google Drive). Ils arrivent dans **À classer**, à vérifier et valider ; ils ne comptent dans
  les totaux et les pièces locatives qu'une fois validés.
- **Recherche dans le contenu** des documents (n° de contrat, adresse…).
- Un fichier choisi puis abandonné dans le formulaire n'encombre plus le NAS.

## 1.0.0

- Première version installable sur un Synology (Docker).
- **Documents** : fiches de paie, factures d'énergie, assurances, impôts… avec le fichier PDF ou
  la photo, classés par catégorie, montant, date, émetteur et bien concerné ; recherche et filtres.
- **Contrats** : assureurs, fournisseurs, prêts, avec n° de contrat, coût, contact et date
  d'échéance ; alerte 60 jours avant le renouvellement.
- **Gestion locative** : une fiche par bien (LMNP, Pinel, location nue), pièces attendues
  chaque année avec suivi « reçues / attendues », alerte de fin d'engagement Pinel,
  **dossier comptable** en zip (pièces renommées + récapitulatif CSV).
- **Rapports** : revenus et dépenses par mois, par catégorie et par bien.
- **Connexion** par compte Google ou mot de passe + code à 6 chiffres, mises à jour
  automatiques avec Watchtower et bouton « Mettre à jour » dans l'appli.
