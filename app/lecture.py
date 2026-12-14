"""Lecture des documents sans IA : extraction du texte, OCR si besoin, puis règles simples.

1. PDF « texte » : pdftotext (poppler), ou pypdf à défaut. Instantané.
2. PDF scanné ou photo : rendu de la page en image (pdftoppm) puis OCR Tesseract en français.
3. analyser(texte) devine l'émetteur, la catégorie, le montant, la date, la période et les
   références avec des expressions régulières. Les règles des fournisseurs sont dans FOURNISSEURS
   et TYPES : c'est là qu'on ajoute un fournisseur ou qu'on corrige une facture mal lue.
"""
from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
import unicodedata
from datetime import date
from pathlib import Path

PAGES_MAX = 3            # pages lues au maximum (les montants sont en première page)
TEXTE_MIN = 60           # en dessous, le PDF est considéré comme scanné → OCR
TIMEOUT_OCR = 120


# ------------------------------------------------------------------ extraction
def _cmd(*args: str, timeout: int = 60) -> str:
    r = subprocess.run(args, capture_output=True, timeout=timeout, check=False)
    return r.stdout.decode("utf-8", "replace")


def texte_pdf(chemin: Path) -> str:
    if shutil.which("pdftotext"):
        return _cmd("pdftotext", "-layout", "-l", str(PAGES_MAX), str(chemin), "-")
    try:
        from pypdf import PdfReader

        lecteur = PdfReader(str(chemin))
        return "\n".join((p.extract_text() or "") for p in lecteur.pages[:PAGES_MAX])
    except Exception:
        return ""


def ocr_disponible() -> bool:
    return bool(shutil.which("tesseract"))


def _ocr_image(chemin: Path) -> str:
    return _cmd("tesseract", str(chemin), "stdout", "-l", "fra", "--psm", "3", timeout=TIMEOUT_OCR)


def ocr_pdf(chemin: Path) -> str:
    if not (ocr_disponible() and shutil.which("pdftoppm")):
        return ""
    with tempfile.TemporaryDirectory() as tmp:
        _cmd("pdftoppm", "-r", "300", "-gray", "-f", "1", "-l", str(PAGES_MAX), "-png", str(chemin), f"{tmp}/p", timeout=TIMEOUT_OCR)
        return "\n".join(_ocr_image(p) for p in sorted(Path(tmp).glob("p*.png")))


def extraire(chemin: Path, type_: str) -> tuple[str, str]:
    """Texte du document et méthode utilisée : 'texte', 'ocr' ou 'aucune'."""
    if type_ == "application/pdf":
        t = texte_pdf(chemin)
        if len(t.strip()) >= TEXTE_MIN:
            return t, "texte"
        t2 = ocr_pdf(chemin)
        return (t2, "ocr") if t2.strip() else (t, "texte" if t.strip() else "aucune")
    if type_ in ("image/jpeg", "image/png", "image/webp", "image/gif") and ocr_disponible():
        t = _ocr_image(chemin)
        return t, "ocr" if t.strip() else "aucune"
    return "", "aucune"


# ------------------------------------------------------------------ règles
def simplifier(s: str) -> str:
    s = (s or "").replace("€", " eur")
    s = unicodedata.normalize("NFD", s).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[ \t ]+", " ", s)


# (nom affiché, mots-clés (texte simplifié), catégorie par défaut)
FOURNISSEURS = [
    ("TotalEnergies", ["totalenergies", "total direct energie", "total energie gaz"], "elec"),
    ("EDF", ["edf", "electricite de france"], "elec"),
    ("Engie", ["engie"], "elec"),
    ("Ekwateur", ["ekwateur"], "elec"),
    ("Suez", ["suez", "toutsurmoneau", "tout sur mon eau"], "eau"),
    ("Veolia", ["veolia"], "eau"),
    ("Saur", ["saur"], "eau"),
    ("Orange", ["orange sa", "sosh", "orange.fr"], "internet"),
    ("Free", ["free mobile", "freebox", "free sas"], "internet"),
    ("SFR", ["sfr"], "internet"),
    ("Bouygues Telecom", ["bouygues telecom"], "internet"),
    ("BNP Paribas", ["bnp paribas"], "banque"),
    ("MAIF", ["maif"], "ass_hab"),
    ("MACIF", ["macif"], "ass_hab"),
    ("MAAF", ["maaf"], "ass_hab"),
    ("Matmut", ["matmut"], "ass_hab"),
    ("AXA", ["axa france", "axa "], "ass_hab"),
    ("Allianz", ["allianz"], "ass_hab"),
    ("GMF", ["gmf"], "ass_hab"),
    ("Groupama", ["groupama"], "ass_hab"),
    ("DGFiP", ["direction generale des finances publiques", "impots.gouv", "dgfip"], "ir"),
]

