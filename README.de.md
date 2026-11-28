# CSV Analysis Agent

Importiere eine lokale CSV-Datei, stelle eine Frage und prüfe Zahlen, Tabellen und Belege. Der Modus **Offline rules** berechnet Ergebnisse lokal und benötigt keinen API-Schlüssel.

1. **Installieren.** Öffne ein Terminal im Repository-Ordner. Du brauchst Python 3.12 und uv. [uv installieren](https://docs.astral.sh/uv/getting-started/installation/)

   ```bash
   uv sync --frozen --no-dev
   ```

2. **Starten.** Warte auf `Uvicorn running on http://127.0.0.1:8000` und lasse das Terminal geöffnet. Mit **Strg+C** beendest du den Server.

   ```bash
   uv run --frozen --no-dev csv-agent serve
   ```

3. **Ausprobieren.** Gib `http://127.0.0.1:8000` im Browser auf dem Computer ein, auf dem der Server läuft. Klicke auf **Load example** und stelle die Frage `Summe von amount nach region`. Klicke auf **Run analysis**, um die Summen **AZ 100.00** und **DE 70.00** zu sehen.

Ist Port 8000 belegt, starte den Server mit `uv run --frozen --no-dev csv-agent serve --port 8010`. Warte auf die Startmeldung und gib `http://127.0.0.1:8010` im Browser ein.

```bash
uv run csv-agent demo --output-dir ./artifacts/demo
uv run csv-agent ask examples/sales.csv --schema examples/sales.schema.json \
  --question "Summe von amount nach region" --mode demo --format json
```

Dateien müssen UTF-8 verwenden und höchstens 5 MiB, 100.000 Zeilen, 200 Spalten und 2.000.000 Zellen enthalten. Ein Import ohne explizites Schema behandelt Spalten als Text. Wähle Typen, Dezimaltrennzeichen und Datumsformat unter **Review schema**. JSON bewahrt unveränderte Werte, während der Tabellen-CSV-Export gefährliche Textformeln entschärft.

Der optionale Modus **Live AI** erfordert einen serverseitig konfigurierten Anbieter. Details stehen in der [englischen Anleitung](README.md), der [Konfiguration](docs/PROVIDERS.md) und der [Beschreibung der Werkzeuge](docs/TOOLS.md).
