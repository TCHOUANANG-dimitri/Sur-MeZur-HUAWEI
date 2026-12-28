"""
Reseau MindSpore et fusion bayesienne de la methode « silhouette » (copie Huawei). Corps DESSINES seulement, SQLite jetable.

    ./venv/Scripts/python.exe -m tests.test_reseau_mindspore

La partie « MindSpore donne les memes resultats » est sautee si SMZ_MINDSPORE_PYTHON ne donne pas un Python ou il est installe.
"""
import copy
import os
import subprocess
import sys
import time
from pathlib import Path

from tests.test_mesures_silhouette import FAILS as _AVANT
from tests.test_mesures_silhouette import E, L, PS, SessionLocal, _validate, check, dessin, json, mesures_du_sexe, np, prives, service

from app.services.mesures_silhouette import fusion as F
from app.services.mesures_silhouette import reseau as R

_AVANT.clear()
MS = os.environ.pop("SMZ_MINDSPORE_PYTHON", None)
os.environ.pop("SMZ_RESEAU_MOTEUR", None)
print("\nR. Reseau MindSpore et fusion bayesienne")


def regler_reseau(v: str) -> None:
    with SessionLocal() as db:
        PS.set_setting(db, "mesures_reseau", v, None)
        db.commit()
    PS.invalidate()


def lectures(gras: float = 1.0, habit: float = 0.0, vues=("face", "profil")) -> dict:
    o = {}
    for vue in vues:
        m, lm, c = dessin(vue, gras=gras, habit=habit)
        o[vue] = L.lire_masque(m, lm, c, 170.0, vue)
    return o


# --- reglage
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
check(sortie.stdout.split() == ["actif", "silhouette", "actif"], "copie Huawei : 21/27, silhouette et fusion allumes d'origine")

# --- le produit des lois normales
g = F.reglages()
par = dict(biais=np.array([[1.0, -2.0, 0.5]]), propre=np.array([[2.0, 1.5, 1.8]]), typique=np.ones((1, 3)), commune=np.array([1.2]))
m, d = np.array([[90.0, 94.0, 88.0]]), np.ones((1, 3))
y, e, p = F.combiner(m, d, par, 1.0, (1.0, 1.0))
grille = np.linspace(60, 120, 60001)
produit = np.exp(sum(-.5 * ((grille - m[0, k] - par["biais"][0, k]) / par["propre"][0, k]) ** 2 for k in range(3)))
produit /= produit.sum()
moyenne = (grille * produit).sum()
check(abs(y[0] - moyenne) < 1e-3, f"moyenne = celle du produit des trois lois normales ({y[0]:.3f})")
check(abs(e[0] - np.sqrt(((grille - moyenne) ** 2 * produit).sum() + 1.2 ** 2)) < 1e-3, f"marge = dispersion du produit + erreur commune ({e[0]:.3f})")
par["propre"] = np.array([[2.0, 0.01, 1.8]])
y, e, p = F.combiner(m, d, par, g["part_max"], g["ecart_dispersion"])
check(abs(p[0, 1] - g["part_max"]) < 1e-9 and abs(p.sum() - 1) < 1e-9, f"source trop sure d'elle : son poids s'arrete a {p[0, 1]:.0%}")
check(e[0] >= 1.2, "la marge ne descend jamais sous l'erreur commune")
par["propre"] = np.array([[2.0, 1.5, 1.8]])
p2 = F.combiner(m, np.array([[1.0, 1e-6, 1.0]]), par, 1.0, g["ecart_dispersion"])[2]
p1 = F.combiner(m, np.array([[1.0, g["ecart_dispersion"][0], 1.0]]), par, 1.0, g["ecart_dispersion"])[2]
check(np.allclose(p1, p2), "dispersion annoncee presque nulle : ramenee a la borne")

# --- mesures completes, sans MindSpore : la methode silhouette repond seule
lec = lectures()
regler_reseau("actif")
for sexe in ("female", "male"):
    res = E.mesurer(lec, 170, 68, sexe)
    avant = copy.deepcopy(res)
    check(service.fusionner(lec, 170, 68, sexe, res) is None and res == avant, f"{sexe}, MindSpore absent : resultat de la methode, inchange")