# Type de document : (clé, mots-clés, catégorie, libellé) — testé avant le fournisseur.
TYPES = [
    ("paie", ["bulletin de paie", "bulletin de salaire", "net a payer avant impot", "net paye", "salaire de base"], "salaire", "Fiche de paie"),
    ("tf", ["taxe fonciere", "taxes foncieres"], "tf", "Taxe foncière"),
    ("th", ["taxe d'habitation", "taxe d habitation"], "th", "Taxe d'habitation"),
    ("cfe", ["cotisation fonciere des entreprises"], "cfe", "CFE"),
    ("ir", ["impot sur le revenu", "avis d'impot", "avis d impot"], "ir", "Impôt sur le revenu"),
    ("copro", ["appel de fonds", "appel de charges", "appel provisionnel", "syndic de copropriete", "charges de copropriete"], "copro", "Appel de charges"),
    ("quittance", ["quittance de loyer"], "loyer", "Quittance de loyer"),
    ("pno", ["proprietaire non occupant"], "ass_pno", "Assurance PNO"),
    ("emp", ["assurance emprunteur", "assurance de pret", "assurance des emprunteurs"], "ass_emp", "Assurance emprunteur"),
    ("amortissement", ["tableau d'amortissement", "tableau d amortissement", "echeancier de pret", "releve annuel des interets"], "interets", "Intérêts d'emprunt"),
    ("gestion", ["compte rendu de gestion", "honoraires de gestion"], "gestion", "Compte rendu de gestion"),
    ("auto", ["assurance automobile", "vehicule assure", "carte verte"], "ass_auto", "Assurance auto"),
    ("hab", ["multirisque habitation", "assurance habitation"], "ass_hab", "Assurance habitation"),
    ("mutuelle", ["mutuelle", "complementaire sante"], "mutuelle", "Mutuelle"),
]

# Montant : libellés par ordre de priorité. Le montant est le premier nombre après le libellé.
MONTANTS = {
    "paie": [r"net paye", r"net a payer avant impot", r"net a payer"],
    "_": [r"(?:montant|total|somme) (?:ttc )?(?:a payer|a regler|du|de votre facture)", r"net a payer", r"montant ttc",
          r"total ttc", r"montant de votre impot", r"montant total", r"total facture", r"reste a payer", r"montant preleve",
          r"montant de l'appel", r"cotisation annuelle", r"prime annuelle", r"total"],
}
SEP = "[ .\u00a0\u202f]"
NOMBRE = (r"(-?\d{1,3}(?:" + SEP + r"\d{3})*,\d{2}|-?\d+[.,]\d{2}"
          r"|\d{1,3}(?:" + SEP + r"\d{3})+(?=\s*eur)|\d+(?=\s*eur))(?:\s*eur)?")

MOIS = {m: i for i, m in enumerate(["janvier", "fevrier", "mars", "avril", "mai", "juin", "juillet", "aout",
                                    "septembre", "octobre", "novembre", "decembre"], 1)}
D_NUM = r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{2,4})"
D_TXT = r"(\d{1,2})(?:er)? (" + "|".join(MOIS) + r") (\d{4})"


def montant_fr(s: str) -> float | None:
    s = s.replace(" ", " ").replace(" ", " ").strip()
    if "," in s:
        s = s.replace(" ", "").replace(".", "").replace(",", ".")
    else:
        s = s.replace(" ", "")
    try:
        return round(float(s), 2)
    except ValueError:
        return None


def _date(j: str, m: str, a: str) -> str | None:
    try:
        a_ = int(a) + (2000 if len(a) == 2 else 0)
        mois = MOIS[m] if m in MOIS else int(m)
        return date(a_, mois, int(j)).isoformat()
    except (ValueError, KeyError):
        return None


def _dates(t: str) -> list[tuple[int, str]]:
    """(position, date ISO) de toutes les dates du texte simplifié."""
    res = [(x.start(), _date(*x.groups())) for x in re.finditer(D_NUM, t)]
    res += [(x.start(), _date(*x.groups())) for x in re.finditer(D_TXT, t)]
    return sorted((p, d) for p, d in res if d and 1990 <= int(d[:4]) <= date.today().year + 2)


