# CSV Analysis Agent

Stelle Fragen zu einer CSV-Datei und prüfe, aus welchen Schritten und Datenzeilen die Ergebnisse stammen.

![CSV Analysis Agent mit Diagramm und Tabelle der regionalen Summen aus synthetischen Verkaufsdaten](docs/screenshots/regional-totals.png)

*Das Verkaufsbeispiel ergibt 100,00 für AZ und 70,00 für DE. Die Oberfläche zeigt das Diagramm, die Ergebnistabelle und die Exportoptionen.*

## Datenqualität prüfen

![Spaltenprofil und Ergebnis der Prüfung auf fehlende Werte](docs/screenshots/data-quality.png)

*In den acht Beispielzeilen fehlen drei Werte. Das Spaltenprofil zeigt je einen fehlenden Wert in `units`, `amount` und `customer`.*

[Einrichtungsanleitung](docs/GETTING_STARTED.md) · [Deutsches Beispiel](docs/GETTING_STARTED.md#deutsches-beispiel) · [English](README.md)

Der Modus **Offline rules** berechnet Werte aus der Datei ohne API-Schlüssel. Ergebnisse können als JSON, CSV und Markdown exportiert werden. Für Diagramme steht PNG zur Verfügung. [Werkzeuge und Abfragen](docs/TOOLS.md)
