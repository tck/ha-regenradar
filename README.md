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
| Farbschema | Automatisch | *Automatisch* folgt in der Regenradar-Karte dem Design von Home Assistant, in anderen Karten der Hell/Dunkel-Einstellung von Browser bzw. Betriebssystem. *Hell* oder *Dunkel* legt das Schema fest. |
| Kartengröße | 120 km | Kantenlänge des quadratischen Ausschnitts um den Standort |
| Maßstab | 6 px/km | Bildpunkte je Kilometer (120 km × 6 = 720 px breit) |
| Bilddauer | 500 ms | Anzeigedauer je 5-Minuten-Schritt der Animation |

## Anzeige

Oben stehen die Uhrzeit des gezeigten Zeitschritts und „Analyse“ bzw.
„Vorhersage +X min“. Darunter liegt der Regenstreifen mit der Regenrate am Standort
für alle Zeitschritte, darunter die aktuelle Rate und die erwartete Summe für 2 Stunden.
Unten erklärt die Legende die Farbstufen als Regenrate (mm/h).

## Dashboard

### Entitäts-ID herausfinden

Die Integration legt zwei Bild-Entitäten an: *Gesamtbild* und *Regenebene*. Ihre IDs
vergibt Home Assistant selbst. Sie hängen von der Sprache beim Einrichten ab
(`…_gesamtbild` bzw. `…_complete_image`) und bekommen den Raum vorangestellt, wenn das
Gerät einem Raum zugeordnet ist, z. B. `image.buero_regenradar_gesamtbild`. Die
tatsächliche ID steht unter Einstellungen → Geräte & Dienste → Regenradar →
*Entitäten*. In den Beispielen unten steht `image.regenradar_gesamtbild`; ersetze sie
durch deine.

### Empfohlen: Regenradar-Karte

Die Integration bringt eine eigene Dashboard-Karte mit. Sie wird automatisch geladen,
eine Ressource musst du nicht eintragen. Im Dashboard-Editor: *Karte hinzufügen* →
„Regenradar (DWD)“, oder in YAML:

```yaml
type: custom:regenradar-card
entity: image.regenradar_gesamtbild
```

Die Karte legt drei deckungsgleiche Ebenen übereinander:

| Ebene | Inhalt | ändert sich |
|---|---|---|
| unten | Hintergrund, Gelände, Grenzen, Gewässer, Legende | nur bei geänderten Optionen |
| Regen | Regenflächen, Zeitangaben, Regenstreifen | alle 5 Minuten |
| oben | Orte, Standortmarke, Entfernungsringe, Maßstab | nur bei geänderten Optionen |

Die festen Ebenen tragen ein ETag. Der Browser fragt nach, bekommt aber
„304 Not Modified“ ohne Inhalt, solange sich nichts geändert hat. Alle 5 Minuten wird
so nur die Regenebene übertragen, nicht die Karte.

Mit dem Farbschema *Automatisch* folgt die Karte dem hellen bzw. dunklen Design von
Home Assistant.

Erscheint nach einem Update noch die alte Karte oder „Custom element doesn't exist“,
lade die Seite im Browser neu bzw. leere in der App den Zwischenspeicher.

### Alternative: ein Bild

Ohne eigene Karte geht es mit der eingebauten Bildkarte:

```yaml
type: picture-entity
entity: image.regenradar_gesamtbild
show_name: false
show_state: false
```

Dabei wird bei jedem neuen Radarprodukt das komplette Bild mit Karte neu übertragen
(ca. 1–3 MB). *Automatisch* folgt hier der Hell/Dunkel-Einstellung von Browser bzw.
Betriebssystem, nicht dem Design von Home Assistant.

### Adressen der Ebenen

Die Ebenen sind auch direkt abrufbar, z. B. für eigene Karten. Die Adressen stehen in
den Attributen `url_unten`, `url_regen` und `url_oben` der Entität *Gesamtbild*
(Entwicklerwerkzeuge → Zustände) und haben die Form
`/api/regenradar/<schlüssel>/unten.svg`. Den Schlüssel erzeugt die Integration beim
Einrichten zufällig. Bei *Automatisch* wählt das Anhängsel `#light` oder `#dark` das
Schema fest aus.

> Die Adressen sind ohne Anmeldung abrufbar, aber nur mit dem geheimen Schlüssel. Sie
> zeigen den Kartenausschnitt um den Standort. Gib sie nicht weiter, wenn du deinen
> Standort nicht teilen möchtest. Ein neuer Schlüssel entsteht, wenn du die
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
* *Automatisch* folgt nur in der Regenradar-Karte dem Design von Home Assistant, in
  anderen Karten der Browser-/Systemeinstellung.

## Fehlerbehebung

* **Integration bleibt bei „Wird erneut versucht“:** Höhen- oder Flussdaten konnten beim
  ersten Start nicht geladen werden. Home Assistant versucht es automatisch erneut. Prüfe
  den Internetzugang von Home Assistant.
* **Bild ist veraltet:** Unter Einstellungen → Geräte & Dienste → Regenradar →
  ⋮ → *Diagnose herunterladen* stehen Produktzeit, nächste Abfrage und letzte Fehler.
* **„Custom element doesn't exist: regenradar-card“:** Home Assistant nach der
  Installation neu starten, dann die Seite neu laden (in der App: Zwischenspeicher leeren).
* **Karte meldet „Bitte die Entität Gesamtbild wählen“:** In der Karte ist die
  Regenebene eingetragen. Die Karte braucht die Entität *Gesamtbild*.
* **Eigene Karte mit festen Adressen zeigt nichts mehr:** Die Adressen haben sich
  geändert, weil die Integration neu hinzugefügt wurde. Neue Adressen aus den
  Attributen übernehmen. Die Regenradar-Karte liest sie selbst aus.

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
