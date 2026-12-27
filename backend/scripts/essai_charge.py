"""Essai de charge : N utilisateurs en meme temps sur une API LOCALE (essai « 100 utilisateurs »).

    python scripts/essai_charge.py --url http://127.0.0.1:8000 --utilisateurs 100 --duree 60

Chaque utilisateur est un visiteur qui parcourt le catalogue, le fil, la recherche, une fiche et la
liste des tailleurs, avec une pause entre deux gestes. Lecture seule, a une exception : la fiche d'un
modele compte une consultation. N'utiliser qu'une base d'essai.

Toute adresse autre que 127.0.0.1 / localhost est refusee : ce script ne vise jamais le serveur en
ligne. Chaque utilisateur annonce sa propre adresse (X-Forwarded-For), que l'API n'accepte que d'un
appel local : sinon les 100 partageraient la limite d'une seule adresse.

Sortie : par route, nombre d'appels, codes, temps median / 95 % / maximum. Code de sortie 1 s'il y a
une erreur 500 ou une connexion en echec. Les 429 (limite) et 503 (plafond du fil) sont comptes a
part : ce sont des protections, a juger d'apres leur nombre.
"""

from __future__ import annotations

import argparse
import random
import sys
import threading
import time
from collections import Counter, defaultdict
from urllib.parse import urlsplit

import httpx

MOTS = ("robe", "kaba", "chemise", "wax", "mariage", "boubou")


def adresse_locale(url: str) -> bool:
    return urlsplit(url).hostname in ("127.0.0.1", "localhost", "::1")


def utilisateur(n: int, args, fin: float, mesures: list, verrou: threading.Lock) -> None:
    alea = random.Random(n)
    entetes = {"X-Forwarded-For": f"10.{n // 250}.{n % 250}.1", "User-Agent": "essai-charge"}
    modeles: list[str] = []
    with httpx.Client(base_url=args.url, headers=entetes, timeout=args.delai) as client:
        time.sleep(alea.uniform(0, args.pause))  # arrivees etalees
        while time.monotonic() < fin:
            gestes = [("catalogue", "/api/models?limit=24"), ("categories", "/api/categories"),
                      ("fil", "/api/feed"), ("recherche", f"/api/search?q={alea.choice(MOTS)}"),
                      ("tailleurs", "/api/tailors")]
            if modeles:
                gestes.append(("fiche", f"/api/models/{alea.choice(modeles)}"))
            nom, chemin = alea.choice(gestes)
            debut = time.monotonic()
            try:
                r = client.get(chemin)
                code = r.status_code
                if nom == "catalogue" and code == 200:
                    modeles = [m["id"] for m in r.json()]
            except httpx.HTTPError as exc:
                code = type(exc).__name__
            with verrou:
                mesures.append((nom, code, time.monotonic() - debut))
            time.sleep(alea.uniform(args.pause / 2, args.pause * 1.5))


def centile(valeurs: list[float], q: float) -> float:
    v = sorted(valeurs)
    return v[min(len(v) - 1, int(q * len(v)))]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--url", default="http://127.0.0.1:8000")
    ap.add_argument("--utilisateurs", type=int, default=100)
    ap.add_argument("--duree", type=float, default=60, help="secondes")
    ap.add_argument("--pause", type=float, default=3, help="pause moyenne entre deux gestes, secondes")
    ap.add_argument("--delai", type=float, default=30, help="attente maximale d'une reponse, secondes")
    args = ap.parse_args()
    if not adresse_locale(args.url):
        print("Refus : adresse non locale. Cet essai ne vise qu'une API sur 127.0.0.1.", file=sys.stderr)
        return 2

    mesures: list = []
    verrou = threading.Lock()
    debut = time.monotonic()
    fils = [threading.Thread(target=utilisateur, args=(n, args, debut + args.duree, mesures, verrou))
            for n in range(args.utilisateurs)]
    for f in fils:
        f.start()
    for f in fils:
        f.join()
    total = time.monotonic() - debut

    par_route = defaultdict(list)
    for nom, code, duree in mesures:
        par_route[nom].append((code, duree))
    print(f"{args.utilisateurs} utilisateurs, {total:.0f} s, {len(mesures)} appels ({len(mesures) / total:.1f}/s)")
    for nom, lignes in sorted(par_route.items()):
        d = [t for _, t in lignes]
        print(f"  {nom:<11} {len(lignes):>5}  median {centile(d, .5):.2f} s  95 % {centile(d, .95):.2f} s  "
              f"max {max(d):.2f} s  codes {dict(Counter(c for c, _ in lignes))}")
    graves = [c for _, c, _ in mesures if isinstance(c, str) or c == 500]
    print(f"Erreurs 500 ou connexions en echec : {len(graves)}")
    return 1 if graves or not mesures else 0


if __name__ == "__main__":
    raise SystemExit(main())
