"""Stockage sur le NAS : une base SQLite (documents, contrats, biens) et un dossier de fichiers."""
from __future__ import annotations

import json
import re
import secrets
import sqlite3
import threading
import time
from pathlib import Path

COLLECTIONS = ("docs", "contrats", "biens")
TYPES_FICHIERS = {
    "application/pdf": ".pdf",
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "image/gif": ".gif",
    "image/heic": ".heic",
}
TAILLE_MAX = 32 * 1024 * 1024
_ID = re.compile(r"^[A-Za-z0-9_-]{8,40}$")


def nouvel_id() -> str:
    return secrets.token_urlsafe(12)


def id_valide(i: str) -> bool:
    return bool(_ID.match(i or ""))


class Store:
    def __init__(self, dossier: str | Path):
        self.dossier = Path(dossier)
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
                """
            )
            colonnes = [r[1] for r in self._db.execute("pragma table_info(fichiers)")]
            if "texte" not in colonnes:   # ajout v1.1 : texte lu dans le document, pour la recherche
                self._db.execute("alter table fichiers add column texte text")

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
    def ajouter_fichier(self, nom: str, type_: str, contenu: bytes) -> dict:
        if type_ not in TYPES_FICHIERS:
            raise ValueError("Type de fichier non accepté : PDF ou image uniquement.")
        if len(contenu) > TAILLE_MAX:
            raise ValueError("Fichier trop lourd (32 Mo maximum).")
        i = nouvel_id()
        (self.fichiers / i).write_bytes(contenu)
        with self._verrou, self._db:
            self._db.execute("insert into fichiers(id, nom, type, taille, cree) values(?,?,?,?,?)", (i, nom[:200], type_, len(contenu), time.time()))
        return {"assetId": i, "fileName": nom[:200], "fileType": type_}

    def fichier(self, i: str) -> tuple[Path, dict] | None:
        if not id_valide(i):
            return None
        with self._verrou:
            r = self._db.execute("select nom, type, taille from fichiers where id=?", (i,)).fetchone()
        p = self.fichiers / i
        if not r or not p.exists():
            return None
        return p, {"nom": r[0], "type": r[1], "taille": r[2]}

    def supprimer_fichier(self, i: str) -> None:
        if not id_valide(i):
            return
        (self.fichiers / i).unlink(missing_ok=True)
        with self._verrou, self._db:
            self._db.execute("delete from fichiers where id=?", (i,))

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
