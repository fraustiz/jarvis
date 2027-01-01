"""Enchaîner sans « Jarvis », rappels, journal, arrêt : sans micro ni Claude. uv run python test_suite.py"""
import sys
import tempfile
import time
from pathlib import Path
import numpy as np
import jarvis as j
import rappels
j.log.disabled = True
sys.stdout.reconfigure(encoding="utf-8")

# Rappels
f = Path(tempfile.mkdtemp()) / "r.json"
r = rappels.Rappels(f)
assert r.commander({"action": "ajouter", "minutes": 0.02, "texte": "pâtes"}).startswith("rappel prévu")
assert r.commander({"action": "ajouter", "minutes": 60, "texte": "four"}).startswith("rappel prévu")
assert r.commander({"action": "ajouter", "quand": "2020-01-01T10:00"}).startswith("Échec") and r.commander({"action": "ajouter"}).startswith("Échec")
assert r.echu() is None
time.sleep(1.5)
assert r.echu()["texte"] == "pâtes" and r.echu() is None
assert [x["texte"] for x in rappels.Rappels(f).liste] == ["four"], "perdu après redémarrage"
assert r.commander({"action": "annuler", "texte": "fou"}) == "annulé : four" and not r.liste
assert r.commander({"action": "annuler", "texte": "x"}).startswith("Échec")

# Journal : les commandes, jamais les secrets
assert "Get-Date" in j.detail_journal("PowerShell", {"command": "Get-Date"})
assert "masqué" in j.detail_journal("PowerShell", {"command": "$env:API_KEY"}) and not j.detail_journal("mcp__vault__read_note", {"path": "x"})

v = j.Voix()


def parole(t):
    a = v.synthetiser(t)
    n = int(len(a) * j.HZ / v.synthese.sample_rate)
    return (np.interp(np.linspace(0, len(a) - 1, n), np.arange(len(a)), a) * 32767 * .7).astype(np.int16)


def entendre(sons, suite, niveau=.05):
    """La suite est ouverte dès le premier bloc."""
    vide = np.random.default_rng(0).normal(0, 2, int(j.HZ * 1.2)).astype(np.int16)
    s = np.concatenate([vide] + [x for p in sons for x in ((parole(p) * niveau).astype(np.int16) if isinstance(p, str) else p, vide)])
    ouvertes = [suite] if suite else []
    return list(j.demandes_vocales((s[i:i + 1280] for i in range(0, len(s) - 1279, 1280)), v.rapide.ecrire, v.ecrire, v.reveil, lambda: False,
                                   lambda e: None, suite=lambda: ouvertes.pop() if ouvertes else None))


bruit = lambda s, n: np.clip(np.random.default_rng(s).normal(0, n, j.HZ) * np.hanning(j.HZ), -32768, 32767).astype(np.int16)
for nom, sons, suite, attendu in [
        ("enchaîne", ["Et après-demain, il fera quel temps ?"], (8, False), 1), ("sans suite ouverte", ["Et après-demain, il fera quel temps ?"], None, 0),
        ("oui à une question", ["Oui, vas-y."], (8, True), 1), ("oui sans question", ["Oui."], (8, False), 0),
        ("trop tard", [np.zeros(j.HZ * 5, np.int16), "Et après-demain, il fera quel temps ?"], (4, False), 0),
        ("une seule phrase", ["Et après-demain, il fera quel temps ?", "On mange quoi ce soir ?"], (8, False), 1),
        ("bruits", [bruit(i, n) for i, n in enumerate((20, 80, 300, 1000))], (12, False), 0), ("bruits, question", [bruit(i, n) for i, n in enumerate((20, 80, 300, 1000), 9)], (12, True), 0),
        ("avec Jarvis", ["Jarvis, éteins la lumière du salon."], (8, False), 1)]:
    r = entendre(sons, suite)
    print("ok " if len(r) == attendu else "ÉCHEC", nom, [(type(x).__name__, x) for x in r])
