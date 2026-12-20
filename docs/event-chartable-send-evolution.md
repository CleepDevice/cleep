# Event.send chartable — évolution

Status: reporté. Le flag charts est aujourd’hui figé sur la classe d’event.  
Target: prochaine évolution Cleep core.

## Décision actuelle

`EVENT_CHARTABLE` est un attribut de classe. `Event.send()` ne permet pas de le changer pour un envoi précis. Charts recrée l’event plus tard et appelle `get_chart_values(params)`.

Sensors a besoin d’un écart temporaire :

- les events `sensors.temperature.update`, `sensors.humidity.update`, `sensors.motion.on` et `sensors.motion.off` sont chartables par défaut
- un DHT22 historise déjà `celsius`, `fahrenheit` et `humidity` via `sensors.dht22.update`
- il réémet ensuite température et humidité pour les apps abonnées, avec `chartable=False` dans les params
- un capteur motion historise `on` via `sensors.motion.update`, puis réémet `motion.on` / `motion.off` avec `chartable=False`
- un contact d’ouverture historise `open` via `sensors.contact.update`, puis réémet `contact.open` / `contact.close` avec `chartable=False`
- un MPU6050 historise `pitch`, `roll` et `vibration` via `sensors.imu.update`, puis réémet `sensors.imu.shock` avec `chartable=False`
- un PN5180 historise `present` via `sensors.nfc.update`, puis réémet `sensors.nfc.detected` et `sensors.nfc.away` avec `chartable=False`
- `get_chart_values` ignore alors cet envoi, parce que charts ne garde qu’un event par UUID

Ce `chartable` dans les params n’est pas le contrat voulu. Il existe seulement en attendant un vrai paramètre de `send()`.

## À faire

1. Ajouter `chartable=True` à `Event.send()` et `Event.send_to_peer()`.
2. Transporter ce flag sur le message bus, comme `propagate`.
3. Faire lire ce flag par charts, en plus de `EVENT_CHARTABLE`.
4. Valeur par défaut : `True`. Un event chartable reste historisé sauf si l’émetteur demande explicitement `chartable=False`.
5. Un event avec `EVENT_CHARTABLE = False` reste non historisé, même si `send(chartable=True)`.
6. Retirer ensuite le paramètre `chartable` des events sensors température / humidité / motion on / motion off, et le contournement dans `get_chart_values`.
