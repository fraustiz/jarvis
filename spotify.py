"""Pilote l'appli Spotify ouverte, par le port local que Spicetify active (spotify_launch_flags, 9222)."""
import difflib
import json
import os
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import websocket

GENRES = {"titre": "tracksV2", "album": "albumsV2", "artiste": "artists", "playlist": "playlists"}


APPLI = Path(os.environ["APPDATA"]) / "Spotify" / "Spotify.exe"
_verrou = threading.Lock()


def page_spotify():
    pages = json.load(urllib.request.urlopen("http://127.0.0.1:9222/json", timeout=3))
    return next(p for p in pages if p["type"] == "page" and "spotify" in p["url"])


def lancer():
    """Ouvre Spotify avec son port de commande. S'il est déjà ouvert sans ce port (par son icône), le relance."""
    with _verrou:
        try:
            page_spotify()
            return "Spotify est déjà ouvert"
        except (OSError, StopIteration):
            pass
        relancer()
        if attendre(40):
            return "Spotify est ouvert"
        # Une mise à jour de Spotify efface Spicetify : on le remet, une seule fois
        subprocess.run(["spicetify", "backup", "apply"], capture_output=True, timeout=120)
        if not attendre(20):
            relancer()
        if attendre(60):
            return "Spotify est ouvert, Spicetify a été réappliqué après une mise à jour"
        raise RuntimeError("Spotify est ouvert mais Spicetify ne répond pas, même réappliqué. Il ne gère peut-être pas encore cette version de Spotify")


def relancer():
    subprocess.run(["taskkill", "/im", "Spotify.exe"], capture_output=True)  # fermeture normale
    for _ in range(20):
        if b"Spotify.exe" not in subprocess.run(["tasklist", "/fi", "imagename eq Spotify.exe"], capture_output=True).stdout:
            break
        time.sleep(0.25)
    else:
        subprocess.run(["taskkill", "/f", "/im", "Spotify.exe"], capture_output=True)
        time.sleep(1)
    subprocess.Popen([str(APPLI), "--remote-debugging-port=9222"], cwd=APPLI.parent)


def attendre(essais):
    for _ in range(essais):
        time.sleep(0.5)
        try:
            if evaluer(page_spotify(), "!!(window.Spicetify?.Platform?.PlayerAPI && Spicetify.Player?.data !== undefined && Spicetify.GraphQL?.Definitions)"):
                return True
        except (OSError, StopIteration, RuntimeError, websocket.WebSocketException):
            pass
    return False


def executer(js):
    try:
        page = page_spotify()
    except (OSError, StopIteration):
        lancer()
        page = page_spotify()
    return evaluer(page, js)


def evaluer(page, js):
    ws = websocket.create_connection(page["webSocketDebuggerUrl"], timeout=15, suppress_origin=True)
    try:
        ws.send(json.dumps({"id": 1, "method": "Runtime.evaluate",
                            "params": {"expression": js, "awaitPromise": True, "returnByValue": True}}))
        while (r := json.loads(ws.recv())).get("id") != 1:
            pass
    finally:
        ws.close()
    r = r["result"]
    if "exceptionDetails" in r:
        raise RuntimeError(r["exceptionDetails"].get("exception", {}).get("description", "erreur Spotify")[:300])
    return r["result"].get("value")



def js(modele, **valeurs):
    """Exécute du code dans Spotify ; chaque $nom est remplacé par sa valeur en JSON, jamais par du code."""
    for nom, v in valeurs.items():
        modele = modele.replace("$" + nom, json.dumps(v))
    return json.loads(executer("(async () => { const P = Spicetify.Platform, L = Spicetify.Player; const r = await (async () => {"
                               + modele + "})(); return JSON.stringify(r ?? null); })()"))


def chercher(recherche, genre="titre", nombre=5):
    return js("""const D = Spicetify.GraphQL.Definitions;
        if (!D.searchDesktop) {  // chargée par Spotify à la première visite de la page Recherche
            P.History.push("/search");
            for (let i = 0; i < 50 && !D.searchDesktop; i++) await new Promise(f => setTimeout(f, 100));
            P.History.goBack();
        }
        const r = await Spicetify.GraphQL.Request(Spicetify.GraphQL.Definitions.searchDesktop,
        {searchTerm: $q, offset: 0, limit: $n, numberOfTopResults: 5, includeAudiobooks: false});
        return (r.data?.searchV2?.[$cle]?.items || []).map(i => i.item?.data || i.data).filter(d => d?.uri).slice(0, $n)
            .map(d => ({nom: d.name || d.profile?.name, de: (d.artists?.items || []).map(a => a.profile.name).join(", "), uri: d.uri}));""",
              q=recherche, cle=GENRES[genre], n=nombre)


def actuel():
    return js("""const i = L.data?.item; return i && {nom: i.name, de: (i.artists || []).map(a => a.name).join(", "),
        album: i.album?.name, uri: i.uri, artiste_uri: i.artists?.[0]?.uri, lecture: L.isPlaying(), aime: L.getHeart(),
        position_s: Math.round(L.getProgress() / 1000), duree_s: Math.round(L.getDuration() / 1000),
        aleatoire: L.getShuffle(), repetition: ["non", "tout", "titre"][L.getRepeat()], volume: Math.round(L.getVolume() * 100)};""")


