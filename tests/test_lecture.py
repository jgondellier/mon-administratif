import shutil

import pytest

import lecture

FACTURE_TOTAL = """
TotalEnergies Electricité et Gaz France
Facture du 14/03/2026                       N° de facture : 10045879123
Référence client : 1 234 567 890
N° de PDL : 09876543210987
Période du 10/02/2026 au 09/03/2026
Montant HT                                   48,12 €
TVA                                          10,31 €
Montant TTC à payer                          58,43 €
Prélevé le 28/03/2026
"""

PAIE = """
BULLETIN DE PAIE
Employeur : ACME SERVICES
Période du 01/02/2026 au 28/02/2026
Salaire de base        151,67   25,00    3 791,75
Mutuelle                                    42,10
Net à payer avant impôt sur le revenu     2 958,40
Impôt sur le revenu prélevé à la source     221,88
NET PAYÉ EN EUROS                         2 736,52
"""

TAXE_FONCIERE = """
DIRECTION GÉNÉRALE DES FINANCES PUBLIQUES
AVIS D'IMPÔT 2026 TAXES FONCIÈRES
Adresse du bien : 12 RUE DES LILAS 69003 LYON
Date d'établissement : 31/08/2026
Montant de votre impôt : 1 214 €
"""

SUEZ = """
SUEZ Eau France — toutsurmoneau.fr
Votre facture d'eau émise le 5 janvier 2026
N° contrat : 4567812
Total à payer : 112,05 €
"""

COPRO = """
Syndic Foncia Lyon
APPEL DE FONDS — 2e trimestre 2026
Copropriété 12 rue des Lilas
Lot 14
Montant de l'appel : 385,00 €
Lyon, le 01/04/2026
"""


def test_facture_totalenergies():
    r = lecture.analyser(FACTURE_TOTAL)
    assert r["emetteur"] == "TotalEnergies" and r["cat"] == "elec" and r["sens"] == "out"
    assert r["montant"] == 58.43
    assert r["date"] == "2026-03-14"
    assert "Période du 10/02/2026 au 09/03/2026" in r["notes"] and "10045879123" in r["notes"]
    assert r["title"] == "Électricité / gaz TotalEnergies mars 2026"


def test_fiche_de_paie():
    r = lecture.analyser(PAIE)
    assert r["cat"] == "salaire" and r["sens"] == "in"
    assert r["montant"] == 2736.52                 # net payé, pas le net avant impôt
    assert r["date"] == "2026-02-28"                # fin de période
    assert r["emetteur"] == "ACME SERVICES"
    assert r["title"] == "Fiche de paie février 2026"


def test_taxe_fonciere_et_bien():
    biens = [{"id": "b1", "name": "Studio Lyon", "adresse": "12 rue des Lilas 69003 Lyon"}, {"id": "b2", "name": "T2 Nantes", "adresse": ""}]
    r = lecture.analyser(TAXE_FONCIERE, biens)
    assert r["cat"] == "tf" and r["montant"] == 1214 and r["date"] == "2026-08-31"
    assert r["bienId"] == "b1" and r["emetteur"] == "DGFiP"
    assert r["title"] == "Taxe foncière 2026"


def test_suez_date_en_lettres():
    r = lecture.analyser(SUEZ)
    assert r["emetteur"] == "Suez" and r["cat"] == "eau"
    assert r["montant"] == 112.05 and r["date"] == "2026-01-05"
    assert "Contrat : 4567812" in r["notes"]


def test_appel_de_charges():
    r = lecture.analyser(COPRO)
    assert r["cat"] == "copro" and r["montant"] == 385 and r["date"] == "2026-04-01"


def test_montants_francais():
    assert lecture.montant_fr("1 234,56") == 1234.56
    assert lecture.montant_fr("1.234,56") == 1234.56
    assert lecture.montant_fr("1 234,56") == 1234.56
    assert lecture.montant_fr("58.43") == 58.43
    assert lecture.analyser("") == {}


def _pdf_texte(chemin, lignes):
    from reportlab.pdfgen import canvas

    c = canvas.Canvas(str(chemin))
    for i, l in enumerate(lignes):
        c.drawString(60, 780 - 18 * i, l)
    c.save()


@pytest.mark.skipif(not shutil.which("pdftotext") and not __import__("importlib").util.find_spec("pypdf"), reason="pas d'extracteur")
def test_extraction_pdf_texte(tmp_path):
    pytest.importorskip("reportlab")
    p = tmp_path / "f.pdf"
    _pdf_texte(p, [l for l in FACTURE_TOTAL.strip().splitlines()])
    texte, methode = lecture.extraire(p, "application/pdf")
    assert methode == "texte"
    assert lecture.analyser(texte)["montant"] == 58.43


@pytest.mark.skipif(not (shutil.which("tesseract") and shutil.which("pdftoppm")), reason="Tesseract absent")
def test_ocr_pdf_scanne(tmp_path):
    PIL = pytest.importorskip("PIL")
    from PIL import Image, ImageDraw, ImageFont

    img = Image.new("L", (1700, 900), 255)
    d = ImageDraw.Draw(img)
    try:
        police = ImageFont.truetype("DejaVuSans.ttf", 40)
    except OSError:
        police = ImageFont.load_default(size=40)
    for i, l in enumerate(["SUEZ Eau France", "Facture du 05/01/2026", "Total à payer : 112,05 €"]):
        d.text((80, 80 + 90 * i), l, fill=0, font=police)
    p = tmp_path / "scan.pdf"
    img.save(p, "PDF", resolution=200)
    texte, methode = lecture.extraire(p, "application/pdf")
    assert methode == "ocr"
    r = lecture.analyser(texte)
    assert r["emetteur"] == "Suez" and r["montant"] == 112.05 and r["date"] == "2026-01-05"
