"""Reconnaître « Jarvis », puis comprendre la phrase.

1. Reveil : petit détecteur (voir apprendre.py), juge la première seconde de chaque phrase (sensible, donc quelques erreurs).
2. Whisper turbo confirme le nom en 0,3 s, puis Whisper large (0,9 s, plus précis) transcrit la phrase.
   Les deux tournent sur la carte graphique, avec les mots des réglages.
"""
import io
import json
import os
import re
import socket
import subprocess
import time
import urllib.request
import uuid
import wave
from pathlib import Path

import numpy as np

ICI = Path(__file__).parent
BLOC, HZ = 1280, 16000
DONNEES = Path(os.environ.get("JARVIS_DONNEES") or Path(os.environ["LOCALAPPDATA"]) / "Jarvis")
DONNEES.mkdir(parents=True, exist_ok=True)
# Whisper imite ce texte : il y apprend le nom, la tournure des phrases et l'orthographe des noms propres.
# Il lui arrive de le recopier quand il entend mal, et Jarvis obéirait : n'y mettre que des questions, jamais un ordre.
VOCABULAIRE = ("Jarvis, quelle heure est-il ? Jarvis, quel temps fait-il ? Jarvis, quel jour sommes-nous ? Jarvis, tu m'entends ? "
               "Spotify, Discord, Steam, YouTube, Chrome, Firefox, Windows, ")


def port_libre():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Reveil:
    def __init__(self, seuil=0.35, modele=None):
        from openwakeword.utils import AudioFeatures
        self.sons, self.seuil = AudioFeatures(inference_framework="onnx"), seuil
        perso = DONNEES / "reveil.npz"  # créé par apprendre.py avec la voix de l'utilisateur
        m = modele or np.load(perso if perso.exists() else ICI / "reveil.npz")
        self.moyenne, self.echelle, self.poids, self.biais = m["moyenne"], m["echelle"], m["poids"], float(m["biais"])
        self.avant, self.apres = int(m["avant"]), int(m["apres"])  # blocs autour du début de la parole

    def empreinte(self, son):
        x = np.zeros((self.avant + self.apres) * BLOC, np.float32)
        x[:min(len(son), len(x))] = son[:len(x)]
        x *= 10000 / max(float(np.abs(x).max()), 1)
        return self.sons._get_embeddings(x.astype(np.int16)).ravel()

    def note(self, son):
        """Probabilité (0 à 1) ; `son` : int16, de `avant` blocs avant le début de la parole à `apres` blocs après."""
        e = self.empreinte(son)
        return float(1 / (1 + np.exp(-(((e - self.moyenne) / self.echelle) @ self.poids + self.biais))))


class Whisper:
    def __init__(self, modele, mots=()):
        self.vocabulaire = VOCABULAIRE + ", ".join(mots)
        self.modele, self.port, self.p = ICI / "whisper" / f"ggml-{modele}-q5_0.bin", port_libre(), None
        self.lancer()

    def lancer(self):
        import win32job
        self.p = subprocess.Popen([str(ICI / "whisper/whisper-server.exe"), "-m", str(self.modele), "-l", "fr", "-nt",
                                   "--host", "127.0.0.1", "--port", str(self.port), "-t", "6"],
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
        # Windows arrête Whisper avec Jarvis, même si Jarvis plante
        self.lien = win32job.CreateJobObject(None, "")
        i = win32job.QueryInformationJobObject(self.lien, win32job.JobObjectExtendedLimitInformation)
        i["BasicLimitInformation"]["LimitFlags"] = win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        win32job.SetInformationJobObject(self.lien, win32job.JobObjectExtendedLimitInformation, i)
        win32job.AssignProcessToJobObject(self.lien, int(self.p._handle))
        for _ in range(120):
            try:
                return self.ecrire(np.zeros(HZ, np.float32))
            except OSError:
                if self.p.poll() is not None:
                    raise RuntimeError("Whisper n'a pas démarré")
                time.sleep(0.25)
        raise RuntimeError("Whisper ne répond pas")

    def ecrire(self, son, vocabulaire=None):
        """son : float32 mono 16 kHz. Renvoie le texte, vide s'il n'y a pas de parole."""
        if self.p.poll() is not None:
            self.lancer()
        fort = float(np.abs(son).max())
        if fort > 1e-6:
            son = son * (0.5 / fort)
        f = io.BytesIO()
        with wave.open(f, "wb") as w:
            w.setparams((1, 2, HZ, 0, "NONE", ""))
            w.writeframes((son * 32767).astype(np.int16).tobytes())
        b, corps = uuid.uuid4().hex, b""
        for k, v in {"response_format": "json", "language": "fr", "prompt": self.vocabulaire if vocabulaire is None else vocabulaire, "temperature": "0", "temperature_inc": "0", "beam_size": "3"}.items():
            corps += f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
        corps += f'--{b}\r\nContent-Disposition: form-data; name="file"; filename="a.wav"\r\n\r\n'.encode() + f.getvalue() + f"\r\n--{b}--\r\n".encode()
        r = urllib.request.Request(f"http://127.0.0.1:{self.port}/inference", corps, {"Content-Type": f"multipart/form-data; boundary={b}"})
        texte = json.load(urllib.request.urlopen(r, timeout=20)).get("text", "")
        texte = re.sub(r"[\[(*][^\])*]*[\])*]", "", texte).strip()  # [Musique], (soupir)…
        return "" if re.fullmatch(r"(?i)\W*|.*(sous-titr|amara\.org|merci d'avoir regardé).*", texte) else texte