def trouver_montant(t: str, cle: str) -> float | None:
    for lib in MONTANTS.get(cle, []) + MONTANTS["_"]:
        for m in re.finditer(lib + r"[^\d\n-]{0,40}" + NOMBRE, t):
            v = montant_fr(m.group(1))
            if v is not None and v != 0:
                return abs(v)
    return None


def trouver_date(t: str, cle: str) -> str | None:
    periode = re.search(r"(?:periode )?du " + D_NUM + r" au " + D_NUM, t)
    if cle == "paie" and periode:
        return _date(*periode.groups()[3:])
    for lib in [r"date (?:de la )?(?:facture|d'emission|d emission|d'etablissement|du document)", r"emise? le", r"facture du",
                r"date d'echeance|echeance", r"paris, le|le"]:
        m = re.search(lib + r"\s*:?\s*(?:" + D_NUM + "|" + D_TXT + ")", t)
        if m:
            g = [x for x in m.groups() if x]
            d = _date(*g[:3])
            if d:
                return d
    ds = _dates(t)
    return ds[0][1] if ds else None


def type_document(texte: str) -> tuple[str, str, str] | None:
    """(clé, catégorie, libellé) si le texte correspond à un type précis de document (fiche de paie, taxe foncière…)."""
    t = simplifier(texte)
    return next(((k, cat, lab) for k, mots, cat, lab in TYPES if any(m in t for m in mots)), None)


def analyser(texte: str, biens: list[dict] | None = None) -> dict:
    """Champs devinés d'après le texte. Rien n'est garanti : l'utilisateur valide."""
    t = simplifier(texte)
    res: dict = {}
    if not t.strip():
        return res
    type_ = type_document(t)
    four = next(((nom, cat) for nom, mots, cat in FOURNISSEURS if any(re.search(r"(?<![a-z])" + re.escape(m), t) for m in mots)), None)

    cle = type_[0] if type_ else "_"
    if type_:
        res["cat"] = type_[1]
    elif four:
        res["cat"] = four[1]
    if four:
        res["emetteur"] = four[0]
    if cle == "paie":
        m = re.search(r"(?:employeur|raison sociale)\s*:?\s*([^\n]{3,40})", texte, re.I)
        if m and not four:
            res["emetteur"] = m.group(1).strip()

    v = trouver_montant(t, cle)
    if v is not None:
        res["montant"] = v
    d = trouver_date(t, cle)
    if d:
        res["date"] = d

    notes = []
    p = re.search(r"du " + D_NUM + r" au " + D_NUM, t)
    if p:
        d1, d2 = _date(*p.groups()[:3]), _date(*p.groups()[3:])
        if d1 and d2:
            notes.append(f"Période du {d1[8:]}/{d1[5:7]}/{d1[:4]} au {d2[8:]}/{d2[5:7]}/{d2[:4]}")
    for lib, nom in [(r"n[°o]? ?(?:de )?contrat", "Contrat"), (r"(?:n[°o]? ?|reference |ref\.? )client", "Client"),
                     (r"n[°o]? ?(?:de )?(?:la )?facture", "Facture"), (r"n[°o]? ?(?:de )?(?:pdl|point de livraison)", "PDL"),
                     (r"reference de l'avis|numero fiscal", "Réf. fiscale")]:
        m = re.search(lib + r"\s*:?\s*([a-z0-9][a-z0-9 /-]{3,24}[a-z0-9])", t)
        if m:
            notes.append(f"{nom} : {m.group(1).upper().strip()}")
    if notes:
        res["notes"] = " · ".join(notes)

    # Bien concerné : nom ou adresse du bien présents dans le texte
    for b in biens or []:
        cles = [simplifier(b.get("adresse") or "")[:25], simplifier(b.get("name") or "")]
        if any(len(c) >= 6 and c in t for c in cles):
            res["bienId"] = b["id"]
            break

    from referentiel import CATEGORIE

    if res.get("cat") in CATEGORIE:
        res["sens"] = CATEGORIE[res["cat"]]["s"]
    titre = type_[2] if type_ else (CATEGORIE.get(res.get("cat"), {}).get("lab", "Document"))
    if four and not type_:
        titre = f"{titre} {four[0]}" if four[0].lower() not in titre.lower() else titre
    if res.get("date"):
        mois = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre"]
        titre += f" {mois[int(res['date'][5:7]) - 1]} {res['date'][:4]}" if cle in ("paie", "_", "copro", "quittance") else f" {res['date'][:4]}"
    res["title"] = titre
    return res
