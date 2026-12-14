"""Authentification, sur le même modèle que pea-tracker.

Variables d'environnement (fichier admin.env) :

- AUTH_MODE=google : connexion par compte Google (OpenID Connect). Seules les adresses de
  AUTH_ALLOWED_EMAILS entrent. Session de 30 jours.
    AUTH_REDIRECT_URI=https://admin.tonnom.synology.me/oauth2callback
    GOOGLE_CLIENT_ID=...  GOOGLE_CLIENT_SECRET=...  AUTH_ALLOWED_EMAILS=moi@gmail.com
- AUTH_MODE=motdepasse : mot de passe haché en Argon2 + code à 6 chiffres (TOTP).
    AUTH_PASSWORD_HASH=b64:...  AUTH_TOTP_SECRET=...
  Déconnexion après 1 h d'inactivité.
- Sans AUTH_MODE : pas de connexion, réseau local uniquement.

AUTH_COOKIE_SECRET (32 caractères ou plus) signe le cookie de session dans les deux modes.

`python auth.py` (dans le conteneur : `docker exec -it mon-administratif python auth.py`)
génère le hachage du mot de passe et le secret TOTP.
"""
from __future__ import annotations

import base64
import hmac
import os
import threading
import time
from dataclasses import dataclass, field

MAX_ECHECS_IP = 5
BLOCAGE_IP_S = 15 * 60
MAX_ECHECS_GLOBAL = 20
FENETRE_GLOBALE_S = 60 * 60
INACTIVITE_S = 60 * 60
SESSION_GOOGLE_S = 30 * 24 * 3600
NOM_APPLI = "Mon administratif"


def mode() -> str:
    m = os.environ.get("AUTH_MODE", "").strip().lower()
    return m if m in ("google", "motdepasse") else "aucune"


def secret_cookie() -> str:
    """Secret de signature du cookie. Obligatoire et long dès qu'une connexion est configurée."""
    s = os.environ.get("AUTH_COOKIE_SECRET", "").strip()
    if mode() != "aucune" and len(s) < 32:
        raise SystemExit("AUTH_COOKIE_SECRET doit faire au moins 32 caractères quand AUTH_MODE est défini.")
    return s or base64.b64encode(os.urandom(32)).decode()


def config_google() -> dict:
    v = {
        "redirect_uri": os.environ.get("AUTH_REDIRECT_URI", "").strip(),
        "client_id": os.environ.get("GOOGLE_CLIENT_ID", "").strip(),
        "client_secret": os.environ.get("GOOGLE_CLIENT_SECRET", "").strip(),
    }
    manquantes = [k for k, x in v.items() if not x]
    if manquantes:
        raise SystemExit(f"AUTH_MODE=google : variables manquantes pour {', '.join(manquantes)}")
    return v


def est_local(ip: str) -> bool:
    """Adresse du réseau local (ou inconnue faute de proxy) : jamais comptée dans le blocage général,
    pour qu'un attaquant extérieur ne puisse pas empêcher le propriétaire de se connecter de chez lui."""
    import ipaddress

    if ip == "local":
        return True
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return a.is_private or a.is_loopback or a.is_link_local


@dataclass
class Limiteur:
    echecs_ip: dict[str, list[float]] = field(default_factory=dict)
    echecs_global: list[float] = field(default_factory=list)
    verrou: threading.Lock = field(default_factory=threading.Lock)

    def bloque(self, ip: str, maintenant: float | None = None) -> int:
        """Secondes de blocage restantes pour cette adresse (0 = autorisé)."""
        t = maintenant or time.time()
        with self.verrou:
            self.echecs_global = [x for x in self.echecs_global if t - x < FENETRE_GLOBALE_S]
            if len(self.echecs_global) >= MAX_ECHECS_GLOBAL and not est_local(ip):
                return int(FENETRE_GLOBALE_S - (t - self.echecs_global[0]))
            recents = [x for x in self.echecs_ip.get(ip, []) if t - x < BLOCAGE_IP_S]
            self.echecs_ip[ip] = recents
            if len(recents) >= MAX_ECHECS_IP:
                return int(BLOCAGE_IP_S - (t - recents[0]))
            return 0

    def echec(self, ip: str, maintenant: float | None = None) -> None:
        t = maintenant or time.time()
        with self.verrou:
            self.echecs_ip.setdefault(ip, []).append(t)
            if not est_local(ip):
                self.echecs_global.append(t)

    def succes(self, ip: str) -> None:
        with self.verrou:
            self.echecs_ip.pop(ip, None)


