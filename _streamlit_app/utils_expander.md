Dieser Prototyp ist Teil eines Projekts des Amts für Statistik und Daten, Kanton Zürich. Damit möchten wir öffentliche Organisationen unterstützen, ihre Kommunikation verständlicher zu gestalten.

## Wichtig

- **:red[Nutze die App nur für öffentliche, nicht sensible Daten.]**
- **:red[Die App erstellt nur einen Entwurf, der Fehler enthalten kann. Prüfe den Text immer und passe ihn bei Bedarf an – idealerweise mit Menschen aus dem Zielpublikum. Bei Leichter Sprache ist diese Prüfung besonders wichtig.]**

## Was macht diese App?

Die App hilft dir, schwierige Texte verständlicher zu machen. Sie ergänzt deinen Text um Sprachregeln und schickt ihn über OpenRouter an ein Sprachmodell (KI) eines externen Anbieters.

Du kannst drei Funktionen nutzen:

- **Vereinfachen:** Schreibt deinen Text nach den Regeln für **Einfache Sprache** oder **Leichte Sprache** um.
- **Analysieren:** Gibt dir Satz für Satz Rückmeldung, wie du deinen Text verständlicher machen kannst.
- **One-Klick:** Schickt deinen Text gleichzeitig an alle verfügbaren Modelle. Du siehst zu jedem Entwurf die Bewertung, sofern sie verfügbar ist. Wenn einzelne Modelle fehlschlagen, zeigt dir die App diese an.

Du kannst den Ausgangstext und das Ergebnis als Word-Dokument herunterladen.

### Einfache Sprache und Leichte Sprache

- **Einfache Sprache** ist eine vereinfachte Alltagssprache. Sie macht Texte für ein breiteres Publikum leichter verständlich.
- **Leichte Sprache** folgt besonders klaren Regeln. Sie hilft unter anderem Menschen mit Lernschwierigkeiten oder geringen Deutschkenntnissen.

Standardmässig schreibt die App in **Einfacher Sprache**. Mit dem Schalter **«Leichte Sprache»** wechselst du auf Leichte Sprache. Dann kannst du zusätzlich wählen, ob das Modell den Text sinnvoll verdichten oder alle Informationen behalten soll. Die Verdichtung ist standardmässig eingeschaltet.

### Wie funktioniert die Bewertung der Verständlichkeit?

Die App nutzt das Open-Source-Werkzeug [ZIX](https://github.com/machinelearningZH/zix_understandability-index). Es bewertet Texte auf einer Skala von -10 bis 10 anhand von Satzlängen, dem Lesbarkeitsindex RIX, häufigen Wörtern und dem Anteil bekannter Wörter (Sprachniveaus A1, A2 und B1).

Die App ordnet den genauen Wert so ein:

- **Unter -2:** schwer verständlich
- **Von -2 bis unter 0:** nur mässig verständlich
- **Ab 0:** gut verständlich

Die angezeigte Punktzahl ist gerundet. Beim **Vereinfachen** siehst du den Wert des neuen Texts und die Veränderung zum Ausgangstext. Beim **Analysieren** und bei **One-Klick** siehst du im Bewertungsfeld den Wert des Ausgangstexts.

Zusätzlich zeigen wir eine **grobe** Schätzung des Sprachniveaus von A1 bis C2 nach dem Europäischen Referenzrahmen ([CEFR](https://www.coe.int/en/web/common-european-framework-reference-languages/level-descriptions)).

ADD_IMAGE_HERE

Die Bewertung und die Grafik dienen nur als Orientierung. Ein guter Wert garantiert nicht, dass der Text inhaltlich richtig ist oder alle Regeln für Einfache oder Leichte Sprache erfüllt.

### Feedback

Wir freuen uns über Rückmeldungen und Anregungen [per E-Mail](mailto:datashop@statistik.zh.ch).
