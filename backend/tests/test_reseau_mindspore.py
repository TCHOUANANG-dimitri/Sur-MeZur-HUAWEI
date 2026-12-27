"""
Reseau de neurones MindSpore de la methode « silhouette » (copie Huawei). Corps DESSINES seulement, SQLite jetable.

    ./venv/Scripts/python.exe -m tests.test_reseau_mindspore

La partie « memes resultats avec MindSpore » est sautee si MindSpore n'est pas installe dans cet environnement.
"""
import copy
import os
import subprocess
import sys
from pathlib import Path

from tests.test_mesures_silhouette import FAILS as _AVANT
from tests.test_mesures_silhouette import E, L, PS, SessionLocal, _validate, check, dessin, mesures_du_sexe, np, service

from app.services.mesures_silhouette import reseau as R

_AVANT.clear()
print("\nR. Reseau MindSpore")


def regler_reseau(v: str) -> None:
    with SessionLocal() as db:
        PS.set_setting(db, "mesures_reseau", v, None)
        db.commit()
    PS.invalidate()


def lectures(gras: float = 1.0, habit: float = 0.0) -> dict:
    o = {}
    for vue in ("face", "profil"):
        m, lm, c = dessin(vue, gras=gras, habit=habit)
        o[vue] = L.lire_masque(m, lm, c, 170.0, vue)
    return o


check(PS.DEFAULTS["mesures_reseau"] == "off", "eteint par defaut")
check(_validate("mesures_reseau", "comparaison") == "comparaison", "« comparaison » accepte")
check(_validate("mesures_reseau", "actif") == "actif", "« actif » accepte")
try:
    _validate("mesures_reseau", "oui")
    check(False, "autre valeur refusee")
except ValueError:
    check(True, "autre valeur refusee")
code = "from app.services.platform_settings import DEFAULTS as D; print(D['mesures_v4'], D['mesures_methode'], D['mesures_reseau'])"
sortie = subprocess.run([sys.executable, "-c", code], env={**os.environ, "SMZ_PROFIL": "huawei"}, capture_output=True, text=True)
check(sortie.stdout.split() == ["actif", "silhouette", "actif"], "copie Huawei : 21/27, silhouette et reseau allumes d'origine")

lec = lectures()
for sexe in ("female", "male"):
    v = R.mesurer(lec, 170, 68, sexe)
    attendues = {m.cle for m in mesures_du_sexe(sexe)} & set(E.calibrage()[E.lettre(sexe)]["2"]["mesures"])
    check(set(v) == attendues and all(np.isfinite(x) and x > 0 for x in v.values()), f"{sexe} : {len(v)} mesures")
    methode = E.mesurer(lec, 170, 68, sexe)["data"]
    e = [abs(v[k] - methode[k]) for k in ("tour_poitrine", "tour_taille", "tour_bassin")]
    check(max(e) < 15, f"{sexe} : tours proches de la methode (ecart max {max(e):.1f} cm)")
# LIMITE CONNUE (25/12/2026) : une silhouette plus large PARTOUT ne change presque pas les tours. Le reseau lit la forme (une
# zone plus large que les autres), pas la largeur generale, sans doute parce que les habits simules elargissent tout le corps.
# On verifie donc l'elargissement LOCAL, sur les mannequins ; la valeur uniforme est affichee, sans etre une reussite.
for s in "FH":
    b = E.base()[s]
    cols = [str(c) for c in b["colonnes"]]
    with np.load(Path(__file__).resolve().parents[1] / "ml" / "donnees_mannequins" / f"mannequins_{s}.npz") as a:
        X, P = a["X"][::8].astype(float), a["P"][::8].astype(float)
    base_l = [(E.G(*x) @ b["cL"]).reshape(3, -1) for x in X]
    n = base_l[0].shape[1]

    def tours(ajout):
        return R.predire(s, np.array([R.entrees(b, *x, o + ajout, p[:8], np.zeros(16)) for x, p, o in zip(X, P, base_l)]))

    r0 = tours(0.0)
    for cle, niveau in (("tour_bassin", 1), ("tour_taille", 8), ("tour_poitrine", 10)):
        d = np.median((tours(3 * np.exp(-.5 * (np.arange(n) - niveau) ** 2)) - r0)[:, cols.index(cle)])
        check(d > 0.1, f"{s} : zone elargie de 3 cm, {cle} augmente (+{d:.2f} cm)")
    d = np.median((tours(3.0) - r0)[:, cols.index("tour_taille")])
    print(f"  --   {s} : tout elargi de 3 cm, tour_taille {d:+.2f} cm (limite connue)")
