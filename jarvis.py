"""Jarvis : assistant vocal local. Voix en local, réflexion par Claude Code."""
import asyncio, ctypes, difflib, json, logging, os, queue, re, shutil, subprocess, sys, threading, time, winsound
import tkinter as tk
from pathlib import Path

import numpy as np
import sounddevice as sd
from claude_agent_sdk import (AssistantMessage, ClaudeAgentOptions, ClaudeSDKClient, HookMatcher,
                              ResultMessage, TextBlock, create_sdk_mcp_server, tool)

import ecoute
import fenetres
import rappels
import spotify
from autorisations import SENSIBLE, a_confirmer, confiance

ICI = Path(__file__).parent
DONNEES = ecoute.DONNEES
REGLAGES = DONNEES / "reglages.json"
TOUJOURS = DONNEES / "toujours.json"  # actions exactes à ne plus confirmer
HZ = 16000


def _sans_console(self, *a, _init=subprocess.Popen.__init__, **k):
    k["creationflags"] = k.get("creationflags", 0) | subprocess.CREATE_NO_WINDOW
    _init(self, *a, **k)


subprocess.Popen.__init__ = _sans_console  # sinon Claude Code, lancé par le SDK, ouvre un terminal visible
logging.basicConfig(filename=DONNEES / "jarvis.log", level=logging.WARNING, encoding="utf-8",
                    format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("jarvis")
log.setLevel(logging.INFO)

# nom : prénom de l'utilisateur ; micro : une partie de son nom, vide = celui de Windows ; mots : noms propres que Whisper doit connaître ;
# whisper_leger : un seul petit modèle, moins précis mais bien plus léger
reglages = {"nom": "", "voix": False, "mot_de_reveil": True, "modele": "sonnet", "micro": "", "timbre": "M1", "sons": True,
            "mots": [], "whisper_leger": False, "suite": True}
if REGLAGES.exists():
    reglages.update(json.loads(REGLAGES.read_text("utf-8-sig")))


def enregistrer():
    REGLAGES.write_text(json.dumps(reglages, ensure_ascii=False, indent=1), "utf-8")


def consigne():
    """Consigne commune, puis perso.md : ce que l'utilisateur veut que Jarvis sache."""
    perso = DONNEES / "perso.md"
    return ((ICI / "consigne.md").read_text("utf-8").replace("{nom}", reglages["nom"] or "l'utilisateur")
            .replace("{ecrans}", ", ".join(f"{e['nom']} : {e['id']}" for e in fenetres.ecrans()))
            + ("\n" + perso.read_text("utf-8-sig") if perso.exists() else ""))


def serveurs_perso():
    """Serveurs MCP ajoutés par l'utilisateur (mcp.json). Sans « confiance », chaque action demande son accord."""
    f = DONNEES / "mcp.json"
    serveurs = json.loads(f.read_text("utf-8-sig")) if f.exists() else {}
    confiance.clear()
    confiance.update(n for n, s in serveurs.items() if s.pop("confiance", False))
    return serveurs


# --- Actions directes sur le PC ---------------------------------------------------------------

_applis = {}


def applis():
    if not _applis:
        r = subprocess.run(["powershell", "-NoProfile", "-Command",
                            "[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-StartApps | ConvertTo-Json"],
                           capture_output=True, text=True, encoding="utf-8")
        _applis.update({a["Name"].lower(): a["AppID"] for a in json.loads(r.stdout)})
    return _applis


def trouver_appli(nom):
    nom, noms = nom.lower().strip(), applis()
    if nom in noms:
        return nom
    debut = sorted((n for n in noms if n.startswith(nom)), key=len)
    return (debut or difflib.get_close_matches(nom, noms, 1, 0.75) or [None])[0]


# Noms français ou courts, pour un Windows en anglais
SYSTEME = {"cmd.exe": "cmd|invite de commandes?|l'invite de commandes?|command prompt|console",
           "wt.exe": "terminal|le terminal|windows terminal", "powershell.exe": "powershell|windows powershell",
           "taskmgr.exe": "gestionnaire des tâches|le gestionnaire des tâches|task manager",
           "calc.exe": "calculatrice|la calculatrice|calculator|calc", "notepad.exe": "bloc-notes|le bloc-notes|bloc notes|notepad",
           "explorer.exe": "explorateur|l'explorateur|explorateur de fichiers|l'explorateur de fichiers|explorer|mes fichiers",
           "ms-settings:": "paramètres|les paramètres|réglages|les réglages|settings", "mspaint.exe": "paint",
           "control.exe": "panneau de configuration|le panneau de configuration"}


def appli_systeme(nom):
    nom = re.sub(r"\.exe$", "", nom.lower().strip())
    return next((exe for exe, noms in SYSTEME.items() if re.fullmatch(noms, nom)), None)


def ouvrir(cible):
    if cible.lower().strip() == "spotify":
        threading.Thread(target=spotify.lancer, daemon=True).start()
        return "Spotify lancé"
    if exe := appli_systeme(cible):
        os.startfile(exe)
        return f"{cible} lancé"
    if re.match(r"(https?://|spotify:)", cible):
        os.startfile(cible)
        return f"{cible} ouvert"
    if Path(cible).is_absolute() and Path(cible).is_dir():
        os.startfile(cible)
        return f"dossier {cible} ouvert"
    nom = trouver_appli(cible)
    if not nom:
        return f"Échec : aucune application nommée « {cible} » dans le menu Démarrer."
    subprocess.Popen(["explorer.exe", "shell:AppsFolder\\" + applis()[nom]])
    return f"{nom} lancé"


TOUCHES = {"lecture_pause": 0xB3, "suivant": 0xB0, "precedent": 0xB1, "muet": 0xAD}


def media(action):
    ctypes.windll.user32.keybd_event(TOUCHES[action], 0, 0, 0)
    ctypes.windll.user32.keybd_event(TOUCHES[action], 0, 2, 0)
    return "fait"


def volume(niveau):
    import comtypes
    from pycaw.pycaw import AudioUtilities
    comtypes.CoInitialize()
    niveau = max(0, min(100, int(niveau)))
    AudioUtilities.GetSpeakers().EndpointVolume.SetMasterVolumeLevelScalar(niveau / 100, None)
    return f"volume à {niveau} %"


def raccourci(texte):
    """Ordres simples traités sans Claude. Renvoie la réponse, ou None."""
    t = re.sub(r"[.,!?]", "", texte.lower()).strip()
    if re.fullmatch(r"(mets |met )?(la )?(pause|lecture)( la musique)?|(coupe|reprends|arrête) la musique", t):
        media("lecture_pause")
        return "C'est fait."
    if re.fullmatch(r"(musique|chanson|morceau|titre) suivante?|(passe à la )?(chanson|musique) suivante|suivant", t):
        media("suivant")
        return "Suivant."
    if m := re.fullmatch(r"(?:mets |met )?(?:le )?(?:volume|son) à (\d{1,3})(?: ?%| pour cent)?", t):
        return volume(m[1]).capitalize() + "."
    if (m := re.fullmatch(r"(?:ouvre|lance|démarre) (?:moi )?([\w .+'-]{2,40})", t)) and " et " not in t:
        if appli_systeme(m[1]) or m[1] in applis():
            ouvrir(m[1])
            return f"J'ouvre {m[1]}."
    return None


def en_outil(fonction, cle):
    async def appel(args):
        try:
            r = await asyncio.to_thread(fonction, args[cle])
        except Exception as e:
            r = f"Échec : {e}"
        return {"content": [{"type": "text", "text": r}]}
    return appel


async def commander_spotify(args):
    try:
        r = await asyncio.to_thread(spotify.commander, args)
    except (OSError, StopIteration) as e:
        r = f"Échec : Spotify ne répond pas ({e})."
    except Exception as e:
        log.exception("Spotify")
        r = f"Échec : {e}"
    return {"content": [{"type": "text", "text": r if isinstance(r, str) else json.dumps(r, ensure_ascii=False)}]}


async def commander_fenetres(args):
    try:
        r = await asyncio.to_thread(fenetres.commander, args)
    except Exception as e:
        log.exception("Fenêtres")
        r = f"Échec : {e}"
    return {"content": [{"type": "text", "text": r if isinstance(r, str) else json.dumps(r, ensure_ascii=False)}]}


RAPPELS = rappels.Rappels(DONNEES / "rappels.json")


async def commander_rappels(args):
    try:
        r = await asyncio.to_thread(RAPPELS.commander, args)
    except Exception as e:
        log.exception("Rappels")
        r = f"Échec : {e}"
    return {"content": [{"type": "text", "text": r if isinstance(r, str) else json.dumps(r, ensure_ascii=False)}]}


OUTILS_PC = create_sdk_mcp_server("pc", tools=[
    tool("ouvrir", "Ouvre une application du menu Démarrer (par son nom), une URL http(s), une URI spotify: "
         "ou un dossier (chemin absolu).", {"cible": str})(en_outil(ouvrir, "cible")),
    tool("spotify", "Télécommande complète de Spotify : lecture, recherche, file, volume, titres aimés, playlists, appareils.",
         spotify.SCHEMA)(commander_spotify),
    tool("fenetres", "Fenêtres et souris : lister, mettre devant, déplacer, partager l'écran, réduire, agrandir, fermer ; défiler ; "
         "cliquer LÀ OÙ SE TROUVE déjà la souris. Pour cliquer sur un élément précis : outils ecran.", fenetres.SCHEMA)(commander_fenetres),
    tool("rappels", "Minuteurs et rappels : ajouter, lister, annuler. Jarvis sonne et affiche le texte à l'heure dite.",
         rappels.SCHEMA)(commander_rappels),
    tool("media", "Commande la lecture en cours.",
         {"type": "object", "properties": {"action": {"type": "string", "enum": list(TOUCHES)}},
          "required": ["action"]})(en_outil(media, "action")),
    tool("volume", "Règle le volume général de Windows, de 0 à 100. Pour la musique, préfère spotify.", {"niveau": int})(en_outil(volume, "niveau")),
])


toujours = set(json.loads(TOUJOURS.read_text("utf-8"))) if TOUJOURS.exists() else set()


# --- Autorisations ----------------------------------------------------------------------------



# --- Cerveau ----------------------------------------------------------------------------------

DESKDIVE = Path(os.environ["LOCALAPPDATA"]) / "DeskDive/bin/deskdive.exe"  # facultatif : voir l'écran et cliquer
ESPACE = DONNEES / "espace"  # dossier de travail de Claude
ESPACE.mkdir(exist_ok=True)


def claude():
    # Installeur d'Anthropic, puis winget : le PATH d'une session ouverte avant l'installation ne les contient pas
    for trouve in (Path.home() / ".local/bin/claude.exe", shutil.which("claude.exe"),
                   Path(os.environ["LOCALAPPDATA"]) / "Microsoft/WinGet/Links/claude.exe"):
        if trouve and Path(trouve).exists():
            return trouve
    raise RuntimeError("Claude Code est introuvable. Installe-le, puis connecte-toi avec la commande « claude ».")


def refus(raison):
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": raison}}


def detail_journal(nom, args):
    """Ce que Jarvis a fait sur le PC, pour pouvoir le relire. Rien qui ressemble à un secret, rien du coffre ni de l'écran."""
    if not nom.startswith("mcp__pc__") and nom not in ("PowerShell", "Write", "Edit"):
        return ""
    t = args.get("command") or args.get("file_path") or json.dumps(args, ensure_ascii=False)
    return " : (détail masqué)" if SENSIBLE.search(t) else " : " + re.sub(r"\s+", " ", t)[:300]


class Cerveau:
    """Une session Claude Code gardée ouverte, dans son propre thread asyncio."""

    def __init__(self, confirmer, dire):
        self.confirmer, self.dire = confirmer, dire
        self.client, self.confirmation, self.arrete = None, False, False
        self.boucle = asyncio.new_event_loop()
        threading.Thread(target=self.boucle.run_forever, daemon=True).start()

    def lancer(self, coroutine):
        return asyncio.run_coroutine_threadsafe(coroutine, self.boucle)

    async def garde(self, entree, _id, _ctx):
        nom, args = entree["tool_name"], entree["tool_input"]
        if self.arrete:
            return refus("Arrêt d'urgence : n'essaie rien d'autre.")
        raison = await asyncio.to_thread(a_confirmer, nom, args)
        ok = not (nom.startswith("mcp__ecran__") and self.confirmation)  # l'IA ne clique pas pendant une question
        if raison and raison not in toujours:
            self.confirmation = True
            try:
                ok = await asyncio.to_thread(self.confirmer, raison)
            finally:
                self.confirmation = False
            if ok == "toujours":
                toujours.add(raison)
                TOUJOURS.write_text(json.dumps(sorted(toujours), ensure_ascii=False, indent=1), "utf-8")
        ok = ok and not self.arrete  # arrêt d'urgence pendant la question
        log.info("%s %s%s", "ok" if ok else "REFUS", nom, detail_journal(nom, args))
        return refus("Refusé par l'utilisateur.") if not ok else {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "allow"}}

    async def connecter(self):
        if self.client:
            await self.client.disconnect()
            self.client = None
        serveurs = {"pc": OUTILS_PC, **serveurs_perso()}
        if DESKDIVE.exists():
            serveurs["ecran"] = {"command": str(DESKDIVE), "args": ["mcp", "--hud-style", "tray-only"]}
        client = ClaudeSDKClient(ClaudeAgentOptions(
            cli_path=claude(), cwd=ESPACE, model=reglages["modele"], effort="low",
            system_prompt=consigne(), setting_sources=[], strict_mcp_config=True,
            max_buffer_size=50_000_000,  # une capture des trois écrans dépasse la limite par défaut (1 Mo)
            tools=["Read", "Glob", "Grep", "Write", "Edit", "PowerShell", "WebSearch", "WebFetch", "ToolSearch"],
            mcp_servers=serveurs,
            hooks={"PreToolUse": [HookMatcher(hooks=[self.garde], timeout=120)]}))
        await client.connect()
        self.client = client
        await self.ecran(False)

    async def demander(self, texte):
        if not self.client:
            await self.connecter()
        self.arrete = False
        await self.ecran(True)
        try:
            return await self._demander(texte)
        finally:
            await self.ecran(False)

    async def ecran(self, actif):
        """DeskDive ne tourne que pendant une demande : sinon il surveille la souris et affiche « Physical input paused automation »."""
        if DESKDIVE.exists() and self.client:
            try:
                await self.client.toggle_mcp_server("ecran", actif)
            except Exception:
                log.exception("DeskDive")

    async def _demander(self, texte):
        await self.client.query(f"[{time.strftime('%d/%m/%Y %H:%M')}] {'(suite) ' if isinstance(texte, Suite) else ''}{texte}")
        repondu = False
        async for m in self.client.receive_response():
            if isinstance(m, AssistantMessage):
                for bloc in m.content:
                    if isinstance(bloc, TextBlock) and re.search(r"\w", t := re.sub(r"\bRIEN\b\W*$", "", bloc.text).strip()):
                        self.dire(t)
                        repondu = True
            elif isinstance(m, ResultMessage) and m.is_error:
                log.error("Claude : %s", m.result)
                self.dire("Claude a renvoyé une erreur, le détail est dans le journal.")
                repondu = True
        return repondu

    def urgence(self):
        """Interrompt Claude et refuse ses actions suivantes ; s'il ne s'arrête pas, ferme sa session."""
        self.arrete = True
        self.interrompre()

    def interrompre(self):
        if self.client:
            self.lancer(self.client.interrupt())


