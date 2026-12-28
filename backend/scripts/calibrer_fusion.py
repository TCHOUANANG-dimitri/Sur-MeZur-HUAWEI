"""
Regle et controle la fusion bayesienne (app/services/mesures_silhouette/fusion.py) sur des CORPS VIRTUELS seulement.

    python scripts/calibrer_fusion.py [--ecrire]

Les mannequins 3D Anny gardes a part par entrainer_reseau_mindspore.py : un huitieme sert au reglage, un autre au controle. Le
reseau n'a vu ni les uns ni les autres, et la methode « silhouette » ne les a pas dans sa liste. Ils sont habilles par calcul, avec
les defauts de lecture d'une photo : ceux de l'entrainement, puis des defauts 1,7 fois plus forts, car une vraie photo est plus
difficile qu'une image de synthese.

--ecrire : calibrage.json (marges et choix de la methode « silhouette ») et calibrage_fusion.json. AUCUN chiffre de ces deux
fichiers ne vient d'une personne. Les decalages y sont nuls : sur des corps virtuels il n'y a rien a decaler (essai du 28/12/2026 :
des decalages appris sur un huitieme des corps n'ameliorent pas l'autre). Les marges valent donc pour des corps virtuels, et l'ecart
habituel entre un metre ruban et la meme mesure prise sur un corps 3D n'est pas corrige.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

RACINE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(RACINE), str(RACINE / "scripts")]
from app.services.collecte_protocol import mesures_du_sexe  # noqa: E402
from app.services.mesures_silhouette import estimation as E  # noqa: E402
from app.services.mesures_silhouette import fusion as F  # noqa: E402
from app.services.mesures_silhouette import reseau as R  # noqa: E402

NU_MESURE = 100.0             # les dispersions d'une mesure sont tirees vers celles de toutes les mesures, comme si 100 corps le disaient
PLANCHER = 0.05               # part minimale de l'erreur propre a chaque source
PART_MAX = 0.6                # aucune source ne pese plus
ECART_DISPERSION = (0.7, 1.4) # de combien la dispersion d'un corps peut s'ecarter de l'habituelle
SEUIL_METRE = 3.5             # cm d'erreur moyenne : au-dela, « a confirmer au metre »
PART_MARGE, GAIN_MIN = 0.7, 0.3   # marge de la methode : 7 cas sur 10 ; gain (cm) qu'il faut pour lui preferer taille + poids
PART_FIXE = 0.25              # le melange fixe d'avant, pour comparaison
MELANGE = {"moulant": 1, "ajuste": 2, "ordinaire": 3, "ample": 1}   # habits du reglage, a peu pres comme a l'entrainement
DEFAUTS = (1.0, 1.7)          # force des defauts de photo, au reglage
NOMS = ("taille+poids", "methode", "reseau", "25 %", "fusion")
ORIGINE = "corps virtuels 3D Anny seulement (scripts/calibrer_fusion.py) ; aucun chiffre ne vient d'une personne"


def cles(s: str) -> list[str]:
    cols = {str(c) for c in E.base()[s]["colonnes"]}
    return [k for k in mesures_du_sexe("female" if s == "F" else "male") if F.colonne(k) in cols]


class Groupe:
    """n corps. X : taille, poids ; obs : n x 3 x 11 ; rep : n x 16 ; Y : mesures vraies, n x J, nan si absente."""

    def __init__(self, s, X, obs, rep, dos: bool, Y, caches=None):
        self.s, self.X, self.obs, self.dos, self.Y, self.n = s, np.asarray(X, float), obs, dos, Y, len(X)
        self.b = b = dict(E.base()[s])
        if caches is not None:                                   # mannequins a ne pas comparer a eux-memes
            b["lp"] = np.where(caches, -1e9, b["lp"])
        cols = [str(c) for c in b["colonnes"]]
        self.j = np.array([cols.index(F.colonne(k)) for k in cles(s)])
        self.k = 16 if dos else 8
        self.rep = np.where(np.arange(16) < self.k, rep, 0.0)
        A = np.array([E.G(*x) for x in self.X])
        self.ecart = np.where(np.arange(16) < self.k, self.rep - A @ b["cP"], 0.0)
        self.corp = (A @ b["cY"])[:, self.j]
        # note des corps virtuels d'apres les largeurs, une fois pour toutes ; les reperes s'ajoutent dans `sources`
        self.lw = [np.log(E.poids_mannequins(b, a, o, (1, int(dos), 1), "usual") + 1e-300) for a, o in zip(A, obs)]

    def sources(self, cp):
        """-> valeurs et dispersions n x J x 3 (ordre de fusion.SOURCES), meme calcul que estimation.loi_silhouette."""
        b, k = self.b, self.k
        rY = b["rY"][:, self.j]
        m1, d1 = np.empty_like(self.corp), np.empty_like(self.corp)
        for i in range(self.n):
            lw = self.lw[i] - .5 * (((self.ecart[i, :k] - cp[:k])[None] - b["rP"][:, :k]) ** 2 / E.TOLERANCE_REPERES[:k] ** 2).sum(1)
            w = np.exp(lw - lw.max())
            w /= w.sum()
            e = w @ rY
            m1[i], d1[i] = self.corp[i] + e, np.sqrt(np.clip(w @ (rY - e) ** 2, 0, None))
        m2, d2 = R.predire(self.s, R.entrees(b, self.X, self.obs, self.rep, cp), "numpy")
        d0 = np.broadcast_to(F.dispersion_a_priori(self.s)[self.j], self.corp.shape)
        return np.stack([self.corp, m1, self.corp + m2[:, self.j]], 2), np.stack([d0, d1, d2[:, self.j]], 2)


def regler(M, D, Y, decaler: bool = False) -> dict:
    """Biais et dispersions de chaque source, mesure par mesure. M, D : n x J x 3 ; Y : n x J. -> tableaux J x 3 et J.

    L'erreur d'une source = erreur commune aux trois + erreur propre. La part commune est la covariance entre les erreurs de
    deux sources ; la part propre, ce qui reste. Avec peu de corps, chaque mesure est tiree vers la moyenne des mesures.
    `decaler` : apprend aussi un biais par source (inutile sur des corps virtuels) ; sinon il est nul."""
    r = Y[:, :, None] - M
    n = np.isfinite(Y).sum(0)
    biais = np.nanmedian(r, 0) if decaler else np.zeros(r.shape[1:])
    e = r - biais
    echelle = np.sqrt(np.nanmean(e ** 2, (0, 2)))
    z = np.nan_to_num(np.clip(e / echelle[:, None], -3, 3))      # une valeur fausse ne decide pas des poids
    C = np.einsum("ijk,ijl->jkl", z, z)
    tous = C.sum(0) / n.sum()
    C = (NU_MESURE * tous + C) / (NU_MESURE + n)[:, None, None]
    commune = C[:, ~np.eye(3, dtype=bool)].mean(1)
    propre = np.maximum(np.einsum("jkk->jk", C) - commune[:, None], PLANCHER)
    par = dict(biais=biais, propre=np.sqrt(propre) * echelle[:, None], commune=np.sqrt(np.clip(commune, 0, None)) * echelle,
               typique=np.nanmedian(D, 0))
    # marge honnete : 68 % des cas a 1 ecart-type ET 95 % a 2, constates sur ces corps. Chacun est compare a la dispersion des
    # AUTRES (v sans lui) : sinon une grande erreur gonfle la marge qui la juge...
    y, s, _ = F.combiner(M, D, par, PART_MAX, ECART_DISPERSION)
    q2 = (Y - y) ** 2
    v = np.nanmean(q2, 0)
    q = np.sqrt(q2 / s ** 2 * v * (n - 1) / np.maximum(n * v - q2, 1e-9))
    g = max(np.nanquantile(q, .68), np.nanquantile(q, .95) / 2)
    if decaler:                       # ... puis elargie pour un corps NOUVEAU : le biais, mediane de n corps, est lui-meme incertain
        g = g * np.sqrt((1 + 1.57 / n) / (1 - 1 / n))
    par["propre"], par["commune"] = par["propre"] * np.reshape(g, (-1, 1)), par["commune"] * g
    return par


def moyenne(e: np.ndarray) -> float:
    """Moyenne des erreurs absolues par mesure, puis moyenne des mesures."""
    return float(np.nanmean(np.nanmean(np.abs(e), 0)))


def couverture(e: np.ndarray, marge: np.ndarray) -> tuple[float, float]:
    q = (np.abs(e) / marge)[np.isfinite(e)]
    return float((q <= 1).mean() * 100), float((q <= 2).mean() * 100)


def mannequins(s: str, plis: tuple, habit: str, rng, defauts: float, dos: bool) -> Groupe:
    """Mannequins jamais montres au reseau, habilles par calcul ; `defauts` : force des defauts de photo (1 = entrainement)."""
    import entrainer_reseau_mindspore as T

    d, pli = T.donnees(s)
    te = np.flatnonzero(np.isin(pli, plis))
    obs, rep = T.lectures(d, te, habit, rng, defauts)
    rep = np.c_[rep, d["P"][te, 8:] + rng.normal(0, T.BRUIT_REPERES, (len(te), 8))]
    q = Groupe(s, d["X"][te], obs, rep, dos, None, caches=np.isin(pli, T.CACHES))
    q.Y = q.corp + E.base()[s]["rY"][te][:, q.j]
    return q


def methode(M, Y, noms: list[str]) -> dict:
    """Reglages de la methode « silhouette » : marge, erreur moyenne et choix du calcul, mesure par mesure."""
    mesures = {}
    for j, k in enumerate(noms):
        r = dict(calcul="silhouette", repli="silhouette", decalages={}, marges={}, au_metre={}, erreurs={})
        for i, nom in ((1, "silhouette"), (0, "corpulence")):
            a = np.abs(Y[:, j] - M[:, j, i])
            r["decalages"][nom], r["marges"][nom] = 0.0, round(float(np.quantile(a, PART_MARGE)), 1)
            r["erreurs"][nom] = round(float(a.mean()), 2)
            r["au_metre"][nom] = r["erreurs"][nom] > SEUIL_METRE
        if r["erreurs"]["corpulence"] <= r["erreurs"]["silhouette"] - GAIN_MIN:
            r["calcul"] = "corpulence"
        mesures[k] = r
    return mesures


def regler_sexe(s: str, dos: bool, graine: int = 99) -> tuple[dict, dict, dict]:
    """-> (parametres de la fusion, sa part de calibrage_fusion.json, celle de calibrage.json)."""
    import entrainer_reseau_mindspore as T

    noms, rng, lus = cles(s), np.random.default_rng(graine), []
    for f in DEFAUTS:
        for h, fois in MELANGE.items():
            for _ in range(fois):
                q = mannequins(s, T.CHOIX, h, rng, f, dos)
                lus.append((*q.sources(np.zeros(16)), q.Y))
    M, D, Y = (np.concatenate(x) for x in zip(*lus))
    par = regler(M, D, Y)
    y, _, _ = F.combiner(M, D, par, PART_MAX, ECART_DISPERSION)
    erreur = np.abs(y - Y).mean(0)
    fusion = {k: dict(biais=[round(float(v), 2) for v in par["biais"][j]], propre=[round(float(v), 3) for v in par["propre"][j]],
                      typique=[round(float(v), 3) for v in par["typique"][j]], commune=round(float(par["commune"][j]), 3),
                      au_metre=bool(erreur[j] > SEUIL_METRE)) for j, k in enumerate(noms)}
    return F.tableaux(list(fusion.values())), fusion, {"corps_virtuels": q.n, "cp": [0.0] * 16, "mesures": methode(M, Y, noms)}


def controle(s: str, dos: bool, par: dict, mesures: dict) -> dict:
    """Le huitieme de controle : jamais montre au reseau, a la methode ni au reglage. -> {force des defauts : erreurs moyennes}."""
    import entrainer_reseau_mindspore as T

    noms, part, bilan = cles(s), np.array(list(T.PART.values())), {}
    silhouette = np.array([mesures[k]["calcul"] == "silhouette" for k in noms])
    print(f"\n=== {s}, {3 if dos else 2} photos : erreur moyenne en cm sur les {len(noms)} mesures, corps virtuels de controle")
    print(f"  {'defauts de photo':24s} " + " ".join(f"{k:>12s}" for k in NOMS) + "   fusion moins methode (95 %)      dans la marge, 1 et 2 ecarts-types")
    for nom, f in (("aucun", 0.0), ("comme a l'entrainement", 1.0), ("1,7 fois plus forts", 1.7)):
        rng, E_, dedans, poids = np.random.default_rng(7), [], [], []
        for h in T.PART:
            q = mannequins(s, T.CONTROLE, h, rng, f, dos)
            M, D = q.sources(np.zeros(16))
            y, e, p = F.combiner(M, D, par, PART_MAX, ECART_DISPERSION)
            corp, res, met = M[:, :, 0], M[:, :, 2], np.where(silhouette, M[:, :, 1], M[:, :, 0])
            E_.append([np.abs(v - q.Y) for v in (corp, met, res, (1 - PART_FIXE) * met + PART_FIXE * res, y)])
            dedans.append(couverture(y - q.Y, e))
            poids.append(p.mean((0, 1)))
        A = np.einsum("h,hvnj->vnj", part, np.array(E_))                 # habits ponderes comme a l'entrainement
        d = (A[4] - A[1]).mean(1)
        t = d[np.random.default_rng(0).integers(0, len(d), (4000, len(d)))].mean(1)
        c = part @ np.array(dedans)
        print(f"  {nom:24s} " + " ".join(f"{x:12.2f}" for x in A.mean((1, 2))) + f"   {d.mean():+.2f} [{np.quantile(t, .025):+.2f} ; {np.quantile(t, .975):+.2f}]"
              + f"           {c[0]:.0f} % et {c[1]:.0f} %   poids " + " / ".join(f"{100 * x:.0f}" for x in part @ np.array(poids)))
        bilan[str(f)] = dict(corps=q.n, erreurs=dict(zip(NOMS, A.mean((1, 2)).tolist())), ecart=[float(x) for x in (d.mean(), *np.quantile(t, [.025, .975]))],
                             couverture=c.tolist(), mesures={k: [float(a), float(b)] for k, a, b in zip(noms, A[1].mean(0), A[4].mean(0))})
    print("  par mesure (defauts comme a l'entrainement), methode -> fusion : "
          + " ; ".join(f"{k} {a:.1f} -> {b:.1f}" for k, (a, b) in bilan["1.0"]["mesures"].items()))
    return bilan


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ecrire", action="store_true", help="remplace calibrage.json et calibrage_fusion.json")
    a = ap.parse_args()
    fusion, silhouette = dict(origine=ORIGINE, part_max=PART_MAX, ecart_dispersion=list(ECART_DISPERSION)), dict(origine=ORIGINE)
    for s in "FH":
        fusion[s], silhouette[s] = {}, {}
        for vues in ("2", "3"):
            par, fusion[s][vues], silhouette[s][vues] = regler_sexe(s, vues == "3")
            controle(s, vues == "3", par, silhouette[s][vues]["mesures"])
    if a.ecrire:
        for nom, d in (("calibrage_fusion.json", fusion), ("calibrage.json", silhouette)):
            (E.ICI / nom).write_text(json.dumps(d, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
            print("ecrit :", nom)


if __name__ == "__main__":
    main()
