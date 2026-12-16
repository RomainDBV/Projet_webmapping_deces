# Projet webmapping décès

Carte web animée tirée du fichier INSEE des personnes décédées : chaque personne
va de son lieu de naissance à son lieu de décès (« trajectoire de vie »).

## Installation

```
py -3.11 -m venv .venv
.venv\Scripts\activate
python -m pip install -e ".[dev]"
```

Dépendances : pandas 3 (`pandas>=3,<4`), pyarrow et shapely. pytest n'est installé
qu'avec le groupe `dev`, d'où le `".[dev]"` ci-dessus.

## Utilisation

```
python -m pytest                              # tests
python scripts/telecharger_oppositions.py     # oppositions INSEE → data/interim/oppositions.csv
python -m pipeline.principal preparer         # brut → data/interim/personnes-2026-m11.parquet
python -m pipeline.principal exporter         # Parquet + oppositions → web/data/paquets-2026-m11.json
python scripts/telecharger_contours.py        # contours Etalab et pays Natural Earth → data/raw/contours/
python -m pipeline.principal contours         # contours et ancres → web/data/zones.geojson
python scripts/servir.py                      # site en local : http://localhost:8000/
python -m pipeline.principal robustesse       # data/raw/ → data/interim/robustesse/, un rapport CSV par fichier
```

Les oppositions s'appliquent à l'export : après une nouvelle liste, relancer
le script puis `exporter`, sans repasser par `preparer`.

La lecture accepte les fins de ligne LF ou CRLF et les lignes en ASCII, UTF-8 ou
Latin-1 (fichiers annuels), et les compte.

`robustesse` est un diagnostic : il passe chaque fichier brut `.txt` de `data/raw/`
par les règles de la chaîne et écrit un rapport CSV par fichier (verdict de la
lecture, fins de ligne et encodages, dates, règles de lieu, lieux inconnus ou non
renseignés, zones sans ancre, doublons, exclusions), sans nom ni contenu de ligne.
La base complète partira des fichiers bruts, pas du Parquet agrégé de data.gouv.fr.

Les fichiers INSEE bruts vont dans `data/raw/` (non suivis par git).
`tests/test_regression.py` vérifie les chiffres de contrôle sur
`data/raw/deces-2026-m11.txt` ; il est sauté si ce fichier ou les sources des
contours (`data/raw/contours/`) sont absents. Les autres tests portent sur le
fichier d'essai (`docs/tests.md`).

Les fichiers de `web/data/` sont générés : les régénérer avant de déployer.
Le site est le dossier `web/` seul, statique, avec Leaflet et les polices (Roboto,
Merriweather) embarqués dans `web/lib/`.
Les tests du site tournent dans Edge ou Chrome sans fenêtre ; ils sont sautés si
aucun des deux n'est trouvé.

Sur la carte : choisir un mode et une zone (la carte se recentre sur la zone et
ses flux ; en vue d'ensemble, seuls les flux de la zone restent), régler dans la
colonne de gauche le seuil, le nombre maximum de flux, les gouttes, le tracé des
flux et des cercles et l'apparence (au curseur, ou en tapant une valeur exacte), puis lire la frise sous la carte : chaque personne avance de
son lieu de naissance à son lieu de décès au fil de sa vie, en avançant ou en
remontant le temps. Chaque zone a deux cercles, bleu pour les naissances et orange
pour les décès, qui se vident ou se remplissent ; les personnes nées et mortes dans
la même zone forment une goutte. Les « ? » expliquent les méthodes. Le tableau des
flux se trie, et survoler une ligne allume son flux. L'état (mode, zone, réglages,
sens) tient dans l'adresse.

Les contours des départements viennent des « Contours administratifs » d'Etalab
(ODbL) : le pied de page du site cite les sources et `zones.geojson` reste sous ODbL.
Les pays viennent de Natural Earth (domaine public), la Crimée étant rattachée à
l'Ukraine. L'ancre de chaque zone est le centroïde de son plus grand polygone, ou
une ancre manuelle (`data/ref/ancres_manuelles.csv`).
Règles et décisions du projet : l'essentiel dans `CLAUDE.md`, le détail dans `docs/decisions.md` ;
le fichier INSEE et sa robustesse dans `docs/robustesse.md`.
Mise en ligne sur alwaysdata : `docs/deploiement.md`.
