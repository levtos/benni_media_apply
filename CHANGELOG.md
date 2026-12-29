# Changelog

## [0.19.22] - 2026-12-29

- In den ersten 60 Sekunden nach einem Neustart oder Neuladen wird der
  Subwoofer nicht ausgeschaltet. Bisher ging er bei laufendem Fernseher kurz aus
  und wieder an.
- Einschalten geht weiterhin sofort. Ist danach wirklich nichts mehr an, geht
  der Subwoofer nach Ablauf der Frist aus.

## [0.19.21] - 2026-12-28

- Die Musik startet wieder von selbst, nachdem ein früherer automatischer Start
  gelaufen ist und die Wiedergabe anders beendet wurde, zum Beispiel durch eine
  Konsolen-Sitzung. Bisher wurden alle weiteren Starts still verworfen, bis die
  Integration neu geladen wurde.
- Solange dieselbe Start-Anforderung ununterbrochen ansteht, wird weiterhin nur
  einmal gestartet.
- Stop-Sperre, Schlaf, Fernseher, manuelle Wiedergabe und Wecken verhalten sich
  wie bisher.

## [0.19.20] - 2026-12-22

- Die HomePods pausieren rund 0,5 Sekunden nach der Entscheidung der Media
  Policy statt nach 5 bis 11,5 Sekunden. Der Subwoofer schaltet gleichzeitig.
- Wird eine Pause sofort wieder zurückgenommen, läuft die Musik weiter.
- Beim Ausschalten des Fernsehers bleibt die bisherige Wartezeit bestehen, damit
  ein kurzer Kontextwechsel die Musik nicht anhält.
- Start, Fortsetzen, Lautstärke, Radio und Wecken verhalten sich wie bisher.

## [0.19.19] - 2026-12-12

- Manuelle Lautst?rke?nderungen und eine konfigurierte Flur-Bewegungsflanke
  setzen den TV-Sleeptimer im Pre-Sleep auf 45 Minuten ab dem Ereignis zur?ck.
- Bei ausgeschaltetem TV startet die zehnmin?tige Aus-Best?tigung neu.
- Die R24-Diagnose zeigt das letzte Wachheitssignal und verworfene Lautst?rke-Echos.
