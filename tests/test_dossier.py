import io
import os
import shutil
import time
import zipfile

import pytest
from fastapi.testclient import TestClient

import dossier
import main
from referentiel import pieces_attendues

H = {"X-Requested-With": "mon-administratif"}
reportlab = pytest.importorskip("reportlab")


def pdf(chemin, lignes):
    from reportlab.pdfgen import canvas

    chemin.parent.mkdir(parents=True, exist_ok=True)
    c = canvas.Canvas(str(chemin))
    for i, l in enumerate(lignes):
        c.drawString(60, 780 - 18 * i, l)
    c.save()


@pytest.fixture
def arbo(tmp_path, monkeypatch):
    """Arborescence semblable à un Google Drive synchronisé par Cloud Sync."""
    for k in ("AUTH_MODE", "AUTH_PASSWORD_HASH", "AUTH_TOTP_SECRET", "AUTH_COOKIE_SECRET"):
        monkeypatch.delenv(k, raising=False)
    src = tmp_path / "Drive"
    pdf(src / "Appartements/Pinel/Impots/2024/avis.pdf", ["Avis de taxe fonciere 2024", "Montant de votre impot : 812,00 EUR"])
    pdf(src / "Appartements/Pinel/Syndic/Appel 2024-03-15.pdf", ["Document du syndic"])
    pdf(src / "Appartements/Savigny/Assurance/attestation.pdf", ["Attestation"])
    pdf(src / "Entreprise/Cardif/Feuille de paie/2024-01.pdf", ["Bulletin de paie", "Net paye : 2 345,67 EUR"])
    pdf(src / "Eau et Force/Facture du 05-01-2025.pdf", ["SUEZ Eau France", "Facture du 05/01/2025", "N° contrat : 4567812",
                                                         "Total a payer : 112,05 EUR"])
    (src / "@eaDir/avis.pdf").mkdir(parents=True)                        # vignettes Synology : ignorées
    (src / "@eaDir/avis.pdf/SYNOPHOTO_THUMB_M.jpg").write_bytes(b"\xff\xd8x")
    (src / "#recycle").mkdir()
    (src / "#recycle/vieux.pdf").write_bytes(b"%PDF-1.4")
    (src / ".SynologyWorkingDirectory").mkdir()
    (src / ".SynologyWorkingDirectory/tmp.pdf").write_bytes(b"%PDF-1.4")
    (src / "Divers/notes.docx").parent.mkdir(parents=True)
    (src / "Divers/notes.docx").write_bytes(b"PK")                       # Word : ignoré
    app = main.creer_app(str(tmp_path / "data"), str(src), scan_auto=False)
    c = TestClient(app)
    return c, src


def docs_par_fichier(c):
    d = c.get("/api/donnees").json()
    return {d["fichiers"][x["assetId"]]["chemin"]: x for x in d["docs"] if x.get("assetId")}, d


