#!/usr/bin/python3
"""convertir_png.py — exporte toutes les fiches drawio/ en images PNG dans png/.

    ./convertir_png.py                  # seulement les fiches modifiées depuis le dernier export
    ./convertir_png.py --tout           # tout réexporter
    ./convertir_png.py --echelle 3      # images plus grandes (défaut : 2)
    ./convertir_png.py --fiches A_Argent,A_Democratie3

Pourquoi Python et pas un simple shell : il faut comparer les dates, appeler docker une
seule fois pour toutes les fiches, puis vérifier que chaque PNG attendu existe vraiment
(le CLI drawio sort parfois en succès sans rien écrire).

L'export se fait avec drawio-desktop en mode sans interface, dans un conteneur :
`rlespinasse/drawio-desktop-headless`. Le conteneur tourne forcément en root — les
fichiers produits le sont aussi, d'où le chown final fait dans un petit conteneur alpine
(ainsi aucune commande n'a besoin de sudo sur la machine hôte).

Le dossier png/ est fait pour être poussé : il contient une image par fiche, même nom
que le .drawio, pour pouvoir être affichée directement sur GitHub.
"""
import argparse
import os
import subprocess
import sys
import time

RACINE = os.path.dirname(os.path.abspath(__file__))
SOURCE = os.path.join(RACINE, "drawio")
SORTIE = os.path.join(RACINE, "png")
IMAGE = "rlespinasse/drawio-desktop-headless:latest"


def fiches(seulement=None):
    """Liste des .drawio à traiter, triée, sans les fichiers de sauvegarde .bkp."""
    noms = []
    for nom in sorted(os.listdir(SOURCE)):
        if not nom.endswith(".drawio") or nom.startswith("."):
            continue
        if seulement and os.path.splitext(nom)[0] not in seulement:
            continue
        noms.append(nom)
    return noms


def a_convertir(noms, tout):
    """Ne garde que les fiches dont le PNG est absent ou plus ancien que le .drawio."""
    if tout:
        return noms
    retenues = []
    for nom in noms:
        src = os.path.join(SOURCE, nom)
        dst = os.path.join(SORTIE, os.path.splitext(nom)[0] + ".png")
        if not os.path.exists(dst) or os.path.getmtime(dst) < os.path.getmtime(src):
            retenues.append(nom)
    return retenues


def docker(args, **kw):
    return subprocess.run(["docker"] + args, capture_output=True, text=True, **kw)


def main():
    p = argparse.ArgumentParser(description="Exporte les fiches drawio en PNG.")
    p.add_argument("--tout", action="store_true", help="réexporter même les fiches inchangées")
    p.add_argument("--echelle", type=int, default=2, help="facteur d'échelle (défaut 2)")
    p.add_argument("--fiches", default="", help="liste de fiches séparées par des virgules")
    args = p.parse_args()

    if not os.path.isdir(SOURCE):
        sys.exit(f"dossier source absent : {SOURCE}")
    os.makedirs(SORTIE, exist_ok=True)

    seulement = {f.strip() for f in args.fiches.split(",") if f.strip()} or None
    noms = fiches(seulement)
    if not noms:
        sys.exit("aucune fiche .drawio trouvée")

    a_faire = a_convertir(noms, args.tout)
    print(f"{len(noms)} fiche(s) dans drawio/, {len(a_faire)} à exporter "
          f"({len(noms) - len(a_faire)} déjà à jour)")
    if not a_faire:
        return

    # Le CLI drawio traite bien plusieurs fichiers, mais au-delà d'une poignée
    # l'instance Electron finit par ne plus rien écrire sans le dire. On travaille donc
    # par petits lots, et on repasse en individuel sur ce qui manque.
    def exporter(lot):
        commande = [
            "run", "--rm", "--shm-size=512m",
            "-v", f"{RACINE}:/data",
            IMAGE,
            "-x", "-f", "png", "-s", str(args.echelle),
            "--border", "10",
            "-o", "/data/png",
        ] + [f"/data/drawio/{nom}" for nom in lot]
        res = docker(commande)
        for ligne in ((res.stdout or "") + (res.stderr or "")).splitlines():
            if "->" in ligne:
                print("  " + ligne.split("/data/")[-1])

    def produit(nom):
        return os.path.exists(os.path.join(SORTIE, os.path.splitext(nom)[0] + ".png"))

    debut = time.time()
    TAILLE_LOT = 4
    for i in range(0, len(a_faire), TAILLE_LOT):
        exporter(a_faire[i:i + TAILLE_LOT])

    manquants = [nom for nom in a_faire if not produit(nom)]
    for nom in list(manquants):
        print(f"  reprise en individuel : {nom}")
        exporter([nom])
    manquants = [nom for nom in a_faire if not produit(nom)]
    if manquants:
        print(f"\n⚠ {len(manquants)} PNG non produit(s) :")
        for nom in manquants:
            print("   " + nom)

    # les fichiers appartiennent à root (le conteneur tourne en root) : on les rend à l'utilisateur
    if any(os.path.exists(os.path.join(SORTIE, os.path.splitext(n)[0] + ".png")) for n in a_faire):
        docker(["run", "--rm", "-v", f"{RACINE}:/data", "alpine:latest",
                "chown", "-R", f"{os.getuid()}:{os.getgid()}", "/data/png"])

    faits = [n for n in a_faire if n not in manquants]
    poids = sum(os.path.getsize(os.path.join(SORTIE, os.path.splitext(n)[0] + ".png"))
                for n in faits if os.path.exists(os.path.join(SORTIE, os.path.splitext(n)[0] + ".png")))
    print(f"\n{len(faits)} PNG exporté(s) en {time.time() - debut:.1f} s "
          f"({poids / 1024 / 1024:.1f} Mo au total dans png/)")
    if manquants:
        sys.exit(1)


if __name__ == "__main__":
    main()