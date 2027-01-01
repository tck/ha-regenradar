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

## Installation (Marketplace, benutzerdefiniertes Repository)

1. Einstellungen → Marketplace → ⋮ → *Benutzerdefinierte Repositories* →
   `https://github.com/tck/ha-regenradar`, Typ *Integration*.
2. „Regenradar (DWD)“ herunterladen und Home Assistant neu starten.
3. Einstellungen → Geräte & Dienste → *Integration hinzufügen* → „Regenradar (DWD)“.

Vor Home Assistant 2026.11 hieß der Marketplace HACS und war eine eigene Erweiterung;
dort funktioniert die Installation genauso.

Neue Versionen erscheinen als GitHub-Release und damit als Update im Marketplace. Ein
benutzerdefiniertes Repository liest der Marketplace von selbst nur etwa alle 48 Stunden
neu ein. Früher geht es über ⋮ → *Informationen aktualisieren* beim Repository.

Die erste Einrichtung dauert einige Sekunden. Dabei werden Höhendaten und Flüsse für den
Ausschnitt einmalig geladen und zwischengespeichert.

### Einstellungen

Beim Einrichten und später unter *Optionen* änderbar:

| Option | Standard | Bedeutung |
|---|---|---|
| Farbschema | Automatisch | *Automatisch* folgt der Hell/Dunkel-Einstellung von Browser bzw. Betriebssystem (CSS `prefers-color-scheme`). *Hell* oder *Dunkel* legt das Schema fest, z. B. wenn das HA-Design unabhängig vom System eingestellt ist. |
| Kartengröße | 120 km | Kantenlänge des quadratischen Ausschnitts um den Standort |
| Maßstab | 6 px/km | Bildpunkte je Kilometer (120 km × 6 = 720 px breit) |
| Bilddauer | 500 ms | Anzeigedauer je 5-Minuten-Schritt der Animation |

## Anzeige

Oben stehen die Uhrzeit des gezeigten Zeitschritts und „Analyse“ bzw.
„Vorhersage +X min“. Darunter liegt der Regenstreifen mit der Regenrate am Standort
für alle Zeitschritte, darunter die aktuelle Rate und die erwartete Summe für 2 Stunden.
Unten erklärt die Legende die Farbstufen als Regenrate (mm/h).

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
| `unten.svg` | Hintergrund, Gelände, Grenzen, Gewässer, Legende | nur bei geänderten Optionen |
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

## Datenaktualisierung

* Der DWD veröffentlicht alle 5 Minuten ein neues Produkt, meist 2½–6 Minuten nach der
  Messzeit. Die Integration fragt erst ab Messzeit + 7½ Minuten nach, danach höchstens
  alle 30 Sekunden per bedingter Anfrage (`If-Modified-Since`), bis das neue Produkt da ist.
* Bei einem neuen Produkt werden Regenebene und Gesamtbild neu berechnet. Die festen
  Kartenebenen entstehen nur beim Start und nach geänderten Optionen.
* Zwischengespeichert werden die letzte Radardatei, Höhenkacheln, Flussdaten und
  Kartenebenen im Cache-Ordner von Home Assistant (nicht in Backups).

## Bekannte Einschränkungen

* Nur für Standorte im DWD-Radarkomposit (Deutschland und Randgebiete).
* Schraffierte Flächen zeigen, wo keine Radardaten oder keine Vorhersage vorliegen. Am
  Rand des Komposits wandert dieser Bereich mit der Zeit, weil die Vorhersage die
  Niederschläge verschiebt und von außen keine Daten nachkommen.
* Uhrzeiten werden immer in deutscher Zeit (MEZ/MESZ) angezeigt.
* *Automatisch* richtet sich nach Browser/Betriebssystem, nicht nach dem in Home Assistant
  gewählten Design.

## Fehlerbehebung

* **Integration bleibt bei „Wird erneut versucht“:** Höhen- oder Flussdaten konnten beim
  ersten Start nicht geladen werden. Home Assistant versucht es automatisch erneut. Prüfe
  den Internetzugang von Home Assistant.
* **Bild ist veraltet:** Unter Einstellungen → Geräte & Dienste → Regenradar →
  ⋮ → *Diagnose herunterladen* stehen Produktzeit, nächste Abfrage und letzte Fehler.
* **Feste Ebenen fehlen in der Karte:** Die Adressen (`url_unten`, `url_oben`) haben
  sich geändert, weil die Integration neu hinzugefügt wurde. Neue Adressen aus den
  Attributen übernehmen.

## Entfernen

Einstellungen → Geräte & Dienste → Regenradar → ⋮ → *Löschen*. Danach im
Marketplace „Regenradar (DWD)“ entfernen und Home Assistant neu starten. Der Cache-Ordner
`regenradar` im Cache-Verzeichnis von Home Assistant kann gelöscht werden.

## Entwicklung

`tools/render.py` erzeugt die Ebenen ohne Home Assistant (`--compact` und `--theme`
wie in der Integration):

```
python tools/render.py --lat 50.11 --lon 8.68 --compact --theme dark --out out
```

Tests (benötigen `pytest-homeassistant-custom-component`, laufen auch in GitHub Actions):

```
pip install -r requirements_test.txt
python -m pytest
```

## Datenquellen und Lizenzen

* Radardaten: [Deutscher Wetterdienst, Open Data](https://opendata.dwd.de/weather/radar/composite/wn/)
  (Produkt WN), Quellenangabe „Deutscher Wetterdienst“.
* Grenzen, Seen: [Natural Earth](https://www.naturalearthdata.com/) (gemeinfrei).
* Orte: [GeoNames](https://www.geonames.org/) (CC BY 4.0).
* Flüsse: © [OpenStreetMap](https://www.openstreetmap.org/copyright)-Mitwirkende (ODbL),
  über die Overpass-API.
* Höhen: [Terrain Tiles](https://registry.opendata.aws/terrain-tiles/) (Mapzen/AWS Open Data).