# --- Voix -------------------------------------------------------------------------------------

def signal_sonore(nom):
    """« ecoute » quand Jarvis se déclenche, « fini » quand il a terminé."""
    if reglages["sons"]:
        try:
            winsound.PlaySound(str(ICI / "sons" / f"{nom}.wav"), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
        except RuntimeError:
            log.exception("Son")


def micro():
    """Numéro du micro choisi, ou None (micro par défaut de Windows) s'il est débranché."""
    for i, d in enumerate(sd.query_devices()):
        if reglages["micro"] and d["hostapi"] == 0 and d["max_input_channels"] and reglages["micro"] in d["name"]:
            return i
    if reglages["micro"]:
        log.warning("Micro %s introuvable, micro par défaut utilisé", reglages["micro"])


TIMBRES = {f"{s}{i}": f"{n} {i}" for s, n in (("M", "Homme"), ("F", "Femme")) for i in range(1, 6)}


class Voix:
    def __init__(self):
        self.synthese = None  # chargée seulement si la voix est activée
        self.rapide = ecoute.Whisper("large-v3-turbo", reglages["mots"])
        self.precis = self.rapide if reglages["whisper_leger"] else ecoute.Whisper("large-v3", reglages["mots"])
        self.reveil = ecoute.Reveil()
        self.file, self.parle, self.tour = queue.Queue(), False, 0
        threading.Thread(target=self._lire, daemon=True).start()

    def ecrire(self, son):
        return self.precis.ecrire(son)

    def synthetiser(self, texte):
        if not self.synthese:
            from supertonic import TTS
            self.synthese = TTS()
        style = self.synthese.get_voice_style(voice_name=reglages["timbre"])
        return self.synthese.synthesize(texte, voice_style=style, lang="fr")[0].squeeze()

    def dire(self, texte):
        for phrase in re.split(r"(?<=[.!?…])\s+", re.sub(r"[*_`#]", "", texte)):
            self.file.put((self.tour, phrase))

    def taire(self):
        self.tour += 1  # les phrases des tours précédents ne seront pas lues
        while not self.file.empty():
            self.file.get_nowait()

    def _lire(self):
        while True:
            tour, texte = self.file.get()
            if tour != self.tour:
                continue
            self.parle = True
            try:
                son = self.synthetiser(texte).astype(np.float32).reshape(-1, 1)
                # Seul ce fil touche à la sortie audio : l'arrêter d'ailleurs fait planter PortAudio
                with sd.OutputStream(samplerate=self.synthese.sample_rate, channels=1, dtype="float32") as sortie:
                    for i in range(0, len(son), 2048):
                        if tour != self.tour:
                            sortie.abort()
                            break
                        sortie.write(son[i:i + 2048])
            except Exception:
                log.exception("Lecture audio")
            self.parle = False


NOM = re.compile(r"^\W*(?:(?:hey|hé|eh|et|a|ah|ok|dis|salut|bonjour)\W+)?(?:hei|hé|a)?(?:d?j['’]?[aeoáó]r?vis+e?|jarvi|j[aá]r?\s?vice|charvis|harvis)\b\W*", re.I)


STOP = re.compile(r"\W*(?:(?:ok|non|bon)\W+)?(?:stop|arr[êe]te|tais[- ]toi|chut|c'est bon|annule|laisse tomber)(?:\W+(?:stop|arr[êe]te|merci))*\W*", re.I)


# Ce que Whisper invente quand il n'entend que du bruit
BRUIT = re.compile(r"\W*(merci( beaucoup)?|au revoir|à bientôt|bonne (journée|soirée|nuit)|oui|euh|hum|ah|oh|you|thank you|bye)\W*", re.I)


# « Jarvis » tel que Whisper l'écrit sans connaître le nom : Jervis, Gervis, j'avise, já vi…
NOM_BRUT = re.compile(r"(?:j|g|ch)\W?\w{0,4}\W?v", re.I)


def blocs_de_voix(son):
    """Nombre de blocs de 80 ms où l'on parle vraiment, l'extrait étant remis à un niveau normal.

    Dans le silence, le souffle du micro amplifié trompe le détecteur de réveil, et Whisper invente des mots.
    « Jarvis » en donne au moins 5 (souvent 7 ou plus), un bruit de 0 à 4.
    """
    from openwakeword.vad import VAD
    x = son.astype(np.float32) - son.mean()
    x = (x * 12000 / max(1.0, float(np.abs(x).max()))).astype(np.int16)
    vad = VAD()
    return sum(vad.predict(x[i:i + 1280]) > 0.5 for i in range(0, len(x) - 1279, 1280))


class Suite(str):
    """Phrase dite sans « Jarvis », juste après une réponse."""


COURT = re.compile(r"\W*(oui|ouais|non|ok|d'accord|vas-y|si)\b.{0,25}", re.I)  # réponses courtes à une question de Jarvis


def demandes_vocales(blocs, verifier, ecrire, reveil, ignorer, signal, parle=lambda: False, suite=lambda: None):
    """Découpe le micro en phrases et rend le texte de celles qui commencent par « Jarvis ».

    Le détecteur juge le début de chaque phrase, Whisper confirme : tant qu'il n'a pas confirmé, rien ne s'affiche.
    Tout se passe en local, les autres phrases sont oubliées. « Jarvis » seul ouvre l'écoute pour la phrase suivante.
    Pendant que Jarvis parle, « stop » suffit.
    `suite` rend (secondes, question) une fois après chaque réponse : pendant ce temps, pas besoin de redire « Jarvis ».
    """
    from collections import deque
    from openwakeword.vad import VAD
    # La voix arrive parfois très faiblement : trois niveaux d'écoute, sans réglage qu'un clic de clavier fausserait
    vads, avant, son = [(g, VAD()) for g in (4, 20, 80)], deque(maxlen=reveil.avant), []
    silence, reconnu, note, attente, pendant = 9, None, 0, 0, False
    libre, question, en_suite = 0, False, False

    def lire(ecrire=ecrire):
        return ecrire(np.concatenate(son).astype(np.float32) / 32768)

    for bloc in blocs:  # 80 ms chacun
        if ignorer():
            son, reconnu, attente, libre = [], None, 0, 0
            continue
        if ouverte := suite():
            libre, question = int(ouverte[0] * 12.5), ouverte[1]
        elif libre and not son:
            libre -= 1
        actif = any(v.predict(np.clip(bloc * float(g), -32768, 32767).astype(np.int16)) > 0.4 for g, v in vads)
        if actif and (not son or (silence >= 3 and not reconnu and not en_suite)):  # début de phrase, ou reprise après une courte pause
            son, reconnu, note, pendant = list(avant), True if attente else None, 0, parle()
            en_suite = bool(libre) and not attente
        elif not son and attente:
            attente -= 1
            if not attente:
                signal(False)
        silence = 0 if actif else silence + 1
        avant.append(bloc)
        if not son:
            continue
        son.append(bloc)
        fini = silence >= 10 or len(son) > 250  # 0,8 s de silence, 20 s maximum
        if reconnu is None and (fini or len(son) == reveil.avant + reveil.apres):
            note = note or reveil.note(np.concatenate(son))
            voises = blocs_de_voix(np.concatenate(son)) if note > reveil.seuil or pendant else 0
            vrai = voises >= 5 or pendant  # « stop » est trop court pour ce filtre, et sans danger
            if vrai:
                debut = lire(ecrire if fini else verifier)  # le petit modèle a un doute : le grand tranche à la fin
                # Whisper recopie parfois son vocabulaire : il doit retrouver le nom sans lui
                if NOM.match(debut) and not pendant and not NOM_BRUT.search(lire(lambda s: verifier(s, ""))):
                    log.info("réveil écarté %.2f, %d blocs de voix", note, voises)
                elif NOM.match(debut) or (pendant and STOP.fullmatch(debut)):
                    reconnu = True
                    log.info("réveil %.2f, %d blocs de voix", note, voises)
                    signal(True)
            if fini or not vrai:
                reconnu = reconnu or False
        if not fini:
            continue
        if not reconnu and en_suite and not pendant:
            # Sans « Jarvis », on est plus exigeant : de la vraie voix, et un texte que Whisper n'invente pas
            voises, texte = blocs_de_voix(np.concatenate(son)), ""
            if voises >= (2 if question else 6):
                texte = lire()
            if question and COURT.fullmatch(texte) or voises >= 6 and len(texte.split()) >= 2 and not BRUIT.fullmatch(texte):
                libre = 0
                log.info("suite, %d blocs de voix", voises)
                yield Suite(NOM.sub("", texte) or texte)
        if reconnu:
            texte = lire()
            demande = NOM.sub("", texte)
            if attente:
                if demande and not BRUIT.fullmatch(demande):
                    attente = 0
                    yield demande
                elif not NOM.match(texte):  # un bruit n'annule pas l'attente ; répéter « Jarvis » la relance
                    attente = max(1, attente - 10)
                else:
                    attente = 75
            elif not NOM.match(texte) and not pendant and (note < 0.6 or not NOM.match(lire(verifier))):
                log.info("faux réveil %.2f", note)  # la phrase entière dément le début : on se referme sans rien dire
                signal(False)
            elif demande:
                yield demande
            else:
                attente = 75  # 6 s pour dire la suite
        son, reconnu = [], None


# --- Fenêtre ----------------------------------------------------------------------------------

FOND, RELIEF, TEXTE, DISCRET, ACCENT = "#1b1c1d", "#2a2b2d", "#ececea", "#a3a4a2", "#e8a33d"


class Fenetre:
    """Bandeau en bas de l'écran. Ne prend jamais le focus."""

    LARGEUR = 480

    def __init__(self):
        self.r = tk.Tk()
        self.r.withdraw()
        self.r.overrideredirect(True)
        self.r.attributes("-topmost", True)
        self.r.configure(bg=FOND, padx=20, pady=16)
        larg = self.LARGEUR - 40
        self.etat = tk.Label(self.r, bg=FOND, fg=DISCRET, font=("Segoe UI", 10), anchor="w")
        self.etat.pack(fill="x")
        self.niveau = tk.Canvas(self.r, bg=RELIEF, height=2, width=larg, highlightthickness=0)
        self.barre = self.niveau.create_rectangle(0, 0, 0, 2, fill=ACCENT, width=0)
        self.texte = tk.Label(self.r, bg=FOND, fg=TEXTE, font=("Segoe UI", 12), anchor="w", justify="left", wraplength=larg)
        self.detail = tk.Text(self.r, bg=RELIEF, fg=TEXTE, font=("Consolas", 10), height=6, relief="flat",
                              padx=12, pady=8, highlightthickness=0, wrap="word")
        self.boutons = tk.Frame(self.r, bg=FOND)
        for nom, val, fond, encre in (("Refuser", False, RELIEF, TEXTE), ("Autoriser", True, TEXTE, FOND),
                                      ("Toujours", "toujours", RELIEF, TEXTE)):
            b = tk.Button(self.boutons, text=nom, bg=fond, fg=encre, activebackground=DISCRET, activeforeground=FOND,
                      relief="flat", bd=0, padx=16, pady=6, font=("Segoe UI", 10), cursor="hand2",
                      command=lambda v=val: self._repondre(v))
            b.pack(side="right", padx=(8, 0))
        self.b_toujours = b
        self.actions, self.reponse, self.cacher_id = queue.Queue(), None, None
        self.r.update_idletasks()
        h = ctypes.windll.user32.GetParent(self.r.winfo_id())
        style = ctypes.windll.user32.GetWindowLongW(h, -20)
        ctypes.windll.user32.SetWindowLongW(h, -20, style | 0x08000000 | 0x80)  # NOACTIVATE, TOOLWINDOW
        ctypes.windll.dwmapi.DwmSetWindowAttribute(h, 33, ctypes.byref(ctypes.c_int(2)), 4)  # coins arrondis
        self.r.after(30, self._pomper)

    def _pomper(self):
        while not self.actions.empty():
            f, a = self.actions.get()
            f(*a)
        self.r.after(30, self._pomper)

    def faire(self, f, *a):
        self.actions.put((f, a))

    def _montrer(self):
        self.r.update_idletasks()
        h = self.r.winfo_reqheight()
        x = (self.r.winfo_screenwidth() - self.LARGEUR) // 2
        self.r.geometry(f"{self.LARGEUR}x{h}+{x}+{self.r.winfo_screenheight() - h - 72}")
        self.r.deiconify()
        self.r.lift()

    def afficher(self, etat, texte="", ecoute=False, duree=None):
        if self.reponse:
            return
        self.etat.config(text=etat)
        self.niveau.pack_forget()
        self.texte.pack_forget()
        if ecoute:
            self.niveau.pack(fill="x", pady=(12, 0))
        if texte:
            self.texte.config(text=texte)
            self.texte.pack(fill="x", pady=(4, 0))
        self._montrer()
        if self.cacher_id:
            self.r.after_cancel(self.cacher_id)
        self.cacher_id = self.r.after(duree, self.cacher) if duree else None

    def cacher(self):
        if not self.reponse:
            self.r.withdraw()

    def regler_niveau(self, v):
        self.niveau.coords(self.barre, 0, 0, int((self.LARGEUR - 40) * min(1, v * 60)), 2)

    def refuser(self):
        if self.reponse:
            self._repondre(False)

    def _demander(self, raison, reponse):
        self.afficher("Jarvis demande ton accord")
        self.reponse = reponse
        self.detail.config(state="normal")
        self.detail.delete("1.0", "end")
        self.detail.insert("1.0", raison)
        self.detail.config(state="disabled")
        self.detail.pack(fill="x", pady=(12, 0))
        self.b_toujours.pack_forget()
        if raison.startswith(("Lancer cette commande", "mcp__")):  # seulement les actions qui se répètent à l'identique
            self.b_toujours.pack(side="left")
        self.boutons.pack(fill="x", pady=(12, 0))
        self._montrer()
        self.r.after(60000, lambda: self.reponse is reponse and self._repondre(False))

    def _repondre(self, v):
        rep, self.reponse = self.reponse, None
        self.detail.pack_forget()
        self.boutons.pack_forget()
        self.afficher("Je m'en occupe" if v else "Refusé", duree=None if v else 3000)
        rep.put(v)

    def confirmer(self, raison):
        """Appelé depuis un autre thread : attend le clic (refus après 60 s)."""
        rep = queue.Queue()
        self.faire(self._demander, raison, rep)
        return rep.get()


# --- Assemblage -------------------------------------------------------------------------------

class Jarvis:
    def __init__(self):
        self.f = Fenetre()
        self.f.afficher("Jarvis démarre")
        self.voix, self.flux, self.morceaux = None, None, []
        self.appui, self.occupe, self.reveil, self.numero = None, False, None, 0
        self.echap, self.suite, self.derniere = 0, None, ""
        self.cerveau = Cerveau(self.f.confirmer, self.repondre)
        threading.Thread(target=self.preparer, daemon=True).start()

    def preparer(self):
        try:
            self.voix = Voix()
            applis()
            self.cerveau.lancer(self.cerveau.connecter()).result(90)
            self.f.faire(self.f.afficher, "Jarvis est prêt", "Dis « Jarvis », ou maintiens Ctrl droit.", False, 5000)
        except Exception as e:
            log.exception("Démarrage")
            self.f.faire(self.f.afficher, "Jarvis n'a pas pu démarrer", str(e)[:200], False, 15000)
        from pynput import keyboard
        self.CTRL, self.ECHAP = keyboard.Key.ctrl_r, keyboard.Key.esc
        threading.Thread(target=self.sonner_rappels, daemon=True).start()
        keyboard.Listener(on_press=self.touche, on_release=self.relache).start()
        if reglages["mot_de_reveil"]:
            self.ecouter_reveil()

    # Clavier : maintenir Ctrl droit
    def touche(self, k):
        if k == self.ECHAP:
            double, self.echap = time.time() - self.echap < 0.5, time.time()
            if double and self.occupe:
                threading.Thread(target=self.urgence, daemon=True).start()
        if k == self.CTRL:
            if not self.appui and self.voix:
                self.appui = time.time()
                self.voix.taire()
                self.commencer()
        elif self.appui:  # Ctrl droit + une autre touche : c'est un raccourci clavier, pas la voix
            self.appui = None
            self.finir(annuler=True)

    def relache(self, k):
        if k == self.CTRL and self.appui:
            court = time.time() - self.appui < 0.35
            self.appui = None
            self.finir(annuler=court)

    # Micro
    def commencer(self):
        self.morceaux = []

        def recevoir(donnees, *_):
            self.morceaux.append(donnees[:, 0].copy())
            self.f.faire(self.f.regler_niveau, float(np.sqrt(np.mean(donnees ** 2))))
        try:
            self.flux = sd.InputStream(device=micro(), samplerate=HZ, channels=1, dtype="float32", blocksize=1280, callback=recevoir)
            self.flux.start()
        except Exception:
            log.exception("Micro")
            self.flux = None
            return self.f.faire(self.f.afficher, "Micro indisponible", "Vérifie le micro par défaut de Windows.", False, 6000)
        self.f.faire(self.f.afficher, "Je t'écoute", "", True)
        signal_sonore("ecoute")

    def finir(self, annuler=False):
        flux, self.flux = self.flux, None
        if flux:
            threading.Thread(target=self._finir, args=(flux, annuler), daemon=True).start()

    def _finir(self, flux, annuler):
        if not annuler:
            time.sleep(0.15)
        flux.stop()
        flux.close()
        if annuler or not self.morceaux:
            return self.f.faire(self.f.cacher)
        texte = NOM.sub("", self.voix.ecrire(np.concatenate(self.morceaux)))
        if not texte:
            return self.f.faire(self.f.afficher, "Je n'ai rien entendu", "", False, 2500)
        self.traiter(texte)

    def urgence(self):
        """Échap deux fois pendant que Jarvis travaille."""
        log.info("arrêt d'urgence")
        self.numero += 1
        self.voix.taire()
        self.f.faire(self.f.refuser)
        self.cerveau.urgence()
        for _ in range(60):
            if not self.occupe:
                break
            time.sleep(0.05)
        else:  # Claude ne répond pas : on ferme sa session, la prochaine demande en ouvrira une autre
            client = self.cerveau.client
            if client:
                self.cerveau.lancer(client.disconnect())
        self.f.faire(self.f.afficher, "Arrêté", "J'ai tout arrêté. Ce qui était déjà fait le reste.", False, 4000)

    def sonner_rappels(self):
        while True:
            time.sleep(1)
            try:
                if not self.occupe and not self.f.reponse and not self.flux and (r := RAPPELS.echu()):
                    log.info("rappel")
                    self.f.faire(self.f.afficher, f"Rappel de {r['quand'][11:16]}", r["texte"], False, 30000)
                    for _ in range(3):
                        winsound.PlaySound(str(ICI / "sons/fini.wav"), winsound.SND_FILENAME | winsound.SND_NODEFAULT)
            except Exception:
                log.exception("Rappels")

    def prendre_suite(self):
        """Une fois la réponse affichée (et lue), ouvre l'écoute sans « Jarvis »."""
        if self.suite and not self.voix.parle and self.voix.file.empty():
            s, self.suite = self.suite, None
            return s

    def traiter(self, texte):
        en_suite = isinstance(texte, Suite)
        if en_suite and self.occupe:
            return
        self.suite, self.derniere = None, ""
        self.voix.taire()
        arret = STOP.fullmatch(texte)
        if not en_suite or arret:  # une phrase pour quelqu'un d'autre ne doit rien afficher
            self.f.faire(self.f.afficher, "D'accord" if arret else "Je m'en occupe", texte, False, 1500 if arret else None)
        self.numero += 1
        numero = self.numero
        if self.occupe:
            self.cerveau.interrompre()
            while self.occupe:
                time.sleep(0.05)
            if numero != self.numero:
                return
        if arret:
            return
        self.occupe = True
        try:
            if not en_suite and (r := raccourci(texte)):
                self.repondre(r)
            else:
                if not self.cerveau.lancer(self.cerveau.demander(texte)).result():
                    if numero == self.numero:
                        self.f.faire(self.f.cacher)
                    return  # Claude a jugé que ce n'était pas pour lui
            if numero == self.numero:  # rien si on l'a interrompu
                signal_sonore("fini")
                if reglages["suite"] and reglages["mot_de_reveil"]:
                    self.suite = (min(12, max(5, 0.07 * len(self.derniere))), self.derniere.rstrip().endswith("?"))
        except Exception as e:
            if self.cerveau.arrete:
                self.cerveau.client = None
                return
            log.exception("Demande")
            self.cerveau.client = None  # la prochaine demande ouvrira une nouvelle session
            self.repondre("Ça n'a pas marché, le détail est dans le journal.")
        finally:
            self.occupe = False

    def repondre(self, texte):
        if self.cerveau.arrete:
            return
        self.derniere = texte
        self.f.faire(self.f.afficher, "Jarvis", texte, False, max(5000, 70 * len(texte)))
        if reglages["voix"]:
            self.voix.dire(texte)

    # Mot de réveil « Jarvis »
    def ecouter_reveil(self):
        self.reveil = threading.Event()
        threading.Thread(target=self._reveil, args=(self.reveil,), daemon=True).start()

    def _reveil(self, arret):
        try:
            file = queue.Queue()  # la vérification dure 0,3 s : rien ne doit se perdre pendant ce temps
            with sd.InputStream(device=micro(), samplerate=HZ, channels=1, dtype="int16", blocksize=1280,
                                callback=lambda d, *_: file.put(d[:, 0].copy())):
                def blocs():
                    while not arret.is_set():
                        yield file.get(timeout=10)
                for texte in demandes_vocales(blocs(), self.voix.rapide.ecrire, self.voix.ecrire, self.voix.reveil, lambda: self.flux, self.signal, lambda: self.voix.parle, self.prendre_suite):
                    threading.Thread(target=self.traiter, args=(texte,), daemon=True).start()
        except Exception:
            log.exception("Mot de réveil")
            self.f.faire(self.f.afficher, "Micro indisponible", "Le mot « Jarvis » n'est plus écouté.", False, 6000)

    def signal(self, ecoute):
        if ecoute:
            signal_sonore("ecoute")
            self.voix.taire()
        self.f.faire(*((self.f.afficher, "Je t'écoute", "", True) if ecoute else (self.f.cacher,)))

    # Icône près de l'horloge
    def icone(self):
        import pystray
        from PIL import Image, ImageDraw
        img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.rounded_rectangle((2, 2, 62, 62), 14, fill=FOND)
        for x, h in ((16, 8), (28, 18), (40, 12)):
            d.rounded_rectangle((x, 32 - h, x + 6, 32 + h), 3, fill=ACCENT)

        def basculer(cle):
            def f(*_):
                reglages[cle] = not reglages[cle]
                enregistrer()
                if cle == "voix" and not reglages[cle]:
                    self.voix.taire()
                if cle == "mot_de_reveil":
                    if reglages[cle]:
                        self.ecouter_reveil()
                    elif self.reveil:
                        self.reveil.set()
            return f

        def timbre(t):
            def f(*_):
                reglages["timbre"] = t
                enregistrer()
                self.voix.dire("Voilà ma nouvelle voix. Elle te plaît ?")
            return f

        def nouvelle(*_):
            self.cerveau.lancer(self.cerveau.connecter())
            self.f.faire(self.f.afficher, "Nouvelle conversation", "", False, 2500)

        pystray.Icon("Jarvis", img, "Dis « Jarvis »", pystray.Menu(
            pystray.MenuItem("Réponses à voix haute", basculer("voix"), checked=lambda _: reglages["voix"]),
            pystray.MenuItem("Petits sons", basculer("sons"), checked=lambda _: reglages["sons"]),
            pystray.MenuItem("Timbre", pystray.Menu(*(
                pystray.MenuItem(nom, timbre(t), checked=lambda _, t=t: reglages["timbre"] == t, radio=True)
                for t, nom in TIMBRES.items()))),
            pystray.MenuItem("Réveil par « Jarvis »", basculer("mot_de_reveil"), checked=lambda _: reglages["mot_de_reveil"]),
            pystray.MenuItem("Enchaîner sans redire « Jarvis »", basculer("suite"), checked=lambda _: reglages["suite"]),
            pystray.MenuItem("Nouvelle conversation", nouvelle),
            pystray.MenuItem("Diagnostic", lambda *_: threading.Thread(target=self.diagnostic, daemon=True).start()),
            pystray.MenuItem("Mettre à jour", lambda *_: os.startfile(ICI / "mettre-a-jour.cmd")),
            pystray.MenuItem("Ouvrir le journal", lambda *_: os.startfile(DONNEES / "jarvis.log")),
            pystray.MenuItem("Quitter", lambda *_: self.f.faire(self.quitter)),
        )).run_detached()

    def diagnostic(self):
        """Vérifie chaque partie et l'affiche."""
        self.f.faire(self.f.afficher, "Diagnostic en cours")

        def essayer(nom, f):
            try:
                r = f()
                return f"{'✓' if r else '✗'} {nom}" + (f" : {r}" if isinstance(r, str) else "")
            except Exception as e:
                return f"✗ {nom} : {str(e)[:80] or type(e).__name__}"

        def niveau():
            son = sd.rec(HZ, samplerate=HZ, channels=1, dtype="float32", device=(m := micro()))
            sd.wait()
            return sd.query_devices(m, "input")["name"] if np.abs(son).max() > 0 else ""

        def whisper(w):
            t = time.time()
            w.ecrire(np.zeros(HZ, np.float32))
            return f"{time.time() - t:.1f} s"

        lignes = [essayer("Micro", niveau), essayer("Whisper rapide", lambda: whisper(self.voix.rapide)),
                  essayer("Whisper précis", lambda: whisper(self.voix.precis)), essayer("DeskDive installé (facultatif)", DESKDIVE.exists),
                  essayer("Spotify", lambda: bool(spotify.page_spotify()))]
        try:
            etats = {s["name"]: s["status"] for s in self.cerveau.lancer(self.cerveau.client.get_mcp_status()).result(20)["mcpServers"]}
            lignes += ["✓ Claude"] + [f"{'✓' if e == 'connected' else '✗'} {'Applis et fenêtres' if k == 'pc' else k}" for k, e in etats.items() if k != "ecran"]
        except Exception as e:
            lignes.append(f"✗ Claude : {str(e)[:80] or 'pas de session, fais une demande pour la rouvrir'}")
        log.info("diagnostic : %s", " | ".join(lignes))
        self.f.faire(self.f.afficher, "Diagnostic", "\n".join(lignes), False, 20000)
        return lignes

    def quitter(self):
        if self.cerveau.client:
            try:
                self.cerveau.lancer(self.cerveau.client.disconnect()).result(5)
            except Exception:
                log.exception("Arrêt")
        os._exit(0)


def essai(demandes):
    """python jarvis.py --essai "demande" : sans micro ni fenêtre, toute confirmation est refusée."""
    def refuser(raison):
        print("  [confirmation refusée]", raison)
        return False
    c = Cerveau(refuser, lambda t: print("  Jarvis :", t))
    t = time.time()
    c.lancer(c.connecter()).result(90)
    print(f"connexion {time.time() - t:.1f} s")
    time.sleep(6)
    print({s["name"]: s["status"] for s in c.lancer(c.client.get_mcp_status()).result(30)["mcpServers"]})
    for d in demandes:
        t = time.time()
        print(">", d)
        c.lancer(c.demander(d)).result(180)
        print(f"  {time.time() - t:.1f} s")
    c.lancer(c.client.disconnect()).result(10)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--essai"]:
        sys.stdout.reconfigure(encoding="utf-8")
        essai(sys.argv[2:])
    else:
        verrou = ctypes.windll.kernel32.CreateMutexW(None, False, "Jarvis-assistant-vocal")
        if ctypes.windll.kernel32.GetLastError() == 183:
            sys.exit()
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
        j = Jarvis()
        j.icone()
        j.f.r.mainloop()
