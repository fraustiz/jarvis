"""Lancement sans console (le pythonw de l'environnement uv ouvre un terminal)."""
import os, runpy, site, sys
ici = os.path.dirname(os.path.abspath(__file__))
os.chdir(ici)
sys.path.insert(0, ici)
site.addsitedir(os.path.join(ici, ".venv", "Lib", "site-packages"))
donnees = os.environ.get("JARVIS_DONNEES") or os.path.join(os.environ["LOCALAPPDATA"], "Jarvis")
os.makedirs(donnees, exist_ok=True)
sys.stdout = sys.stderr = open(os.path.join(donnees, "demarrage.log"), "w", encoding="utf-8", buffering=1)
import faulthandler
faulthandler.enable(sys.stderr)  # note aussi les plantages natifs
runpy.run_path("jarvis.py", run_name="__main__")
