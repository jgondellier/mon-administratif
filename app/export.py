"""Dossier comptable d'un bien pour une année : un zip avec un récapitulatif CSV et les pièces."""
from __future__ import annotations

import io
import re
import unicodedata
import zipfile

from referentiel import CATEGORIE, REGIMES, annee, pieces_attendues
from store import Store


def _propre(s: str, n: int = 80) -> str:
    s = unicodedata.normalize("NFD", str(s or "")).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", re.sub(r"[^\w .-]+", " ", s)).strip()[:n]


def _q(s) -> str:
    return '"' + str(s if s is not None else "").replace('"', '""') + '"'


def _date_fr(d: str) -> str:
    return f"{d[8:10]}/{d[5:7]}/{d[:4]}" if d and len(d) >= 10 else ""


def _montant(m) -> str:
    return "" if m is None else f"{float(m):.2f}".replace(".", ",")


def dossier_comptable(store: Store, bien_id: str, an: int) -> tuple[str, bytes]:
    bien = store.lire("biens", bien_id)
    if not bien:
        raise KeyError(bien_id)
    docs = store.lister("docs")
    pieces = sorted((d for d in docs if not d.get("aClasser") and d.get("bienId") == bien_id and annee(d.get("date")) == an), key=lambda d: d.get("date") or "")
    base = _propre(f"{bien.get('name', 'Bien')} {REGIMES.get(bien.get('regime'), '')} {an}")

    lignes = ["Date;Catégorie;Libellé;Émetteur;Montant;Sens;Fichier;Notes"]
    buf = io.BytesIO()
    manquants = 0
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for n, d in enumerate(pieces, 1):
            nom = ""
            f = store.fichier(d.get("assetId") or "")
            if f:
                chemin, meta = f
                ext = re.search(r"\.\w+$", meta["nom"] or "")
                cat = CATEGORIE.get(d.get("cat"), {}).get("lab", d.get("cat"))
                nom = f"{n:02d} {d.get('date', '')} {_propre(cat, 40)} {_propre(d.get('emetteur') or d.get('title'), 40)}{ext.group(0) if ext else ''}"
                z.write(chemin, "pieces/" + nom)
            elif d.get("assetId"):
                manquants += 1
            sens = {"in": "Recette", "out": "Dépense"}.get(d.get("sens"), "")
            lignes.append(";".join([_date_fr(d.get("date")), _q(CATEGORIE.get(d.get("cat"), {}).get("lab")), _q(d.get("title")),
                                    _q(d.get("emetteur")), _montant(d.get("montant")), sens, _q(nom), _q(d.get("notes"))]))
        lignes += ["", "Pièces attendues;Reçues;Attendues"]
        for p in pieces_attendues(bien, docs, an):
            lignes.append(f"{_q(CATEGORIE.get(p['cat'], {}).get('lab', p['cat']))};{p['got']};{p['n']}")
        if manquants:
            lignes += ["", f"{manquants} fichier(s) introuvable(s) sur le NAS"]
        z.writestr(f"{base} - recapitulatif.csv", "﻿" + "\r\n".join(lignes) + "\r\n")
    return base + ".zip", buf.getvalue()
