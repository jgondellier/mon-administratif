"""Stockage sur le NAS : une base SQLite (documents, contrats, biens) et les fichiers.

Depuis la 1.3, les fichiers restent dans ton arborescence (dossier source, monté en lecture seule) :
la base ne retient que leur chemin, leur empreinte et le texte lu. Les fichiers envoyés avec une
version antérieure restent dans data/fichiers et sont toujours servis.
"""
from __future__ import annotations

import json
import re
import secrets
import sqlite3
import threading
import time
from pathlib import Path

COLLECTIONS = ("docs", "contrats", "biens")
_ID = re.compile(r"^[A-Za-z0-9_-]{8,40}$")


def nouvel_id() -> str:
    return secrets.token_urlsafe(12)


def id_valide(i: str) -> bool:
    return bool(_ID.match(i or ""))


class Store:
    def __init__(self, dossier: str | Path, source: str | Path | None = None):
        self.dossier = Path(dossier)
        self.source = Path(source).resolve() if source else None
        self.fichiers = self.dossier / "fichiers"
        self.fichiers.mkdir(parents=True, exist_ok=True)
        self._verrou = threading.Lock()
        self._db = sqlite3.connect(self.dossier / "admin.db", check_same_thread=False)
        with self._verrou, self._db:
            self._db.execute("pragma journal_mode=wal")
            self._db.executescript(
                """
                create table if not exists items(coll text not null, id text not null, data text not null,
                                                 maj real not null, primary key(coll, id));
                create table if not exists fichiers(id text primary key, nom text, type text, taille integer, cree real);
                create table if not exists reglages(cle text primary key, valeur text not null);
                """
            )
            colonnes = [r[1] for r in self._db.execute("pragma table_info(fichiers)")]
            if "texte" not in colonnes:   # ajout v1.1 : texte lu dans le document, pour la recherche
                self._db.execute("alter table fichiers add column texte text")
            # ajout v1.3 : fichier laissé dans l'arborescence (chemin relatif au dossier source)
            for col, typ in (("chemin", "text"), ("empreinte", "text"), ("mtime", "real"), ("absent", "real")):
                if col not in colonnes:
                    self._db.execute(f"alter table fichiers add column {col} {typ}")
            self._db.execute("create index if not exists fichiers_chemin on fichiers(chemin)")
            self._db.execute("create index if not exists fichiers_empreinte on fichiers(empreinte)")

    # ------------------------------------------------------------ éléments
    def lister(self, coll: str) -> list[dict]:
        with self._verrou:
            rows = self._db.execute("select id, data from items where coll=?", (coll,)).fetchall()
        return [{**json.loads(d), "id": i} for i, d in rows]

    def lire(self, coll: str, i: str) -> dict | None:
        with self._verrou:
            r = self._db.execute("select data from items where coll=? and id=?", (coll, i)).fetchone()
        return {**json.loads(r[0]), "id": i} if r else None

    def ecrire(self, coll: str, i: str, data: dict) -> dict:
        data = {k: v for k, v in data.items() if k != "id"}
        with self._verrou, self._db:
            self._db.execute("insert or replace into items values(?,?,?,?)", (coll, i, json.dumps(data, ensure_ascii=False), time.time()))
        return {**data, "id": i}

    def supprimer(self, coll: str, i: str) -> None:
        with self._verrou, self._db:
            self._db.execute("delete from items where coll=? and id=?", (coll, i))

    # ------------------------------------------------------------ fichiers
    def chemin_source(self, rel: str) -> Path | None:
        """Chemin absolu d'un fichier de l'arborescence, refusé s'il sort du dossier source."""
        if not self.source or not rel:
            return None
        p = (self.source / rel).resolve()
        return p if p.is_relative_to(self.source) else None

    def fichier(self, i: str) -> tuple[Path, dict] | None:
        if not id_valide(i):
            return None
        with self._verrou:
            r = self._db.execute("select nom, type, taille, chemin, absent from fichiers where id=?", (i,)).fetchone()
        if not r or r[4]:
            return None
        p = self.chemin_source(r[3]) if r[3] else self.fichiers / i
        if not p or not p.is_file():
            return None
        return p, {"nom": r[0], "type": r[1], "taille": r[2], "chemin": r[3]}

    def supprimer_fichier(self, i: str) -> None:
        """Efface un fichier envoyé avec une ancienne version. Un fichier de l'arborescence n'est jamais touché."""
        if not id_valide(i):
            return
        with self._verrou:
            r = self._db.execute("select chemin from fichiers where id=?", (i,)).fetchone()
        if not r or r[0]:
            return
        (self.fichiers / i).unlink(missing_ok=True)
        with self._verrou, self._db:
            self._db.execute("delete from fichiers where id=?", (i,))

    # ------------------------------------------------------------ arborescence
    def fichiers_source(self) -> dict[str, dict]:
        """Fichiers connus de l'arborescence, par chemin."""
        with self._verrou:
            rows = self._db.execute("select id, chemin, empreinte, taille, mtime, absent from fichiers where chemin is not null").fetchall()
        return {r[1]: {"id": r[0], "empreinte": r[2], "taille": r[3], "mtime": r[4], "absent": r[5]} for r in rows}

    def ajouter_source(self, chemin: str, type_: str, taille: int, mtime: float, empreinte: str) -> str:
        i = nouvel_id()
        with self._verrou, self._db:
            self._db.execute("insert into fichiers(id, nom, type, taille, cree, chemin, empreinte, mtime) values(?,?,?,?,?,?,?,?)",
                             (i, Path(chemin).name[:200], type_, taille, time.time(), chemin, empreinte, mtime))
        return i

    def maj_source(self, i: str, **champs) -> None:
        """Met à jour chemin, nom, taille, mtime, empreinte, absent ou texte d'un fichier."""
        autorises = {"chemin", "nom", "taille", "mtime", "empreinte", "absent", "texte"}
        cles = [k for k in champs if k in autorises]
        if not cles:
            return
        with self._verrou, self._db:
            self._db.execute(f"update fichiers set {', '.join(k + '=?' for k in cles)} where id=?", [champs[k] for k in cles] + [i])

    # ------------------------------------------------------------ réglages
    def reglage(self, cle: str, defaut=None):
        with self._verrou:
            r = self._db.execute("select valeur from reglages where cle=?", (cle,)).fetchone()
        return json.loads(r[0]) if r else defaut

    def ecrire_reglage(self, cle: str, valeur) -> None:
        with self._verrou, self._db:
            self._db.execute("insert or replace into reglages values(?,?)", (cle, json.dumps(valeur, ensure_ascii=False)))

    def exclusions(self) -> list[str]:
        """Dossiers de l'arborescence pour lesquels aucune fiche n'est créée."""
        return list(self.reglage("exclusions", []))

    def supprimer_source(self, i: str) -> None:
        """Oublie un fichier de l'arborescence (la base seulement : le fichier lui-même n'est jamais touché)."""
        with self._verrou, self._db:
            self._db.execute("delete from fichiers where id=? and chemin is not null", (i,))

    def a_lire(self) -> list[tuple[str, str, str]]:
        """(id, chemin, type) des fichiers présents dont le texte n'a pas encore été lu."""
        with self._verrou:
            return self._db.execute("select id, chemin, type from fichiers where chemin is not null and absent is null and texte is null").fetchall()

    def etat_fichiers(self) -> dict[str, dict]:
        """Chemin et absence de chaque fichier de l'arborescence, pour l'interface."""
        with self._verrou:
            rows = self._db.execute("select id, chemin, absent from fichiers where chemin is not null").fetchall()
        return {i: {"chemin": c, "absent": a} for i, c, a in rows}

    def chercher_fichiers(self, mots: list[str], n: int = 30) -> list[dict]:
        """Fichiers présents dont le chemin contient tous les mots (déjà simplifiés)."""
        from lecture import simplifier

        with self._verrou:
            rows = self._db.execute("select id, chemin, type from fichiers where chemin is not null and absent is null").fetchall()
        res = [{"assetId": i, "chemin": c, "fileName": Path(c).name, "fileType": t} for i, c, t in rows if all(m in simplifier(c) for m in mots)]
        return sorted(res, key=lambda x: x["chemin"].lower())[:n]

    def texte(self, i: str) -> str | None:
        with self._verrou:
            r = self._db.execute("select texte from fichiers where id=?", (i,)).fetchone()
        return r[0] if r else None

    def enregistrer_texte(self, i: str, texte: str) -> None:
        with self._verrou, self._db:
            self._db.execute("update fichiers set texte=? where id=?", (texte, i))

    def rechercher_texte(self, mots: list[str]) -> set[str]:
        """Identifiants des fichiers dont le texte contient tous les mots (déjà simplifiés)."""
        if not mots:
            return set()
        from lecture import simplifier

        with self._verrou:
            rows = self._db.execute("select id, texte from fichiers where texte is not null and texte != ''").fetchall()
        return {i for i, t in rows if all(m in simplifier(t) for m in mots)}

    def fichier_utilise(self, i: str) -> bool:
        return any(x.get("assetId") == i for c in ("docs", "contrats") for x in self.lister(c))
