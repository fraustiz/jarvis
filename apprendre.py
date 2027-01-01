"""Apprend « Jarvis » dit par toi : uv run python apprendre.py (environ 4 minutes).

Seul le résultat est gardé (reveil.npz, dans le dossier de données) : tes enregistrements restent en mémoire et sont oubliés.
"""
import sys
from collections import deque

import numpy as np
from threadpoolctl import threadpool_limits

import ecoute
from ecoute import BLOC, DONNEES, HZ, ICI

AVANT, APRES = 4, 12  # blocs de 80 ms gardés avant et après le début de la parole

OUI = ["Jarvis", "Jarvis, quelle heure est-il ?", "Jarvis, mets de la musique", "Jarvis, baisse le son", "Jarvis, ouvre Discord",
       "Jarvis, il fait quel temps ?", "Jarvis, mets en pause", "Jarvis, chanson suivante", "Jarvis, lance un minuteur", "Jarvis"]
CONSIGNES = ["Normalement", "Un peu plus loin du micro, ou à voix basse"]
NON = ["J'arrive dans cinq minutes", "J'avais oublié ça", "On mange quoi ce soir ?", "Il est au service informatique", "Je vais voir demain",
       "C'est pas grave, laisse", "Attends, je regarde", "Tu as vu le match hier ?", "J'ai rien compris", "On se retrouve à la gare",
       "Ça marche, à plus tard", "Charles vit à Paris"]


@threadpool_limits.wrap(limits=4)  # avec un fil par cœur, numpy met 18 s au lieu de 0,4 s
def entrainer(x, y, poids=None, force=30.0):
    """Régression logistique (méthode de Newton). x : empreintes, y : 1 pour « Jarvis ». Rend le modèle lu par ecoute.Reveil."""
    x, y = np.asarray(x, np.float64), np.asarray(y, np.float64)
    p = np.ones(len(y)) if poids is None else np.asarray(poids, np.float64)
    p = p * np.where(y == 1, 0.5 / p[y == 1].sum(), 0.5 / p[y == 0].sum()) * len(y)  # autant de poids des deux côtés
    moyenne, echelle = x.mean(0), x.std(0) + 1e-3
    z = np.hstack([(x - moyenne) / echelle, np.ones((len(x), 1))])
    regle, b = np.full(z.shape[1], force), np.zeros(z.shape[1])
    regle[-1] = 1e-6
    for _ in range(25):
        q = 1 / (1 + np.exp(-np.clip(z @ b, -30, 30)))
        pas = np.linalg.solve((z * (p * q * (1 - q))[:, None]).T @ z + np.diag(regle), z.T @ (p * (y - q)) - regle * b)
        b += pas
        if np.abs(pas).max() < 1e-6:
            break
    return {"moyenne": moyenne.astype(np.float32), "echelle": echelle.astype(np.float32), "poids": b[:-1].astype(np.float32),
            "biais": np.float32(b[-1]), "avant": AVANT, "apres": APRES}


def debut_parole(blocs):
    """Coupe autour du début de la parole, comme jarvis.demandes_vocales. None si personne ne parle."""
    from openwakeword.vad import VAD
    vads, avant, son = [(g, VAD()) for g in (4, 20, 80)], deque(maxlen=AVANT), None
    for bloc in blocs:
        actif = any([v.predict(np.clip(bloc * float(g), -32768, 32767).astype(np.int16)) > 0.4 for g, v in vads])
        if son is None and actif:
            son = list(avant)
        avant.append(bloc)
        if son is not None:
            son.append(bloc)
            if len(son) == AVANT + APRES:
                return np.concatenate(son)


def decaler(son, rng):
    """Variantes d'une même prise : léger décalage, et souffle."""
    for d in (-BLOC // 2, 0, BLOC // 2):
        x = np.roll(son, d).astype(np.float32)
        if d > 0:
            x[:d] = x[d]
        elif d < 0:
            x[d:] = x[d - 1]
        yield (x + rng.normal(0, np.abs(x).max() * 0.01, len(x))).astype(np.int16)


def main():
    import sounddevice as sd
    import jarvis
    sys.stdout.reconfigure(encoding="utf-8")
    jarvis.log.disabled = True
    reveil, rng, micro = ecoute.Reveil(), np.random.default_rng(0), jarvis.micro()
    print(f"Micro : {sd.query_devices(micro, 'input')['name']}\nLis chaque phrase à voix haute quand elle s'affiche. Ctrl+C pour arrêter.\n")

    def prise(phrase):
        """Trois essais, puis on passe."""
        for _ in range(3):
            print(f"  → {phrase}", flush=True)
            x = sd.rec(HZ * 3, samplerate=HZ, channels=1, dtype="int16", device=micro)
            sd.wait()
            x = x[:, 0]
            son = debut_parole(x[i:i + BLOC] for i in range(0, len(x) - BLOC + 1, BLOC))
            if son is not None and jarvis.blocs_de_voix(son) >= 4:
                return son
            print("    (je n'ai rien entendu, recommence)")

    input("Appuie sur Entrée pour commencer. ")
    oui, non = [], []
    for c in CONSIGNES:
        print(f"\n{c} :")
        oui += [s for p in OUI if (s := prise(p)) is not None]
    print("\nMaintenant des phrases sans « Jarvis » :")
    non += [s for p in NON if (s := prise(p)) is not None]
    if len(oui) < 10 or len(non) < 6:
        sys.exit("\nTrop peu de prises entendues : vérifie le micro dans les réglages de Windows, puis recommence. Rien n'a été changé.")

    base = np.load(ICI / "base_reveil.npz")
    prises = [(s, 1) for s in oui] + [(s, 0) for s in non]
    empreintes = [[reveil.empreinte(v) for v in decaler(s, rng)] for s, _ in prises]

    def modele(garder):
        x = [base["x"]] + [np.array(empreintes[i]) for i in garder]
        y = [base["y"]] + [np.full(len(empreintes[i]), prises[i][1]) for i in garder]
        p = [np.ones(len(base["y"]))] + [np.full(len(empreintes[i]), 5.0) for i in garder]
        return entrainer(np.concatenate(x), np.concatenate(y), np.concatenate(p))

    print("\nApprentissage…")
    # Jugé sur des prises que le modèle n'a pas apprises : chaque quart à son tour
    justes = {0: 0, 1: 0}
    for k in range(4):
        essai = ecoute.Reveil(modele=modele([i for i in range(len(prises)) if i % 4 != k]))
        for i in range(k, len(prises), 4):
            s, y = prises[i]
            justes[y] += (essai.note(s) > essai.seuil) == bool(y)
    avant = sum(reveil.note(s) > reveil.seuil for s in oui)
    print(f"« Jarvis » reconnu : {justes[1]} sur {len(oui)} (avant : {avant}). Autres phrases écartées : {justes[0]} sur {len(non)}.")
    print("(Les phrases mal écartées ne réveillent pas Jarvis pour autant : Whisper vérifie ensuite le nom.)")
    if justes[1] < avant:
        sys.exit("C'est moins bien qu'avant : je garde l'ancien réglage.")
    np.savez_compressed(DONNEES / "reveil.npz", **modele(range(len(prises))))
    print("Enregistré. Quitte Jarvis (icône près de l'horloge) et relance-le pour l'utiliser.")


if __name__ == "__main__":
    main()
