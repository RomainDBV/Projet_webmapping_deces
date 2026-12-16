# Projet webmapping décès

Carte web animée tirée du fichier INSEE des personnes décédées. Chaque personne part de son lieu de naissance à sa date de naissance et arrive à son lieu de décès à sa date de décès (« trajectoire de vie »). Prototype sur un mois (novembre 2026), cible : toute la base depuis 1970, environ 26 millions de décès.

Analyse complète : https://claude.ai/artifact/RhLfAMbuJYhe6vNMAodrCM

Langue du projet : français (code, commentaires, messages de commit).

## Règles à ne jamais enfreindre

- Les décisions de `docs/decisions.md` ne changent pas sans l'accord de Romain.
- Noms et prénoms sont lus puis jetés : jamais stockés, jamais écrits sur disque. Aucun nom ni empreinte de nom dans les sorties (Parquet, JSON, journaux) ; l'empreinte de doublon n'est jamais exportée.
- Le numéro d'acte reste dans le Parquet local, jamais dans le JSON. Seul le JSON part sur le site.
- Les décès du fichier des oppositions de l'INSEE sont exclus ; `exporter` refuse de tourner sans ce fichier.
- Ne jamais modifier `tests/fixtures/attendus.csv` ni un chiffre de contrôle pour faire passer un test : signaler l'écart à Romain.
- Ne jamais mettre à jour une empreinte (référentiel, source des contours) sans comprendre ce qui a changé ; pour `communes.json`, lancer d'abord `scripts/verifier_communes.py`.
- Seul `tests/test_regression.py` lit le vrai fichier INSEE ; ne jamais citer le contenu d'une ligne des fichiers bruts.
- Pas de backend ni de CDN : pipeline Python en local, site statique `web/` (Leaflet et polices embarqués), déployé sur alwaysdata. Les fichiers de `web/data/` sont générés et ignorés par git.

## Commandes

```
python -m pip install -e ".[dev]"            # dans .venv/ (Python 3.11 ou plus)
python scripts/telecharger_oppositions.py   # data.gouv.fr → data/interim/oppositions.csv
python -m pipeline.principal preparer       # brut → data/interim/personnes-2026-m11.parquet
python -m pipeline.principal exporter       # Parquet + oppositions → web/data/paquets-2026-m11.json
python scripts/telecharger_contours.py      # Etalab et Natural Earth → data/raw/contours/
python -m pipeline.principal contours       # contours + data/ref → web/data/zones.geojson
python -m pipeline.principal robustesse     # diagnostic des fichiers bruts → data/interim/robustesse/
python scripts/servir.py                    # site en local : http://localhost:8000/
python scripts/verifier_web.py              # web/ avant envoi : rien de data/, chemins relatifs, poids
.\scripts\deployer.ps1 -Compte COMPTE       # après git push : verifier_web, scp de web/data/, git pull sur alwaysdata
python -m pytest -q                         # tous les tests ; régression OK/ÉCHEC : docs/regression.md
```

## Arborescence

```
pipeline/    lecture, dates, lieux, pays, doublons, oppositions, paquets, table, export, contours, robustesse ; fichiers, telechargement (communs) ; principal (commandes)
scripts/     téléchargements (oppositions, contours), serveur local, verifier_communes.py, verifier_web.py, deployer.ps1
data/        raw/ (bruts, non suivis), ref/ (référentiels et tables de décisions), interim/ (Parquet, rapports)
tests/       conftest.py (partagé), test_regression.py, une règle par brique sur fixtures/ (fichier d'essai), test_referentiels.py, test_web.py et web/ (flux.js, clics)
web/         seul dossier déployé : index.html, .htaccess, css/, js/ (flux.js pur, carte.js, animation.js, aide.js), lib/ (Leaflet, Roboto, Merriweather), data/
docs/        la documentation, ci-dessous : sur le disque seulement, ignorée par git et absente de l'historique
```

## Documentation

- `docs/decisions.md` : décisions prises ; règles (zones, lieux, pays, dates, doublons, oppositions, paquets, pipeline, export, contours et ancres, site, sources et licences) ; chiffres de contrôle ; conventions ; état ; arborescence détaillée.
- `docs/robustesse.md` : le fichier INSEE (format, lecture, pièges, constats sur les fichiers annuels) et le diagnostic `robustesse`.
- `docs/comprendre.md` : le projet expliqué, du fichier brut à la carte.
- `docs/regression.md` : commande de régression, vérifications visuelles, code à simplifier.
- `docs/tests.md` : les tests et leurs cas.
- `docs/deploiement.md` : mise en ligne sur alwaysdata (site statique, par SFTP ou par un clone git du dépôt GitHub), mise à jour, vérifications une fois en ligne.

## Conventions essentielles

- Petites fonctions pures, une brique par module, annotations de type ; pandas 3 (colonnes de texte en `str`), pyarrow, shapely 2.
- JavaScript : modules ES sans outil de construction ; les calculs vont dans `flux.js` (sans Leaflet ni DOM), testés par `tests/web/test_flux.html`.
- Interface : vocabulaire flux, personnes, zone (jamais « arc », « paquet », « point ») ; Roboto pour le texte, Merriweather pour les titres.
- Sous Windows, vérifier les fins de ligne avec Python, pas avec le `grep` de Git Bash.