def test_indexation_deplacement_disparition(arbo):
    c, src = arbo
    pinel = c.post("/api/biens", json={"name": "Appartement Pinel", "regime": "pinel", "dossier": "Appartements/Pinel",
                                       "expected": [{"cat": "tf", "n": 1}]}, headers=H).json()
    savigny = c.post("/api/biens", json={"name": "Savigny", "regime": "lmnp"}, headers=H).json()
    idx = c.app.state.indexeur

    e = idx.passage()
    assert e["erreur"] == "" and e["compte"]["nouveaux"] == 5 and e["compte"]["lus"] == 5
    docs, donnees = docs_par_fichier(c)
    assert set(docs) == {"Appartements/Pinel/Impots/2024/avis.pdf", "Appartements/Pinel/Syndic/Appel 2024-03-15.pdf",
                         "Appartements/Savigny/Assurance/attestation.pdf", "Entreprise/Cardif/Feuille de paie/2024-01.pdf",
                         "Eau et Force/Facture du 05-01-2025.pdf"}
    assert all(d["aClasser"] for d in docs.values())

    tf = docs["Appartements/Pinel/Impots/2024/avis.pdf"]
    assert tf["bienId"] == pinel["id"] and tf["cat"] == "tf" and tf["montant"] == 812.0 and tf["date"].startswith("2024")
    syndic = docs["Appartements/Pinel/Syndic/Appel 2024-03-15.pdf"]
    assert syndic["cat"] == "copro" and syndic["date"] == "2024-03-15" and syndic["bienId"] == pinel["id"]
    assert syndic["title"] == "Appel 2024-03-15"
    assu = docs["Appartements/Savigny/Assurance/attestation.pdf"]
    assert assu["bienId"] == savigny["id"] and assu["cat"] == "ass_pno"      # bien reconnu à son nom
    paie = docs["Entreprise/Cardif/Feuille de paie/2024-01.pdf"]
    assert paie["cat"] == "salaire" and paie["montant"] == 2345.67 and paie["sens"] == "in"
    eau = docs["Eau et Force/Facture du 05-01-2025.pdf"]
    assert eau["emetteur"] == "Suez" and eau["montant"] == 112.05 and eau["date"] == "2025-01-05" and eau["cat"] == "eau"

    # à classer : ne compte pas ; validé en lot : compte
    assert not pieces_attendues(next(b for b in donnees["biens"] if b["id"] == pinel["id"]), donnees["docs"], 2024)[0]["ok"]
    assert c.post("/api/valider", json={"ids": [tf["id"], "inexistant123"]}, headers=H).json() == {"valides": 1}
    donnees = c.get("/api/donnees").json()
    assert pieces_attendues(next(b for b in donnees["biens"] if b["id"] == pinel["id"]), donnees["docs"], 2024)[0]["ok"]

    # fichier servi depuis l'arborescence, recherche dans le contenu et dans les chemins
    assert c.get(f"/fichiers/{tf['assetId']}").content == (src / "Appartements/Pinel/Impots/2024/avis.pdf").read_bytes()
    assert c.get("/api/recherche?q=4567812").json()["docs"] == [eau["id"]]
    assert [f["chemin"] for f in c.get("/api/fichiers?q=pinel syndic").json()] == ["Appartements/Pinel/Syndic/Appel 2024-03-15.pdf"]

    # dossier comptable : la pièce validée est copiée depuis l'arborescence
    z = zipfile.ZipFile(io.BytesIO(c.get(f"/api/export/{pinel['id']}?annee=2024").content))
    assert any(n.startswith("pieces/") for n in z.namelist())

    # 2e passage sans changement : rien de nouveau
    assert idx.passage()["compte"] == {**idx.etat["compte"], "nouveaux": 0, "deplaces": 0, "introuvables": 0, "aLire": 0}

    # déplacé et renommé : même fiche, même validation
    (src / "Archives").mkdir()
    shutil.move(src / "Appartements/Pinel/Impots/2024/avis.pdf", src / "Archives/TF 2024.pdf")
    e = idx.passage()["compte"]
    assert e["deplaces"] == 1 and e["nouveaux"] == 0 and e["introuvables"] == 0
    docs, _ = docs_par_fichier(c)
    assert docs["Archives/TF 2024.pdf"]["id"] == tf["id"] and not docs["Archives/TF 2024.pdf"]["aClasser"]

    # supprimé : fiche conservée, marquée introuvable
    (src / "Archives/TF 2024.pdf").rename(src.parent / "ailleurs.pdf")
    assert idx.passage()["compte"]["introuvables"] == 1
    d = c.get("/api/donnees").json()
    assert d["fichiers"][tf["assetId"]]["absent"] and any(x["id"] == tf["id"] for x in d["docs"])
    assert c.get(f"/fichiers/{tf['assetId']}").status_code == 404
    assert c.get("/api/scan").json()["introuvables"] == 1

    # revenu à sa place : retrouvé
    (src.parent / "ailleurs.pdf").rename(src / "Archives/TF 2024.pdf")
    assert idx.passage()["compte"]["retrouves"] == 1
    assert not c.get("/api/donnees").json()["fichiers"][tf["assetId"]]["absent"]

    # modifié sur place : relu, la fiche validée n'est pas écrasée
    pdf(src / "Archives/TF 2024.pdf", ["Avis de taxe fonciere 2024", "Montant de votre impot : 900,00 EUR"])
    os.utime(src / "Archives/TF 2024.pdf", (time.time() + 5, time.time() + 5))
    e = idx.passage()["compte"]
    assert e["modifies"] == 1 and e["lus"] == 1
    docs, _ = docs_par_fichier(c)
    assert docs["Archives/TF 2024.pdf"]["montant"] == 812.0

    # supprimer la fiche ne touche jamais au fichier, et elle ne revient pas au passage suivant
    c.delete(f"/api/docs/{tf['id']}", headers=H)
    assert (src / "Archives/TF 2024.pdf").exists()
    assert idx.passage()["compte"]["nouveaux"] == 0