def playlists():
    return js("""const plat = l => l.flatMap(i => i.type === "folder" ? plat(i.items || []) : [i]);
        return plat((await P.RootlistAPI.getContents()).items).filter(i => i.type === "playlist")
            .map(i => ({nom: i.name, uri: i.uri, titres: i.totalLength, a_moi: i.isOwnedBySelf, modifiable: i.canAdd}));""")


def la_playlist(nom, modifiable=False):
    toutes = [p for p in playlists() if p["modifiable"] or not modifiable]
    noms = {p["nom"].lower(): p for p in toutes}
    trouve = [n for n in noms if n == nom.lower()] or [n for n in noms if nom.lower() in n] or difflib.get_close_matches(nom.lower(), noms, 1, 0.6)
    if not trouve:
        raise LookupError(f"pas de playlist « {nom} ». Playlists : " + ", ".join(p["nom"] for p in toutes))
    return noms[trouve[0]]


def cible(a):
    """Ce que vise la demande : une uri, une recherche, sinon le titre en cours."""
    if a.get("uri"):
        return {"nom": a["uri"], "de": "", "uri": a["uri"]}
    if a.get("recherche"):
        r = chercher(a["recherche"], a.get("genre", "titre"), 1)
        if not r:
            raise LookupError(f"rien trouvé pour « {a['recherche']} »")
        return r[0]
    if not (r := actuel()):
        raise LookupError("rien en cours de lecture")
    return r


def nomme(c):
    return c["nom"] + (f", {c['de']}" if c.get("de") else "")


def sans_spicetify(act):
    """Touches multimédia du clavier : elles agissent sur l'appli qui joue, sans rien savoir du titre."""
    touche = {"pause": 0xB3, "reprendre": 0xB3, "suivant": 0xB0, "precedent": 0xB1}.get(act)
    if not touche:
        return "Échec : sans Spicetify, seuls pause, reprendre, suivant et precedent marchent (et l'outil volume)"
    import win32api
    win32api.keybd_event(touche, 0, 0, 0)
    win32api.keybd_event(touche, 0, 2, 0)
    return "touche envoyée (pause et lecture sont la même touche)"


