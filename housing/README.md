# CoffeePy – print package for the Creality K2 Plus (ABS)

Version 2026-12-21 · Deutsche Fassung: [README.de.md](README.de.md) · How it fits the rest: [docs/ARCHITECTURE.md](../docs/ARCHITECTURE.md#housing)

Since 2026-12-13 the enclosure consists of **two printed parts**: the **lower part** (LCD box, card box, logo and badge inlaid flush) and the **mug rim**, which is plugged on with six printed locating pins and glued after assembly. The lower part is printed with its visible face on the bed: the visible face takes on the texture of the build plate, logo and badge are printed in the first five layers, and the part rests on about 32,500 mm² instead of 2,700 mm². The adhesion tabs, the adhesion test and the foot at the left end are gone. **Heat-set threaded inserts** are used instead of nuts.

**Changed on 2026-12-21 (after the first test print):** the inner front wall of the LCD box is now closed all the way along (the slot along the mug bulge is gone, the wall no longer breaks off); the two rear relief notches for the display lugs are larger (radius 4.5 → 6.75 mm, at least 1.25 mm clearance, no filing needed); USB-C opening 12.8 × 6.1 mm instead of 12.3 × 5.6 mm, wall at the socket 1.5 instead of 2.0 mm. Only `Gehaeuse_Unterteil.stl` and plate 1 change; mug rim, bottom plates and inlay are unchanged.

## Contents
| Folder/file | Contents |
|---|---|
| `platten/Platte_1_Unterteil_zweifarbig.3mf` | Enclosure lower part, visible face on the bed, as **one object with two parts**: lower part (filament 1) and inlay logo + badge (filament 2) |
| `platten/Platte_2_weiss_Becherrand.3mf` | Mug rim, glue face on the bed |
| `platten/Platte_4_Inlaytest_zweifarbig.3mf` | Inlay test: two 1.6 mm thin cut-outs of the visible face with logo and badge, two colours, same settings as plate 1 |
| `platten/Platte_3_weiss_Boeden_Stopfen_Stifte_Testteile.3mf` | LCD bottom plate, card bottom plate, 2× blanking plug, 8× locating pin, keystone test frame, insert test block, pin test block |
| `creality_print/*.json` | Process and filament presets for Creality Print (see below) |
| `stl/*.stl` | All printed parts individually, in print orientation |
| `anleitung/` | Assembly guide as PDF, German and English |
| `pruefung/` | Pictures from the checks: supports and top view of plate 1, top view of plate 3, simulated warping of the lower part and the mug rim |
| `Shopping_list_BOM_EN.csv` | Printed and standard parts, electronics, small items, tools (Excel: separator “;”) |

## Build plates
| Plate | Filament | Parts | Print height | Print time / filament (sliced) |
|---|---|---|---|---|
| 1 | ABS white + ABS 2nd colour | Enclosure lower part (A) with logo and badge in colour 2, one printed part | 58.9 mm | about 12 h 55 min, 277 g (about 4 g of it second colour), 5 colour changes |
| 4 | ABS white + ABS 2nd colour | Inlay test (cut-outs around logo and badge) | 1.6 mm | 52 min, 11 g, 5 colour changes |
| 2 | ABS white | Mug rim (E) | 8 mm | 2 h 42 min, 57 g, no supports |
| 3 | ABS white | LCD bottom plate (B), card bottom plate (C), 2× blanking plug (D, optional), 8× locating pin (F, 6 + 2 spare), keystone test frame, insert test block, pin test block | 11 mm | 3 h 23 min, 112 g, a few small supports |

**Do not change the orientation** (rotating about Z is fine, do not tilt):
- The lower part lies upside down with the sloped visible face (display plane) flat on the bed. The open bottom side points up at an angle.
- The mug rim lies with its glue face on the bed (about 13,400 mm² contact), the rounding points up.
- Both bottom plates lie with their outer side (screw countersinks) on the bed; standoffs, eyelets and the raised centre point up.
- Blanking plugs lie with the cover (visible side) on the bed, locating pins stand upright.

## Opening the plates
- Since 2026-12-13 the three files in `platten/` are **complete Creality Print projects**: printer (K2 Plus 0.4), process, filaments, part positions and, for plate 1, the prime tower are stored in the file. Open them with File → Open Project or by dragging them into the window. The JSON presets do **not** have to be imported first.
- The presets show up in the project as “CoffeePy …”. If the program asks whether to take over the (modified) presets contained in the project: yes.
- Checked with Creality Print **7.3.3**: the slicer loads each of the three files without any further input and slices it with the project values (command line; the GUI itself was not operated). An older program version may report that the file comes from a newer version – then update Creality Print, or load the STL files from `stl/` and import the JSON presets.
- Build plate: the project carries the plate type of the system profile. The bed temperatures are set the same for all plate types (105/100 °C); select the plate actually fitted in the program.

## Two colours with the CFS (or one colour)
- Open plate 1: the object “CoffeePy_Gehaeuse_Unterteil” has two parts. Part “Gehaeuse-Unterteil” → filament 1 (ABS white), part “Logo + Badge (Farbe 2)” → filament 2. Both filaments must be ABS.
- If Creality Print does not take over the assignment, load `Gehaeuse_Unterteil.stl` and `Inlay_Logo_Badge.stl` from `stl/` **at the same time** and answer “load as one object with multiple parts” with Yes. The coordinates already match. Then give the part `Inlay_Logo_Badge` filament 2 in the object tree.
- Logo and badge are 0.8 mm thick (5 layers of 0.16 mm) and lie **flush in the visible face**, directly on the bed. The colour change only happens in these first five layers.
- The radio arcs of the NFC badge are separate islands without connecting bridges; they are printed straight into their pockets.
- **Single colour:** print `Gehaeuse_Unterteil.stl` only. Logo and badge then remain visible as a 0.8 mm deep engraving.

## Mug rim, locating pins, gluing
- Six holes of **Ø 3.0 mm** in the lower part and in the rim fix the position. The pins are printed (Ø 2.8 × 8 mm, upright); no metal pins are needed.
- **Re-drilling:** if the pins are too tight, re-drill the holes with a 3.0 mm bit in a cordless drill. In the rim no deeper than 4.5 mm (3.5 mm of material remain above), with tape around the bit as a depth stop. In the lower part four of the six holes break through into the inside after about 5 mm, two are 6 mm deep blind holes.
- **Test first:** the `Stift_Testblock` (plate 3) has four holes of Ø 2.9 / 3.0 / 3.1 / 3.2 mm. It shows how the pins fit on this printer.
- **Order:** first put the pins into the rim with a drop of glue (they sit in blind holes there and cannot slip through), then plug on the rim. The rim is the last part to go onto the enclosure, see step 14 of the guide.
- **Glue:** ABS cement or superglue, thinly, keeping clear of the inner edges.
- Pins printed onto one of the parts instead of loose pins are not possible in this orientation: both glue faces lie on the bed.

## Creality Print settings
`creality_print/` contains three process presets and two filament presets. All three plates were sliced with these values in Creality Print for “Creality K2 Plus 0.4 nozzle” on 2026-12-13 (command line), without errors, warnings or conflicts.

| File | For | Key values |
|---|---|---|
| `CoffeePy_Gehaeuse_zweifarbig_0.16mm_K2Plus.json` | Plates 1 and 4 (process, since 2026-12-21) | as the enclosure preset, plus against smeared inlays: **first layer 0.16 mm** (logo/badge = exactly 5 layers) with **0.42 mm line width** instead of 0.5, first layer 25 mm/s (infill 40), **Arachne walls** (fine strokes as walls instead of hairline gap fill), travel avoids crossing walls. In the project also: **nozzle lifts on every travel** (Normal Lift) and **flush volumes 440 / 1000 mm³** (white→black / black→white, instead of 337 / 767) |
| `CoffeePy_Gehaeuse_0.16mm_K2Plus.json` | Plate 2 (process; plate 1 too until 2026-12-20) | 0.16 mm layers, 4 walls, 6/5 top/bottom, 20 % gyroid, **supports on (tree, auto, 40°)**, 8 mm brim outside and inside without gap, elephant foot 0.1, prime tower on, first layer 35 mm/s, outer wall 120 mm/s, inner wall 180 mm/s |
| `CoffeePy_Boeden_0.20mm_K2Plus.json` | Plate 3 (process) | 0.20 mm layers, 4 walls, 5/4, 25 % gyroid, **supports on (normal, auto, 30°)** with the same distances as for the enclosure, 5 mm brim, elephant foot 0.1 |
| `CoffeePy_Filament_HyperABS_weiss_K2Plus.json` | White (Creality Hyper ABS) | nozzle 260 °C, **bed 105 °C first layer, then 100 °C** (system profile: only 80 °C), chamber 60 °C, fan 10–30 %, overhangs 40 %, no fan for the first 5 layers |
| `CoffeePy_Filament_CR-ABS_schwarz_K2Plus.json` | Black (Creality CR-ABS) | same values as white |

- **Import:** File → Import → Import Configs, select the JSON. The presets then appear under “User”.
- **Note on the import:** all four files were checked against the rules of the import dialog on 2026-12-13 and loaded by the slicer in a test; the dialog itself was not operated. If a file is refused anyway, set the values from the table by hand: process in “0.20mm Standard @Creality K2 Plus 0.4 nozzle”, filament in “Hyper ABS” or “CR-ABS @Creality K2 Plus 0.4 nozzle”.
- **White must be filament 1:** with two filaments the first one sets the bed temperature. Please check on the spool whether 100 °C bed is within the manufacturer's range for Hyper ABS.
- **Prime tower (plate 1 only):** at the default position the prime tower can stand inside the part (G-code conflict). Its position is stored in the project of plate 1: x 150, y 20, it needs about 25 × 25 mm and stands 44 mm from the part. After opening, briefly check that it stands there.
- **Supports:** on the lower part about 2 % of the print paths (picture `pruefung/Platte_1_Stuetzen_3D.png`): three trunks in the display cut-out that grow up to the keystone and USB-C openings in the back wall, one trunk outside at the back wall near the USB-C socket and short supports along the display seat. A small support mark remains outside on the back wall. The mug rim prints without supports. On plate 3 small supports stand under the 3 mm wide nose of the card bottom plate, in the two cable-tie eyelets of the LCD bottom plate and at the snap hooks of the blanking plugs and the test frame (under 1 % in total).
- **Removing supports:** the preset leaves 0.24 mm of air above and below the supports (default 0.20), 0.6 mm sideways to the walls (default 0.35), prints the trunks with a single wall and cools the interface layer with 60 % fan. Break the supports out in pieces with pointed pliers, taking care at the insert bosses and the display seat.
- **Visible face:** it is the first layer. The plate must be clean and undamaged; every scratch and every streak of glue stick shows. Peel off the brim all round after cooling and lightly deburr the edge; the elephant foot compensation (0.1) keeps the edge narrow.
- **Chamber and adhesion:** textured PEI plate, degreased. Chamber heater on, door and lid closed, let the chamber heat up for 20–30 minutes with the bed hot before starting. Do not drop the brim. After printing, let the part cool in the closed chamber until the bed is below about 50 °C.
- **Mesh:** all STL files in the package are closed meshes (checked on 2026-12-13).

## Threaded inserts
| Location | Qty | Insert | Hole | Screw |
|---|---|---|---|---|
| Screw bosses | 8 | M3, L 5.7 | Ø 4.0, 6.7 deep | M3 × 8 countersunk |
| Display corners | 4 | M3 short, L 4.0 | Ø 4.0, 5.0 deep, 2.5 mm to the bezel | M3 × 6 pan head + washer |
| NFC corners | 4 | M2.5, L 5.7 | Ø 4.0, 6.5 deep, 1.0 mm to the card surface | M2.5 × 6 nylon + nylon washer |
| Pi standoffs in the LCD bottom plate | 4 | M2.5, L 5.7 | Ø 4.0, 6.7 deep from the seat, 1.0 mm wall in the seat collar | M2.5 × 6 nylon |

- **Practise on the `Einsatz_Testblock` (plate 3) first:** one hole each for M3, M3 short and M2.5, same depths as in the enclosure.
- Soldering iron with an insert tip, about 220–240 °C. Let the insert sink in straight and without force until flush, then pull the tip away at once.
- The NFC inserts sit close below the card surface (1.0 mm). Work slowly and not too hot there, otherwise the spot shows on top.
- Pi standoffs: the seat collar (Ø 6, because of the keep-out area around the Pi mounting hole) has only 1.0 mm of wall next to the insert. Let it sink in slowly and scrape the seat flat afterwards.
- Brass near the NFC antenna can reduce the read range a little. Test with a card after assembly.

## Fits
- Logo/badge: inlays in the multi-colour print without clearance, no finishing.
- Screw clearance holes in the bottom plates Ø 3.2 (M3).

## Keystone slots
- Two standard keystone openings 14.9 × 19.3 mm in the back wall, wall at the latch 2.0 mm, 0.8 mm recess outside for flush covers.
- Example modules in model and guide: Digitus USB 2.0 (DN-93402) on the left, Digitus DN-93613-1 RJ45 coupler on the right. The coupler has to go into the **right** slot. Housing dimensions of both modules are assumed.
- Before the big print, test-print the `Keystone_Testrahmen` and try a module and a blanking plug in it.
- Blanking plugs: if too tight, raise elephant foot compensation to 0.2 mm.

**Tip:** print plate 4 (inlay test, just under 1 h) before plate 1: if logo and badge come out clean there, they will on the enclosure too. Otherwise adjust the first layer (Z offset) before the long print. Print plate 3 first. The test blocks and the test frame then show whether insert holes, pin holes and keystone fit before the enclosure runs for many hours.

## Warping (simulation)
Calculated on 2026-12-13 for ABS, bed 100 °C, chamber 60 °C. The simulation is simplified (purely elastic, no brim); its stresses are upper bounds and only serve to compare the variants with each other.

| Part and orientation | Contact area | Pull on the bed, worst spot | Distortion once off the bed |
|---|---|---|---|
| Before: one-piece enclosure, open underside on the bed | 3,050 mm² | 33 MPa | 1.12 mm |
| Lower part, visible face on the bed | 32,660 mm² | 12 MPa | 0.32 mm |
| Mug rim | 13,380 mm² | 21 MPa (finer calculation grid, rather too high) | 0.07 mm |

- Recalculated on 2026-12-21 with the changed lower part: 12 MPa, 0.33 mm, practically unchanged.
- The lower part pulls hardest on the bed at the outer corner of the card box, the mug rim at the inner corner next to the card recess. Do not shorten the brim there.
- Both parts shrink by about 0.75 %, in length by 1.8 mm (lower part) and 2.1 mm (rim). The pin holes can therefore be offset by a few tenths over the length; that is why they can be re-drilled with 3.0 mm.

## Not included
- No ready G-code. All plates were run through Creality Print on 2026-12-13, plate 1 in two colours. The first test print led to the changes of 2026-12-21; the changed lower part has not been printed yet. Only the print will show whether it stays free of warping and how tight the pins fit.
- Glue for the mug rim, electronics and standard parts: see the shopping list and the guide.
