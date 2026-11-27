# CSV Analysis Agent

Importiere eine lokale CSV-Datei, stelle eine Frage und prüfe Zahlen, Tabellen und Belege. Der Modus **Offline rules** berechnet Ergebnisse lokal und benötigt keinen API-Schlüssel.

```bash
uv sync --frozen
uv run csv-agent serve
```

Öffne [http://127.0.0.1:8000](http://127.0.0.1:8000) und klicke auf **Load example**. Die Frage `Summe von amount nach region` ergibt für die Beispieldaten **AZ 100.00** und **DE 70.00**. Auch `Wie viele Zeilen?` oder `Zeige Zeilen mit status = pending` funktionieren.

```bash
uv run csv-agent demo --output-dir ./artifacts/demo
uv run csv-agent ask examples/sales.csv --schema examples/sales.schema.json \
  --question "Summe von amount nach region" --mode demo --format json
```

Dateien müssen UTF-8 verwenden und höchstens 5 MiB, 100.000 Zeilen, 200 Spalten und 2.000.000 Zellen enthalten. Ein Import ohne explizites Schema behandelt Spalten als Text. Wähle Typen, Dezimaltrennzeichen und Datumsformat unter **Review schema**. JSON bewahrt unveränderte Werte, während der Tabellen-CSV-Export gefährliche Textformeln entschärft.

Der optionale Modus **Live AI** erfordert einen serverseitig konfigurierten Anbieter. Details stehen in der [englischen Anleitung](README.md), der [Konfiguration](docs/PROVIDERS.md) und der [Beschreibung der Werkzeuge](docs/TOOLS.md).
