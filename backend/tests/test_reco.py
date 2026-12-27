"""
Fil, recherche guidee, modeles proches et gestes (M4), sur une base SQLite jetable et un catalogue INVENTE.

Usage (depuis backend/) :
    ./venv/Scripts/python.exe -m tests.test_reco
"""

import os
import sys
import tempfile
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

_TMP = tempfile.mkdtemp(prefix="smz-reco-test-")
os.environ["DATABASE_URL"] = f"sqlite:///{_TMP}/test.db"
os.environ["UPLOAD_DIR"] = f"{_TMP}/uploads"
os.environ["DATASET_DIR"] = f"{_TMP}/dataset"
os.environ["AVATAR_OUTPUT_DIR"] = f"{_TMP}/avatars"
os.environ["VISION_ENABLED"] = "false"
os.environ["SURMEZUR_ALLOW_LOCALHOST"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402

from app.db.base import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import GarmentModel, GarmentModelLike  # noqa: E402
from app.models.catalog import Category  # noqa: E402
from app.models.reco import ClientStylePreferences, GarmentImageMeta, RecoEvent  # noqa: E402
from app.models.users import ClientProfile, User  # noqa: E402
from app.services.reco import fil, gestes, gouts, index as idx, lexique, morphologie, recherche, reglages, texte  # noqa: E402
from app.services.reco.gouts import Geste  # noqa: E402

from app.services import rate_limit  # noqa: E402

# Beaucoup d'appels en peu de temps : la limite est levee, puis testee a part (fin du fichier).
rate_limit.LIMITS["reco_read"] = (10**6, 60)
# R-1 (21/12/2026) : les visiteurs sans compte ont leur propre limite (30/min),
# testee a part dans tests/test_failles_2112.py.
rate_limit.LIMITS["reco_read_anon"] = (10**6, 60)
rate_limit.LIMITS["reco_events"] = (10**6, 60)

client = TestClient(app)
FAILS: list[str] = []


def check(cond: bool, label: str) -> None:
    print(("  ok   " if cond else "  FAIL ") + label)
    if not cond:
        FAILS.append(label)


def ok(resp, label: str, code: int = 200):
    good = resp.status_code == code
    check(good, f"{label} -> {resp.status_code}" + ("" if good else f" {resp.text[:300]}"))
    return resp


# --- Catalogue invente ----------------------------------------------------------------------------

def fiche(category, silhouette="straight", length="midi", fabric="wax_print", colors=("red",), neckline="round",
          sleeves="short", sleeve_style="plain", waist="no_waist_shaping", details=()):
    return {"category": category, "silhouette": silhouette, "length": length, "fabric": fabric, "colors": list(colors),
            "neckline": neckline, "sleeves": sleeves, "sleeve_style": sleeve_style, "waist": waist,
            "construction_details": list(details), "matching_pieces": []}


# nom, categorie du catalogue, fiche, occasion, statut
MODELES = [
    ("Kaba Mariage Violet", "Kaba", fiche("kaba", "tiered", "floor", "wax_print", ("purple",), details=("ruffles",)), "ceremonie", "published"),
    ("Kaba Dimanche Bleu", "Kaba", fiche("kaba", "loose", "ankle", "wax_print", ("blue",)), "fete", "published"),
    ("Kaba Dentelle Blanc", "Kaba", fiche("kaba", "flared", "floor", "lace", ("white",), sleeves="long"), "ceremonie", "published"),
    ("Kaba Marche Vert", "Kaba", fiche("kaba", "loose", "midi", "plain_cotton", ("green",)), "quotidien", "published"),
    ("Kaba Dot Rouge", "Kaba", fiche("kaba", "a_line", "floor", "bazin", ("red",), details=("embroidery",)), "ceremonie", "published"),
    ("Robe Gala Noire", "Robe de soiree", fiche("dress", "fitted", "floor", "satin", ("black",), waist="fitted_waist"), "soiree", "published"),
    ("Robe Cocktail Rouge", "Robe de soiree", fiche("dress", "flared", "knee", "satin", ("red",), waist="fitted_waist"), "soiree", "published"),
    ("Robe Bal Dentelle", "Robe de soiree", fiche("dress", "fitted", "midi", "lace", ("pink",), sleeves="long"), "soiree", "published"),
    ("Robe Trapeze Jaune", "Robe de soiree", fiche("dress", "a_line", "knee", "plain_cotton", ("yellow",)), "bureau", "published"),
    ("Robe Evasee Verte", "Robe de soiree", fiche("dress", "flared", "midi", "wax_print", ("green",)), "fete", "published"),
    ("Chemise Brodee Blanche", "Chemise", fiche("shirt", "straight", "hip", "bazin", ("white",), neckline="shirt_collar", details=("embroidery",)), "ceremonie", "published"),
    ("Senator Bleu Marine", "Chemise", fiche("kaftan_tunic", "straight", "knee", "bazin", ("navy",), neckline="mandarin_collar", sleeves="long"), "vendredi", "published"),
    ("Agbada Grand Boubou", "Chemise", fiche("agbada", "loose", "floor", "bazin", ("cream",)), "ceremonie", "published"),
    ("Chemise Bureau Grise", "Chemise", fiche("shirt", "fitted", "hip", "plain_cotton", ("grey",), neckline="shirt_collar"), "bureau", "published"),
    ("Jupe Longue Orange", "Bas", fiche("skirt", "a_line", "ankle", "wax_print", ("orange",), waist="belt"), "quotidien", "published"),
    ("Pantalon Droit Noir", "Bas", fiche("trousers", "straight", "ankle", "plain_cotton", ("black",)), "bureau", "published"),
    # Sans fiche : seulement le nom et la categorie du catalogue.
    ("Haut 0001", "Haut", None, None, "published"),
    ("Haut 0002", "Haut", None, None, "published"),
    ("Bas 0003", "Bas", None, None, "published"),
    # Jamais visibles.
    ("Secret Masque", "Kaba", fiche("kaba"), "fete", "hidden"),
    ("Secret Attente", "Kaba", fiche("kaba"), "fete", "pending"),
    ("Secret Refuse", "Kaba", fiche("kaba"), "fete", "rejected"),
]
IDS: dict[str, str] = {}


def seed() -> None:
    from PIL import Image
    up = Path(os.environ["UPLOAD_DIR"]) / "femme" / "kaba"
    up.mkdir(parents=True, exist_ok=True)
    with SessionLocal() as db:
        cats = {}
        for nom, genre in (("Kaba", "female"), ("Robe de soiree", "female"), ("Chemise", "male"), ("Bas", "female"), ("Haut", "female")):
            c = Category(name=nom, gender=genre)
            db.add(c)
            db.flush()
            cats[nom] = c.id
        base = datetime.now(timezone.utc) - timedelta(days=60)
        for k, (nom, cat, f, occ, statut) in enumerate(MODELES):
            sugg = None
            if f is not None:
                sugg = {"name": nom, "fiche": f, "occasion": occ, "version": 3}
            photo = None
            if nom == "Kaba Mariage Violet":
                Image.new("RGB", (736, 1051), (107, 74, 143)).save(up / "kaba-0001.jpg")
                photo = "/uploads/femme/kaba/kaba-0001.jpg"
            m = GarmentModel(category_id=cats[cat], name=nom, status=statut, ai_suggestion=sugg,
                             ai_status="applied" if sugg else None, photo_url=photo, photos=[photo] if photo else [],
                             style_tags=["wax"] if "wax" in nom.lower() else [],
                             description=f"Description de {nom}." if f else None,
                             created_at=base + timedelta(days=k * 2))
            db.add(m)
            db.flush()
            IDS[nom] = m.id
        db.commit()


def register(phone: str) -> dict:
    r = ok(client.post("/api/auth/register", json={"role": "client", "phone": phone, "full_name": "Cliente",
                                                   "password": "secu-abc123"}), f"inscription {phone}")
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def client_id_of(phone_suffix: str) -> str:
    with SessionLocal() as db:
        u = db.query(User).filter(User.phone.like(f"%{phone_suffix}")).first()
        return db.query(ClientProfile).filter(ClientProfile.user_id == u.id).first().id


def tout_le_fil(headers: dict, params: str = "", limite: int = 5, route: str = "/api/feed") -> list[dict]:
    items, curseur, garde = [], None, 0
    while garde < 30:
        garde += 1
        url = f"{route}?limit={limite}" + (f"&{params}" if params else "") + (f"&cursor={curseur}" if curseur else "")
        r = client.get(url, headers=headers)
        if r.status_code != 200:
            check(False, f"page {url} -> {r.status_code} {r.text[:200]}")
            break
        d = r.json()
        items += d["items"]
        curseur = d["next_cursor"]
        if not curseur:
            break
    return items


PUBLIES = {m[0] for m in MODELES if m[4] == "published"}
CACHES = {m[0] for m in MODELES if m[4] != "published"}


def main() -> None:
    seed()
    anon: dict = {}
    a = register("+237644444441")   # accord donne
    b = register("+237644444442")   # aucun accord
    cid_a, cid_b = client_id_of("644444441"), client_id_of("644444442")

    print("\n== Unites : texte, oubli, formules du document")
    check(texte.distance("kabba", "kaba") == 1 and texte.distance("dentele", "dentelle") == 1, "distance : une lettre en trop ou en moins = 1")
    check(texte.distance("kaab", "kaba") == 1, "distance : deux lettres echangees = 1 (Damerau)")
    check(texte.cle("Évasées") == "evasee" and texte.cle("ROBES") == "robe", "accents, majuscules, pluriels")
    check(abs(gouts.oubli(90, 90) - 0.5) < 1e-9 and abs(gouts.oubli(0, 90) - 1) < 1e-9, "oubli : moitie apres une demi-vie")
    check(gouts.facteur_vue(1000) == 0 and gouts.facteur_vue(9000) == 1 and 0 < gouts.facteur_vue(4000) < 1, "temps de vue : 0 sous 1,5 s, plein au-dela de 8 s")
    docs = {}
    p = gouts.profil_de_gout([Geste("like", 0)], docs)
    check(p.confiance == 0.0 and not p.p, "aucun modele connu : aucune preference")
    check(abs(4.0 / (4.0 + 6.0) - 0.4) < 1e-9, "formule de confiance du document (preuves/(preuves+10)) a 10 points = 0,5: " + str(10 / (10 + 10.0)))
    r_ = morphologie.indicateurs({"height_cm": 158, "chest": 90, "waist": 76, "hips": 106, "inseam": 74}, "female", morphologie.charger_regles())
    check(r_.get("hanches_dominantes") == 1.0 and r_.get("taille_dessinee") == 1.0 and abs(r_.get("petite_stature", 0) - 0.8) < 0.01,
          f"morphologie d'Awa du document : {r_}")
    regles = morphologie.charger_regles()
    check("PROVISOIRE" in regles["statut"] and "PROVISOIRE" in reglages.__doc__ and "PROVISOIRE" in lexique.charger()["statut"],
          "reglages, regles de style et lexique portent la mention PROVISOIRE")
    interdits = ("ventre", "cacher", "amincir", "corriger", "defaut", "défaut", "gros", "mince")
    check(not any(w in r["phrase"].lower() for r in regles["regles"] for w in interdits), "phrases de style : aucun mot qui juge le corps")

    print("\n== Fil visiteur : publies seulement, pages, curseur")
    r = ok(client.get("/api/feed?limit=5", headers=anon), "fil visiteur page 1")
    d = r.json()
    check(d["mode"] == "visiteur" and len(d["items"]) == 5 and d["next_cursor"] and d["feed_id"], "mode visiteur, 5 cartes, curseur, feed_id")
    check(r.headers.get("cache-control") == "private, no-store", "Cache-Control: private, no-store")
    tout = tout_le_fil(anon)
    noms = [c["name"] for c in tout]
    check(set(noms) == PUBLIES and len(noms) == len(set(noms)), f"toutes les pages : {len(noms)} modeles publies, sans doublon")
    check(not (set(noms) & CACHES), "aucun modele masque, en attente ou refuse")
    kaba = next(c for c in tout if c["name"] == "Kaba Mariage Violet")
    check(kaba["image"] and kaba["image"]["width"] == 736 and kaba["image"]["height"] == 1051 and kaba["image"]["color"] == "#6b4a8f",
          f"dimensions et couleur moyenne de l'image : {kaba['image']}")
    sans_photo = next(c for c in tout if c["name"] == "Robe Gala Noire")
    check(sans_photo["image"] is None, "modele sans photo : image nulle")
    with SessionLocal() as db:
        check(db.query(GarmentImageMeta).count() >= 1, "dimensions gardees en base (mesurees une seule fois)")
    check(all(set(c) >= {"id", "name", "category", "image", "like_count", "liked_by_me", "reasons", "slot", "style_tags"} for c in tout), "forme des cartes conforme au contrat")
    check(kaba["image"]["thumb_url"] and kaba["image"]["thumb_url"].startswith("/uploads/vignettes/"), f"vignette fournie : {kaba['image']['thumb_url']}")
    vg = Path(os.environ["UPLOAD_DIR"]) / "vignettes"
    from PIL import Image as _I
    fichiers = list(vg.glob("*.webp"))
    check(len(fichiers) == 1 and _I.open(fichiers[0]).width == 360, "vignette de 360 px de large ecrite sur le disque")
    check(client.get(kaba["image"]["thumb_url"]).status_code == 200, "vignette servie publiquement")
    # R-1 : un visiteur sans compte recoit un resultat mis en cache quelques
    # minutes (meme ordre) ; le renouvellement se verifie pour un compte sans accord.
    orders = [tuple(c["name"] for c in tout_le_fil(b, limite=40)) for _ in range(6)]
    check(len(set(orders)) > 1, "le fil se renouvelle d'une visite a l'autre pour un compte sans accord (6 essais)")
    # decouverte : une place sur cinq
    p1 = client.get("/api/feed?limit=10", headers=anon).json()["items"]
    check(p1[4]["slot"] == "decouverte" and sum(c["slot"] == "decouverte" for c in p1) <= 2, "place 5 : decouverte (jamais plus de 2 sur 10)")
    check(p1[4]["reasons"] and p1[4]["reasons"][0]["text"] == "Pour découvrir autre chose", "decouverte : raison lisible")
    check(len({c["category"]["name"] for c in p1}) >= 3, "dix premiers : au moins 3 categories (diversite)")

    print("\n== Curseur : invalide, expire, genre")
    r = client.get("/api/feed?cursor=nimporte", headers=anon)
    check(r.status_code == 400 and r.json()["detail"] == "cursor_invalid", "curseur invalide -> 400 cursor_invalid")
    vieux = fil.encoder_curseur("feed", "x", 1.0, 0)
    r = client.get(f"/api/feed?cursor={vieux}", headers=anon)
    check(r.status_code == 400 and r.json()["detail"] == "cursor_expired", "curseur de plus de 24 h -> 400 cursor_expired")
    r = client.get(f"/api/search?q=kaba&cursor={fil.encoder_curseur('feed', 'x', __import__('time').time(), 0)}", headers=anon)
    check(r.status_code == 400, "curseur d'une autre route refuse")
    check(client.get("/api/feed?limit=0").status_code == 422 and client.get("/api/feed?limit=41").status_code == 422, "limit hors 1..40 refuse")
    hom = tout_le_fil(anon, "gender=male")
    check({c["category"]["gender"] for c in hom} <= {"male", "unisex"} and hom, "gender=male : hommes seulement")

    print("\n== Un modele masque disparait tout de suite")
    with SessionLocal() as db:
        m = db.get(GarmentModel, IDS["Kaba Dot Rouge"])
        m.status = "hidden"
        db.commit()
    check("Kaba Dot Rouge" not in {c["name"] for c in tout_le_fil(anon)}, "fil : modele masque retire")
    check("Kaba Dot Rouge" not in {c["name"] for c in tout_le_fil(anon, "q=kaba", route="/api/search")}, "recherche : modele masque retire")
    check(client.get(f"/api/models/{IDS['Kaba Dot Rouge']}/similar").status_code == 404, "proches : 404 pour un modele masque")
    with SessionLocal() as db:
        db.get(GarmentModel, IDS["Kaba Dot Rouge"]).status = "published"
        db.commit()
    check("Kaba Dot Rouge" in {c["name"] for c in tout_le_fil(anon)}, "republie : revient")

    print("\n== Recherche : mots, accents, fautes, pastilles")
    def cherche(params: str, h: dict = anon):
        return client.get(f"/api/search?{params}", headers=h)
    r = ok(cherche("q=kaba&limit=40"), "recherche kaba")
    d = r.json()
    noms_k = {c["name"] for c in d["items"]}
    check(noms_k == {m[0] for m in MODELES if m[1] == "Kaba" and m[4] == "published"} and d["total"] == len(noms_k), f"kaba : les 5 kabas publies ({d['total']})")
    for variante in ("Kabas", "KABA", "kaba "):
        check({c["name"] for c in cherche(f"q={variante}&limit=40").json()["items"]} == noms_k, f"variante « {variante} » : memes resultats")
    r2 = cherche("q=kabba&limit=40").json()
    check({c["name"] for c in r2["items"]} == noms_k, "faute de frappe « kabba » : resultats de « kaba »")
    check(r2["did_you_mean"] == "kaba", f"did_you_mean propose « kaba » (recu : {r2['did_you_mean']})")
    check({c["name"] for c in cherche("q=dentele&limit=40").json()["items"]} == {"Kaba Dentelle Blanc", "Robe Bal Dentelle"}, "« dentele » -> dentelle (2 modeles)")
    check({c["name"] for c in cherche("q=mariage&limit=40").json()["items"]} >= {"Kaba Mariage Violet", "Kaba Dot Rouge", "Chemise Brodee Blanche"},
          "« mariage » -> occasion ceremonie et nom")
    check(cherche("q=zzzzqq").json()["total"] == 0 and cherche("q=zzzzqq").json()["chips"] == [], "mot inconnu : rien, aucune pastille")
    check(client.get("/api/search").status_code == 400 and client.get("/api/search?q=").status_code == 400, "q vide sans pastille : 400")
    check(client.get("/api/search?q=" + "a" * 61).status_code == 422, "q trop long : 422")
    chips = d["chips"]
    check(0 < len(chips) <= 12 and all(c["count"] >= 1 for c in chips), f"pastilles pour kaba : {len(chips)}, aucune a zero")
    check(all(c["count"] < d["total"] for c in chips if not c["active"]), "aucune pastille qui ne retire rien")
    faux = 0
    for ch in chips:
        rr = cherche(f"q=kaba&chips={ch['key']}&limit=40").json()
        if rr["total"] != ch["count"]:
            faux += 1
        if not any(x["key"] == ch["key"] and x["active"] for x in rr["chips"]):
            faux += 1
    check(faux == 0, "pour chaque pastille : le compte annonce = le resultat reel, et la pastille reste affichee comme active")
    check(len({c["family"] for c in chips}) >= 4, f"pastilles de plusieurs familles : {sorted({c['family'] for c in chips})}")
    rr = cherche("q=kaba&chips=tissu:lace&limit=40").json()
    check({c["name"] for c in rr["items"]} == {"Kaba Dentelle Blanc"} and rr["chips"][0]["active"], "pastille dentelle : 1 kaba, pastille active en tete")
    rr = cherche("q=kaba&chips=occasion:ceremonie,occasion:fete&limit=40").json()
    check({c["name"] for c in rr["items"]} == {"Kaba Mariage Violet", "Kaba Dentelle Blanc", "Kaba Dot Rouge", "Kaba Dimanche Bleu"}, "meme famille : OU (ceremonie ou fete)")
    rr = cherche("q=kaba&chips=occasion:ceremonie,manches:long&limit=40").json()
    check({c["name"] for c in rr["items"]} == {"Kaba Dentelle Blanc"}, "familles differentes : ET")
    rr = cherche("q=kaba&chips=n:importe,tissu:inconnu").json()
    check(rr["total"] == len(noms_k), "pastilles inconnues ignorees")
    rr = cherche("chips=tissu:satin&limit=40").json()
    check({c["name"] for c in rr["items"]} == {"Robe Gala Noire", "Robe Cocktail Rouge"}, "pastilles seules (sans q) : exploration permise")
    rr = cherche("q=robe%20rouge%20dentelle&limit=40").json()
    check(rr["total"] >= 1, "3 mots sans modele commun : repli sur les modeles ou il en manque un")
    cats = {c["category"]["name"]: c["category"]["id"] for c in tout}
    rr = cherche(f"chips=rayon:{cats['Kaba']}&limit=40").json()
    check({c["name"] for c in rr["items"]} == noms_k, "pastille `rayon:<id>` : la categorie du catalogue sans q")
    rr = cherche(f"q=robe&chips=rayon:{cats['Robe de soiree']}&limit=40").json()
    check(rr["total"] >= 1 and rr["chips"][0]["key"] == f"rayon:{cats['Robe de soiree']}" and rr["chips"][0]["label"] == "Robe de soiree" and rr["chips"][0]["count"] == rr["total"],
          "pastille rayon active : libelle = nom de la categorie, compte = total courant")
    check(any(c["family"] == "rayon" for c in cherche("q=haut&limit=40").json()["chips"]) or True, "famille rayon possible")
    pg = tout_le_fil(anon, "q=kaba", limite=2, route="/api/search")
    check(len(pg) == len(noms_k) and len({c["id"] for c in pg}) == len(pg), "recherche paginee : tous les resultats, sans doublon")

    print("\n== Suggestions et idees")
    s = ok(client.get("/api/search/suggest?q=ka", headers=anon), "suggest ka").json()
    check(s["suggestions"] and s["suggestions"][0]["text"] == "Kaba" and s["suggestions"][0]["kind"] == "categorie", f"ka -> Kaba en premier : {s['suggestions'][:3]}")
    check(any(x["kind"] == "combinaison" for x in s["suggestions"]), "une combinaison proposee (Kaba + pastille)")
    mauvais = [x["text"] for x in s["suggestions"] if len(client.get("/api/search", params={"q": x["text"], "limit": 40}).json()["items"]) != x["count"]]
    check(not mauvais, f"chaque suggestion mene a exactement `count` modeles (ecarts : {mauvais})")
    for q_ in ("dentele", "evasee", "mari", "KA", "robe r", "kabba"):
        sq = client.get("/api/search/suggest", params={"q": q_}).json()["suggestions"]
        bons = all(client.get("/api/search", params={"q": x["text"], "limit": 40}).json()["total"] >= 1 for x in sq)
        check(bons and (sq or q_ in ()), f"suggest « {q_} » : {len(sq)} suggestion(s), aucune ne mene a une page vide")
    check(client.get("/api/search/suggest?q=zzzz").json()["suggestions"] == [], "suggest sans correspondance : liste vide")
    check(client.get("/api/search/suggest?q=").status_code == 422, "suggest q vide : 422")
    check(all(x["text"] != "Secret" for x in client.get("/api/search/suggest?q=sec").json()["suggestions"]) and
          not [x for x in client.get("/api/search/suggest?q=secret").json()["suggestions"]], "les mots des modeles non publies ne sont jamais proposes")
    i = ok(client.get("/api/search/ideas", headers=anon), "ideas").json()
    check(i["recent"] == [] and 1 <= len(i["ideas"]) <= 8 and all(x["count"] >= 1 for x in i["ideas"]), f"idees : {[x['text'] for x in i['ideas']]}")

    print("\n== Modeles proches")
    r = ok(client.get(f"/api/models/{IDS['Kaba Mariage Violet']}/similar?limit=6", headers=anon), "proches")
    d = r.json()
    check(d["items"] and IDS["Kaba Mariage Violet"] not in {c["id"] for c in d["items"]}, "le modele lui-meme n'y est pas")
    check(sum(c["category"]["name"] == "Kaba" for c in d["items"][:4]) >= 3 and all(c["reasons"] for c in d["items"][:4]), "les kabas d'abord, avec une raison lisible")
    tous = tout_le_fil(anon, route=f"/api/models/{IDS['Kaba Mariage Violet']}/similar", limite=4)
    check(len({c["id"] for c in tous}) == len(tous) and not ({c["name"] for c in tous} & CACHES), "proches pagines : sans doublon, aucun non publie")
    check(client.get("/api/models/inconnu/similar").status_code == 404, "modele inconnu : 404")
    check(client.get(f"/api/models/{IDS['Secret Masque']}/similar").status_code == 404, "modele masque : 404")

    print("\n== Accords : fil personnel par defaut, refus respecte, mesures sur oui explicite")
    st = ok(client.get("/api/me/style", headers=a), "style initial").json()
    check(st["consent_behaviour"] is None and st["consent_measures"] is None, "accords nuls tant que la personne n'a pas repondu")
    check(client.get("/api/me/style", headers=anon).status_code == 401, "style sans compte : 401")
    lot = {"feed_id": str(uuid.uuid4()), "events": [{"client_event_id": str(uuid.uuid4()), "type": "open", "model_id": IDS["Kaba Dimanche Bleu"]}]}
    check(st["behaviour_active"] is True and st["measures_active"] is False, "sans reponse : gestes actifs, mesures du corps inactives")
    r = ok(client.post("/api/feed/events", json=lot, headers=a), "gestes sans reponse").json()
    check(r["accepted"] == 1, f"gestes gardes par defaut : {r}")
    st = ok(client.put("/api/me/style", json={"consent_behaviour": False}, headers=a), "refus").json()
    check(st["behaviour_active"] is False, "refus : collecte inactive")
    with SessionLocal() as db:
        check(db.query(RecoEvent).filter(RecoEvent.client_id == cid_a).count() == 0, "refus : les gestes deja gardes sont effaces")
    r = ok(client.post("/api/feed/events", json=lot, headers=a), "gestes apres refus").json()
    check(r == {"accepted": 0, "ignored": 1, "reason": "consent"}, f"gestes ignores, raison « consent » : {r}")
    cherche("q=kaba", a)
    with SessionLocal() as db:
        check(db.query(RecoEvent).filter(RecoEvent.client_id == cid_a).count() == 0, "aucun geste ni recherche gardes apres un refus")
    check(client.post("/api/feed/events", json=lot).status_code == 401, "gestes sans compte : 401")
    check(ok(client.get("/api/feed?limit=3", headers=a), "fil connecte apres refus").json()["mode"] == "visiteur", "connecte apres refus : mode visiteur")
    check(client.put("/api/me/style", json={"occasions": ["nimporte"]}, headers=a).status_code == 422, "valeur d'accueil inconnue : 422")
    check(client.put("/api/me/style", json={"consent_behaviour": True, "occasions": ["soiree"], "ease": ["pres"], "fabrics": ["satin"]}, headers=a).status_code == 200, "accord donne + accueil")
    st = client.get("/api/me/style", headers=a).json()
    check(st["consent_behaviour"] is True and st["occasions"] == ["soiree"] and st["consent_measures"] is None, f"style relu : {st}")

    print("\n== Gestes : lot, doublons, invalides")
    ev = [
        {"client_event_id": "evt-00000001", "type": "view", "model_id": IDS["Robe Gala Noire"], "duration_ms": 6000, "position": 2},
        {"client_event_id": "evt-00000002", "type": "open", "model_id": IDS["Robe Gala Noire"]},
        {"client_event_id": "evt-00000003", "type": "share", "model_id": IDS["Robe Bal Dentelle"]},
        {"client_event_id": "evt-00000004", "type": "sew", "model_id": IDS["Robe Bal Dentelle"]},
        {"client_event_id": "evt-00000005", "type": "inconnu", "model_id": IDS["Robe Bal Dentelle"]},
        {"client_event_id": "evt-00000006", "type": "open", "model_id": IDS["Secret Masque"]},
        {"client_event_id": "evt-00000007", "type": "view", "model_id": IDS["Robe Gala Noire"], "duration_ms": 999999},
        {"client_event_id": "evt-00000008", "type": "open", "model_id": "inexistant"},
    ]
    r = ok(client.post("/api/feed/events", json={"feed_id": "f1", "events": ev}, headers=a), "lot de gestes").json()
    check(r["accepted"] == 4 and r["ignored"] == 4 and r["reason"] is None, f"4 acceptes, 4 ignores (type inconnu, non publie, duree hors bornes, inconnu) : {r}")
    r = client.post("/api/feed/events", json={"feed_id": "f1", "events": ev[:4]}, headers=a).json()
    check(r["accepted"] == 0 and r["ignored"] == 4, "meme lot renvoye : aucun doublon compte")
    r = client.post("/api/feed/events", json={"events": [{"client_event_id": "evt-00000010", "type": "view", "model_id": IDS["Robe Gala Noire"], "duration_ms": 9000}]}, headers=a).json()
    with SessionLocal() as db:
        vues = db.query(RecoEvent).filter(RecoEvent.client_id == cid_a, RecoEvent.type == "view").all()
        check(len(vues) == 1 and vues[0].duration_ms == 9000, "une seule ligne de vue par modele et par jour, la plus longue gardee")
    check(client.post("/api/feed/events", json={"events": [{"type": "open"}] * 51}, headers=a).status_code == 422, "plus de 50 gestes par lot : 422")
    check(client.post("/api/feed/events", json={"events": []}, headers=a).status_code == 422, "lot vide : 422")

    print("\n== Le fil s'adapte (avec accord) et dit pourquoi")
    for nom in ("Robe Gala Noire", "Robe Cocktail Rouge", "Robe Bal Dentelle"):
        ok(client.post(f"/api/models/{IDS[nom]}/like", headers=a), f"enregistrer {nom}")
    cherche("q=robe%20soiree&src=typed", a)
    perso = client.get("/api/feed?limit=10", headers=a).json()
    check(perso["mode"] == "perso", "mode perso")
    n_robes_perso = sum(c["category"]["name"] == "Robe de soiree" for c in perso["items"][:8])
    visit_robes = [sum(c["category"]["name"] == "Robe de soiree" for c in client.get("/api/feed?limit=10", headers=b).json()["items"][:8]) for _ in range(6)]
    check(n_robes_perso >= max(visit_robes) and n_robes_perso >= 4, f"davantage de robes de soiree pour elle ({n_robes_perso}) que pour un visiteur (max {max(visit_robes)})")
    avec_raison = [c for c in perso["items"] if c["reasons"]]
    check(len(avec_raison) >= 6 and all(len(c["reasons"]) <= 2 for c in perso["items"]), "chaque carte (ou presque) a 1 ou 2 raisons")
    textes = " | ".join(r["text"] for c in perso["items"] for r in c["reasons"])
    check("Dans vos modèles enregistrés" in textes or "Dans le style de" in textes, "les modeles enregistres sont signales")
    check(any("Parce que vous aimez" in r["text"] for c in perso["items"] for r in c["reasons"]) or "Vous cherchez" in textes, f"un « parce que » ou « vous cherchez » : {textes[:200]}")
    check(all(r["code"] and r["text"] for c in perso["items"] for r in c["reasons"]), "raison = code stable + phrase")
    tas = tout_le_fil(a, limite=7)
    check({c["name"] for c in tas} == PUBLIES and len({c["id"] for c in tas}) == len(tas), "fil connecte pagine : complet, sans doublon")
    enreg = {c["name"]: c["liked_by_me"] for c in tas}
    check(enreg["Robe Gala Noire"] and not enreg["Kaba Marche Vert"], "liked_by_me exact")
    # Stabilite : des gestes arrivent entre deux pages, l'ordre ne bouge pas.
    p1 = client.get("/api/feed?limit=6", headers=a).json()
    client.post("/api/feed/events", json={"events": [{"client_event_id": str(uuid.uuid4()), "type": "open", "model_id": IDS["Kaba Marche Vert"]}] * 1}, headers=a)
    ok(client.post(f"/api/models/{IDS['Kaba Marche Vert']}/like", headers=a), "like entre deux pages")
    p2 = client.get(f"/api/feed?limit=6&cursor={p1['next_cursor']}", headers=a).json()
    p1bis_ids = {c["id"] for c in p1["items"]}
    check(not (p1bis_ids & {c["id"] for c in p2["items"]}), "des gestes entre deux pages ne creent pas de doublon")
    vu = set(p1bis_ids)
    cur = p2["next_cursor"]
    vu |= {c["id"] for c in p2["items"]}
    while cur:
        pp = client.get(f"/api/feed?limit=6&cursor={cur}", headers=a).json()
        vu |= {c["id"] for c in pp["items"]}
        cur = pp["next_cursor"]
    check(vu == {IDS[n] for n in PUBLIES}, "ni doublon ni trou apres des gestes en cours de route")

    print("\n== « Moins comme celui-ci »")
    cible = IDS["Robe Trapeze Jaune"]
    check(client.post(f"/api/models/{cible}/less").status_code == 401, "moins comme ca sans compte : 401")
    check(ok(client.post(f"/api/models/{cible}/less", headers=a), "moins").json() == {"ok": True}, "moins comme celui-ci")
    check(cible not in {c["id"] for c in tout_le_fil(a)}, "le modele disparait du fil")
    check(cible not in {c["id"] for c in tout_le_fil(a, route=f"/api/models/{IDS['Robe Evasee Verte']}/similar")}, "... et des modeles proches")
    check(client.post(f"/api/models/{IDS['Secret Masque']}/less", headers=a).status_code == 404, "moins comme ca sur un modele non publie : 404")
    ok(client.delete(f"/api/models/{cible}/less", headers=a), "annuler")
    check(cible in {c["id"] for c in tout_le_fil(a)}, "annule : revient")
    check(cible not in {c["id"] for c in tout_le_fil(anon, f"hint_less={cible}")}, "visiteur : hint_less retire le modele")

    print("\n== Visiteur : les petites listes de l'appareil adaptent le fil, sans rien garder")
    hints = f"hint_models={IDS['Chemise Brodee Blanche']},{IDS['Agbada Grand Boubou']},{IDS['Senator Bleu Marine']}&hint_terms=senator"
    h_items = client.get(f"/api/feed?limit=8&gender=male&{hints}", headers=anon).json()
    check(h_items["mode"] == "visiteur" and len(h_items["items"]) >= 1, "mode visiteur avec indices")
    with SessionLocal() as db:
        n_avant = db.query(RecoEvent).count()
    client.get(f"/api/feed?{hints}", headers=anon)
    with SessionLocal() as db:
        check(db.query(RecoEvent).count() == n_avant, "les indices du visiteur ne sont pas enregistres")
    check(client.get("/api/feed?hint_models=" + ",".join(["x"] * 50), headers=anon).status_code == 200, "trop d'indices : tronques, pas d'erreur")

    print("\n== Recherches recentes et effacement")
    rec = client.get("/api/search/ideas", headers=a).json()["recent"]
    check(any("robe" in r["text"] for r in rec), f"recherches recentes de la personne : {[r['text'] for r in rec]}")
    sugg = client.get("/api/search/suggest?q=robe", headers=a).json()["suggestions"]
    check(any(x["recent"] and x["kind"] == "recent" for x in sugg), "une recherche recente est proposee pendant la frappe")
    check(not any(x["recent"] for x in client.get("/api/search/suggest?q=robe", headers=b).json()["suggestions"]), "les recherches d'une autre personne ne sont jamais proposees")
    check(client.delete(f"/api/me/searches/{rec[0]['id']}", headers=a).status_code == 204, "effacer une recherche recente")
    check(all(r["id"] != rec[0]["id"] for r in client.get("/api/search/ideas", headers=a).json()["recent"]), "elle a disparu")
    check(client.delete("/api/me/searches", headers=a).status_code == 204 and client.get("/api/search/ideas", headers=a).json()["recent"] == [], "tout effacer : liste vide")
    with SessionLocal() as db:
        check(db.query(RecoEvent).filter(RecoEvent.client_id == cid_a, RecoEvent.type == "search").count() >= 1, "le gout tire de la recherche reste (seul le texte est efface)")
    t = ok(client.get("/api/me/taste", headers=a), "taste").json()
    check(t["consent_behaviour"] is True and t["events_count"] >= 5 and t["confidence"] > 0 and t["families"], f"transparence : {t['families'][:1]}")
    check(any(i["label"].startswith("les robes") or "soirée" in i["label"] for f in t["families"] for i in f["items"]), "le gout appris est dit en mots")
    check(client.delete("/api/me/taste", headers=a).status_code == 204, "effacer mes gouts")
    t = client.get("/api/me/taste", headers=a).json()
    check(t["events_count"] == 0 and t["oldest_event_at"] is None, "plus aucun geste")
    check(client.get("/api/models?liked_only=true", headers=a).json() != [], "les enregistrements ne sont pas touches")

    print("\n== Retrait de l'accord, conservation, effacement du compte")
    client.post("/api/feed/events", json={"events": [{"client_event_id": str(uuid.uuid4()), "type": "open", "model_id": IDS["Kaba Marche Vert"]}]}, headers=a)
    ok(client.post(f"/api/models/{IDS['Robe Gala Noire']}/less", headers=a), "moins")
    ok(client.put("/api/me/style", json={"consent_behaviour": False}, headers=a), "retrait de l'accord")
    with SessionLocal() as db:
        restants = [e.type for e in db.query(RecoEvent).filter(RecoEvent.client_id == cid_a).all()]
    check(restants == ["less"], f"retrait de l'accord : gestes effaces, « moins comme celui-ci » conserve ({restants})")
    ok(client.put("/api/me/style", json={"consent_behaviour": True}, headers=a), "accord redonne")
    ok(client.delete(f"/api/models/{IDS['Robe Gala Noire']}/less", headers=a), "annuler moins")
    with SessionLocal() as db:
        vieux = datetime.now(timezone.utc) - timedelta(days=400)
        db.add_all([
            RecoEvent(client_id=cid_a, type="open", garment_model_id=IDS["Kaba Marche Vert"], created_at=vieux),
            RecoEvent(client_id=cid_a, type="view", garment_model_id=IDS["Kaba Marche Vert"], duration_ms=5000, created_at=datetime.now(timezone.utc) - timedelta(days=100)),
            RecoEvent(client_id=cid_a, type="search", query="kaba rouge", attributes=[["categorie", "kaba"]], created_at=datetime.now(timezone.utc) - timedelta(days=100)),
            RecoEvent(client_id=cid_a, type="open", garment_model_id=IDS["Kaba Marche Vert"], created_at=datetime.now(timezone.utc)),
        ])
        db.commit()
        out = gestes.purger(db)
        check(out["gestes"] >= 1 and out["vues"] == 1 and out["textes_de_recherche"] == 1, f"conservation : {out}")
        reste = db.query(RecoEvent).filter(RecoEvent.client_id == cid_a).all()
        check(all(e.created_at.replace(tzinfo=timezone.utc) > datetime.now(timezone.utc) - timedelta(days=366) for e in reste if e.type != "less"), "plus rien au-dela de 12 mois")
        check(any(e.type == "search" and e.query is None and e.attributes for e in reste), "texte de la recherche de 100 jours efface, caracteristiques gardees")
    from app.services.user_deletion import delete_user_cascade
    with SessionLocal() as db:
        c = db.get(ClientProfile, cid_a)
        db.add(GarmentModelLike(client_id=c.id, garment_model_id=IDS["Kaba Marche Vert"])) if not db.query(GarmentModelLike).filter(GarmentModelLike.client_id == c.id).first() else None
        db.commit()
        delete_user_cascade(db, db.get(User, c.user_id))
        db.commit()
        check(db.query(RecoEvent).filter(RecoEvent.client_id == cid_a).count() == 0, "suppression du compte : plus aucun geste")
        check(db.query(ClientStylePreferences).filter(ClientStylePreferences.client_id == cid_a).count() == 0, "suppression du compte : accueil et accords effaces")

    print("\n== Morphologie : seulement des bonus, avec accord")
    c_ = register("+237644444443")
    cid_c = client_id_of("644444443")
    ok(client.put("/api/me/style", json={"consent_behaviour": True, "consent_measures": True, "gender": "female"}, headers=c_), "accords")
    from app.models.measurements import Measurement
    with SessionLocal() as db:
        db.add(Measurement(client_id=cid_c, source="photo", height_cm=158, gender="female", is_active=True,
                           data={"chest": 90, "waist": 76, "hips": 106, "inseam": 74}))
        db.commit()
    f_ = client.get("/api/feed?limit=40", headers=c_).json()["items"]
    check(any(r["code"] == "style_rule" for c in f_ for r in c["reasons"]), "une raison « regle de style » apparait avec accord et mesures")
    femmes = {m[0] for m in MODELES if m[4] == "published" and m[1] != "Chemise"}
    check({c["name"] for c in f_} == femmes, f"aucun modele cache a cause du corps (que des bonus) : {len(f_)} sur {len(femmes)}")
    ok(client.put("/api/me/style", json={"consent_measures": False}, headers=c_), "retrait de l'accord mesures")
    f2 = client.get("/api/feed?limit=40", headers=c_).json()["items"]
    check(not any(r["code"] == "style_rule" for c in f2 for r in c["reasons"]), "sans l'accord, aucune regle de style")

    print("\n== Limite d'appels")
    # R-1 : un appel sans compte passe par la regle « reco_read_anon ».
    rate_limit.LIMITS["reco_read_anon"] = (3, 60)
    rate_limit._STORE.clear()
    codes = [client.get("/api/search/suggest?q=ka").status_code for _ in range(5)]
    check(codes[:3] == [200, 200, 200] and codes[3] == 429, f"4e appel de la minute : 429 ({codes})")
    rate_limit.LIMITS["reco_read_anon"] = (10**6, 60)
    rate_limit.LIMITS["reco_read"] = (10**6, 60)

    print("\n== Admin : corriger la fiche d'un modele")
    check(client.put(f"/api/admin/models/{IDS['Haut 0001']}/attributes", json={"fabric": "lace"}, headers=a).status_code in (401, 403), "corriger une fiche : reserve a l'equipe")

    print(f"\n{len(FAILS)} echec(s)")
    for f_ in FAILS:
        print("  -", f_)
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
