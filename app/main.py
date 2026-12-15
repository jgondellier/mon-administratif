"""Serveur de Mon administratif : API JSON, fichiers, connexion, mises à jour."""
from __future__ import annotations

import os
import threading
import time
from pathlib import Path
from urllib.parse import quote

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

import auth
import dossier as arbo
import lecture
import maj
from export import dossier_comptable
from referentiel import referentiel
from store import COLLECTIONS, Store, id_valide, nouvel_id

ICI = Path(__file__).resolve().parent
STATIC = ICI / "static"
DATA = os.environ.get("ADMIN_DATA_DIR", str(ICI.parent / "data"))
SOURCE = os.environ.get("ADMIN_SOURCE_DIR", "/srv/documents")


def creer_app(dossier: str | None = None, source: str | None = None, scan_auto: bool | None = None) -> FastAPI:
    store = Store(dossier or DATA, source or SOURCE)
    indexeur = arbo.Indexeur(store)
    if scan_auto is None:
        scan_auto = os.environ.get("ADMIN_SCAN_AUTO", "1") != "0"
    if scan_auto and indexeur.configure():
        indexeur.boucle(max(5, int(os.environ.get("ADMIN_SCAN_MINUTES", "60"))) * 60)
    limiteur = auth.Limiteur()
    mode = auth.mode()
    app = FastAPI(title="Mon administratif", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.store, app.state.indexeur = store, indexeur
    https = mode == "google" or os.environ.get("AUTH_COOKIE_SECURE", "") == "1"
    app.add_middleware(SessionMiddleware, secret_key=auth.secret_cookie(), session_cookie="admin_session",
                       max_age=auth.SESSION_GOOGLE_S, same_site="lax", https_only=https)

    oauth = None
    if mode == "google":
        from authlib.integrations.starlette_client import OAuth

        g = auth.config_google()
        oauth = OAuth()
        oauth.register("google", client_id=g["client_id"], client_secret=g["client_secret"],
                       server_metadata_url="https://accounts.google.com/.well-known/openid-configuration",
                       client_kwargs={"scope": "openid email"})

    @app.middleware("http")
    async def securite(request: Request, call_next):
        # Protection CSRF : toute écriture passe par fetch() avec cet en-tête, qu'un formulaire d'un autre site ne peut pas poser.
        if request.method not in ("GET", "HEAD", "OPTIONS") and request.url.path.startswith("/api/") \
                and request.headers.get("x-requested-with") != "mon-administratif":
            return JSONResponse({"detail": "Requête refusée."}, status_code=403)
        r = await call_next(request)
        r.headers.setdefault("Content-Security-Policy",
                             "default-src 'self'; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
                             "font-src https://fonts.gstatic.com; img-src 'self' data: blob:; frame-ancestors 'self'; "
                             "form-action 'self' https://accounts.google.com; base-uri 'none'")
        r.headers.setdefault("X-Content-Type-Options", "nosniff")
        r.headers.setdefault("Referrer-Policy", "same-origin")
        return r

    def connecte(request: Request) -> None:
        if not auth.session_valide(request.session):
            raise HTTPException(401, "Connexion requise.")

    def ip(request: Request) -> str:
        return auth.ip_depuis_entetes(dict(request.headers), request.client.host if request.client else "local")

    # ------------------------------------------------------------ mises à jour (GitHub, toutes les 6 h)
    cache = {"t": 0.0, "release": None, "ok": None}
    REVERIFIER_S, ECHEC_S = 6 * 3600, 10 * 60

    def rafraichir() -> bool:
        rel = maj.derniere_release()
        if rel and rel.get("version"):
            cache.update(release=rel, ok=time.time())
            return True
        # GitHub injoignable : on garde la dernière réponse connue et on réessaie dans 10 minutes
        cache["t"] = time.time() - REVERIFIER_S + ECHEC_S
        return False

    def etat_maj() -> dict:
        if time.time() - cache["t"] > REVERIFIER_S:
            cache["t"] = time.time()
            threading.Thread(target=rafraichir, daemon=True).start()
        loc, rel = maj.version_locale(), cache["release"]
        dispo = bool(rel) and maj.mise_a_jour_disponible(loc, rel["version"])
        return {"version": loc, "disponible": dispo, "nouvelle": rel if dispo else None, "watchtower": maj.watchtower_configure(),
                "verifie": cache["ok"]}

    # ------------------------------------------------------------ pages
    @app.get("/", include_in_schema=False)
    def index():
        return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})

    @app.get("/sante", include_in_schema=False)
    def sante():
        return {"ok": True}

    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    # ------------------------------------------------------------ connexion
    @app.get("/api/etat")
    def etat(request: Request):
        ok = auth.session_valide(request.session)
        d = {"auth": mode, "connecte": ok, "user": request.session.get("user") if ok else None}
        if ok:
            d["maj"] = etat_maj()
        return d

    @app.post("/api/login")
    async def login(request: Request):
        if mode != "motdepasse":
            raise HTTPException(400, "Connexion par mot de passe non configurée.")
        adresse = ip(request)
        attente = limiteur.bloque(adresse)
        if attente:
            raise HTTPException(429, f"Trop de tentatives. Réessaie dans {attente // 60 + 1} min.")
        corps = await request.json()
        hachage = os.environ.get("AUTH_PASSWORD_HASH", "")
        secret = os.environ.get("AUTH_TOTP_SECRET", "").strip()
        valide = bool(hachage) and auth.verifier_mot_de_passe(str(corps.get("password", "")), hachage) \
            and (not secret or auth.verifier_totp(str(corps.get("code", "")), secret))
        if not valide:
            limiteur.echec(adresse)
            time.sleep(1.5)
            raise HTTPException(401, "Identifiants incorrects.")
        limiteur.succes(adresse)
        request.session.clear()
        request.session.update({"mode": mode, "user": "moi", "vu": time.time()})
        return {"ok": True, "totp": bool(secret)}

    @app.get("/login/google", include_in_schema=False)
    async def login_google(request: Request):
        if not oauth:
            return RedirectResponse("/")
        return await oauth.google.authorize_redirect(request, auth.config_google()["redirect_uri"])

    @app.get("/oauth2callback", include_in_schema=False)
    async def oauth2callback(request: Request):
        if not oauth:
            return RedirectResponse("/")
        try:
            jeton = await oauth.google.authorize_access_token(request)
        except Exception:
            return RedirectResponse("/?erreur=google")
        info = jeton.get("userinfo") or {}
        email = info.get("email")
        if not (auth.email_autorise(email) and info.get("email_verified", False)):
            request.session.clear()
            return RedirectResponse("/?erreur=refuse")
        request.session.clear()
        request.session.update({"mode": mode, "user": email.lower(), "debut": time.time()})
        return RedirectResponse("/")

    @app.post("/api/logout")
    def logout(request: Request):
        request.session.clear()
        return {"ok": True}

    @app.post("/api/securite/generer")
    async def generer(request: Request):
        """Génère les lignes du mode mot de passe. Disponible uniquement tant qu'aucune connexion n'est configurée."""
        if mode != "aucune":
            raise HTTPException(403, "Une connexion est déjà configurée.")
        corps = await request.json()
        try:
            return auth.generer_lignes(str(corps.get("password", "")))
        except ValueError as e:
            raise HTTPException(400, str(e))

    # ------------------------------------------------------------ données
    @app.get("/api/referentiel", dependencies=[Depends(connecte)])
    def ref():
        return referentiel()

    @app.get("/api/donnees", dependencies=[Depends(connecte)])
    def donnees():
        return {**{c: store.lister(c) for c in COLLECTIONS}, "fichiers": store.etat_fichiers()}

    def verifier(coll: str, i: str | None = None):
        if coll not in COLLECTIONS or (i is not None and not id_valide(i)):
            raise HTTPException(404, "Introuvable.")

    def nettoyer_fichier(ancien: str | None):
        """Ancien fichier envoyé (1.x) devenu inutile : effacé. Les fichiers de l'arborescence ne sont jamais touchés."""
        if ancien and not store.fichier_utilise(ancien):
            store.supprimer_fichier(ancien)

    # ------------------------------------------------------------ arborescence de documents
    @app.get("/api/scan", dependencies=[Depends(connecte)])
    def etat_scan():
        f = store.etat_fichiers()
        return {**indexeur.etat, "configure": indexeur.configure(), "source": str(store.source or ""), "exclus": store.exclusions(),
                "fichiers": len(f), "introuvables": sum(1 for x in f.values() if x["absent"])}

    @app.post("/api/scan", dependencies=[Depends(connecte)])
    def lancer_scan():
        if not indexeur.configure():
            raise HTTPException(400, "Dossier de documents introuvable : vérifie le volume dans docker-compose.yml.")
        return {"lance": indexeur.lancer()}

    @app.put("/api/exclusions", dependencies=[Depends(connecte)])
    async def exclusions(request: Request):
        """Dossiers exclus : aucune fiche n'y est créée, les fiches à classer existantes sont supprimées à l'analyse."""
        corps = await request.json()
        liste = corps.get("dossiers") if isinstance(corps, dict) else None
        if not isinstance(liste, list) or not all(isinstance(d, str) for d in liste):
            raise HTTPException(400, "Liste de dossiers attendue.")
        dossiers = sorted({arbo.normaliser_dossier(d) for d in liste} - {""}, key=str.lower)
        store.ecrire_reglage("exclusions", dossiers)
        return {"exclus": dossiers, "lance": indexeur.lancer()}

    @app.get("/api/fichiers", dependencies=[Depends(connecte)])
    def chercher_fichiers(q: str = ""):
        """Fichiers de l'arborescence dont le chemin contient les mots, pour rattacher une pièce à une fiche."""
        return store.chercher_fichiers(lecture.simplifier(q).split())

    def lire_et_analyser(asset_id: str) -> dict:
        """Texte du fichier (mis en cache dans la base) et champs devinés."""
        f = store.fichier(asset_id)
        if not f:
            raise HTTPException(404, "Fichier introuvable.")
        chemin, meta = f
        texte = store.texte(asset_id)
        methode = "cache"
        if texte is None:
            texte, methode = lecture.extraire(chemin, meta["type"])
            store.enregistrer_texte(asset_id, texte)
        biens = store.lister("biens")
        if meta.get("chemin"):
            champs = arbo.proposer(meta["chemin"], texte, biens, chemin.stat().st_mtime)
        else:
            champs = lecture.analyser(texte, biens)
        return {"champs": champs, "methode": methode, "caracteres": len(texte.strip())}

    @app.post("/api/analyser/{asset_id}", dependencies=[Depends(connecte)])
    def analyser(asset_id: str):
        return lire_et_analyser(asset_id)

    @app.post("/api/valider", dependencies=[Depends(connecte)])
    async def valider(request: Request):
        """Valide d'un coup plusieurs fiches à classer (par exemple tout un dossier)."""
        corps = await request.json()
        ids = corps.get("ids") if isinstance(corps, dict) and isinstance(corps.get("ids"), list) else []
        n = 0
        for i in ids:
            if isinstance(i, str) and id_valide(i) and (d := store.lire("docs", i)) and d.get("aClasser"):
                store.ecrire("docs", i, {**d, "aClasser": False})
                n += 1
        return {"valides": n}

    @app.get("/api/recherche", dependencies=[Depends(connecte)])
    def recherche(q: str = ""):
        mots = lecture.simplifier(q).split()
        ids = store.rechercher_texte(mots)
        return {c: [x["id"] for x in store.lister(c) if x.get("assetId") in ids] for c in ("docs", "contrats")}

    @app.get("/fichiers/{i}", dependencies=[Depends(connecte)], include_in_schema=False)
    def lire_fichier(i: str):
        f = store.fichier(i)
        if not f:
            raise HTTPException(404, "Fichier introuvable.")
        chemin, meta = f
        return FileResponse(chemin, media_type=meta["type"],
                            headers={"Content-Disposition": f"inline; filename*=UTF-8''{quote(meta['nom'] or 'document')}",
                                     "Cache-Control": "private, max-age=86400"})

    @app.get("/api/export/{bien_id}", dependencies=[Depends(connecte)])
    def export(bien_id: str, annee: int):
        if not id_valide(bien_id):
            raise HTTPException(404, "Bien introuvable.")
        try:
            nom, contenu = dossier_comptable(store, bien_id, annee)
        except KeyError:
            raise HTTPException(404, "Bien introuvable.")
        return Response(contenu, media_type="application/zip",
                        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(nom)}"})

    @app.post("/api/maj/verifier", dependencies=[Depends(connecte)])
    def verifier_maj():
        """Interroge GitHub tout de suite, sans attendre la vérification des 6 heures."""
        cache["t"] = time.time()
        ok = rafraichir()
        return {**etat_maj(), "joignable": ok}

    @app.post("/api/maj", dependencies=[Depends(connecte)])
    def lancer_maj():
        if not maj.watchtower_configure():
            raise HTTPException(400, "Watchtower n'est pas configuré (WATCHTOWER_HTTP_API_TOKEN).")
        try:
            return {"message": maj.lancer_watchtower(timeout=10)}
        except Exception:
            # Watchtower redémarre ce conteneur pendant l'appel : une coupure est normale.
            return {"message": "Mise à jour lancée. Recharge la page dans une minute."}

    @app.post("/api/{coll}", dependencies=[Depends(connecte)])
    async def creer(coll: str, request: Request):
        verifier(coll)
        corps = await request.json()
        if not isinstance(corps, dict):
            raise HTTPException(400, "Objet attendu.")
        corps.setdefault("created", time.time() * 1000)
        r = store.ecrire(coll, nouvel_id(), corps)
        if coll == "biens":
            r = {**r, "fichesMisesAJour": arbo.reappliquer(store, [r.get("dossier") or ""], r["id"])}
        return r

    @app.put("/api/{coll}/{i}", dependencies=[Depends(connecte)])
    async def modifier(coll: str, i: str, request: Request):
        verifier(coll, i)
        corps = await request.json()
        if not isinstance(corps, dict):
            raise HTTPException(400, "Objet attendu.")
        avant = store.lire(coll, i) or {}
        r = store.ecrire(coll, i, corps)
        if avant.get("assetId") != r.get("assetId"):
            nettoyer_fichier(avant.get("assetId"))
        if coll == "biens":
            r = {**r, "fichesMisesAJour": arbo.reappliquer(store, [avant.get("dossier") or "", r.get("dossier") or ""], i)}
        return r

    @app.delete("/api/{coll}/{i}", dependencies=[Depends(connecte)])
    def supprimer(coll: str, i: str):
        verifier(coll, i)
        avant = store.lire(coll, i) or {}
        store.supprimer(coll, i)
        nettoyer_fichier(avant.get("assetId"))
        if coll == "biens":
            arbo.reappliquer(store, [avant.get("dossier") or ""], i)
        return {"ok": True}

    return app


app = creer_app() if os.environ.get("ADMIN_NO_AUTOSTART") != "1" else None
