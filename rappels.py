"""Minuteurs et rappels, gardés sur le disque : ils survivent à un redémarrage."""
import json
import threading
from datetime import datetime, timedelta

verrou = threading.Lock()
SCHEMA = {"type": "object", "properties": {
    "action": {"type": "string", "enum": ["ajouter", "lister", "annuler"]},
    "texte": {"type": "string", "description": "Ce qu'il faut rappeler, ou « Minuteur ». Pour annuler : le texte, même approximatif."},
    "minutes": {"type": "number", "description": "Dans combien de minutes (0.5 = 30 secondes)."},
    "quand": {"type": "string", "description": "Ou date et heure locales : 2027-01-31T18:30."}}, "required": ["action"]}


class Rappels:
    def __init__(self, fichier):
        self.fichier = fichier
        self.liste = json.loads(fichier.read_text("utf-8")) if fichier.exists() else []

    def _garder(self, liste):
        self.liste = sorted(liste, key=lambda r: r["quand"])
        self.fichier.write_text(json.dumps(self.liste, ensure_ascii=False, indent=1), "utf-8")

    def commander(self, a):
        with verrou:
            if a["action"] == "lister":
                return self.liste or "Aucun rappel"
            if a["action"] == "annuler":
                mot = a.get("texte", "").lower()
                vises = [r for r in self.liste if mot in r["texte"].lower()]
                if len(vises) != 1:
                    return f"Échec : {len(vises)} rappels correspondent. Rappels : {json.dumps(self.liste, ensure_ascii=False)}"
                self._garder([r for r in self.liste if r is not vises[0]])
                return f"annulé : {vises[0]['texte']}"
            maintenant = datetime.now()
            if a.get("minutes") is not None:
                quand = maintenant + timedelta(minutes=float(a["minutes"]))
            elif a.get("quand"):
                quand = datetime.fromisoformat(a["quand"]).replace(tzinfo=None)
            else:
                return "Échec : donne minutes ou quand"
            if quand <= maintenant:
                return "Échec : cette heure est déjà passée"
            self._garder(self.liste + [{"quand": quand.isoformat(timespec="seconds"), "texte": a.get("texte") or "Minuteur"}])
            return f"rappel prévu le {quand:%d/%m à %H:%M:%S}"

    def echu(self):
        """Retire et rend le premier rappel arrivé à l'heure, sinon None."""
        with verrou:
            if self.liste and datetime.fromisoformat(self.liste[0]["quand"]) <= datetime.now():
                r = self.liste[0]
                self._garder(self.liste[1:])
                return r
