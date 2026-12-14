# Projet webmapping décès

Carte web animée tirée du fichier INSEE des personnes décédées. Chaque personne part de son lieu de naissance à sa date de naissance et arrive à son lieu de décès à sa date de décès (« trajectoire de vie »). Prototype sur un mois (novembre 2026), cible : toute la base depuis 1970, environ 26 millions de décès.

Analyse complète : https://claude.ai/artifact/RhLfAMbuJYhe6vNMAodrCM

Langue du projet : français (code, commentaires, messages de commit).

## Décisions prises

Ne pas les changer sans demander à Romain.

- Chaque lieu est ramené à une zone : département (métropole et DROM), collectivité d'outre-mer ou pays.
- Noms et prénoms sont lus puis jetés : jamais stockés, jamais écrits sur disque.
- Les décès présents dans le fichier des oppositions de l'INSEE sont exclus.
- Dates incomplètes : jour 00 → 1er du mois ; mois 00 → 1er janvier. Année inconnue, date impossible ou naissance après le décès → personne exclue de l'animation et comptée à part.
- Les personnes sont regroupées en paquets (voir « Paquets ») ; le sexe fait partie de la clé.
- Modes du prototype : « où sont mortes les personnes nées ici ? » (lecture en avançant), « où sont nées les personnes mortes ici ? » (lecture en remontant), vue d'ensemble. « Restés sur place » et « solde par zone » viendront après le prototype.
- Les personnes nées et mortes dans la même zone forment un arc en boucle sur cette zone, masquable par un filtre.
- Pas de backend : pipeline Python en local, site statique (Leaflet) déployé sur alwaysdata (offre gratuite, 1 Go).
- Contours des pays : Natural Earth au 1:50m, pas au 1:110m, auquel manquent les Comores, Maurice, Monaco et le Cap-Vert. Jointure sur `ISO_A3_EH`, car `ISO_A3` vaut -99 pour la France et la Norvège. Le code ISO3 d'un pays vient de la table des pays (voir « Pays »).
- Contours des départements : IGN Admin Express (data.gouv.fr, licence ODbL).
- Ancres des zones : la capitale pour un pays (Natural Earth, populated places au 1:50m) ; `polylabel` de shapely plutôt que le centroïde pour les zones françaises et les pays sans capitale ; les ancres manuelles passent avant les deux.
- Lecture du temps : « nées ici » et la vue d'ensemble se lisent en avançant, « mortes ici » en remontant ; le sens peut être inversé.

## Le fichier INSEE

Une ligne par décès, en largeur fixe. Les lignes réelles font 198 caractères (176 utiles + 22 espaces), en ASCII, avec des fins de ligne LF. Accepter toute ligne de 176 à 198 caractères.

| Champ | Positions | Tranche Python |
|---|---|---|
| nom (`NOM*PRENOMS/`) | 1-80 | `[0:80]` |
| sexe (1 homme, 2 femme) | 81 | `[80:81]` |
| date_naissance (AAAAMMJJ) | 82-89 | `[81:89]` |
| code_lieu_naissance | 90-94 | `[89:94]` |
| commune_naissance (libellé) | 95-124 | `[94:124]` |
| pays_naissance (libellé) | 125-154 | `[124:154]` |
| date_deces (AAAAMMJJ) | 155-162 | `[154:162]` |
| code_lieu_deces | 163-167 | `[162:167]` |
| numero_acte | 168-176 | `[167:176]` |

Lecture stricte : une ligne hors de 176 à 198 caractères, ou dont le sexe n'est ni 1 ni 2, arrête la lecture avec son numéro de ligne, sans jamais citer son contenu ; un fichier en CRLF est refusé. Le sexe est converti en entier dès la lecture.

Pièges vérifiés sur `deces-2026-m11.txt` :

- Les codes de naissance sont souvent ceux de l'époque, pas ceux du COG actuel, contrairement à la documentation. Ne jamais déduire le département des deux premiers caractères sans passer par les règles ci-dessous : 91352 à 94352 = Algérie française ; 75012 = Boulogne-Billancourt (92) ; 78018 = Argenteuil (95) ; 20004 = Ajaccio (2A).
- Les codes 98501 à 98506 désignent soit une commune de Mayotte, soit l'Indochine ou Pondichéry : seul le libellé de la commune tranche. Les autres codes 985XX sont d'anciens codes de Mayotte (avant 2011).
- Le libellé du pays peut être vide alors que le code 99XXX est bon.
- Un fichier mensuel suit la date d'enregistrement : il contient aussi des décès plus anciens, et une même personne peut y figurer deux fois.

