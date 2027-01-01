"""Fabrique reveil.npz (détecteur de départ, sans aucune vraie voix) et base_reveil.npz (ses exemples, repris par apprendre.py).

uv run python outils/base_reveil.py : environ 10 minutes, avec les voix de synthèse de Supertonic.
"""
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parents[1]))
import ecoute
from apprendre import debut_parole, entrainer
from ecoute import BLOC, HZ, ICI

OUI = ["Jarvis.", "Jarvis ?", "Jarvis !", "Jarvis, quelle heure est-il ?", "Jarvis, mets de la musique.", "Jarvis, baisse le son.", "Jarvis, ouvre Discord.",
       "Jarvis, il fait quel temps ?", "Jarvis, est-ce que tu m'entends ?", "Jarvis, arrête la vidéo.", "Jarvis, lance un minuteur.", "Jarvis, ferme la fenêtre.",
       "Hey Jarvis, tu es là ?", "Hé Jarvis, chanson suivante.", "Dis Jarvis, c'est quand ?", "OK Jarvis, allume la lumière."]
NON = ["J'arrive dans cinq minutes.", "J'avais oublié ça.", "J'avise et je te dis.", "On mange quoi ce soir ?", "Il est au service informatique.", "Je vais voir demain.",
       "C'est pas grave, laisse.", "Attends, je regarde.", "Tu as vu le match hier ?", "J'ai rien compris.", "On se retrouve à la gare.", "Ça marche, à plus tard.",
       "Charles vit à Paris.", "Le jardin est magnifique.", "Service compris.", "J'ai vissé la planche.", "Charlie, viens ici.", "Je reviens tout de suite.", "Bonjour tout le monde.",
       "Claude, regarde le code.", "Oui, d'accord.", "Non mais attends.", "Et du coup, tu fais quoi ?", "La vis est tombée.", "Gervaise habite à côté.", "Arrive un peu plus tôt.",
       "Il y a du vent aujourd'hui.", "Merci beaucoup.", "Je suis en train de jouer.", "Parce que c'est mieux comme ça.", "Mais pourquoi il fait ça ?", "Hier, j'ai dormi tard.",
       "Ouvre la porte.", "Elle a dit que non.", "Trois, quatre, cinq.", "Hey, ça va ?"]
VOIX = [f"{s}{i}" for s in "MF" for i in range(1, 6)]
EXCLUES = ("M5", "F5")  # gardées pour juger le résultat


def main():
    from supertonic import TTS
    synthese = TTS()
    styles = {v: synthese.get_voice_style(voice_name=v) for v in VOIX}
    reveil = ecoute.Reveil(modele={"moyenne": 0, "echelle": 1, "poids": np.zeros(672), "biais": 0, "avant": 4, "apres": 12})

    def dire(t):
        voix, phrase, vitesse, y = t
        a = synthese.synthesize(phrase, voice_style=styles[voix], lang="fr", speed=vitesse)[0].squeeze()
        return voix, a, y

    taches = [(v, p, s, y) for y, phrases in ((1, OUI), (0, NON)) for p in phrases for v in VOIX for s in ((0.9, 1.05, 1.25) if y else (1.05, 1.3))]
    print(len(taches), "phrases")
    x, y, qui = [], [], []
    rng = np.random.default_rng(0)
    with ThreadPoolExecutor(4) as fils:
        for voix, a, vrai in fils.map(dire, taches):
            for hauteur in (0.92, 1.0, 1.08):
                n = int(len(a) * HZ / synthese.sample_rate / hauteur)
                s = np.interp(np.linspace(0, len(a) - 1, n), np.arange(len(a)), a)
                s = s / np.abs(s).max() * rng.choice([300, 2000, 12000])
                s = np.concatenate([np.zeros(HZ), s, np.zeros(HZ * 2)]) + rng.normal(0, rng.choice([1, 3]), n + HZ * 3)
                s = s[rng.integers(0, BLOC):].astype(np.int16)
                if (coupe := debut_parole(s[i:i + BLOC] for i in range(0, len(s) - BLOC + 1, BLOC))) is not None:
                    x.append(reveil.empreinte(coupe)); y.append(vrai); qui.append(voix)
    x, y, qui = np.array(x, np.float32), np.array(y), np.array(qui)
    neuf = np.isin(qui, EXCLUES)
    m = ecoute.Reveil(modele=entrainer(x[~neuf], y[~neuf]))
    p = 1 / (1 + np.exp(-(((x[neuf] - m.moyenne) / m.echelle) @ m.poids + m.biais))) > m.seuil
    print(f"voix jamais entendues : « Jarvis » {p[y[neuf] == 1].mean():.1%}, autres phrases prises pour « Jarvis » {p[y[neuf] == 0].mean():.1%}")
    np.savez_compressed(ICI / "reveil.npz", **entrainer(x, y))
    np.savez_compressed(ICI / "base_reveil.npz", x=x.astype(np.float16), y=y.astype(np.int8))
    print(len(y), "exemples")


if __name__ == "__main__":
    main()
