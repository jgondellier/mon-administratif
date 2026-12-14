# Nouveautés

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