## Règles

### Zones

Identifiants : `DEP:69`, `DEP:2A`, `DEP:974` (départements et DROM 971, 972, 973, 974 et 976), `COM:987` (collectivités 975, 977, 978, 984, 986, 987, 988, 989 ; 985 n'en est pas une), `PAYS:99352` (code pays INSEE), `PAYS:INCONNU`, `INCONNU`.

### Lieux, dans cet ordre

1. `data/ref/cas_speciaux.csv` : d'abord la clé (code, libellé exact de la commune), puis (code, `*`), puis les motifs (code terminé par des X, libellé `*`), du plus précis au plus large. Le motif `985XX` donne `DEP:976` quand aucune ligne exacte ne s'applique : « EX-TONKIN », « PONDICHERY »… restent des pays.
2. Code commençant par 99 → `PAYS:<code>`.
3. Code présent dans `data/ref/communes.json` → zone de son champ `departement` : `COM:` pour les collectivités (975, 977, 978, 984, 986, 987, 988, 989), `DEP:` sinon.
4. Code présent dans le champ `anciensCodes` d'une commune → zone de cette commune.
5. Préfixe (2 caractères, ou 3 pour 97 et 98) qui est un département ou une collectivité existants → cette zone.
6. Sinon → `INCONNU`, compté mais jamais dessiné.

Chaque personne garde la règle appliquée : `cas_special`, `pays`, `code_actuel`, `ancien_code`, `prefixe` ou `inconnu`. Les lignes de `cas_speciaux.csv` au statut `a_decider` sont des choix par défaut à confirmer avec Romain. Le lieu de décès n'a pas de libellé : pour lui, seules les lignes `*` et les motifs de la table s'appliquent.

### Pays

Code pays INSEE (99XXX) → ISO 3166-1 alpha-3 : `pipeline/pays.py`, d'après `data/ref/v_pays_territoire_2026.csv` (COG de l'INSEE, pays et territoires étrangers au 1er janvier 2026, https://www.insee.fr/fr/statistiques/fichier/8740222/v_pays_territoire_2026.csv), colonne `CODEISO3`.

- Le fichier est gardé octet pour octet, CRLF compris (règle `-text` du `.gitattributes`) ; les tests figent son empreinte.
- Un territoire (`ACTUAL` = 4) a son propre code et, s'il existe, son propre ISO3 ; `CRPAY` donne son pays de rattachement.
- Pas d'ISO3 pour un code absent du fichier ou dont `CODEISO3` est vide.
- Zones de novembre 2026 sans ISO3, décisions de Romain :
  - `PAYS:99143` (« CHYPRE EUROPE », ancien code, 1 naissance) → `PAYS:99254` (Chypre, `CYP`), par une ligne de `cas_speciaux.csv`.
  - `PAYS:99157` (Kosovo, 7) : contour Natural Earth `KOS` (`ADM0_A3`), par la table de secours (voir « Contours et ancres »).
  - `PAYS:99237` (« COREE », Corée d'avant la partition, absente du COG 2026, 4) : Corée du Sud (`KOR`) par convention, par la table de secours. La zone reste distincte de `PAYS:99239` : elle prend l'ancre de la Corée du Sud, pas son contour.
  - `PAYS:99425` (territoires britanniques des Antilles et Bermudes, 6) : ancre manuelle dans les Caraïbes, sans contour.
  - `PAYS:INCONNU` : jamais dessiné.

### Dates

Qualités : `complete`, `jour_impute`, `mois_impute`, `annee_inconnue`, `invalide`. Mois 00 → 1er janvier, le jour est alors ignoré (`19350015` → 1935-01-01).

Motifs d'exclusion : `opposition`, `annee_inconnue`, `date_invalide`, `naissance_apres_deces`. Une personne a au plus un motif : le premier qui s'applique, dans cet ordre. Un doublon est compté comme doublon, pas comme exclusion.

### Doublons

Clé : empreinte SHA-256 de (nom, date de naissance brute, code de naissance, date de décès brute, code de décès), calculée à la lecture ; le nom est jeté ensuite. La deuxième occurrence est retirée. L'empreinte n'est jamais exportée.

### Oppositions

Fichier des oppositions à la rediffusion centralisées par l'INSEE, publié dans le jeu data.gouv.fr « Fichier des personnes décédées » sous le nom `fichier-opposition-deces-AAMMJJ.csv` : UTF-8 avec BOM, séparateur `;`, colonnes « Date de décès », « Code du lieu de décès », « Numéro d'acte de décès » (2 226 lignes dans la version du 9 décembre 2026).

- Jointure sur (date_deces, code_lieu_deces, numero_acte), espaces autour retirés ; le numéro d'acte perd aussi ses zéros de tête. Même normalisation des deux côtés.
- `python scripts/telecharger_oppositions.py` télécharge la version la plus récente et la convertit au format interne (celui de `tests/fixtures/oppositions_synthetique.csv`) dans `data/interim/oppositions.csv`.
- Les oppositions s'appliquent à l'export, pas à la préparation : le Parquet des personnes est écrit avant ce filtre et garde la clé (date de décès brute, lieu, numéro d'acte). Une nouvelle liste ne demande que de relancer `exporter`, sans relire le brut. Sans fichier d'oppositions, `exporter` refuse de tourner.

### Paquets

Un paquet regroupe les personnes qui ont la même zone de naissance, la même zone de décès, la même période de naissance, la même période de décès et le même sexe. Son poids est leur nombre.

- Index de mois : année × 12 + (mois − 1).
- Maille = (pas de naissance, pas de décès), en mois. Période = index // pas × pas.
- Prototype : maille (1, 1). Base complète : (60, 12) envisagée, à confirmer.
- Un paquet part au milieu de sa période de naissance et arrive au milieu de sa période de décès.
- Les modes ne changent pas les paquets : « nés ici » charge ceux dont la zone de naissance est la zone cliquée, « morts ici » ceux dont la zone de décès l'est, la vue d'ensemble les charge tous.

### Pipeline

```
python scripts/telecharger_oppositions.py   # data.gouv.fr → data/interim/oppositions.csv
python -m pipeline.principal preparer       # brut → data/interim/personnes-2026-m11.parquet
python -m pipeline.principal exporter       # Parquet + oppositions → web/data/paquets-2026-m11.json
python scripts/telecharger_contours.py      # Etalab et Natural Earth → data/raw/contours/
python -m pipeline.principal contours       # contours + data/ref → web/data/zones.geojson
python scripts/servir.py                    # site en local : http://localhost:8000/
```

`preparer` accepte `--brut` et `--personnes` ; `exporter` accepte `--personnes`, `--oppositions`, `--sortie` et `--maille NAISSANCE DECES` (défaut : 1 1) ; `contours` accepte `--sources` et `--sortie`.

Le Parquet garde une ligne par enregistrement lu, doublons et exclusions compris, sans nom ni empreinte : sexe, dates imputées et qualités, codes, zones et règles des deux lieux, doublon, motif d'exclusion lié aux dates, clé d'opposition. Il reste en local ; seul le JSON part sur le site.

### Export

JSON pour le site, compact :

- `version` : 1, à augmenter si la structure change.
- `maille` : `{"naissance": pas, "deces": pas}`, en mois.
- `comptes` : personnes comptées à part (doublons, exclusions par motif).
- `zones` : identifiants triés ; `paquets` : 6 entiers par paquet, dans l'ordre de `colonnes` (rang de la zone de naissance, rang de la zone de décès, début de période de naissance, début de période de décès, sexe, poids).

Les périodes sont des index de mois ; le site calcule le milieu avec la maille. Les paquets `INCONNU` sont exportés, jamais dessinés. Seules ces colonnes sortent.

Prototype : un seul fichier pour le mois. Base complète : l'export sera découpé en un fichier par zone.

Les fichiers de `web/data/` (JSON et GeoJSON) sont générés : git les ignore, il faut les régénérer avant de déployer.

### Contours et ancres

`pipeline/contours.py` écrit `web/data/zones.geojson`, indépendant du mois : toutes les zones possibles.

Sources, téléchargées par `python scripts/telecharger_contours.py` dans `data/raw/contours/` (non suivi par git) et figées par leur empreinte SHA-256 dans `pipeline/contours.py` ; `contours` refuse une source dont l'empreinte a changé :

- Départements et collectivités : « Contours administratifs » d'Etalab sur data.gouv.fr (ODbL), tirés d'IGN Admin Express COG, généralisés à 1 000 m : `departements-1000m.geojson.gz` de l'édition 2026. 109 entités (101 départements, 8 collectivités dont Clipperton), propriétés `code` et `nom`.
- Pays : Natural Earth 1:50m, `ne_50m_admin_0_countries.geojson` de la version 5.1.2 (domaine public).
- Capitales : Natural Earth 1:50m, `ne_50m_populated_places.geojson` de la version 5.1.2 (domaine public). La couche 1:10m a les mêmes capitales (202 d'État, 28 de territoire) : le 1:50m suffit.

Contour d'une zone :

- Département ou collectivité : son contour Etalab. Celui des Terres australes (`COM:984`) est coupé sous −60° (`COUPURES_SUD` dans `pipeline/contours.py`) : la Terre Adélie en est retirée, Kerguelen, Crozet, Amsterdam et les îles Éparses restent.
- Pays de la table de secours (`data/ref/secours_natural_earth.csv`) : l'entité Natural Earth désignée par `ADM0_A3`. Si un pays l'a déjà pour contour, la zone n'en prend que l'ancre.
- Autre pays : l'union des entités Natural Earth dont `ISO_A3_EH` vaut son ISO3 (l'Australie en a trois). Si plusieurs codes INSEE ont le même ISO3, seul le code sans pays de rattachement prend le contour : `PAYS:99313` (territoires espagnols d'Afrique du Nord) et `PAYS:99319` (Açores et Madère) n'en ont pas.

Ancre d'une zone : l'ancre manuelle (`data/ref/ancres_manuelles.csv`) si elle existe ; sinon, pour un pays, sa capitale ; sinon l'ancre calculée. Une ancre manuelle remplace l'ancre d'une zone qui a un contour, et doit tomber dans ce contour ; elle peut aussi donner une ancre à une zone sans contour. Une zone sans contour ni ancre n'est pas dessinée. Les zones françaises n'ont jamais de capitale pour ancre.

- Capitale d'un pays : un lieu de classe (`FEATURECLA`) « Admin-0 capital » (capitale d'État), à défaut « Admin-0 region capital » (capitale de territoire : Nuuk, Oranjestad…), dont l'`ADM0_A3` vaut l'ISO3 du pays ou l'`ADM0_A3` de son contour (pour la table de secours, celui de la table). Juba est rangée sous `SSD`, le contour du Soudan du Sud sous `SDS` : les deux codes sont essayés. À classe égale, la capitale principale passe avant (`CAPALT` = 0, puis `ADM0CAP` = 1), puis la plus peuplée (`POP_MAX`) : La Paz plutôt que Sucre, Pretoria plutôt que Bloemfontein, Abidjan plutôt que Yamoussoukro. Pour la Palestine, la règle donnerait Gaza (deux capitales de territoire, Gaza la plus peuplée) : une ancre manuelle la met à Ramallah. L'ancre est le point du lieu, arrondi à 4 décimales ; elle peut tomber un peu hors du contour généralisé (port, île).
- Pays sans capitale dans la couche, qui gardent l'ancre calculée : Féroé (99158), Sainte-Hélène (99306), Territoire britannique de l'océan Indien (99308), Sahara occidental (99389, sa capitale n'est qu'une « capital alt »), Saint-Martin néerlandais (99445), Pitcairn (99503), Nauru (99507), Cook (99520), Niue (99521), Antarctique (99699).
- Ancres manuelles, toutes décidées par Romain : `COM:984` au centre de la Grande Terre des Kerguelen, `PAYS:99133` à Gibraltar (absent du 1:50m), `PAYS:99261` (Palestine) à Ramallah, `PAYS:99425` à Road Town.
- La table de secours ne porte que sur des zones `PAYS:` ; les ancres manuelles, sur toute zone dessinable.
- Les deux tables ont une colonne `statut` : `verifie` (décidé par Romain) ou `a_decider` (choix par défaut à confirmer).

Les entités Natural Earth françaises (`SOV_A3` = `FR1`) sont écartées : la France est faite de ses départements et collectivités, et `PAYS:99100` n'a pas de zone. Les entités qui ne sont le contour d'aucune zone (Somaliland, Chypre du Nord, Porto Rico, Bermudes…) restent en fond de carte.

- Ancre calculée (zones françaises, pays sans capitale) : pôle d'inaccessibilité (`polylabel` de shapely) du plus grand polygone de la zone, en surface réelle (le continent plutôt que le Svalbard). Il est calculé en Web Mercator, la projection de la carte, latitudes bornées à ±85,05°, et arrondi à 4 décimales.
- Contours : coordonnées calées au millième de degré (environ 100 m), géométries gardées valides.
- GeoJSON : une entité par zone, propriétés `zone`, `nom` et `ancre` (`[longitude, latitude]`), géométrie nulle pour une zone sans contour ; puis le fond de carte, avec `zone` et `ancre` nulles.
- `zones.geojson` contient des données Etalab : il est sous ODbL (voir « Sources et licences »).

### Site

`web/` est le seul dossier déployé : `index.html`, `css/carte.css`, `js/flux.js` (calculs, sans Leaflet ni DOM), `js/carte.js` (dessin et commandes), `js/animation.js` (frise et animation), `lib/leaflet/` et `data/`. Pas de CDN : Leaflet 1.9.4 est embarqué tel que publié sur npm (archive `leaflet-1.9.4.tgz`, intégrité sha512 vérifiée ; licence BSD-2, fichier `LICENSE` gardé). Essai en local : `python scripts/servir.py`, puis http://localhost:8000/ (les modules et les données ne se chargent pas depuis `file://`).

Carte (prototype, étapes 8 et 9) :

- Fond : les entités de `zones.geojson`, terre grise sur mer claire, sans tuiles. Les zones sont cliquables (ou choisies dans une liste) ; une zone sans contour est un point cliquable à son ancre.
- Modes : « nées ici » (arcs vers les zones de décès), « mortes ici » (arcs depuis les zones de naissance), vue d'ensemble (flux entre zones différentes d'au moins un seuil de personnes). Arcs et totaux : toutes périodes et sexes confondus.
- Seuil de la vue d'ensemble : un curseur parmi 1, 2, 3, 5, 10, 20, 50 et 100 personnes par flux, 10 par défaut (618 arcs sur 7 532 pour novembre 2026), affiché seulement dans ce mode avec le nombre d'arcs tracés. Il ne touche que les arcs : cercles, totaux, tableau et animation gardent toutes les personnes.
- Recentrage : choisir une zone (carte, liste ou cercle) ou un mode, quand une zone est choisie, cadre la zone et les autres bouts de ses flux, des plus forts aux plus faibles, jusqu'à 95 % des personnes (`cadre` dans `flux.js`), avec le contour de la zone s'il fait moins de 15° de côté (l'Algérie est cadrée par sa capitale). Zoom 7 au plus. Pas de recentrage en vue d'ensemble, ni en changeant le seuil, le sens ou les boucles.
- Cercles à surface proportionnelle au nombre de personnes ; arcs et boucles d'épaisseur proportionnelle à sa racine. Les arcs sont des courbes de Bézier tracées en Web Mercator, bombées à gauche de leur trajet. Les boucles (nées et mortes dans la même zone) sont des cercles posés sur l'ancre, masquables par une case à cocher qui retire ces personnes des arcs, des cercles, des totaux et de l'animation.
- Les cercles sont au bout d'arrivée de la lecture : zones de décès en avançant, zones de naissance en remontant. Ce sont des anneaux (Leaflet, cliquables, totaux) que l'animation remplit.
- Une seule teinte pour les flux (bleu `#257de0`, `#338ced` en sombre : contraste ≥ 3:1 sur la terre et sur la zone choisie). Mode sombre choisi, par `prefers-color-scheme`.
- Le panneau donne le résumé, la légende et un tableau des flux (100 lignes en vue d'ensemble). Les personnes dont l'autre lieu n'a pas d'ancre (`PAYS:INCONNU`) sont comptées, pas dessinées. Les comptes à part (doublons, oppositions) sont rappelés.
- L'état tient dans l'adresse : `#mode=nes_ici&zone=DEP:75&boucles=0&seuil=50&sens=remonter`, les valeurs par défaut n'y étant pas écrites ; sans état, vue d'ensemble. Changer de mode remet le sens par défaut du mode. La date de la frise n'est pas dans l'adresse.
- Les noms viennent des données : ils sont insérés comme texte, jamais comme HTML.

Frise et animation (étape 9, `js/animation.js`) :

- Frise sous la carte : lecture et pause, curseur de date au mois près, date affichée (« mars 1952 »), sens (en avançant, de la naissance au décès ; en remontant, du décès à la naissance), vitesse (1, 2, 5, 10 ou 20 ans par seconde, 5 par défaut), et à la date affichée le nombre de personnes en vie, mortes et pas encore nées (leur somme est le total du mode).
- Temps : index de mois réels. Un paquet naît au milieu de sa période de naissance et meurt au milieu de sa période de décès (`milieu`, avec la maille de l'export). La frise va d'un mois entier avant la première naissance à un mois entier après le dernier décès de la sélection (`bornesTemps`).
- À la date t, un paquet en vie (naissance ≤ t < décès) est un point sur son arc, à la fraction de sa vie écoulée (`fraction`, `pointBezier`), ou sur sa boucle s'il reste dans sa zone (`pointDeBoucle`). Point de 2 px de rayon pour une personne, surface proportionnelle au poids, liseré couleur du fond ; au-delà de 5 000 trajets (vue d'ensemble), carrés de 1,25 px translucides, dont la superposition fonce la couleur.
- En avançant, les personnes mortes s'accumulent en cercles pleins à leur zone de décès ; en remontant, les personnes pas encore nées à leur zone de naissance (`cumulsA`), à la même échelle que les anneaux. Au bout de la lecture, cercles pleins et anneaux coïncident.
- La frise s'ouvre au bout de la lecture (fin en avançant, début en remontant) : la carte montre alors les totaux. Pendant l'animation, arcs et boucles s'estompent et servent de rails. « Lire » au bout repart du début de la lecture. Changer de mode, de zone ou de sens arrête la lecture et revient au bout ; masquer les boucles garde la date.
- Dessin : un canvas dans un calque Leaflet propre (au-dessus des flux, sous les infobulles, sans interaction), recalé sur le conteneur à chaque image, caché pendant l'animation du zoom (`leaflet-zoom-hide`). Ancres projetées en Web Mercator une fois, puis passage des mètres aux pixels par une affinité recalculée à chaque image.
- Coût mesuré dans Edge sans fenêtre ni GPU : environ 38 ms par image en vue d'ensemble (51 703 paquets), dont 4 ms de calcul ; 2 ms pour Paris. Pour la base complète, il faudra un autre rendu (WebGL) ou moins de points.

### Sources et licences

Pied de page du site (`web/index.html`), à garder à jour :

- Décès : Insee, Fichier des personnes décédées (data.gouv.fr), fichier de novembre 2026, Licence Ouverte 2.0 ; décès en opposition exclus, aucun nom conservé.
- Codes des pays : Insee, Code officiel géographique 2026, Licence Ouverte 2.0.
- Départements et collectivités : Etalab, Contours administratifs 2026, d'après IGN Admin Express COG, ODbL.
- Pays et capitales : Natural Earth 1:50m, domaine public.
- `zones.geojson` est diffusé sous ODbL (base dérivée des contours Etalab).
- Carte : Leaflet. Le contrôle d'attribution de la carte reprend en bref Etalab, l'IGN (ODbL) et Natural Earth.

## Architecture

```
Projet_webmapping_deces/
├── CLAUDE.md
├── README.md
├── pyproject.toml            # dépendances et configuration de pytest
├── .gitignore                # exclut data/ (sauf data/ref/), web/data/*.json et web/data/*.geojson
├── .gitattributes            # LF forcé (Git pour Windows convertit en CRLF), sauf référentiels officiels et web/lib/
├── data/
│   ├── raw/                  # fichiers INSEE bruts (deces-2026-m11.txt) ; contours/ : sources des contours
│   ├── ref/                  # communes.json (6.1.0), cas_speciaux.csv, v_pays_territoire_2026.csv,
│   │                         # secours_natural_earth.csv, ancres_manuelles.csv
│   └── interim/              # oppositions.csv, personnes-2026-m11.parquet (sans nom, avant oppositions)
├── scripts/
│   ├── telecharger_oppositions.py   # data.gouv.fr → data/interim/oppositions.csv
│   ├── telecharger_contours.py      # Etalab et Natural Earth (pays, capitales) → data/raw/contours/, empreintes vérifiées
│   └── servir.py                    # sert web/ en local, types MIME fixés
├── pipeline/
│   ├── __init__.py
│   ├── lecture.py            # largeur fixe → enregistrements sans nom + clé de doublon
│   ├── dates.py              # lecture des dates, imputation, qualité
│   ├── lieux.py              # code + libellé → zone et règle appliquée
│   ├── pays.py               # code pays INSEE → ISO3
│   ├── doublons.py
│   ├── oppositions.py        # formats INSEE et interne, jointure
│   ├── paquets.py            # regroupement à une maille donnée
│   ├── export.py             # JSON pour le site, écrit dans web/data/
│   ├── contours.py           # contours et ancres (capitales, polylabel, manuelles) des zones → GeoJSON du site
│   └── principal.py          # preparer : brut → Parquet ; exporter : Parquet + oppositions → JSON ; contours
├── tests/
│   ├── fixtures/             # deces_synthetique.txt, attendus.csv, oppositions_synthetique.csv
│   ├── test_communes.py      # communes.json : version 6.1.0 figée, structure, zones du fichier d'essai
│   ├── test_lecture.py
│   ├── test_dates.py
│   ├── test_lieux.py
│   ├── test_pays.py          # table des pays : version 2026 figée, ISO3, zones sans ISO3
│   ├── test_doublons.py
│   ├── test_oppositions.py
│   ├── test_paquets.py
│   ├── test_export.py
│   ├── test_contours.py      # ancres, tables de data/ref, zones fabriquées ; vrais contours si téléchargés
│   ├── test_principal.py     # chaîne sur le fichier d'essai (attendus.csv), Parquet, preparer, exporter, contours
│   ├── test_integration.py   # sur data/raw/deces-2026-m11.txt, sauté si le fichier est absent
│   ├── test_web.py           # pied de page, Leaflet embarqué ; flux.js, la page, la frise et le seuil dans Edge ou Chrome sans fenêtre
│   └── web/test_flux.html    # tests de web/js/flux.js, lancés par test_web.py
└── web/                      # seul dossier déployé sur alwaysdata
    ├── index.html            # panneau, carte, frise, pied de page des sources
    ├── css/carte.css
    ├── js/
    │   ├── flux.js           # agrégation, échelles, seuil, cadrage, arcs, temps, état de l'adresse (sans Leaflet ni DOM)
    │   ├── carte.js          # Leaflet : fond, zones, flux, recentrage, panneau, commandes
    │   └── animation.js      # frise du temps, points et cercles animés sur un canvas
    ├── lib/leaflet/          # Leaflet 1.9.4 embarqué (BSD-2)
    └── data/                 # paquets-2026-m11.json, zones.geojson (générés, ignorés par git)
```

## Tests

- Fichier d'essai : `tests/fixtures/deces_synthetique.txt`, 29 lignes fabriquées (aucune personne réelle). `tests/fixtures/attendus.csv` donne pour chaque ligne les dates, qualités, zones, règle de lieu, exclusion et doublon attendus : chaque brique doit retrouver exactement ces valeurs.
- Paquets sur le fichier d'essai (25 personnes après retrait du doublon et des 3 exclusions) : maille (1, 1) → 25 paquets ; maille (60, 12) → 23 paquets, dont un de poids 3 (lignes 27 à 29).
- Oppositions : avec `oppositions_synthetique.csv`, la ligne 2 est exclue avec le motif `opposition` ; il reste 24 personnes.
- Invariant, à chaque maille et dans chaque mode : somme des poids = nombre de personnes retenues.

### Chiffres de contrôle sur `data/raw/deces-2026-m11.txt`, avant oppositions

- 55 249 lignes, toutes de 198 caractères.
- Dates de naissance : 54 967 `complete`, 265 `mois_impute`, 17 `jour_impute`. Dates de décès : 1 `jour_impute`. Aucune exclusion.
- 2 doublons, soit 55 247 personnes retenues.
- Règle du lieu de naissance : `code_actuel` 44 043, `pays` 6 951, `ancien_code` 3 260, `cas_special` 983, `prefixe` 12, `inconnu` 0. (Avant la ligne 99143 → Chypre de `cas_speciaux.csv` : `pays` 6 952 et `cas_special` 982.)
- Zones de naissance les plus fréquentes : `DEP:75` 2 989, `DEP:59` 2 367, `PAYS:99352` 1 959, `DEP:62` 1 573.
- Zones de décès les plus fréquentes : `DEP:59` 2 002, `DEP:13` 1 687, `DEP:75` 1 459, `DEP:33` 1 291.
- Paquets : 51 714 à la maille (1, 1), 24 827 à la maille (60, 12).
- Toutes les zones du mois, sauf `INCONNU` et `PAYS:INCONNU`, ont une ancre ; trois n'ont pas de contour : `PAYS:99133`, `PAYS:99237` et `PAYS:99425`.

Pour information, pas un chiffre de contrôle : avec les oppositions du 9 décembre 2026, 11 décès sont exclus et 55 236 personnes retenues.

## Démarrage

Pour la première session, dans l'ordre, en s'arrêtant après chaque étape pour que Romain relise :

1. Créer l'arborescence, un environnement virtuel, `pyproject.toml` (pandas 3 et pyarrow ; pytest dans le groupe `dev`), le `.gitignore`, le `.gitattributes` et un dépôt git local.
2. Télécharger `communes.json` du paquet npm `@etalab/decoupage-administratif`, version 6.1.0, dans `data/ref/` : archive https://registry.npmjs.org/@etalab/decoupage-administratif/-/decoupage-administratif-6.1.0.tgz, fichier `package/data/communes.json`.
3. Écrire `lecture.py` et ses tests, puis `dates.py`, `lieux.py`, `doublons.py`, `oppositions.py`, `paquets.py` et `export.py` : chaque fois, le test d'abord, sur le fichier d'essai.
4. Écrire `test_integration.py` et vérifier les chiffres de contrôle sur le vrai fichier.
5. Ensuite seulement : exporter le JSON du mois pour le site.
6. Table des pays INSEE vers ISO3, à partir de `v_pays_territoire_2026.csv` (colonne `CODEISO3`), avec ses tests.
7. Contours et ancres des zones : `pipeline/contours.py`, ses tables de secours et d'ancres manuelles, ses tests.
8. Carte Leaflet sans animation : fond, zones cliquables, choix du mode, cercles et arcs pondérés, pied de page des sources.
9. Ancres des pays à leur capitale, recentrage sur la zone choisie, seuil de la vue d'ensemble ; frise du temps et animation des points dans les deux sens.

État au 14 décembre 2026 : étapes 1 à 9 faites, premier commit local « Prototype mensuel » sur `main`.

- `web/data/paquets-2026-m11.json` : maille (1, 1), 51 703 paquets, 55 236 personnes (oppositions du 9 décembre 2026 : 11 exclues), 254 zones (99143 rejoint Chypre), 1,25 Mo (185 Ko compressé).
- `web/data/zones.geojson` : 323 zones (109 françaises, 214 pays), dont 3 sans contour, et 21 entités de fond ; 2,0 Mo (641 Ko compressé), dont 82 % pour les pays.

Plus tard : « restés sur place » et « solde par zone », puis la base complète (export par zone, rendu de l'animation à revoir).

## Conventions

- Python 3.11 ou plus. Petites fonctions pures, une brique par module, annotations de type.
- Dépendances : pandas 3 (`pandas>=3,<4` ; les colonnes de texte y sont par défaut de type `str`, pas `object`), pyarrow et shapely 2 ; pytest est dans le groupe `dev`. Installation : `python -m pip install -e ".[dev]"` dans `.venv/`.
- Aucun nom ni empreinte de nom dans les sorties (Parquet, JSON, journaux). Le numéro d'acte reste dans le Parquet local, jamais dans le JSON.
- Seul `test_integration.py` lit le vrai fichier INSEE. Les tests sur les vrais contours sont sautés si `data/raw/contours/` est vide ; ceux du site, si ni Edge ni Chrome n'est trouvé (variable `NAVIGATEUR` pour en désigner un) ou si `web/data/` n'est pas généré.
- JavaScript : modules ES sans outil de construction ; les calculs vont dans `flux.js` (fonctions pures, sans Leaflet ni DOM), testés par `tests/web/test_flux.html` ; `carte.js` et `animation.js` ne font que dessiner et relier les commandes.
- Ne jamais modifier `tests/fixtures/attendus.csv` pour faire passer un test : signaler l'écart à Romain.
- Sous Windows, le `grep` de Git Bash retire les `\r` : vérifier les fins de ligne avec Python, pas avec `grep`.
