"""Non-regression « base + transformations » (note de conception : app/services/patrons/transformations.py).

Regle commune n°2 (Coordination\\TRANSFORMATIONS.md) : sans transformation demandee, chaque patron de base reste
STRICTEMENT identique. Ce test compare l'empreinte (noms, quantites, contours de coupe et de couture, pinces,
remarques) des 20 bases sur 2 corps (medians) a celle enregistree avec le moteur f6bce4d, avant les transformations.

Usage (depuis backend/) :
    ./venv/Scripts/python.exe -m tests.test_transformations                  # compare, avec transformations=None et []
    ./venv/Scripts/python.exe -m tests.test_transformations --ecrire         # ENREGISTRE les empreintes (a ne faire qu'avec
                                                                              # l'accord de l'utilisateur : change la reference)
"""
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402

from app.services import patrons  # noqa: E402
from app.services.patrons import catalogue as cat  # noqa: E402
from tests.test_patrons_justesse import CORPS, echantillon  # noqa: E402

FICHIER = Path(__file__).parent / "donnees" / "empreintes_bases.json"


def _arr(a) -> list:
    return np.round(np.asarray(a, dtype=float), 3).tolist() if a is not None else None


def empreinte(p) -> str:
    h = hashlib.sha1()
    for x in p.pieces:
        h.update(json.dumps([x.nom, x.quantite, x.consigne, _arr(x.coupe), _arr(x.anneau()),
                             [[_arr(pc["a"]), _arr(pc["sommet"]), _arr(pc["b"])] for pc in x.pinces]]).encode())
    h.update(json.dumps(p.remarques, ensure_ascii=False).encode())
    h.update(json.dumps(p.coutures, default=str, sort_keys=True).encode())
    return h.hexdigest()


def corps_reference() -> list:
    """Les deux corps medians (une femme, un homme) : 20 bases x 2 = 40 empreintes. Assez pour voir toute
    derive du moteur, et deux fois plus rapide que 4 corps sur une machine chargee."""
    return [c for c in CORPS if c["median"]]


def toutes(transformations=None, cache: Path | None = None) -> dict:
    """Empreintes de toutes les bases. Avec `cache`, ecrit le fichier apres chaque patron et reprend ou
    il s'est arrete (le calcul est long : plusieurs minutes de processeur par base et par corps)."""
    out = json.loads(cache.read_text(encoding="utf-8")) if cache and cache.exists() else {}
    for c in corps_reference():
        for b in cat.BASES:
            cle = f"{b.id}|{c['id']}"
            if cle in out:
                continue
            kw = {} if transformations is None else {"transformations": transformations}
            p = patrons.generer(b.id, c["mesures"], None, **kw)
            out[cle] = empreinte(p)
            if cache:
                cache.write_text(json.dumps(out, indent=1, sort_keys=True), encoding="utf-8")
                print(len(out), cle, flush=True)
    return out


def toutes_une_par_programme(arg, ref) -> dict:
    """`[]` : une base de chaque programme GarmentCode, sur le corps median femme (le reste de `ref` est repris tel quel)."""
    out = dict(ref)
    vus = set()
    c = corps_reference()[0]
    for b in cat.BASES:
        if b.programme in vus:
            continue
        vus.add(b.programme)
        out[f"{b.id}|{c['id']}"] = empreinte(patrons.generer(b.id, c["mesures"], None, transformations=arg))
    return out


if __name__ == "__main__":
    if "--ecrire" in sys.argv:
        toutes(cache=FICHIER)
        print("empreintes ecrites :", FICHIER)
        sys.exit(0)
    ref = json.loads(FICHIER.read_text(encoding="utf-8"))
    echecs = 0
    # `None` et `[]` passent par le meme chemin (le moteur teste `if transformations:`) : on compare
    # donc `None` sur toutes les bases, et `[]` sur une seule base de chaque programme.
    for etiquette, arg in (("sans argument", None), ("transformations=[]", [])):
        now = toutes(arg) if arg is None else toutes_une_par_programme(arg, ref)
        diff = sorted(k for k in ref if now.get(k) != ref[k])
        print(f"{etiquette} : {len(ref) - len(diff)}/{len(ref)} identiques")
        for k in diff[:20]:
            print("  DIFFERENT :", k)
        echecs += len(diff)
    print("OK" if not echecs else f"ECHEC : {echecs}")
    sys.exit(1 if echecs else 0)
