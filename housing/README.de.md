# CoffeePy – Druckpaket für Creality K2 Plus (ABS)

Stand 21.12.2026 · English version: [README.md](README.md) · Wie es zum Rest passt: [docs/ARCHITECTURE.md](../docs/ARCHITECTURE.md#housing)

Das Gehäuse besteht seit 13.12.2026 aus **zwei Druckteilen**: dem **Unterteil** (LCD-Box, Kartenbox, Logo und Badge bündig eingelegt) und dem **Becherrand**, der nach dem Aufbau mit sechs gedruckten Passstiften aufgesteckt und verklebt wird. Das Unterteil liegt beim Druck mit der Sichtseite auf dem Bett: Die Sichtfläche bekommt die Struktur der Druckplatte, Logo und Badge werden in den ersten fünf Schichten gedruckt, und das Teil hat rund 32.500 mm² Auflage statt 2.700 mm². Haftlaschen, Haftungstest und der Fuß am linken Ende entfallen. Statt Muttern stecken **Gewindeeinsätze zum Einschmelzen** im Gehäuse.

**Geändert am 21.12.2026 (nach dem ersten Probedruck):** Vorderwand der LCD-Box innen durchgehend geschlossen (der Schlitz entlang der Becherwölbung ist weg, die Wand bricht nicht mehr ab); die zwei hinteren Freistiche für die Display-Laschen größer (Radius 4,5 → 6,75 mm, mindestens 1,25 mm Luft, kein Nachfeilen); USB-C-Durchbruch 12,8 × 6,1 mm statt 12,3 × 5,6 mm, Wand an der Buchse 1,5 statt 2,0 mm. Betroffen ist nur `Gehaeuse_Unterteil.stl` bzw. Platte 1; Becherrand, Böden und Einlage sind unverändert.

## Inhalt
| Ordner/Datei | Inhalt |
|---|---|
| `platten/Platte_1_Unterteil_zweifarbig.3mf` | Gehäuse-Unterteil, Sichtseite auf dem Bett, als **ein Objekt mit zwei Teilen**: Unterteil (Filament 1) und Einlage Logo + Badge (Filament 2) |
| `platten/Platte_2_weiss_Becherrand.3mf` | Becherrand, Klebefläche auf dem Bett |
| `platten/Platte_4_Inlaytest_zweifarbig.3mf` | Inlay-Test: zwei 1,6 mm dünne Ausschnitte der Sichtseite mit Logo und Badge, zweifarbig, mit denselben Einstellungen wie Platte 1 |
| `platten/Platte_3_weiss_Boeden_Stopfen_Stifte_Testteile.3mf` | LCD-Boden, Kartenboden, 2× Blindstopfen, 8× Passstift, Keystone-Testrahmen, Einsatz-Testblock, Stift-Testblock |
| `creality_print/*.json` | Prozess- und Filament-Voreinstellungen für Creality Print (siehe unten) |
| `stl/*.stl` | Alle Druckteile einzeln, in Drucklage |
| `anleitung/` | Aufbauanleitung als PDF, Deutsch und Englisch |
| `pruefung/` | Bilder aus der Prüfung: Stützen und Draufsicht von Platte 1, Draufsicht Platte 3, simulierter Verzug von Unterteil und Becherrand |
| `Einkaufsliste_Stueckliste.csv` | Druck- und Normteile, Elektronik, Kleinkram, Werkzeug (Excel: Trennzeichen „;“) |

## Druckplatten
| Platte | Filament | Teile | Druckhöhe | Druckzeit / Filament (gesliced) |
|---|---|---|---|---|
| 1 | ABS weiß + ABS 2. Farbe | Gehäuse-Unterteil (A) mit Logo und Badge in Farbe 2, ein Druckteil | 58,9 mm | rund 12 h 55 min, 277 g (davon rund 4 g Farbe 2), 5 Farbwechsel |
| 4 | ABS weiß + ABS 2. Farbe | Inlay-Test (Ausschnitte um Logo und Badge) | 1,6 mm | 52 min, 11 g, 5 Farbwechsel |
| 2 | ABS weiß | Becherrand (E) | 8 mm | 2 h 42 min, 57 g, keine Stützen |
| 3 | ABS weiß | LCD-Boden (B), Kartenboden (C), 2× Blindstopfen (D, optional), 8× Passstift (F, 6 + 2 Reserve), Keystone-Testrahmen, Einsatz-Testblock, Stift-Testblock | 11 mm | 3 h 23 min, 112 g, wenige kleine Stützen |

**Ausrichtung nicht ändern** (drehen um Z ist in Ordnung, nicht kippen):
- Das Unterteil liegt kopfüber mit der schrägen Sichtfläche (Displayebene) flach auf dem Bett. Die offene Bodenseite zeigt schräg nach oben.
- Der Becherrand liegt mit der Klebefläche auf dem Bett (rund 13.400 mm² Auflage), die Rundung zeigt nach oben.
- Beide Böden liegen mit der Außenseite (Senkungen der Schrauben) auf dem Bett, Abstandshalter, Ösen und der erhöhte Mittelteil zeigen nach oben.
- Blindstopfen liegen mit dem Deckel (Sichtseite) aufs Bett, Passstifte stehen.

## Platten öffnen
- Die drei Dateien in `platten/` sind seit 13.12.2026 **vollständige Creality-Print-Projekte**: Drucker (K2 Plus 0,4), Prozess, Filamente, Lage der Teile und bei Platte 1 der Spülturm stecken in der Datei. Öffnen mit Datei → Projekt öffnen oder per Ziehen ins Fenster. Die JSON-Profile müssen dafür **nicht** vorher importiert werden.
- Die Voreinstellungen erscheinen im Projekt als „CoffeePy …“. Fragt das Programm, ob es die im Projekt enthaltenen (geänderten) Voreinstellungen übernehmen soll: ja.
- Geprüft mit Creality Print **7.3.3**: Der Slicer lädt jede der drei Dateien ohne weitere Angaben und sliced sie mit den Projektwerten (Kommandozeile; die Oberfläche selbst wurde nicht bedient). Eine ältere Programmversion kann melden, die Datei stamme aus einer neueren Version – dann Creality Print aktualisieren oder die STL aus `stl/` laden und die JSON-Profile importieren.
- Druckplatte: Im Projekt steht der Plattentyp des Systemprofils. Die Bett-Temperaturen sind für alle Plattentypen gleich gesetzt (105/100 °C); den tatsächlich eingelegten Typ im Programm wählen.

## Zweifarbig mit CFS (oder einfarbig)
- Platte 1 öffnen: Das Objekt „CoffeePy_Gehaeuse_Unterteil“ hat zwei Teile. Teil „Gehaeuse-Unterteil“ → Filament 1 (ABS weiß), Teil „Logo + Badge (Farbe 2)“ → Filament 2. Beide Filamente müssen ABS sein.
- Übernimmt Creality Print die Zuordnung nicht, `Gehaeuse_Unterteil.stl` und `Inlay_Logo_Badge.stl` aus `stl/` **gleichzeitig** laden und die Frage „als ein Objekt mit mehreren Teilen laden“ mit Ja beantworten. Die Koordinaten passen schon zueinander. Dann im Objektbaum dem Teil `Inlay_Logo_Badge` Filament 2 geben.
- Logo und Badge sind 0,8 mm dick (5 Schichten à 0,16 mm) und liegen **bündig in der Sichtfläche**, direkt auf dem Bett. Der Farbwechsel findet nur in diesen ersten fünf Schichten statt.
- Die Funkbögen des NFC-Badges sind einzelne Inseln ohne Verbindungsstege; sie werden direkt in ihre Taschen gedruckt.
- **Einfarbig:** nur `Gehaeuse_Unterteil.stl` drucken. Logo und Badge bleiben dann als 0,8 mm tiefe Gravur sichtbar.

## Becherrand, Passstifte, Kleben
- Sechs Löcher **Ø 3,0 mm** im Unterteil und im Rand legen die Lage fest. Die Stifte sind gedruckt (Ø 2,8 × 8 mm, stehend), Metallstifte braucht es nicht.
- **Nachbohren:** Sitzen die Stifte zu stramm, die Löcher mit einem 3,0-mm-Bohrer im Akkuschrauber nachbohren. Im Rand höchstens 4,5 mm tief (darüber bleiben 3,5 mm Material), Klebeband als Tiefenanschlag um den Bohrer. Im Unterteil gehen vier der sechs Löcher nach rund 5 mm ins Innere durch, zwei sind 6 mm tiefe Sacklöcher.
- **Erst testen:** Der `Stift_Testblock` (Platte 3) hat vier Löcher Ø 2,9 / 3,0 / 3,1 / 3,2 mm. Daran zeigt sich, wie die Stifte auf diesem Drucker sitzen.
- **Reihenfolge:** Stifte zuerst mit einem Tropfen Kleber in den Rand stecken (dort sitzen sie im Sackloch und können nicht durchrutschen), dann den Rand aufstecken. Der Rand kommt als letztes Teil ans Gehäuse, siehe Anleitung Schritt 14.
- **Kleber:** ABS-Kleber oder Sekundenkleber, dünn, mit Abstand zu den Innenkanten.
- Angedruckte Zapfen statt loser Stifte gehen in dieser Drucklage nicht: Beide Klebeflächen liegen auf dem Bett.

## Creality-Print-Einstellungen
In `creality_print/` liegen drei Prozess- und zwei Filament-Voreinstellungen. Alle drei Platten sind am 13.12.2026 mit diesen Werten in Creality Print für „Creality K2 Plus 0.4 nozzle“ gesliced worden (Kommandozeile), ohne Fehler, Warnungen oder Konflikte.

| Datei | Für | Wichtigste Werte |
|---|---|---|
| `CoffeePy_Gehaeuse_0.16mm_K2Plus.json` | Platte 2 (Prozess; bis 20.12.2026 auch Platte 1) | 0,16 mm Schicht, 4 Wände, 6/5 Deckel/Boden, 20 % Gyroid, **Stützen an (Baum, auto, 40°)**, Brim 8 mm außen und innen ohne Spalt, Elefantenfuß 0,1, Spülturm an, erste Schicht 35 mm/s, Außenwand 120 mm/s, Innenwand 180 mm/s |
| `CoffeePy_Gehaeuse_zweifarbig_0.16mm_K2Plus.json` | Platte 1 und 4 (Prozess, seit 21.12.2026) | wie Gehäuse, dazu gegen verwischte Einlagen: **erste Schicht 0,16 mm** (Logo/Badge = genau 5 Schichten) mit **0,42 mm Linienbreite** statt 0,5, erste Schicht 25 mm/s (Füllung 40), **Arachne-Wände** (feine Striche als Wände statt Haarlinien-Lückenfüllung), Leerfahrten umfahren Wände. Im Projekt dazu: **Düse hebt bei jeder Leerfahrt an** (Normal Lift) und **Spülmengen 440 / 1000 mm³** (weiß→schwarz / schwarz→weiß, statt 337 / 767) |
| `CoffeePy_Boeden_0.20mm_K2Plus.json` | Platte 3 (Prozess) | 0,20 mm Schicht, 4 Wände, 5/4, 25 % Gyroid, **Stützen an (normal, auto, 30°)** mit den gleichen Abständen wie beim Gehäuse, Brim 5 mm, Elefantenfuß 0,1 |
| `CoffeePy_Filament_HyperABS_weiss_K2Plus.json` | Weiß (Creality Hyper ABS) | Düse 260 °C, **Bett 105 °C erste Schicht, dann 100 °C** (Systemprofil: nur 80 °C), Kammer 60 °C, Lüfter 10–30 %, Überhang 40 %, erste 5 Schichten ohne Lüfter |
| `CoffeePy_Filament_CR-ABS_schwarz_K2Plus.json` | Schwarz (Creality CR-ABS) | gleiche Werte wie Weiß |

- **Import:** Datei → Importieren → Konfigurationen importieren, die JSON auswählen. Danach erscheinen die Voreinstellungen unter „Benutzer“.
- **Hinweis zum Import:** Alle vier Dateien sind am 13.12.2026 gegen die Regeln des Import-Dialogs geprüft und vom Slicer testweise geladen worden; der Dialog selbst wurde nicht bedient. Lehnt das Programm trotzdem eine Datei ab, die Werte aus der Tabelle von Hand setzen: Prozess in „0.20mm Standard @Creality K2 Plus 0.4 nozzle“, Filament in „Hyper ABS“ bzw. „CR-ABS @Creality K2 Plus 0.4 nozzle“.
- **Weiß muss Filament 1 sein:** Bei zwei Filamenten bestimmt das erste die Bett-Temperatur. Ob 100 °C Bett für Hyper ABS im Herstellerbereich liegen, bitte auf der Spule gegenprüfen.
- **Spülturm (nur Platte 1):** An der Standardposition kann der Spülturm im Teil stehen (G-Code-Konflikt). Im Projekt von Platte 1 ist seine Lage hinterlegt: x 150, y 20, er braucht rund 25 × 25 mm und steht 44 mm vom Teil entfernt. Nach dem Öffnen kurz nachsehen, dass er dort steht.
- **Stützen:** Beim Unterteil rund 2 % der Druckbahnen (Bild `pruefung/Platte_1_Stuetzen_3D.png`): drei Stämme im Displayausschnitt, die zu den Ausschnitten für Keystone und USB-C in der Rückwand hochwachsen, ein Stamm außen an der Rückwand bei der USB-C-Buchse und kurze Stützen entlang der Display-Auflage. Außen bleibt eine kleine Stützspur an der Rückwand. Der Becherrand druckt ohne Stützen. Auf Platte 3 stehen kleine Stützen unter der 3 mm breiten Nase des Kartenbodens, in den zwei Kabelbinder-Ösen des LCD-Bodens und an den Rasthaken von Blindstopfen und Testrahmen (zusammen unter 1 %).
- **Stützen lösen:** Die Voreinstellung lässt 0,24 mm Luft über und unter den Stützen (Standard 0,20), 0,6 mm seitlich zu den Wänden (Standard 0,35), druckt die Stämme einwandig und kühlt die Trennschicht mit 60 % Lüfter. Stützen mit einer Spitzzange in Stücken herausbrechen, Vorsicht an den Einsatz-Domen und der Display-Auflage.
- **Sichtfläche:** Sie ist die erste Schicht. Die Platte muss sauber und unbeschädigt sein, jeder Kratzer und jeder Klebestift-Streifen zeichnet sich ab. Den Brim nach dem Abkühlen rundum abziehen und die Kante fein entgraten; die Elefantenfuß-Kompensation (0,1) hält die Kante schmal.
- **Kammer und Haftung:** Strukturierte PEI-Platte, entfettet. Kammerheizung an, Tür und Deckel zu, vor dem Start 20–30 Minuten mit heißem Bett durchwärmen. Brim nicht weglassen. Nach dem Druck in der geschlossenen Kammer abkühlen lassen, bis das Bett unter etwa 50 °C ist.
- **Netz:** Alle STL im Paket sind geschlossene Netze (geprüft am 13.12.2026).

## Gewindeeinsätze
| Ort | Anz. | Einsatz | Bohrung | Schraube |
|---|---|---|---|---|
| Bodendome | 8 | M3, L 5,7 | Ø 4,0, 6,7 tief | M3 × 8 Senkkopf |
| Display-Ecken | 4 | M3 Short, L 4,0 | Ø 4,0, 5,0 tief, 2,5 mm Restwand zur Blende | M3 × 6 Linsenkopf + Scheibe |
| NFC-Ecken | 4 | M2,5, L 5,7 | Ø 4,0, 6,5 tief, 1,0 mm Restwand zur Kartenfläche | M2,5 × 6 Nylon + Nylonscheibe |
| Pi-Abstandshalter im LCD-Boden | 4 | M2,5, L 5,7 | Ø 4,0, 6,7 tief ab Auflage, 1,0 mm Wand im Auflagekragen | M2,5 × 6 Nylon |

- **Zuerst den `Einsatz_Testblock` (Platte 3) üben:** je eine Bohrung für M3, M3 Short und M2,5, gleiche Tiefen wie im Gehäuse.
- Lötkolben mit Einschmelzspitze, ca. 220–240 °C, Einsatz gerade und ohne Druck einsinken lassen, bis er bündig ist, dann sofort Spitze abziehen.
- Die NFC-Einsätze sitzen dicht unter der Kartenfläche (1,0 mm). Dort besonders langsam und nicht zu heiß arbeiten, sonst zeichnet sich die Stelle oben ab.
- Pi-Abstandshalter: Der Auflagekragen (Ø 6, wegen der Sperrfläche am Pi-Loch) hat neben dem Einsatz nur 1,0 mm Wand. Langsam einsinken lassen und die Auflage danach eben schaben.
- Messing in der Nähe der NFC-Antenne kann die Reichweite etwas verringern. Nach dem Aufbau mit einer Karte testen.

## Passungen
- Logo/Badge: als Einlage im Mehrfarbdruck ohne Spiel, keine Nacharbeit.
- Schrauben-Durchgänge in den Böden Ø 3,2 (M3).

## Keystone-Plätze
- Zwei Standard-Keystone-Öffnungen 14,9 × 19,3 mm in der Rückwand, Wandstärke an der Rastung 2,0 mm, außen 0,8 mm Senkung für bündige Deckel.
- Beispielmodule in Modell und Anleitung: links Digitus USB 2.0 (DN-93402), rechts RJ45-Kupplung Digitus DN-93613-1. Die Kupplung muss in den **rechten** Platz. Gehäusemaße beider Module sind angenommen.
- Vor dem großen Druck den `Keystone_Testrahmen` probedrucken und ein Modul sowie einen Blindstopfen einsetzen.
- Blindstopfen: bei zu strammem Sitz die Elefantenfuß-Kompensation auf 0,2 mm erhöhen.

**Tipp:** Platte 4 (Inlay-Test, knapp 1 h) vor Platte 1 drucken: Kommen Logo und Badge dort sauber, passt es auch am Gehäuse. Sonst vor dem großen Druck die erste Schicht (Z-Versatz) nachstellen. Platte 3 zuerst drucken. Die Testblöcke und der Testrahmen zeigen dann, ob Einsatzbohrungen, Stiftlöcher und Keystone passen, bevor das Gehäuse viele Stunden läuft.

## Verzug (Simulation)
Gerechnet am 13.12.2026 für ABS, Bett 100 °C, Kammer 60 °C. Die Simulation ist vereinfacht (rein elastisch, ohne Brim); ihre Spannungen sind Obergrenzen und taugen nur zum Vergleich der Varianten untereinander.

| Teil und Lage | Auflage | Zug am Bett, schlimmste Stelle | Verformung nach dem Abnehmen |
|---|---|---|---|
| Früher: Gehäuse einteilig, offene Unterseite auf dem Bett | 3.050 mm² | 33 MPa | 1,12 mm |
| Unterteil, Sichtseite auf dem Bett | 32.660 mm² | 12 MPa | 0,32 mm |
| Becherrand | 13.380 mm² | 21 MPa (feineres Rechenraster, eher zu hoch) | 0,07 mm |

- Am 21.12.2026 mit dem geänderten Unterteil nachgerechnet: 12 MPa, 0,33 mm, praktisch unverändert.
- Das Unterteil zieht am stärksten an der äußeren Ecke der Kartenbox am Bett, der Becherrand an der Innenecke am Übergang zur Kartenmulde. Dort den Brim nicht kürzen.
- Beide Teile schrumpfen um rund 0,75 %, in der Länge um 1,8 mm (Unterteil) und 2,1 mm (Rand). Die Stiftlöcher können deshalb über die Länge um wenige Zehntel versetzt sein; dafür lassen sie sich mit 3,0 mm nachbohren.

## Was nicht drin ist
- Kein fertiges G-Code. Alle Platten sind am 13.12.2026 durch Creality Print gelaufen, Platte 1 zweifarbig. Der erste Probedruck hat zu den Änderungen vom 21.12.2026 geführt; das geänderte Unterteil ist noch nicht gedruckt. Ob es verzugsfrei bleibt und wie stramm die Stifte sitzen, zeigt erst der Druck.
- Kleber für den Becherrand, Elektronik und Normteile: siehe Einkaufsliste und Anleitung.
