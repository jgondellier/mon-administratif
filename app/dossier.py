"""Indexation de l'arborescence de documents existante (par exemple synchronisée avec Google Drive).

Le dossier est monté en lecture seule : l'appli ne crée, ne déplace ni ne supprime aucun fichier.
Chaque passage :

1. Inventaire (rapide) : liste les PDF et images, compare taille et date de modification avec la
   base. Un nouveau fichier reçoit une fiche « à classer » pré-remplie d'après son chemin
   (bien, catégorie, année), sauf dans les dossiers exclus. Un fichier déplacé ou renommé est reconnu à son empreinte et garde
   sa fiche. Un fichier disparu est marqué « introuvable » si sa fiche est validée ; ses fiches
   encore à classer sont supprimées.
2. Lecture (lente) : texte des PDF, OCR des scans, puis les fiches encore à classer sont
   complétées (émetteur, montant, date…).
"""
from __future__ import annotations

import hashlib
import os
import re
import threading
import time
import traceback
from datetime import date
from pathlib import Path

import lecture
from referentiel import CATEGORIE
from store import Store, nouvel_id

EXTENSIONS = {
    ".pdf": "application/pdf",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".heic": "image/heic",
}
LECTURE_MAX = 100 * 1024 * 1024        # au-delà, le fichier est indexé mais pas lu

# Catégorie devinée d'après le nom d'un dossier ou du fichier (mots entiers, texte simplifié).
# Testée du dossier le plus profond au plus haut : « Pinel/Impots » → taxe foncière (voir plus bas).
CHEMIN_CATEGORIES: list[tuple[list[str], str]] = [
    (["feuille de paie", "feuilles de paie", "fiche de paie", "fiches de paie", "bulletin de paie", "bulletins de paie",
      "bulletin de salaire", "paie", "salaire", "salaires"], "salaire"),
    (["taxe fonciere", "taxes foncieres", "fonciere"], "tf"),
    (["taxe d habitation", "taxe habitation"], "th"),
    (["cfe"], "cfe"),
    (["avis d imposition", "avis imposition"], "avis"),
    (["assurance proprietaire", "proprietaire non occupant", "pno"], "ass_pno"),
    (["assurance emprunteur", "assurance pret", "assurance credit"], "ass_emp"),
    (["assurance habitation", "multirisque", "mrh"], "ass_hab"),
    (["assurance auto", "assurance voiture", "assurance moto", "carte verte"], "ass_auto"),
    (["mutuelle", "prevoyance", "sante"], "mutuelle"),
    (["syndic", "copropriete", "copro", "ag", "assemblee generale", "appel de fonds", "appels de fonds",
      "charges de copropriete"], "copro"),
    (["pret", "prets", "emprunt", "emprunts", "deblocage fonds", "deblocage des fonds", "tableau d amortissement",
      "amortissement"], "interets"),
    (["loyer", "loyers", "quittance", "quittances"], "loyer"),
    (["bail", "baux", "etat des lieux", "locataire", "locataires"], "bail"),
    (["gestion locative", "agence"], "gestion"),
    (["comptable", "compta", "expert comptable", "liasse", "liasse fiscale"], "compta"),
    (["travaux", "entretien", "reparation", "reparations"], "travaux"),
    (["mobilier", "meubles", "equipement"], "mobilier"),
    (["electricite", "edf", "engie", "gaz", "energie", "totalenergies"], "elec"),
    (["eau", "veolia", "suez", "saur"], "eau"),
    (["internet", "box", "telephone", "mobile", "orange", "free", "sfr", "bouygues"], "internet"),
    (["caf", "allocation", "allocations", "aide", "aides"], "aides"),
    (["impot", "impots", "impot sur le revenu", "fiscal", "fiscalite"], "ir"),
    (["banque", "releve", "releves"], "banque"),
    (["attestation", "attestations"], "attest"),
    (["amende", "amendes"], "dep_autre"),
]
# Sous le dossier d'un bien, ces catégories prennent leur sens locatif.
SOUS_BIEN = {"ir": "tf", "ass_hab": "ass_pno"}
ASSURANCE_SEULE = re.compile(r"^assurances?$")


def ignore(nom: str) -> bool:
    """Dossiers et fichiers techniques : cachés, vignettes Synology (@eaDir), corbeille (#recycle), brouillons Office."""
    return nom.startswith((".", "@", "#", "~$")) or nom.lower() in ("thumbs.db", "desktop.ini")


def normaliser_dossier(d: str) -> str:
    """« /Animaux/ » → « Animaux » ; refuse les remontées (..)."""
    parties = [x for x in str(d or "").replace("\\", "/").split("/") if x and x != "."]
    return "" if ".." in parties else "/".join(parties)


