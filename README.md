![ymshNokta](docs/nokta.jpg)

# ymshNokta

**Vorlesungen und Meetings aufnehmen und lokal mitschreiben lassen.** Aufnahme, Transkript und Sprechertrennung laufen auf dem eigenen Rechner.

## Herunterladen

| System | Datei |
|---|---|
| Windows | [yumosh-Nokta-Windows.zip](https://github.com/Yumosh20/ymsh-nokta/releases/latest/download/yumosh-Nokta-Windows.zip), entpacken und `Installieren.bat` starten |
| Mac (Apple-Chip, macOS 14.4+) | [yumosh-Nokta-Mac.zip](https://github.com/Yumosh20/ymsh-nokta/releases/latest/download/yumosh-Nokta-Mac.zip), entpacken und `Installieren.command` öffnen. **Diese Fassung ist am Mac ungetestet.** |
| Android 11+ | [yumosh-Nokta.apk](https://github.com/Yumosh20/ymsh-nokta/releases/latest/download/yumosh-Nokta.apk) |

Beim ersten Mal lädt der Installer Python und Pakete direkt bei den Anbietern (Windows rund 1,5 GB, Mac rund 400 MB); Sprachmodelle holt die App beim Start.

## Was es kann

- **Getrennte Spuren**: Mikrofon und Systemton werden einzeln aufgenommen.
- **Transkript mit Sprechern**, mit Geräuscherkennung und mehreren Sprachen.
- **Handy dabei**: Android-App, per QR-Code gekoppelt.
- **Nach Notion**: Transkripte mit einem Klick übertragen.
- **ymshTalk**: Wer [ymshTalk](https://github.com/Yumosh20/ymsh-talk) installiert hat, stellt es im selben Fenster ein.

## Updates

ymshNokta sieht beim Start und alle sechs Stunden in diesem Repository nach, ohne Konto und ohne Schlüssel. Neue Fassungen spielt es still ein, wenn nichts aufgenommen oder transkribiert wird und das Fenster nicht vorn ist; die alte Fassung bleibt liegen. Startet die neue nicht, kommt die vorige zurück. Abschalten, „Jetzt prüfen“ und „Zurück auf …“: Einstellungen → Updates. Auf Android fragt das System vor jeder Installation nach.

## Aufbau

`app/` Programm für Windows und Mac (Python) · `android/` Handy-App · `install/` Installer und `packen.py` · `test/` Tests

Bitte beachte beim Aufnehmen die Rechte aller, die zu hören sind.

Lizenz: [MIT](LICENSE). Mitgeliefertes: [LIZENZEN.md](LIZENZEN.md). Änderungen: [CHANGELOG.md](CHANGELOG.md).
