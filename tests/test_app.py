import io
import zipfile

import pyotp
import pytest
from fastapi.testclient import TestClient

import auth
import main
from referentiel import pieces_attendues

H = {"X-Requested-With": "mon-administratif"}
PDF = b"%PDF-1.4\n%test\n"


def client(tmp_path, monkeypatch, **env):
    for k in ("AUTH_MODE", "AUTH_PASSWORD_HASH", "AUTH_TOTP_SECRET", "AUTH_COOKIE_SECRET"):
        monkeypatch.delenv(k, raising=False)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    return TestClient(main.creer_app(str(tmp_path), str(tmp_path / "pas-de-source"), scan_auto=False))


def test_crud_et_pieces_attendues(tmp_path, monkeypatch):
    c = client(tmp_path, monkeypatch)
    assert c.get("/api/etat").json()["connecte"]
    assert "categories" in c.get("/api/referentiel").json()

    b = c.post("/api/biens", json={"name": "Studio Lyon", "regime": "lmnp",
                                   "expected": [{"cat": "tf", "n": 1}, {"cat": "copro", "n": 4}]}, headers=H).json()
    d = c.post("/api/docs", json={"title": "Taxe foncière", "cat": "tf", "sens": "out", "montant": 812.5,
                                  "date": "2026-10-15", "bienId": b["id"]}, headers=H).json()
    c.post("/api/docs", json={"title": "Appel T1", "cat": "copro", "sens": "out", "montant": 210,
                              "date": "2026-01-10", "bienId": b["id"]}, headers=H)

    donnees = c.get("/api/donnees").json()
    assert len(donnees["docs"]) == 2 and donnees["biens"][0]["name"] == "Studio Lyon" and donnees["fichiers"] == {}
    att = {p["cat"]: p for p in pieces_attendues(donnees["biens"][0], donnees["docs"], 2026)}
    assert att["tf"]["ok"] and att["copro"]["got"] == 1 and not att["copro"]["ok"]

    z = zipfile.ZipFile(io.BytesIO(c.get(f"/api/export/{b['id']}?annee=2026").content))
    csv = z.read(next(n for n in z.namelist() if n.endswith(".csv"))).decode("utf-8-sig")
    assert "812,50" in csv and "Charges de copropriété\";1;4" in csv
    assert c.delete(f"/api/docs/{d['id']}", headers=H).json()["ok"]
    assert len(c.get("/api/donnees").json()["docs"]) == 1


def test_fichier_envoye_avant_la_1_3_toujours_servi(tmp_path, monkeypatch):
    c = client(tmp_path, monkeypatch)
    store = c.app.state.store
    i = "ancienfichier01"
    (tmp_path / "fichiers" / i).write_bytes(PDF)
    with store._db:
        store._db.execute("insert into fichiers(id, nom, type, taille, cree) values(?,?,?,?,0)", (i, "vieux.pdf", "application/pdf", len(PDF)))
    d = c.post("/api/docs", json={"title": "Vieux", "assetId": i}, headers=H).json()
    assert c.get(f"/fichiers/{i}").content == PDF
    c.delete(f"/api/docs/{d['id']}", headers=H)
    assert c.get(f"/fichiers/{i}").status_code == 404


def test_csrf_et_validation(tmp_path, monkeypatch):
    c = client(tmp_path, monkeypatch)
    assert c.post("/api/docs", json={"title": "x"}).status_code == 403          # sans en-tête
    assert c.post("/api/inconnu", json={}, headers=H).status_code == 404
    assert c.put("/api/docs/../../x", json={}, headers=H).status_code == 404
    # plus d'envoi de fichiers : les documents viennent uniquement de l'arborescence
    assert c.post("/api/fichiers", files={"fichier": ("a.pdf", PDF, "application/pdf")}, headers=H).status_code in (404, 405)
    assert c.post("/api/importer", files={"fichier": ("a.pdf", PDF, "application/pdf")}, headers=H).status_code in (404, 405)
    assert c.get("/fichiers/inexistant123").status_code == 404


def test_connexion_mot_de_passe(tmp_path, monkeypatch):
    secret = auth.nouveau_secret_totp()
    c = client(tmp_path, monkeypatch, AUTH_MODE="motdepasse", AUTH_COOKIE_SECRET="s" * 40,
               AUTH_PASSWORD_HASH=auth.encoder_hachage(auth.hacher("un-long-mot-de-passe")), AUTH_TOTP_SECRET=secret)
    monkeypatch.setattr(main.time, "sleep", lambda s: None)
    assert c.get("/api/etat").json() == {"auth": "motdepasse", "connecte": False, "user": None}
    assert c.get("/api/donnees").status_code == 401
    assert c.post("/api/login", json={"password": "un-long-mot-de-passe", "code": "000000"}, headers=H).status_code == 401
    r = c.post("/api/login", json={"password": "un-long-mot-de-passe", "code": pyotp.TOTP(secret).now()}, headers=H)
    assert r.status_code == 200
    assert c.get("/api/donnees").status_code == 200
    assert c.post("/api/securite/generer", json={"password": "x" * 12}, headers=H).status_code == 403
    c.post("/api/logout", headers=H)
    assert c.get("/api/donnees").status_code == 401