def test_dossier_absent(tmp_path, monkeypatch):
    for k in ("AUTH_MODE",):
        monkeypatch.delenv(k, raising=False)
    c = TestClient(main.creer_app(str(tmp_path / "data"), str(tmp_path / "rien"), scan_auto=False))
    assert c.get("/api/scan").json()["configure"] is False
    assert c.post("/api/scan", headers=H).status_code == 400


def test_chemin_hors_source_refuse(arbo):
    c, src = arbo
    store = c.app.state.store
    assert store.chemin_source("../data/admin.db") is None
    assert store.chemin_source("Divers/notes.docx") == (src / "Divers/notes.docx").resolve()


def test_indices_du_chemin():
    assert dossier.categorie_du_chemin("Appartements/Pinel/AG/pv 2023.pdf", True) == "copro"
    assert dossier.categorie_du_chemin("Appartements/Pinel/Assurance Proprietaire/x.pdf", True) == "ass_pno"
    assert dossier.categorie_du_chemin("Appartements/Pinel/pret/tableau.pdf", True) == "interets"
    assert dossier.categorie_du_chemin("Appartements/Pinel/Locataire/bail signé.pdf", True) == "bail"
    assert dossier.categorie_du_chemin("Impots/2023/declaration.pdf", False) == "ir"
    assert dossier.categorie_du_chemin("Amende/pv.jpg", False) == "dep_autre"
    assert dossier.categorie_du_chemin("Billets/train.pdf", False) == ""
    assert dossier.date_du_chemin("a/Facture 2023-11-02.pdf", 0) == "2023-11-02"
    assert dossier.date_du_chemin("a/releve_15.06.2022.pdf", 0) == "2022-06-15"
    assert dossier.date_du_chemin("a/paie 2021-07.pdf", 0) == "2021-07-01"
    assert dossier.date_du_chemin("Impots/2019/avis.pdf", time.mktime((2024, 5, 1, 12, 0, 0, 0, 0, -1))) == "2019-01-01"
    assert dossier.date_du_chemin("Divers/x.pdf", time.mktime((2024, 5, 1, 12, 0, 0, 0, 0, -1))) == "2024-05-01"


def test_fiche_a_classer_supprimee_si_fichier_disparu(arbo):
    c, src = arbo
    idx = c.app.state.indexeur
    idx.passage()
    docs, _ = docs_par_fichier(c)
    paie = docs["Entreprise/Cardif/Feuille de paie/2024-01.pdf"]          # à classer
    eau = docs["Eau et Force/Facture du 05-01-2025.pdf"]
    c.post("/api/valider", json={"ids": [eau["id"]]}, headers=H)            # validée
    (src / "Entreprise/Cardif/Feuille de paie/2024-01.pdf").rename(src.parent / "paie.pdf")
    (src / "Eau et Force/Facture du 05-01-2025.pdf").rename(src.parent / "eau.pdf")

    e = idx.passage()["compte"]
    assert e["supprimees"] == 1 and e["introuvables"] == 1
    d = c.get("/api/donnees").json()
    ids = {x["id"] for x in d["docs"]}
    assert paie["id"] not in ids and paie["assetId"] not in d["fichiers"]   # fiche à classer supprimée
    assert eau["id"] in ids and d["fichiers"][eau["assetId"]]["absent"]     # fiche validée conservée
    assert idx.passage()["compte"]["supprimees"] == 0

    # le fichier revient : nouvelle fiche à classer
    (src.parent / "paie.pdf").rename(src / "Entreprise/Cardif/Feuille de paie/2024-01.pdf")
    assert idx.passage()["compte"]["nouveaux"] == 1
    docs, _ = docs_par_fichier(c)
    assert docs["Entreprise/Cardif/Feuille de paie/2024-01.pdf"]["aClasser"]