# --- meme calcul en NumPy (controle)
os.environ["SMZ_RESEAU_MOTEUR"] = "numpy"
for sexe in ("female", "male"):
    s = E.lettre(sexe)
    attendues = {m.cle for m in mesures_du_sexe(sexe)} & set(E.calibrage()[s]["2"]["mesures"])
    check(set(g[s]["2"]) == attendues and set(g[s]["3"]) == attendues, f"{sexe} : {len(attendues)} mesures reglees, 2 et 3 photos")
    for vues in (("face", "profil"), ("face", "profil", "dos")):
        q = lectures(vues=vues)
        res = E.mesurer(q, 170, 68, sexe)
        avant = copy.deepcopy(res)
        n = len(vues)
        regler_reseau("off")
        check(service.fusionner(q, 170, 68, sexe, res) is None and res == avant, f"{sexe}, {n} photos, eteint : rien de calcule")
        regler_reseau("comparaison")
        c = service.fusionner(q, 170, 68, sexe, res)
        check(c and set(c["mesures"]) == attendues and c["melees"] == [] and res == avant, f"{sexe}, {n} photos, comparaison : garde a cote")
        check(all(c["marges"][k] > 0 and abs(c["marges_95"][k] - 2 * c["marges"][k]) <= .11 for k in attendues), f"{sexe}, {n} photos : une marge par mesure")
        check(all(max(p.values()) <= g["part_max"] + .006 and abs(sum(p.values()) - 1) < .02 for p in c["poids"].values()), f"{sexe}, {n} photos : poids bornes, somme 1")
        regler_reseau("actif")
        c = service.fusionner(q, 170, 68, sexe, res)
        check(set(c["melees"]) == attendues and all(res["calculs"][k] == "fusion" and res["marges"][k] == c["marges"][k] for k in attendues),
              f"{sexe}, {n} photos, actif : {len(attendues)} valeurs et marges remplacees")
        e = [abs(res["data"][k] - avant["data"][k]) for k in ("tour_poitrine", "tour_taille", "tour_bassin")]
        check(max(e) < 8, f"{sexe}, {n} photos : tours proches de la methode (ecart max {max(e):.1f} cm)")
k, sexe = ("longueur_haut", "male")
res = E.mesurer(lec, 170, 68, sexe)
avant = copy.deepcopy(res["data"][k])
service.fusionner(lec, 170, 68, sexe, res)
ecarts = {a: round(res["data"][k][a] - avant[a], 1) for a in avant}
check(max(ecarts.values()) - min(ecarts.values()) <= .11, f"longueur a plusieurs arrets : decalee d'un bloc ({ecarts['genou']:+.1f} cm)")
cal = copy.deepcopy(E.calibrage())                      # reglage fabrique : une mesure lue par la premiere chaine
r = cal["H"]["2"]["mesures"]["tour_cou"]
r["calcul"] = "directe"
for champ, v in (("decalages", 0.0), ("marges", 1.0), ("au_metre", False)):
    r[champ]["directe"] = v
res = E.mesurer(lec, 170, 68, sexe, None, {"tour_cou": 40.0}, cal)
c = service.fusionner(lec, 170, 68, sexe, res)
check(res["data"]["tour_cou"] == 40.0 and res["calculs"]["tour_cou"] == "directe" and "tour_cou" not in c["melees"] and len(c["melees"]) == len(c["mesures"]) - 1,
      "mesure de la premiere chaine : laissee telle quelle")


def inventes() -> None:
    """Decalages prives INVENTES (le vrai fichier n'est pas dans ce depot) : +1, +2 et +3 cm pour les trois sources."""
    prives(json.dumps({"fusion": {"F": {"2": {k: [1.0, 2.0, 3.0] for k in g["F"]["2"]}}}}))


sans = F.calculer(lec, 170, 68, "female", "usual", "numpy")
inventes()
avec = F.calculer(lec, 170, 68, "female", "usual", "numpy")
check(np.allclose(avec["valeurs"] - sans["valeurs"], avec["poids"] @ [1, 2, 3]) and np.allclose(avec["dispersions"], sans["dispersions"]),
      "decalages prives poses : ajoutes a chaque source, marges inchangees")
prives(None)
check(np.array_equal(F.calculer(lec, 170, 68, "female", "usual", "numpy")["valeurs"], sans["valeurs"]), "decalages prives absents : corps virtuels seulement")
enorme = lectures(1.0, 60.0)
v = service.fusionner(enorme, 170, 68, "female", E.mesurer(enorme, 170, 68, "female"))["mesures"]["tour_taille"]
check(v < 140, f"lecture absurde : pas d'extrapolation ({v})")