def decoder_hachage(valeur: str) -> str:
    valeur = valeur.strip().strip("'\"")
    if valeur.startswith("b64:"):
        return base64.b64decode(valeur[4:]).decode()
    return valeur


def encoder_hachage(hachage: str) -> str:
    return "b64:" + base64.b64encode(hachage.encode()).decode()


def verifier_mot_de_passe(mot_de_passe: str, hachage: str) -> bool:
    from argon2 import PasswordHasher
    from argon2.exceptions import Argon2Error, InvalidHashError

    try:
        return PasswordHasher().verify(decoder_hachage(hachage), mot_de_passe)
    except (Argon2Error, InvalidHashError, ValueError):
        return False


def verifier_totp(code: str, secret: str) -> bool:
    import pyotp

    code = "".join(c for c in (code or "") if c.isdigit())
    return len(code) == 6 and pyotp.TOTP(secret).verify(code, valid_window=1)


def hacher(mot_de_passe: str) -> str:
    from argon2 import PasswordHasher

    return PasswordHasher().hash(mot_de_passe)


def nouveau_secret_totp() -> str:
    import pyotp

    return pyotp.random_base32()


def uri_totp(secret: str) -> str:
    import pyotp

    return pyotp.TOTP(secret).provisioning_uri(name=NOM_APPLI, issuer_name=NOM_APPLI)


def qr_svg(texte: str) -> str:
    import io

    import qrcode
    import qrcode.image.svg

    buf = io.BytesIO()
    qrcode.make(texte, image_factory=qrcode.image.svg.SvgPathImage, box_size=8).save(buf)
    return buf.getvalue().decode()


def generer_lignes(mot_de_passe: str) -> dict:
    """Lignes à copier dans admin.env pour le mode mot de passe + code."""
    if len(mot_de_passe) < 12:
        raise ValueError("Le mot de passe doit faire au moins 12 caractères.")
    secret = nouveau_secret_totp()
    uri = uri_totp(secret)
    lignes = "\n".join([
        "AUTH_MODE=motdepasse",
        f"AUTH_PASSWORD_HASH={encoder_hachage(hacher(mot_de_passe))}",
        f"AUTH_TOTP_SECRET={secret}",
        f"AUTH_COOKIE_SECRET={base64.urlsafe_b64encode(os.urandom(36)).decode()}",
    ])
    return {"lignes": lignes, "secret": secret, "uri": uri, "qr": qr_svg(uri)}


def emails_autorises() -> set[str]:
    return {e.strip().lower() for e in os.environ.get("AUTH_ALLOWED_EMAILS", "").split(",") if e.strip()}


def email_autorise(email: str | None) -> bool:
    autorises = emails_autorises()
    return bool(email) and bool(autorises) and email.strip().lower() in autorises


def ip_depuis_entetes(entetes: dict, direct: str = "local") -> str:
    """Adresse du client derrière le proxy inversé du Synology.

    X-Real-IP est posé par le proxy ; dans X-Forwarded-For seule la DERNIÈRE adresse vient du proxy.
    """
    h = {k.lower(): v for k, v in (entetes or {}).items()}
    if h.get("x-real-ip"):
        return h["x-real-ip"].strip()
    if h.get("x-forwarded-for"):
        return h["x-forwarded-for"].split(",")[-1].strip()
    return direct


def session_valide(session: dict, maintenant: float | None = None) -> bool:
    """Vérifie la session et prolonge l'inactivité en mode mot de passe."""
    m = mode()
    if m == "aucune":
        return True
    t = maintenant or time.time()
    if session.get("mode") != m or not session.get("user"):
        return False
    if m == "google":
        return email_autorise(session["user"]) and t - session.get("debut", 0) < SESSION_GOOGLE_S
    if t - session.get("vu", 0) >= INACTIVITE_S:
        return False
    session["vu"] = t
    return True


def _cli() -> None:
    import getpass

    print("Génération des secrets pour AUTH_MODE=motdepasse\n")
    while True:
        a = getpass.getpass("Nouveau mot de passe (12 caractères minimum) : ")
        if len(a) < 12:
            print("Trop court.")
            continue
        if hmac.compare_digest(a, getpass.getpass("Confirme : ")):
            break
        print("Les deux saisies diffèrent.")
    r = generer_lignes(a)
    print("\nÀ copier dans admin.env :\n")
    print(r["lignes"])
    print("\nDans ton appli d'authentification, ajoute ce compte avec la clé AUTH_TOTP_SECRET ou ce lien :")
    print(r["uri"])


if __name__ == "__main__":
    _cli()
