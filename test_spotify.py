"""Sur le vrai Spotify, sans couper la musique : playlist temporaire créée puis supprimée, réglages remis."""
import sys
import time
import spotify
sys.stdout.reconfigure(encoding="utf-8")


def c(action, **a):
    r = spotify.commander({"action": action, **a})
    print(f"{action:22}", str(r)[:150])
    time.sleep(.7)
    return r


NOM = "Essai Jarvis temporaire"
avant = c("etat")
uri = c("chercher", recherche="Greenpath Hollow Knight")[0]["uri"]
c("chercher", recherche="Hollow Knight", genre="album"); c("chercher", recherche="Christopher Larkin", genre="artiste"); c("chercher", recherche="lofi", genre="playlist")
c("voir_file"); c("appareils"); c("mes_playlists")
c("creer_playlist", playlist=NOM)
try:
    c("ajouter_a_playlist", playlist=NOM, uri=uri)
    assert len(c("titres_playlist", playlist=NOM)) == 1
    c("retirer_de_playlist", playlist=NOM, uri=uri)
    assert len(c("titres_playlist", playlist=NOM)) == 0
finally:
    if spotify.la_playlist(NOM)["nom"] == NOM:
        c("supprimer_playlist", playlist=NOM)
assert NOM not in [p["nom"] for p in spotify.playlists()]
c("volume", ecart=-5); assert abs(spotify.actuel()["volume"] - avant["volume"] + 5) <= 1
c("volume", valeur=avant["volume"])
c("repetition", mode="titre"); assert spotify.actuel()["repetition"] == "titre"
c("repetition", mode=avant["repetition"])
deja = spotify.js("return P.LibraryAPI.containsSync ? (await P.LibraryAPI.contains($u))[0] : null;", u=uri)
if deja is False:
    c("aimer", uri=uri); assert spotify.js("return (await P.LibraryAPI.contains($u))[0];", u=uri)
    c("ne_plus_aimer", uri=uri); assert not spotify.js("return (await P.LibraryAPI.contains($u))[0];", u=uri)
apres = spotify.actuel()
assert (apres["volume"], apres["repetition"]) == (avant["volume"], avant["repetition"])
print("spotify ok")