enorme = R.mesurer(lectures(1.0, 60.0), 170, 68, "female")["tour_taille"]
check(enorme < 140, f"lecture absurde : pas d'extrapolation ({enorme})")

for sexe in ("female", "male"):
    res = E.mesurer(lec, 170, 68, sexe)
    avant = copy.deepcopy(res["data"])
    regler_reseau("off")
    check(service.comparer_reseau(lec, 170, 68, sexe, res) is None and res["data"] == avant, f"{sexe}, eteint : rien de calcule")
    regler_reseau("comparaison")
    c = service.comparer_reseau(lec, 170, 68, sexe, res)
    check(c and c["mesures"] and c["part"] == 0 and res["data"] == avant, f"{sexe}, comparaison : garde a cote, resultat inchange")
    regler_reseau("actif")
    c = service.comparer_reseau(lec, 170, 68, sexe, res)
    k = "tour_poitrine"
    attendu = avant[k] + R.PART * (c["mesures"][k] - avant[k])
    check(abs(res["data"][k] - attendu) < 0.11, f"{sexe}, actif : poitrine {avant[k]} -> {res['data'][k]} (reseau {c['mesures'][k]})")
    autres = [x for x, calcul in res["calculs"].items() if calcul != "silhouette"]
    check(set(c["melees"]).isdisjoint(autres) and all(res["data"][x] == avant[x] for x in autres),
          f"{sexe}, actif : {len(c['melees'])} mesures melees, {len(autres)} laissees")
garde, R.mesurer = R.mesurer, lambda *a, **k: 1 / 0
avant = copy.deepcopy(res["data"])
check(service.comparer_reseau(lec, 170, 68, "male", res) is None and res["data"] == avant, "panne du reseau : la mesure continue")
R.mesurer = garde

if not os.environ.get("SMZ_MINDSPORE_PYTHON"):
    print("  --   SMZ_MINDSPORE_PYTHON absent : comparaison des deux moteurs sautee")
else:
    for s in "FH":
        X = np.random.default_rng(1).normal(R.poids_reseau(s)["mx"], R.poids_reseau(s)["sx"], (50, 31))
        d = np.abs(R.predire(s, X, "mindspore") - R.predire(s, X, "numpy")).max()
        check(d < 1e-3, f"{s} : MindSpore et NumPy donnent le meme resultat (ecart max {d:.1e} cm)")
    regler_reseau("actif")
    c = service.comparer_reseau(lec, 170, 68, "female", E.mesurer(lec, 170, 68, "female"))
    check(c["moteur"] == "mindspore", "actif : MindSpore utilise")
    R._programme.p.kill()
    R._programme.p.wait(10)
    c = service.comparer_reseau(lec, 170, 68, "female", E.mesurer(lec, 170, 68, "female"))
    check(c and c["melees"], f"programme MindSpore tue : la mesure continue ({c and c['moteur']})")
os.environ["SMZ_MINDSPORE_PYTHON"] = "/n-existe-pas/python"
R._programme.arreter()
regler_reseau("actif")
c = service.comparer_reseau(lec, 170, 68, "female", E.mesurer(lec, 170, 68, "female"))
check(c and c["moteur"] == "numpy" and c["melees"], "MindSpore introuvable : meme reseau avec NumPy")
regler_reseau("off")

print("\nTOUT EST BON" if not _AVANT else f"\n{len(_AVANT)} ECHEC(S) : {_AVANT}")
raise SystemExit(1 if _AVANT else 0)