def est_exclu(dossiers: list[str]):
    """Fonction qui dit si un chemin est dans un des dossiers exclus (sans tenir compte des majuscules)."""
    prefixes = [d.lower() + "/" for d in dossiers if d]
    return lambda rel: any(rel.lower().startswith(p) for p in prefixes)


def parcourir(source: Path):
    """(chemin relatif, taille, mtime, type) de chaque PDF ou image de l'arborescence."""
    for racine, dossiers, fichiers in os.walk(source, followlinks=False):
        dossiers[:] = sorted(d for d in dossiers if not ignore(d))
        for nom in sorted(fichiers):
            type_ = EXTENSIONS.get(Path(nom).suffix.lower())
            if not type_ or ignore(nom):
                continue
            p = Path(racine) / nom
            try:
                st = p.stat()
            except OSError:
                continue
            if p.is_symlink() or not st.st_size:
                continue
            yield p.relative_to(source).as_posix(), st.st_size, st.st_mtime, type_


def empreinte(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for bloc in iter(lambda: f.read(1 << 20), b""):
            h.update(bloc)
    return h.hexdigest()


# ------------------------------------------------------------------ indices tirés du chemin
def _mots(s: str) -> str:
    return " " + re.sub(r"[^a-z0-9]+", " ", lecture.simplifier(s)).strip() + " "


def bien_du_chemin(rel: str, biens: list[dict]) -> str:
    """Bien dont le dossier (réglé dans sa fiche) contient le fichier, sinon dont le nom est un dossier du chemin."""
    chemin = _mots(rel)
    for b in biens:
        d = _mots(b.get("dossier") or "")
        if d.strip() and chemin.startswith(d):
            return b["id"]
    segments = [_mots(s) for s in rel.split("/")[:-1]]
    for b in biens:
        nom = _mots(b.get("name") or "")
        if len(nom.strip()) >= 3 and any(nom == s or (len(s.strip()) >= 4 and s in nom) for s in segments):
            return b["id"]
    return ""


def categorie_du_chemin(rel: str, dans_un_bien: bool) -> str:
    # dossiers du plus profond au plus haut, puis le nom du fichier : ton rangement prime sur le nom
    parties = rel.split("/")
    for seg in [*reversed(parties[:-1]), Path(parties[-1]).stem]:
        m = _mots(seg)
        if dans_un_bien and ASSURANCE_SEULE.match(m.strip()):
            return "ass_pno"
        for mots, cat in CHEMIN_CATEGORIES:
            if any(f" {x} " in m for x in mots):
                return SOUS_BIEN.get(cat, cat) if dans_un_bien else cat
    return ""


_D_ISO = re.compile(r"(?<!\d)((?:19|20)\d\d)[-_. ]?(0[1-9]|1[0-2])[-_. ]?(0[1-9]|[12]\d|3[01])(?!\d)")
_D_FR = re.compile(r"(?<!\d)(0[1-9]|[12]\d|3[01])[-_. ](0[1-9]|1[0-2])[-_. ]((?:19|20)\d\d)(?!\d)")
_MOIS_AN = re.compile(r"(?<!\d)((?:19|20)\d\d)[-_. ](0[1-9]|1[0-2])(?!\d)")
_ANNEE = re.compile(r"(?<!\d)((?:19|20)\d\d)(?!\d)")


def _valide(a: str, m: str, j: str) -> str | None:
    try:
        d = date(int(a), int(m), int(j))
    except ValueError:
        return None
    return d.isoformat() if 1990 <= d.year <= date.today().year + 1 else None


def date_du_chemin(rel: str, mtime: float) -> str:
    """Date du nom de fichier (2024-03-15, 15-03-2024, 2024-03), sinon année d'un dossier, sinon date de modification."""
    nom = Path(rel).stem
    for rx, ordre in ((_D_ISO, (0, 1, 2)), (_D_FR, (2, 1, 0))):
        m = rx.search(nom)
        if m:
            g = m.groups()
            d = _valide(g[ordre[0]], g[ordre[1]], g[ordre[2]])
            if d:
                return d
    m = _MOIS_AN.search(nom)
    if m and (d := _valide(m.group(1), m.group(2), "01")):
        return d
    modif = date.fromtimestamp(mtime).isoformat() if mtime else date.today().isoformat()
    for seg in reversed(rel.split("/")):
        m = _ANNEE.search(seg)
        if m and 1990 <= int(m.group(1)) <= date.today().year + 1:
            a = m.group(1)
            return modif if modif.startswith(a) else f"{a}-01-01"
    return modif


def proposer(rel: str, texte: str, biens: list[dict], mtime: float) -> dict:
    """Champs d'une fiche : le texte lu prime pour l'émetteur, le montant et la date ; le chemin pour le bien
    et la catégorie (tu as rangé le fichier toi-même), sauf si le texte reconnaît un type précis de document."""
    lu = lecture.analyser(texte, biens) if texte and texte.strip() else {}
    type_lu = lecture.type_document(texte) if texte else None
    bien = bien_du_chemin(rel, biens) or lu.get("bienId", "")
    cat_chemin = categorie_du_chemin(rel, bool(bien))
    cat = (lu.get("cat") if type_lu else "") or cat_chemin or lu.get("cat") or "doc_autre"
    titre = lu["title"] if type_lu else re.sub(r"[_]+", " ", Path(rel).stem).strip()[:80] or "Document"
    champs = {"title": titre, "cat": cat, "sens": CATEGORIE.get(cat, {}).get("s", "none"), "bienId": bien,
              "date": lu.get("date") or date_du_chemin(rel, mtime), "emetteur": lu.get("emetteur", ""),
              "montant": lu.get("montant"), "notes": lu.get("notes", "")}
    if champs["sens"] == "none":
        champs["montant"] = None
    return champs


def reappliquer(store: Store, dossiers: list[str], bien_id: str = "") -> int:
    """Recalcule les fiches à classer rangées sous ces dossiers (ou rattachées à ce bien) après la création,
    la modification ou la suppression d'un bien. Les fiches validées ne changent jamais."""
    prefixes = [_mots(d) for d in dossiers if normaliser_dossier(d)]
    if not prefixes and not bien_id:
        return 0
    fichiers = {f["id"]: (rel, f["mtime"]) for rel, f in store.fichiers_source().items()}
    biens = store.lister("biens")
    n = 0
    for d in store.lister("docs"):
        if not d.get("aClasser") or d.get("assetId") not in fichiers:
            continue
        rel, mtime = fichiers[d["assetId"]]
        if not (any(_mots(rel).startswith(p) for p in prefixes) or (bien_id and d.get("bienId") == bien_id)):
            continue
        nouveau = {**d, **proposer(rel, store.texte(d["assetId"]) or "", biens, mtime or 0)}
        if nouveau != d:
            store.ecrire("docs", d["id"], nouveau)
            n += 1
    return n


# ------------------------------------------------------------------ indexation
class Indexeur:
    def __init__(self, store: Store):
        self.store = store
        self._verrou = threading.Lock()
        self.etat: dict = {"enCours": False, "phase": "", "debut": None, "fin": None, "erreur": "", "compte": {}}

    @property
    def source(self) -> Path | None:
        return self.store.source

    def configure(self) -> bool:
        return bool(self.source and self.source.is_dir())

    def lancer(self) -> bool:
        """Démarre un passage en arrière-plan. Faux si un passage est déjà en cours."""
        if not self.configure() or self._verrou.locked():
            return False
        threading.Thread(target=self.passage, daemon=True).start()
        return True

    def boucle(self, intervalle_s: float, premier_s: float = 15) -> None:
        def tourner():
            time.sleep(premier_s)
            while True:
                self.lancer()
                time.sleep(intervalle_s)

        threading.Thread(target=tourner, daemon=True).start()

    def passage(self, lire: bool = True) -> dict:
        if not self._verrou.acquire(blocking=False):
            return self.etat
        c = {"vus": 0, "nouveaux": 0, "deplaces": 0, "modifies": 0, "introuvables": 0, "supprimees": 0, "exclues": 0, "retrouves": 0, "aLire": 0, "lus": 0}
        self.etat = {"enCours": True, "phase": "inventaire", "debut": time.time(), "fin": None, "erreur": "", "compte": c}
        try:
            if not self.configure():
                raise RuntimeError("Dossier de documents introuvable : vérifie le volume dans docker-compose.yml.")
            self._inventaire(c)
            if lire:
                self.etat["phase"] = "lecture"
                self._lecture(c)
        except Exception as e:   # l'erreur est affichée dans l'onglet Dossier, le prochain passage réessaie
            traceback.print_exc()
            self.etat["erreur"] = str(e)
        finally:
            self.etat.update(enCours=False, phase="", fin=time.time())
            self._verrou.release()
        return self.etat

    def _inventaire(self, c: dict) -> None:
        s, source = self.store, self.source
        connus = s.fichiers_source()
        disque = {rel: (taille, mtime, type_) for rel, taille, mtime, type_ in parcourir(source)}
        c["vus"] = len(disque)
        exclu = est_exclu(s.exclusions())
        par_fichier: dict[str, list[dict]] = {}
        for d in s.lister("docs"):
            if d.get("assetId"):
                par_fichier.setdefault(d["assetId"], []).append(d)
        # fichiers rattachés à une fiche validée ou à un contrat : jamais oubliés
        utilises = {d["assetId"] for ds in par_fichier.values() for d in ds if not d.get("aClasser")}
        utilises |= {x["assetId"] for x in s.lister("contrats") if x.get("assetId")}

        def retirer_a_classer(i: str, cle: str) -> None:
            for d in par_fichier.pop(i, []):
                if d.get("aClasser"):
                    s.supprimer("docs", d["id"])
                    c[cle] += 1

        # fichiers connus qui ne sont plus à leur place : candidats à un déplacement, par empreinte
        partis = {f["empreinte"]: rel for rel, f in connus.items() if rel not in disque}
        # vers un dossier exclu, seuls les départs de ce passage sont suivis (évite de relire tout le dossier exclu)
        recents = {h for h, rel in partis.items() if not connus[rel]["absent"]}
        biens = s.lister("biens")
        for rel, (taille, mtime, type_) in disque.items():
            f = connus.get(rel)
            if exclu(rel):
                if f:   # dossier exclu après coup : fiches à classer supprimées, fiches validées conservées
                    retirer_a_classer(f["id"], "exclues")
                    if f["id"] not in utilises:
                        s.supprimer_source(f["id"])
                        del connus[rel]
                        continue
                elif not recents:
                    continue
            if f and f["taille"] == taille and f["mtime"] == mtime:
                if f["absent"]:
                    s.maj_source(f["id"], absent=None)
                    c["retrouves"] += 1
                continue
            try:
                h = empreinte(source / rel)
            except OSError:
                continue
            if f:   # même chemin, contenu modifié (ou simple date) : à relire si l'empreinte change
                maj = {"taille": taille, "mtime": mtime, "absent": None}
                if h != f["empreinte"]:
                    maj.update(empreinte=h, texte=None)
                    c["modifies"] += 1
                s.maj_source(f["id"], **maj)
                continue
            if exclu(rel) and h not in recents:
                continue
            ancien = partis.pop(h, None)
            if ancien:   # déplacé ou renommé : la fiche suit le fichier
                g = connus.pop(ancien)
                if exclu(rel):
                    retirer_a_classer(g["id"], "exclues")
                    if g["id"] not in utilises:
                        s.supprimer_source(g["id"])
                        continue
                s.maj_source(g["id"], chemin=rel, nom=Path(rel).name[:200], taille=taille, mtime=mtime, absent=None)
                connus[rel] = g
                c["deplaces"] += 1
                continue
            i = s.ajouter_source(rel, type_, taille, mtime, h)
            doc = {**proposer(rel, "", biens, mtime), "assetId": i, "fileName": Path(rel).name[:200], "fileType": type_,
                   "aClasser": True, "created": time.time() * 1000}
            s.ecrire("docs", nouvel_id(), doc)
            c["nouveaux"] += 1
        maintenant = time.time()
        for rel, f in connus.items():
            if rel in disque:
                continue
            # fichier disparu : ses fiches encore à classer sont supprimées, les fiches validées conservées
            retirer_a_classer(f["id"], "supprimees")
            if f["id"] not in utilises:
                s.supprimer_source(f["id"])      # s'il revient, il sera traité comme un nouveau fichier
            elif not f["absent"]:
                s.maj_source(f["id"], absent=maintenant)
                c["introuvables"] += 1

    def _lecture(self, c: dict) -> None:
        s = self.store
        todo = s.a_lire()
        c["aLire"] = len(todo)
        if not todo:
            return
        biens = s.lister("biens")
        par_fichier: dict[str, list[dict]] = {}
        for d in s.lister("docs"):
            if d.get("assetId"):
                par_fichier.setdefault(d["assetId"], []).append(d)
        for i, rel, type_ in todo:
            p = s.chemin_source(rel)
            try:
                if not p or not p.is_file():
                    continue
                texte = lecture.extraire(p, type_)[0] if p.stat().st_size <= LECTURE_MAX else ""
            except Exception:
                texte = ""
            s.maj_source(i, texte=texte)
            for d in par_fichier.get(i, []):
                d = s.lire("docs", d["id"])     # relue : tu as pu la valider entre-temps
                if d and d.get("aClasser"):
                    s.ecrire("docs", d["id"], {**d, **proposer(rel, texte, biens, p.stat().st_mtime)})
            c["lus"] += 1
