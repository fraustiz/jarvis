"""Vérifications sans micro ni Claude : uv run python test_jarvis.py"""
import sys
import numpy as np
import jarvis as j
j.log.disabled = True  # ne pas mélanger au vrai journal
sys.stdout.reconfigure(encoding="utf-8")
v = j.Voix()

def parole(t):
    a = v.synthetiser(t)
    sr = v.synthese.sample_rate
    n = int(len(a) * j.HZ / sr)
    return (np.interp(np.linspace(0, len(a) - 1, n), np.arange(len(a)), a) * 32767 * .7).astype(np.int16)

def entendre(*phrases, pause=1.6, niveau=1.0, parle=False):
    vide = (np.random.default_rng(0).normal(0, 2, int(j.HZ * pause))).astype(np.int16)
    s = np.concatenate([vide] + [x for p in phrases for x in ((parole(p) * niveau).astype(np.int16), vide)])
    blocs = (s[i:i + 1280] for i in range(0, len(s) - 1279, 1280))
    return [x for x in j.demandes_vocales(blocs, v.rapide.ecrire, v.ecrire, v.reveil, lambda: False, lambda e: None, lambda: parle)]

for cas, attendu in [(["Jarvis, éteins la lumière du salon."], 1), (["Jarvis.", "Quelle heure est-il ?"], 1),
                     (["Hey Jarvis, mets le volume à trente."], 1), (["On mange quoi ce soir ?", "Je ne sais pas trop."], 0),
                     (["J'ai demandé à Jarvis de regarder l'heure."], 0), (["Claude, regarde le code."], 0), (["Bonjour tout le monde.", "Jarvis, lance Spotify."], 1)]:
    for niveau in (1.0, 0.02, 0.005):  # 0.02 : voix normale dans un micro peu sensible, 0.005 : voix basse
        r = entendre(*cas, niveau=niveau)
        print("ok " if len(r) == attendu else "ÉCHEC", niveau, cas, "->", r)

for cas, attendu in [(["Stop."], 1), (["Arrête."], 1), (["Jarvis, stop."], 1), (["Je pense que c'est trop tard."], 0)]:
    r = entendre(*cas, niveau=0.02, parle=True)
    print("ok " if len(r) == attendu else "ÉCHEC", "pendant qu'il parle", cas, "->", r)
assert not entendre("Stop.", niveau=0.02), "« stop » ne doit compter que pendant qu'il parle"
v.dire("Une très longue réponse que personne ne veut entendre jusqu'au bout.")
v.taire()
import time; time.sleep(2.5)
assert not v.parle, "la voix ne s'est pas arrêtée"
assert j.appli_systeme("Invite de commandes") == "cmd.exe"
assert j.trouver_appli("spotify"), "Spotify introuvable"
assert j.ouvrir(r"C:\Temp\inconnu.exe").startswith("Échec")
print("applis :", len(j.applis()), "; spotify =", j.trouver_appli("spotify"))
