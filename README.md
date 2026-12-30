# Regenradar (DWD) für Home Assistant

Animiertes Regenradar als SVG für den Standort deiner Home-Assistant-Installation:
Radarkomposit des Deutschen Wetterdienstes plus Nowcast bis +120 Minuten. Dazu gibt es
eine Karte mit Gelände, Grenzen, Flüssen und Orten, einen Regenstreifen mit der
vorhergesagten Menge am Standort und eine Legende.

* Keine zusätzlichen Python-Pakete nötig, nur die Standardbibliothek.
* Der Standort wird aus der Home-Assistant-Konfiguration gelesen
  (Einstellungen → System → Allgemein).
* Die Daten werden passend zum 5-Minuten-Takt des DWD abgerufen. Neu berechnet wird
  nur, wenn ein neues Produkt erscheint.

## Installation (HACS, benutzerdefiniertes Repository)

1. HACS → ⋮ → *Benutzerdefinierte Repositories* →
   `https://github.com/tck/ha-regenradar`, Typ *Integration*.
2. „Regenradar (DWD)“ installieren und Home Assistant neu starten.
3. Einstellungen → Geräte & Dienste → *Integration hinzufügen* → „Regenradar (DWD)“.
   Kartengröße, Maßstab und Bilddauer lassen sich später unter *Optionen* ändern.

Die erste Einrichtung dauert einige Sekunden. Dabei werden Höhendaten und Flüsse für den
Ausschnitt einmalig geladen und zwischengespeichert.

## Dashboard

### Einfach: ein Bild

```yaml
type: picture-entity
entity: image.regenradar_gesamtbild
show_name: false
show_state: false
```

Bei jedem neuen Radarprodukt (alle 5 Minuten) wird das komplette Bild mit Karte neu
übertragen (ca. 1–3 MB).

### Sparsam: feste Ebenen nur einmal laden

Das Bild besteht aus drei deckungsgleichen Ebenen:

| Ebene | Inhalt | ändert sich |
|---|---|---|
| `unten.svg` | Hintergrund, Gelände, Grenzen, Gewässer, Titel, Legende | nur bei geänderten Optionen |
| Regenebene (Entität) | Regenflächen, Zeitangaben, Regenstreifen | alle 5 Minuten |
| `oben.svg` | Orte, Standortmarke, Entfernungsringe, Maßstab | nur bei geänderten Optionen |

Die festen Ebenen tragen ein ETag. Der Browser fragt nach, bekommt aber
„304 Not Modified“ ohne Inhalt, solange sich nichts geändert hat. Die Adressen
(mit einem zufälligen Zugriffsschlüssel) stehen in den Attributen `url_unten` und
`url_oben` der Entität `image.regenradar_gesamtbild`
(Entwicklerwerkzeuge → Zustände).

```yaml
type: picture-elements
image: /api/regenradar/<schlüssel>/unten.svg
elements:
  - type: image
    image_entity: image.regenradar_regenebene
    style:
      top: 50%
      left: 50%
      width: 100%
  - type: image
    image: /api/regenradar/<schlüssel>/oben.svg
    style:
      top: 50%
      left: 50%
      width: 100%
```

Die Entitäts-IDs können abweichen, wenn Home Assistant beim Einrichten auf Englisch
eingestellt war (`image.regenradar_complete_image`, `image.regenradar_rain_layer`).

> Die Adressen der festen Ebenen sind ohne Anmeldung abrufbar, aber nur mit dem geheimen
> Schlüssel. Sie zeigen den Kartenausschnitt um den Standort. Gib sie nicht weiter, wenn
> du deinen Standort nicht teilen möchtest. Ein neuer Schlüssel entsteht, wenn du die
> Integration entfernst und neu hinzufügst.

## Entwicklung

`tools/render.py` erzeugt die Ebenen ohne Home Assistant:

```
python tools/render.py --lat 50.11 --lon 8.68 --out out
```

## Datenquellen und Lizenzen

* Radardaten: [Deutscher Wetterdienst, Open Data](https://opendata.dwd.de/weather/radar/composite/wn/)
  (Produkt WN), Quellenangabe „Deutscher Wetterdienst“.
* Grenzen, Seen: [Natural Earth](https://www.naturalearthdata.com/) (gemeinfrei).
* Orte: [GeoNames](https://www.geonames.org/) (CC BY 4.0).
* Flüsse: © [OpenStreetMap](https://www.openstreetmap.org/copyright)-Mitwirkende (ODbL),
  über die Overpass-API.
* Höhen: [Terrain Tiles](https://registry.opendata.aws/terrain-tiles/) (Mapzen/AWS Open Data).
