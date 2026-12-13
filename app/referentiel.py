"""Catégories de documents, types de contrats, régimes locatifs et pièces attendues par défaut.

Le navigateur les reçoit par /api/referentiel : c'est la seule liste à modifier pour ajouter
une catégorie.
"""
from __future__ import annotations

# (groupe, [(clé, libellé, sens)]) ; sens : in = revenu, out = dépense, none = sans montant
CATEGORIES: list[tuple[str, list[tuple[str, str, str]]]] = [
    ("Revenus", [
        ("salaire", "Salaire / fiche de paie", "in"),
        ("loyer", "Loyer encaissé", "in"),
        ("aides", "Aides / allocations", "in"),
        ("rev_autre", "Autre revenu", "in"),
    ]),
    ("Logement et énergie", [
        ("elec", "Électricité / gaz", "out"),
        ("eau", "Eau", "out"),
        ("internet", "Internet / téléphone", "out"),
    ]),
    ("Assurances", [
        ("ass_hab", "Assurance habitation", "out"),
        ("ass_pno", "Assurance PNO (propriétaire non occupant)", "out"),
        ("ass_auto", "Assurance auto / moto", "out"),
        ("ass_emp", "Assurance emprunteur", "out"),
        ("mutuelle", "Mutuelle / santé", "out"),
    ]),
    ("Impôts et taxes", [
        ("tf", "Taxe foncière", "out"),
        ("th", "Taxe d'habitation", "out"),
        ("ir", "Impôt sur le revenu", "out"),
        ("cfe", "CFE", "out"),
    ]),
    ("Immobilier locatif", [
        ("copro", "Charges de copropriété", "out"),
        ("interets", "Intérêts / échéancier de prêt", "out"),
        ("gestion", "Frais de gestion locative", "out"),
        ("compta", "Honoraires comptable", "out"),
        ("travaux", "Travaux / entretien", "out"),
        ("mobilier", "Mobilier / équipement", "out"),
    ]),
    ("Divers", [
        ("banque", "Frais bancaires", "out"),
        ("dep_autre", "Autre dépense", "out"),
    ]),
    ("Documents sans montant", [
        ("avis", "Avis d'imposition", "none"),
        ("bail", "Bail / état des lieux", "none"),
        ("attest", "Attestation / relevé", "none"),
        ("doc_autre", "Autre document", "none"),
    ]),
]

CATEGORIE = {k: {"lab": lab, "s": s, "g": g} for g, items in CATEGORIES for k, lab, s in items}

# (clé, libellé, mots-clés pour la recherche)
CONTRATS = [
    ("hab", "Assurance habitation (logement)", "assureur assurance logement maison appartement mrh multirisque"),
    ("pno", "Assurance PNO", "assureur assurance proprietaire non occupant location"),
    ("auto", "Assurance auto / moto", "assureur assurance voiture vehicule"),
    ("emp", "Assurance emprunteur", "assureur pret credit"),
    ("mutuelle", "Mutuelle / prévoyance", "sante complementaire"),
    ("energie", "Électricité / gaz", "energie fournisseur edf engie"),
    ("eau", "Eau", "eau"),
    ("telecom", "Internet / mobile", "box fibre telephone operateur"),
    ("credit", "Prêt immobilier / crédit", "banque emprunt pret"),
    ("gestion", "Agence / gestion locative", "agence gestionnaire"),
    ("compta", "Cabinet comptable", "expert comptable lmnp"),
    ("autre", "Autre", ""),
]

REGIMES = {"lmnp": "LMNP", "pinel": "Pinel", "nu": "Location nue", "autre": "Autre"}

# Pièces attendues chaque année, par régime : (catégorie, nombre par an)
DEFAUTS = {
    "lmnp": [("loyer", 12), ("tf", 1), ("cfe", 1), ("ass_pno", 1), ("copro", 4), ("interets", 1), ("ass_emp", 1), ("compta", 1)],
    "pinel": [("loyer", 12), ("tf", 1), ("ass_pno", 1), ("copro", 4), ("interets", 1), ("ass_emp", 1)],
    "nu": [("loyer", 12), ("tf", 1), ("ass_pno", 1), ("copro", 4)],
    "autre": [("loyer", 12)],
}


def referentiel() -> dict:
    return {
        "categories": [[g, [list(i) for i in items]] for g, items in CATEGORIES],
        "contrats": [list(c) for c in CONTRATS],
        "regimes": REGIMES,
        "defauts": {k: [list(x) for x in v] for k, v in DEFAUTS.items()},
    }


def annee(date: str | None) -> int:
    try:
        return int((date or "")[:4])
    except ValueError:
        return 0


def pieces_attendues(bien: dict, documents: list[dict], an: int) -> list[dict]:
    """Pour chaque pièce attendue du bien : nombre reçu dans l'année et statut."""
    res = []
    for e in bien.get("expected") or []:
        cat, n = e.get("cat"), max(1, int(e.get("n") or 1))
        recu = sum(1 for d in documents if not d.get("aClasser") and d.get("bienId") == bien.get("id") and d.get("cat") == cat and annee(d.get("date")) == an)
        res.append({"cat": cat, "n": n, "got": recu, "ok": recu >= n})
    return res
