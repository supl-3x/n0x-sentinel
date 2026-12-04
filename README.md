# N0X Sentinel

Outil de surveillance d'intégrité de fichiers en C (Linux / WSL).

## Objectif

Créer une référence SHA-256 des fichiers réguliers d'un répertoire, puis comparer
son état ultérieur à cette référence afin de repérer des créations, suppressions
et modifications de contenu. C'est un prototype pédagogique de File Integrity
Monitoring (FIM), destiné à des répertoires de test autorisés.

## Installation

```sh
sudo apt install build-essential libssl-dev
make
make test
```

La compilation utilise C11 et OpenSSL EVP pour SHA-256.

## Démonstration locale, sans toucher à tes fichiers

```sh
make demo
```

Le script crée trois fichiers fictifs et une référence dans un dossier
temporaire. Il vérifie d’abord que rien n’a changé, puis modifie
`sub/config.txt`, supprime `old.txt` et crée `new.txt`. Le rapport final
affiche `MODIFIED`, `DELETED` et `NEW`, ainsi qu’un fichier inchangé.
Le dossier temporaire est automatiquement supprimé.

La commande `sentinel scan` renvoie `0` sans différence, `1` avec des
différences et `2` en cas d’erreur. La démonstration se termine avec succès
quand elle obtient le code `1` attendu ; elle échoue si le scénario ne se passe
pas comme prévu.

## Rapport JSON et options (v1.1)

```sh
./sentinel --help
./sentinel --version
make
sh scripts/demo.sh --json > report.json
```

Le JSON contient les événements, les compteurs, un horodatage UTC et la durée
écoulée de la lecture de la référence et de la collecte. Un scan détectant des
changements retourne toujours 1, même avec `--json`. Les noms sont encodés
byte par byte : les octets non ASCII sont représentés par `\u00XX`, ce qui
permet de les retrouver (par exemple avec `path.encode("latin-1")` en Python).
Le terminal interactif affiche des couleurs ; une sortie redirigée reste simple.
GitHub Actions compile et lance les tests à chaque push ou pull request.

## Architecture

- `src/main.c` : CLI et orchestration.
- `src/report.c` : comparaison, rapport terminal et JSON.
- `src/scanner.c` : parcours récursif, stockage dynamique et tri des entrées.
- `src/hash.c` : lecture par blocs et SHA-256 avec OpenSSL EVP.
- `src/baseline.c` : écriture et lecture de la référence, validation du format.
- `include/sentinel.h` : types et interfaces.
- `tests/test.sh` : tests d'intégration.

Le tri des chemins permet de comparer deux listes par fusion en O(n + m),
après un tri en O(n log n). Le coût du hachage dépend du volume de données lu.
Les chemins sont encodés en hexadécimal dans la référence pour gérer les noms
contenant des espaces ou des caractères spéciaux.

## Limites et sécurité

- Le CLI effectue un scan ponctuel ; le tableau de bord lance des scans périodiques, pas une surveillance temps réel.
- Seuls les fichiers réguliers sont comparés ; liens symboliques et fichiers
  spéciaux sont ignorés. Les permissions, propriétaires et dates ne sont pas suivis.
- Les erreurs de lecture interrompent l'analyse plutôt que de produire un faux
  rapport complet. Le parcours n'est pas conçu pour résister aux modifications
  concurrentes hostiles du système de fichiers.
- La référence n'est ni signée ni authentifiée : elle doit être protégée et créée
  à partir d'un état connu comme sain. La conserver hors du dossier surveillé
  ne suffit pas à la protéger contre un attaquant privilégié.
- Ce prototype ne remplace pas un outil FIM de production.

## Tableau de bord web local

La version affichée par `sentinel --version` correspond au moteur C (1.1.0), pas au tableau de bord.

Le moteur reste entièrement en C. Un adaptateur HTTP Python (bibliothèque
standard uniquement) appelle `sentinel scan ... --json` automatiquement et
met les résultats à disposition d'une page HTML/CSS/JavaScript locale.

```sh
make
python3 web/server.py
```

Ouvrir http://localhost:8080. Créer un dossier de démonstration autorisé et
indiquer son chemin Linux ainsi que celui de la baseline (hors dossier surveillé,
parent existant). Cocher la création de référence uniquement si l'état est sain.
Configurer et démarrer, puis arrêter ou reprendre depuis le navigateur.
Une référence existante n'est jamais écrasée. On peut aussi démarrer directement :

```sh
python3 web/server.py /chemin/vers/dossier-test /chemin/vers/reference --interval 2
```

Le serveur écoute uniquement sur 127.0.0.1. Les routes POST exigent une origine
locale identique et un en-tête spécifique ; aucune authentification locale.
Ne pas exposer ce prototype sur le réseau. Ctrl+C arrête le serveur au premier
plan. `--port 8081` change le port. L'API `/api/status` expose le rapport, les
30 derniers scans et les 100 dernières transitions OPENED/RESOLVED. Les routes
POST `/api/configure`, `/api/stop` et `/api/start` pilotent le monitoring.

SQLite conserve jusqu'à 500 scans et 1000 transitions par identité de référence
(chemin, métadonnées du fichier) dans `~/.local/state/n0x-sentinel/history.sqlite3`.
Utiliser `--db CHEMIN` pour choisir une autre base hors du dossier surveillé.
Après redémarrage, sélectionner de nouveau la même référence pour retrouver son
historique ; la configuration ne redémarre pas seule. Un écart persistant ne
crée pas un nouvel incident à chaque scan ; le retour à l'état initial produit
une transition RESOLVED. Un changement de contenu qui reste MODIFIED n'est pas
un nouvel incident. Les transitions sont observées, pas des preuves d'attaque.

Les scans sont périodiques et relisent les fichiers ; un changement transitoire
entre deux scans peut passer inaperçu. Une erreur conserve le dernier rapport
valide avec avertissement. La baseline n'est ni signée ni authentifiée ; elle
ne doit pas être modifiée pendant la surveillance. Le serveur n'est pas un
outil de production et utilise les droits du compte qui le lance. Ne surveiller
que des fichiers de démonstration ou explicitement autorisés.

Tests :

```sh
make test
python3 tests/test_web.py
python3 tests/test_control.py
```