def test_blocage_apres_echecs(tmp_path, monkeypatch):
    c = client(tmp_path, monkeypatch, AUTH_MODE="motdepasse", AUTH_COOKIE_SECRET="s" * 40,
               AUTH_PASSWORD_HASH=auth.encoder_hachage(auth.hacher("un-long-mot-de-passe")))
    monkeypatch.setattr(main.time, "sleep", lambda s: None)
    for _ in range(auth.MAX_ECHECS_IP):
        c.post("/api/login", json={"password": "faux"}, headers=H)
    r = c.post("/api/login", json={"password": "un-long-mot-de-passe"}, headers=H)
    assert r.status_code == 429


def test_secret_cookie_obligatoire(tmp_path, monkeypatch):
    with pytest.raises(SystemExit):
        client(tmp_path, monkeypatch, AUTH_MODE="motdepasse", AUTH_COOKIE_SECRET="court")


def test_generer_lignes(tmp_path, monkeypatch):
    c = client(tmp_path, monkeypatch)
    assert c.post("/api/securite/generer", json={"password": "court"}, headers=H).status_code == 400
    r = c.post("/api/securite/generer", json={"password": "un-long-mot-de-passe"}, headers=H).json()
    assert "AUTH_MODE=motdepasse" in r["lignes"] and r["qr"].lstrip().startswith("<")
    h = next(l for l in r["lignes"].splitlines() if l.startswith("AUTH_PASSWORD_HASH="))
    assert auth.verifier_mot_de_passe("un-long-mot-de-passe", h.split("=", 1)[1])


def test_session_et_ip(monkeypatch):
    monkeypatch.setenv("AUTH_MODE", "motdepasse")
    s = {"mode": "motdepasse", "user": "moi", "vu": 1000.0}
    assert auth.session_valide(s, 1000.0 + 60)
    assert not auth.session_valide(s, 1060.0 + auth.INACTIVITE_S)
    monkeypatch.setenv("AUTH_MODE", "google")
    monkeypatch.setenv("AUTH_ALLOWED_EMAILS", "moi@gmail.com")
    assert auth.session_valide({"mode": "google", "user": "moi@gmail.com", "debut": 0}, 100)
    assert not auth.session_valide({"mode": "google", "user": "pirate@gmail.com", "debut": 0}, 100)
    assert auth.ip_depuis_entetes({"X-Forwarded-For": "6.6.6.6, 1.2.3.4"}) == "1.2.3.4"


def test_reseau_local_hors_blocage_general():
    lim = auth.Limiteur()
    for i in range(auth.MAX_ECHECS_GLOBAL):
        lim.echec(f"81.250.1.{i}", 1000.0)          # attaque depuis Internet
    assert lim.bloque("5.6.7.8", 1001.0) > 0   # autre adresse extérieure : bloquée
    assert lim.bloque("192.168.1.20", 1001.0) == 0  # depuis la maison : toujours possible
    for _ in range(auth.MAX_ECHECS_IP):
        lim.echec("192.168.1.20", 1002.0)
    assert lim.bloque("192.168.1.20", 1003.0) > 0   # mais 5 erreurs locales bloquent quand même
    assert auth.est_local("local") and auth.est_local("127.0.0.1") and not auth.est_local("8.8.8.8")


def test_verifier_maj_maintenant(tmp_path, monkeypatch):
    c = client(tmp_path, monkeypatch)
    monkeypatch.setattr(main.maj, "version_locale", lambda: "1.3.1")
    monkeypatch.setattr(main.maj, "derniere_release", lambda: None)
    r = c.post("/api/maj/verifier", headers=H).json()
    assert r["joignable"] is False and r["disponible"] is False
    monkeypatch.setattr(main.maj, "derniere_release", lambda: {"version": "1.4.0", "notes": "", "url": "", "date": ""})
    r = c.post("/api/maj/verifier", headers=H).json()
    assert r["joignable"] and r["disponible"] and r["nouvelle"]["version"] == "1.4.0" and r["verifie"]
    # un échec ultérieur garde la dernière réponse connue
    monkeypatch.setattr(main.maj, "derniere_release", lambda: None)
    assert c.post("/api/maj/verifier", headers=H).json()["disponible"]
    assert c.post("/api/maj/verifier").status_code == 403