def commander(a):
    """Exécute une action et renvoie une phrase ou des données pour Claude."""
    act = a["action"]
    if not shutil.which("spicetify") and not (Path(os.environ["LOCALAPPDATA"]) / "spicetify/spicetify.exe").exists():
        return sans_spicetify(act)
    if act == "etat":
        return actuel() or "rien en cours"
    if act == "chercher":
        return chercher(a["recherche"], a.get("genre", "titre"))
    if act == "jouer":
        c = la_playlist(a["playlist"]) if a.get("playlist") else cible(a)
        js("await L.playUri($u);", u=c["uri"])
        return "lecture de " + nomme(c)
    if act == "jouer_titres_aimes":
        js("await L.playUri(`spotify:user:${P.username || (await P.UserAPI.getUser()).username}:collection`);")
        return "lecture des titres aimés"
    if act in ("pause", "reprendre", "suivant", "precedent"):
        js({"pause": "L.pause();", "reprendre": "L.play();", "suivant": "L.next();", "precedent": "await P.PlayerAPI.skipToPrevious();"}[act])
        return "fait"
    if act == "deplacer":  # position absolue ou écart, en secondes
        js("L.seek(Math.max(0, $e === null ? $p * 1000 : L.getProgress() + $e * 1000));", e=a.get("ecart"), p=a.get("valeur", 0))
        return "fait"
    if act == "volume":
        v = a["valeur"] if a.get("valeur") is not None else actuel()["volume"] + a.get("ecart", 0)
        js("L.setVolume($v);", v=max(0, min(100, v)) / 100)
        return f"volume de Spotify à {max(0, min(100, v))} %"
    if act == "aleatoire":
        js("L.setShuffle($o);", o=bool(a.get("oui", True)))
        return "lecture aléatoire " + ("activée" if a.get("oui", True) else "désactivée")
    if act == "repetition":
        js("L.setRepeat($m);", m=("non", "tout", "titre").index(a.get("mode", "tout")))
        return "répétition : " + a.get("mode", "tout")
    if act in ("aimer", "ne_plus_aimer", "suivre_artiste", "ne_plus_suivre_artiste"):
        if "artiste" in act:
            c = cible({**a, "genre": "artiste"})
            uri = c.get("artiste_uri") or c["uri"]
        else:
            c = cible(a)
            uri = c["uri"]
        js("await P.LibraryAPI[$f]({uris: [$u]});", f="remove" if act.startswith("ne_plus") else "add", u=uri)
        return f"fait pour {nomme(c)}"
    if act in ("ajouter_a_la_file", "jouer_ensuite"):
        c = cible(a)
        # playAsNextInQueue lance le titre tout de suite : on l'insère plutôt avant le suivant
        js("""const q = await P.PlayerAPI.getQueue(), s = q.queued[0] || q.nextUp[0];
            if ($ensuite && s) await P.PlayerAPI.insertIntoQueue([{uri: $u}], {before: s});
            else await P.PlayerAPI.addToQueue([{uri: $u}]);""", ensuite=act == "jouer_ensuite", u=c["uri"])
        return f"{nomme(c)} dans la file d'attente"
    if act == "voir_file":
        return js("""const q = await P.PlayerAPI.getQueue(); const n = t => `${t.name}, ${(t.artists || []).map(a => a.name).join(", ")}`;
            return {ajoutes: q.queued.map(n), ensuite: q.nextUp.slice(0, 10).map(n)};""")
    if act == "vider_file":
        js("await P.PlayerAPI.clearQueue();")
        return "file d'attente vidée"
    if act == "mes_playlists":
        return [{k: p[k] for k in ("nom", "titres", "a_moi")} for p in playlists()]
    if act == "titres_playlist":
        p = la_playlist(a["playlist"])
        return js("""return (await P.PlaylistAPI.getContents($u, {limit: 100})).items
            .map(i => `${i.name}, ${(i.artists || []).map(a => a.name).join(", ")}`);""", u=p["uri"])
    if act == "creer_playlist":
        js("return await P.RootlistAPI.createPlaylist($n, {before: 'start'});", n=a["playlist"])
        return f"playlist « {a['playlist']} » créée"
    if act == "supprimer_playlist":
        p = la_playlist(a["playlist"])
        if p["nom"].lower() != a["playlist"].lower():
            return f"Échec : il faut le nom exact. Voulait-il dire « {p['nom']} » ?"
        js("await P.RootlistAPI.remove([{uri: $u}]);", u=p["uri"])
        return f"playlist « {p['nom']} » supprimée"
    if act == "ajouter_a_playlist":
        p, c = la_playlist(a["playlist"], modifiable=True), cible(a)
        js("await P.PlaylistAPI.add($p, [$u], {after: 'end'});", p=p["uri"], u=c["uri"])
        return f"{nomme(c)} ajouté à « {p['nom']} »"
    if act == "retirer_de_playlist":
        p, c = la_playlist(a["playlist"], modifiable=True), cible(a)
        n = js("""const l = (await P.PlaylistAPI.getContents($p, {limit: 10000})).items.filter(i => i.uri === $u);
            if (l.length) await P.PlaylistAPI.remove($p, l.map(i => ({uri: i.uri, uid: i.uid}))); return l.length;""", p=p["uri"], u=c["uri"])
        return f"{nomme(c)} retiré de « {p['nom']} »" if n else f"Échec : {nomme(c)} n'est pas dans « {p['nom']} »"
    appareils = js("return P.ConnectAPI.getState().devices.map(d => ({nom: d.name, id: d.id, actif: d.isActive}));")
    if act == "appareils":
        return [{"nom": d["nom"], "actif": d["actif"]} for d in appareils]
    if act == "changer_appareil":
        noms = {d["nom"].lower(): d for d in appareils}
        t = [n for n in noms if a["appareil"].lower() in n] or difflib.get_close_matches(a["appareil"].lower(), noms, 1, 0.5)
        if not t:
            return "Échec : appareil introuvable. Disponibles : " + ", ".join(d["nom"] for d in appareils)
        js("await P.ConnectAPI.transferPlayback($i);", i=noms[t[0]]["id"])
        return "lecture envoyée sur " + noms[t[0]]["nom"]
    return "Échec : action inconnue"


ACTIONS = """etat chercher jouer jouer_titres_aimes pause reprendre suivant precedent deplacer volume aleatoire repetition aimer
ne_plus_aimer suivre_artiste ne_plus_suivre_artiste ajouter_a_la_file jouer_ensuite voir_file vider_file mes_playlists titres_playlist
creer_playlist supprimer_playlist ajouter_a_playlist retirer_de_playlist appareils changer_appareil""".split()
SCHEMA = {"type": "object", "required": ["action"], "properties": {
    "action": {"type": "string", "enum": ACTIONS},
    "recherche": {"type": "string", "description": "Ce qu'il faut chercher. Sans recherche ni uri, l'action vise le titre en cours."},
    "genre": {"type": "string", "enum": list(GENRES), "description": "Type cherché (titre par défaut ; bande originale : album)."},
    "uri": {"type": "string"},
    "playlist": {"type": "string", "description": "Nom d'une playlist de l'utilisateur, même approximatif."},
    "valeur": {"type": "integer", "description": "volume : 0 à 100. deplacer : position en secondes."},
    "ecart": {"type": "integer", "description": "volume : +15 ou -15. deplacer : secondes en avant ou en arrière."},
    "oui": {"type": "boolean", "description": "aleatoire : activer ou couper."},
    "mode": {"type": "string", "enum": ["non", "tout", "titre"], "description": "repetition."},
    "appareil": {"type": "string"}}}
