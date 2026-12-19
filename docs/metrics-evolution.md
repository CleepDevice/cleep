# Unités d’affichage — évolution

Status: reporté. L’UI sensors affiche aujourd’hui le Celsius uniquement.  
Target: prochaine évolution **parameters**.

## Décision actuelle

On n’ajoute pas encore de préférence d’unités. Les devices continuent de stocker `celsius`, `fahrenheit` et, pour le DHT22, `humidity`. L’affichage dashboard / config sensors reste en Celsius.

Le paramètre capteur `offsetunit` reste stocké, mais l’UI sensors envoie toujours `celsius` tant que Parameters n’expose pas le choix d’unité. Ce n’est pas une préférence utilisateur globale.

## Pourquoi c’est reporté

Il n’existe pas encore, dans **parameters**, de réglage du système d’unités. Tant que ce choix n’est pas centralisé, chaque widget devrait inventer sa propre bascule Celsius / Fahrenheit.

## À faire

1. Ajouter dans **parameters** le choix des métriques d’affichage, au minimum température (`celsius` / `fahrenheit`).
2. Faire lire cette préférence par les widgets et listes sensors, au lieu de figer le Celsius.
3. Garder le stockage des deux températures : charts et events n’ont pas à changer quand l’unité d’affichage change.