# LIMITE CONNUE (25/12/2026) : une silhouette plus large PARTOUT ne change presque pas les tours du reseau. Il lit la forme (une
# zone plus large que les autres), pas la largeur generale, sans doute parce que les habits simules elargissent tout le corps.
# On verifie donc l'elargissement LOCAL, sur les mannequins ; la valeur uniforme est affichee, sans etre une reussite.
for s in "FH":
    b = E.base()[s]
    cols = [str(c) for c in b["colonnes"]]
    with np.load(Path(__file__).resolve().parents[1] / "ml" / "donnees_mannequins" / f"mannequins_{s}.npz") as a:
        X, P = a["X"][::8].astype(float), a["P"][::8].astype(float)
    base_l = (np.array([E.G(*x) for x in X]) @ b["cL"]).reshape(len(X), 3, -1)
    niveaux = np.arange(base_l.shape[2])

    def tours(ajout):
        return R.predire(s, R.entrees(b, X, base_l + ajout, P, np.zeros(16)), "numpy")

    r0, d0 = tours(0.0)
    check((d0 > 0).all(), f"{s} : une incertitude pour chaque mesure ({d0.min():.1f} a {d0.max():.1f} cm)")
    for cle, niveau in (("tour_bassin", 1), ("tour_taille", 8), ("tour_poitrine", 10)):
        d = np.median((tours(3 * np.exp(-.5 * (niveaux - niveau) ** 2))[0] - r0)[:, cols.index(cle)])
        check(d > 0.1, f"{s} : zone elargie de 3 cm, {cle} augmente (+{d:.2f} cm)")
    d = np.median((tours(3.0)[0] - r0)[:, cols.index("tour_taille")])
    print(f"  --   {s} : tout elargi de 3 cm, tour_taille {d:+.2f} cm (limite connue)")

# --- pannes
garde, F.calculer = F.calculer, lambda *a, **k: 1 / 0
res = E.mesurer(lec, 170, 68, "male")
avant = copy.deepcopy(res)
check(service.fusionner(lec, 170, 68, "male", res) is None and res == avant, "panne de la fusion : la methode repond seule")
F.calculer = garde
del os.environ["SMZ_RESEAU_MOTEUR"]
os.environ["SMZ_MINDSPORE_PYTHON"] = "/n-existe-pas/python"
check(service.fusionner(lec, 170, 68, "male", res) is None and res == avant, "MindSpore introuvable : la methode repond seule")

if not MS:
    print("  --   SMZ_MINDSPORE_PYTHON absent : comparaison des deux moteurs sautee")
else:
    os.environ["SMZ_MINDSPORE_PYTHON"] = MS
    t = time.perf_counter()
    for s in "FH":
        X = np.random.default_rng(1).normal(R.poids_reseau(s)["mx"], R.poids_reseau(s)["sx"], (50, 31))
        d = max(np.abs(a - b).max() for a, b in zip(R.predire(s, X, "mindspore"), R.predire(s, X, "numpy")))
        check(d < 1e-3, f"{s} : meme reseau avec MindSpore et NumPy (ecart max {d:.1e} cm)")
        if s == "F":
            print(f"  --   demarrage de MindSpore : {time.perf_counter() - t:.0f} s")
    for sexe in ("female", "male"):
        for vues in (("face", "profil"), ("face", "profil", "dos")):
            q = lectures(vues=vues)
            a, b = (F.calculer(q, 170, 68, sexe, "usual", moteur) for moteur in ("mindspore", "numpy"))
            d = max(np.abs(a[k] - b[k]).max() for k in ("valeurs", "dispersions", "poids", "reseau"))
            check(d < 1e-3, f"{sexe}, {len(vues)} photos : meme fusion avec MindSpore et NumPy (ecart max {d:.1e})")
    inventes()
    a, b = (F.calculer(lec, 170, 68, "female", "usual", moteur) for moteur in ("mindspore", "numpy"))
    check(np.abs(a["valeurs"] - b["valeurs"]).max() < 1e-3 and (b["valeurs"] - sans["valeurs"]).min() > .9, "decalages prives : transmis au programme MindSpore")
    prives(None)
    durees = []
    for _ in range(10):
        res = E.mesurer(lec, 170, 68, "female")
        t = time.perf_counter()
        c = service.fusionner(lec, 170, 68, "female", res)
        durees.append(time.perf_counter() - t)
    check(c["moteur"] == "mindspore" and c["melees"], "actif : fusion calculee par MindSpore")
    check(sorted(durees)[5] < 2, f"une personne : {1000 * sorted(durees)[5]:.0f} ms (la plus longue : {1000 * max(durees):.0f} ms)")
    R.programme.p.kill()
    R.programme.p.wait(60)
    c = service.fusionner(lec, 170, 68, "female", E.mesurer(lec, 170, 68, "female"))
    check(c and c["melees"], "programme MindSpore tue : relance a la demande suivante")
    R.programme.arreter()
regler_reseau("off")

print("\nTOUT EST BON" if not _AVANT else f"\n{len(_AVANT)} ECHEC(S) : {_AVANT}")
raise SystemExit(1 if _AVANT else 0)
