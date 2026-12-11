# Local Agent Harness

**Eine kleine, sichere Agent-Schleife für lokale Modelle. Sie repariert die kaputten Werkzeugaufrufe kleiner Modelle, begrenzt, was Werkzeuge dürfen, und protokolliert jeden Schritt.**

[🇬🇧 English](README.md) · 🇩🇪 Deutsch

Kleine Open-Weight-Modelle (1B bis 8B) befolgen Anweisungen, liefern aber oft *fast* JSON: Markdown-Zäune, einfache Anführungszeichen, Komma am Ende, `True`/`None` oder mittendrin abgeschnittene Ausgaben. Ein strenger Parser scheitert dann, und der Agent bricht ab. Dieses Gerüst ist genau dafür gebaut.

Läuft mit jedem **OpenAI-kompatiblen** Server: Ollama, llama.cpp-Server, vLLM, LM Studio. Nur Python-Standardbibliothek.

## Was es kann

| Teil | Aufgabe |
|---|---|
| `repair` | Nachsichtiger JSON-Parser (Zäune, Text drumherum, Anführungszeichen, Kommas, Kommentare, Python-Werte, abgeschnittene Ausgabe) |
| Schema-Prüfung | Prüft Argumente und schickt dem Modell eine genaue Fehlermeldung zurück |
| Agent-Schleife | Native Werkzeugaufrufe **oder** JSON im Text für Modelle ohne Werkzeug-Unterstützung; Schrittlimit; Versuchsbudget |
| Sandbox | Dateizugriff nur im Arbeitsordner (Symlinks und `..` gesperrt); **Schreiben und Befehle sind standardmäßig aus**; Befehle nur per exakter Erlaubnisliste, ohne Shell, mit Zeitlimit; Rechner ohne `eval` |
| Protokoll | Jede Modellantwort und jeder Werkzeugaufruf landet in einer lesbaren JSONL-Datei |

## Schnellstart

```bash
git clone https://github.com/algebrainx/local-agent-harness && cd local-agent-harness
ollama pull qwen2.5:7b
python -m agentharness run "Was steht in notes.txt? Rechne dann 17*23." --model qwen2.5:7b --root ./work
```

Mehr erlauben, bewusst:

```bash
python -m agentharness run "Fasse todo.md in summary.md zusammen" --model qwen2.5:7b --root ./work --allow-write
python -m agentharness run "..." --model qwen2.5:7b --dry-run   # geplante Tool-Aufrufe zeigen, nichts ausführen
python -m agentharness run "Starte die Tests" --model qwen2.5:7b --root ./work --allow-cmd python
```

Reparatur an eigenen Modellausgaben testen:

```bash
echo "Klar! {'tool': 'read_file', 'args': {'path': 'a.txt',}}" | python -m agentharness repair
```

## Sicherheit

- Die Ausgabe eines Modells ist **nicht vertrauenswürdig**. Pfade werden mit `realpath` aufgelöst und müssen im Arbeitsordner bleiben. Befehle laufen ohne Shell und nur mit exakt freigegebenem Programmnamen.
- Ablehnungen gehen als Werkzeug-Ergebnis an das Modell zurück, die Schleife läuft weiter.
- Die Sandbox ist ein Geländer, **keine** Sicherheitsgrenze gegen feindliche Programme. Für unsichere Programme nimm Container oder VM und erlaube keine Befehle.

## Ehrliche Grenzen

- Getestet mit vorgegebenen Modellantworten und einem lokalen HTTP-Server. **Noch nicht mit einem echten Modell getestet.** Passe Prompt und `--mode` für dein Modell an.
- Im Textmodus ein Werkzeugaufruf pro Antwort, kein Streaming, keine parallelen Agenten.
- Die Reparatur rät bestmöglich. Bei Unsinn kommt ein Validierungsfehler, keine Magie.

## Lizenz

MIT.
