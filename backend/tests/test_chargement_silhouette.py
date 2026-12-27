"""Deux analyses au demarrage : la seconde attend la fin du chargement du modele de silhouette au lieu de s'en passer.

    ./venv/Scripts/python.exe -m tests.test_chargement_silhouette      (faux modele, moins d'une seconde)
"""
import sys
import threading
import time
import types

import torch  # noqa: F401 — charge avant, pour ne chronometrer que le faux modele

from app.services.vision import silhouette as S

charges = []


class FauxModele:
    def to(self, _):
        return self

    def eval(self):
        return self


def charger(checkpoint):
    charges.append(checkpoint)
    time.sleep(0.4)
    return FauxModele()


faux = types.ModuleType("mobile_sam")
faux.SamPredictor = lambda sam: ("predicteur", sam)
faux.sam_model_registry = {"vit_t": charger}
sys.modules["mobile_sam"] = faux
S.is_available = lambda: True
S.settings.sam_backend = "mobile_sam"

recu = {}
premiere = threading.Thread(target=lambda: recu.__setitem__("premiere", S._get_predictor()))
premiere.start()
time.sleep(0.1)                                   # le chargement est en cours
recu["seconde"] = S._get_predictor()
premiere.join()
ok = recu["seconde"] is not None and recu["seconde"] is recu["premiere"] and len(charges) == 1
print("  ok   la seconde analyse attend le modele, charge une seule fois" if ok else f"  FAIL {recu}, {len(charges)} chargement(s)")
raise SystemExit(0 if ok else 1)
