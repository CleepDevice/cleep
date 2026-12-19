# Dépendances de test Cleep — évolution

Status: reporté. Les tests d’apps passent aujourd’hui par chance.  
Target: prochaine release Cleep.

## Décision actuelle

On ne change rien pour l’instant. `pytest` est présent sur le Pi developer et dans l’image CI `cleep/cleep`, mais pas parce que le chemin de test des apps l’installe.

## Pourquoi ça marche aujourd’hui

`parameters` installe `pycountry-convert==0.7.2`. Le wheel PyPI déclare `pytest`, `pytest-cov` et `pytest-mock` dans `Requires-Dist`, alors que le runtime n’en a pas besoin. Sur Python 3.9, `pycountry_convert` importe `pycountry` et `functools.lru_cache`.

Conséquence : `modtests` trouve `pytest` sans l’installer lui-même. `coverage` vient de `cleepcli` (`coverage>=7.2.7,<8.0.0`).

## Split voulu

Deux fichiers distincts :

- `requirements.txt` : runtime Cleep, installé par le `.deb`
- `requirements-test.txt` : outils de test uniquement

Aujourd’hui `requirements-test.txt` commence par `-r requirements.txt`. `pip install -r requirements-test.txt` réinstalle donc aussi le runtime. La CI core s’appuie sur ce raccourci. Ce n’est pas le split d’origine.

Contenu test actuel :

- `boddle==0.2.9`
- `responses==0.26.3`
- `coverage==7.10.7`
- `pytest>=8.3,<9`

## À faire à la prochaine release

1. **Installer les outils de test pour les apps**, depuis `requirements-test.txt`, sans réinstaller `requirements.txt`.
   - Lignes à installer : `boddle`, `responses`, `coverage`, `pytest`.
   - Le faire dans `modtests` / `cimodinstall`, pour le Pi developer et la CI apps.
   - Lire le fichier à la racine du dépôt Cleep (`REPO_DIR`, sur le Pi `/root/cleep-dev/requirements-test.txt`). `CORE_SRC` pointe vers le package Python `/root/cleep-dev/cleep`, où ce fichier n’existe pas.
   - En CI apps, le dépôt Cleep n’est pas cloné. Il faut récupérer `requirements-test.txt` de la version de Cleep testée, rc ou release.
   - Le CLI local 1.50.25 n’installe aujourd’hui que `boddle` et `responses`, et saute volontairement `pytest` et `coverage`.

2. **Garder le split des deux fichiers.**
   - Retirer `-r requirements.txt` de `requirements-test.txt`, ou cesser de s’en servir comme install unique.
   - La CI core devra alors installer explicitement `requirements.txt` puis `requirements-test.txt`.

3. **Une seule source de vérité pour la version de `coverage`.**
   - Le pin exact reste `coverage==7.10.7` dans `requirements-test.txt`.
   - `cleepcli` garde une plage compatible.
   - Le tracer C n’est pas une autre version : c’est une recompilation armv7l. Après l’install du pin, recompiler cette même version avec `--no-binary=coverage`. Aujourd’hui la CI recompile `coverage` sans version, et PyPI propose 7.18.0.

4. **Plus tard : installer `pycountry-convert` sans ses dépendances de test.**
   - Ajouter `no-deps` à la whitelist `pip_args` de `update` (`ALLOWED_PIP_ARGS` n’autorise aujourd’hui que `ignore-installed`).
   - Dans `parameters`, installer `pycountry-convert==0.7.2` avec `--no-deps`, puis ses vraies dépendances runtime, au minimum `pycountry`.
   - Après ça, `pytest` ne viendra plus de `parameters`. Le point 1 devient obligatoire avant ce changement.

## Hors scope immédiat

Ne pas mettre `pytest` dans le `requirements.txt` runtime. Cela l’installerait sur chaque appareil Cleep, y compris sans developer, et n’empêcherait pas `pycountry-convert` de tirer ses propres dépendances.