def test_dossiers_exclus(arbo):
    c, src = arbo
    idx = c.app.state.indexeur
    idx.lancer = lambda: False      # les passages sont lancés à la main ci-dessous
    pdf(src / "Appartements/Pinel/Photos/salon.pdf", ["Photo"])
    idx.passage()
    docs, _ = docs_par_fichier(c)
    syndic = docs["Appartements/Pinel/Syndic/Appel 2024-03-15.pdf"]
    c.post("/api/valider", json={"ids": [syndic["id"]]}, headers=H)

    # exclusion après coup : fiches à classer supprimées, fiche validée conservée, fichiers intacts
    r = c.put("/api/exclusions", json={"dossiers": ["/appartements/pinel/", "Appartements/Pinel/Photos", "..", "a/../b"]}, headers=H).json()
    assert r["exclus"] == ["appartements/pinel", "Appartements/Pinel/Photos"]
    assert c.get("/api/scan").json()["exclus"] == r["exclus"]
    e = idx.passage()["compte"]
    assert e["nouveaux"] == 0 and e["introuvables"] == 0
    docs, d = docs_par_fichier(c)
    assert set(docs) == {"Appartements/Pinel/Syndic/Appel 2024-03-15.pdf", "Appartements/Savigny/Assurance/attestation.pdf",
                         "Entreprise/Cardif/Feuille de paie/2024-01.pdf", "Eau et Force/Facture du 05-01-2025.pdf"}
    assert not d["fichiers"][syndic["assetId"]]["absent"]
    assert (src / "Appartements/Pinel/Photos/salon.pdf").exists()

    # nouveau fichier dans un dossier exclu : pas de fiche
    pdf(src / "Appartements/Pinel/AG/pv 2025.pdf", ["PV"])
    assert idx.passage()["compte"]["nouveaux"] == 0

    # fichier validé déplacé vers un dossier exclu : il garde sa fiche
    shutil.move(src / "Eau et Force/Facture du 05-01-2025.pdf", src / "Appartements/Pinel/eau.pdf")
    eau = docs["Eau et Force/Facture du 05-01-2025.pdf"]
    c.post("/api/valider", json={"ids": [eau["id"]]}, headers=H)
    e = idx.passage()["compte"]
    assert e["deplaces"] == 1 and e["introuvables"] == 0
    # fichier à classer déplacé vers un dossier exclu : fiche supprimée
    shutil.move(src / "Entreprise/Cardif/Feuille de paie/2024-01.pdf", src / "Appartements/Pinel/paie.pdf")
    e = idx.passage()["compte"]
    assert e["exclues"] == 1 and e["introuvables"] == 0
    docs, _ = docs_par_fichier(c)
    assert "Appartements/Pinel/eau.pdf" in docs and "Appartements/Pinel/paie.pdf" not in docs

    # ne plus exclure : les fichiers reçoivent une fiche à classer
    c.put("/api/exclusions", json={"dossiers": []}, headers=H)
    idx.passage()
    docs, _ = docs_par_fichier(c)
    assert docs["Appartements/Pinel/Photos/salon.pdf"]["aClasser"] and "Appartements/Pinel/paie.pdf" in docs
    assert c.put("/api/exclusions", json={"dossiers": "x"}, headers=H).status_code == 400


def test_dossier_du_bien_applique_aux_fiches_a_classer(arbo):
    c, src = arbo
    c.app.state.indexeur.passage()                       # analyse AVANT de créer le bien
    docs, _ = docs_par_fichier(c)
    tf, syndic = docs["Appartements/Pinel/Impots/2024/avis.pdf"], docs["Appartements/Pinel/Syndic/Appel 2024-03-15.pdf"]
    assert tf["bienId"] == ""
    c.post("/api/valider", json={"ids": [syndic["id"]]}, headers=H)

    b = c.post("/api/biens", json={"name": "Mon T2", "dossier": "Appartements/Pinel"}, headers=H).json()
    assert b["fichesMisesAJour"] == 1
    docs, _ = docs_par_fichier(c)
    assert docs["Appartements/Pinel/Impots/2024/avis.pdf"]["bienId"] == b["id"]
    assert docs["Appartements/Savigny/Assurance/attestation.pdf"]["cat"] == "attest"   # hors bien : simple attestation
    assert docs["Appartements/Pinel/Syndic/Appel 2024-03-15.pdf"]["bienId"] == ""  # validée : inchangée
    assert docs["Appartements/Savigny/Assurance/attestation.pdf"]["bienId"] == ""

    # changement de dossier : les fiches à classer suivent
    r = c.put(f"/api/biens/{b['id']}", json={"name": "Mon T2", "dossier": "Appartements/Savigny"}, headers=H).json()
    assert r["fichesMisesAJour"] == 2
    docs, _ = docs_par_fichier(c)
    assert docs["Appartements/Pinel/Impots/2024/avis.pdf"]["bienId"] == ""
    assert docs["Appartements/Savigny/Assurance/attestation.pdf"]["bienId"] == b["id"]
    assert docs["Appartements/Savigny/Assurance/attestation.pdf"]["cat"] == "ass_pno"

    # suppression du bien : plus de rattachement
    c.delete(f"/api/biens/{b['id']}", headers=H)
    docs, _ = docs_par_fichier(c)
    assert docs["Appartements/Savigny/Assurance/attestation.pdf"]["bienId"] == ""
