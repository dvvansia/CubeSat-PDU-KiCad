# CubeSat Power Distribution Unit (PDU) – KiCad 9.0 schematic

A hierarchical KiCad 9.0 schematic of a small power distribution unit for an educational Earth-observation
CubeSat. A solar panel and a 2S Li-ion battery are combined with a diode-OR, protected by a fuse, a TVS diode
and a reverse-polarity P-MOSFET, and regulated to a 5 V payload rail and a 3.3 V rail for the onboard computer
and sensors.

> **Educational design, not flight-qualified.** Parts are commercial/industrial grade, not radiation-tolerant,
> and no space derating or outgassing review has been done. See [Limitations](#limitations).

| | |
|---|---|
| Tool | KiCad 9.0.7 (Schematic Editor) |
| Structure | ROOT sheet + 4 hierarchical sheets |
| Parts | 44 (23 BOM lines) |
| ERC | **0 errors, 0 warnings** (kicad-cli and KiCad GUI, default rules, nothing excluded) |
| Status | v1.0 schematic complete, footprints assigned. **No PCB layout yet.** |

![Root sheet](05_Results/screenshots/00_ROOT_KiCad.png)

## Architecture

```
 SOLAR PANEL (J1) ─SOLAR_IN──►|D1 SS34 ─┐
                                        ├─ VIN_MAIN ─► F1 2 A ─► Q1 P-FET ─ VIN_PROTECTED ─┬─► U1 LM2937-5.0 ─ +5V_MAIN ──┬─► J3 Payload 5 V
 BATTERY 2S (J2) ─BATTERY_IN─►|D2 SS34 ─┘                │ D3 SMAJ10A   (reverse pol.)    │                             └─► D4 LED
                                                         ▼ GND                            └─► U2 LM1117-3.3 ─ +3V3_MAIN ─┬─► J4 OBC 3.3 V
                                                                                                                         ├─► J5 Sensors 3.3 V
                                                                                                                         └─► D5 LED
```

| Sheet | File | Contents | Sheet pins |
|---|---|---|---|
| 00 ROOT | `CubeSat_PDU.kicad_sch` | Architecture overview, 4 sheet symbols, net summary, power budget | – |
| 01 POWER_INPUT | `01_POWER_INPUT.kicad_sch` | J1, J2, C1–C4, D1/D2 diode-OR, GND PWR_FLAG | VIN_MAIN (out) |
| 02 INPUT_PROTECTION | `02_INPUT_PROTECTION.kicad_sch` | F1 fuse, D3 TVS, Q1 + R1 reverse polarity, C5/C6, TP1 | VIN_MAIN (in), VIN_PROTECTED (out) |
| 03 VOLTAGE_REGULATION | `03_VOLTAGE_REGULATION.kicad_sch` | U1 5 V and U2 3.3 V LDOs, C7–C12, TP2, TP3 | VIN_PROTECTED (in), +5V_MAIN, +3V3_MAIN (out) |
| 04 POWER_DISTRIBUTION | `04_POWER_DISTRIBUTION.kicad_sch` | J3–J5, C13–C15, D4/D5 + R2/R3 indicators, TP4 | +5V_MAIN, +3V3_MAIN (in) |

Nets: `SOLAR_IN`, `BATTERY_IN`, `VIN_MAIN`, `VIN_FUSED` (local), `VIN_PROTECTED`, `+5V_MAIN`, `+3V3_MAIN`, `GND`.

## How it works

1. **Inputs.** J1 (solar) and J2 (battery) each have 10 µF + 100 nF decoupling. Schottky diodes D1/D2 form a
   diode-OR: whichever source is higher feeds `VIN_MAIN`, with no switching between sun and eclipse, and the
   battery can never back-feed the panel.
2. **Protection.** `VIN_MAIN` goes through fuse F1 (2 A). TVS D3 clamps transients after the fuse; a sustained
   over-voltage makes it conduct hard and blow F1. P-MOSFET Q1 (gate to GND via R1) turns fully on with correct
   polarity (65 mΩ) and blocks with reversed polarity. C5/C6 filter the result into `VIN_PROTECTED`.
3. **Regulation.** U1 LM2937-5.0 makes `+5V_MAIN`, U2 LM1117-3.3 makes `+3V3_MAIN`, both directly from
   `VIN_PROTECTED`. Output tantalum capacitors (22 µF, ESR 0.3–3 Ω) sit inside both datasheets' stability windows.
4. **Distribution.** `+5V_MAIN` feeds J3 (payload); `+3V3_MAIN` feeds J4 (OBC) and J5 (sensors). Green LEDs
   D4/D5 show each rail is present. All connectors: pin 1 = supply, pin 2 = GND.

| Sheet | Screenshot |
|---|---|
| 01 POWER_INPUT | ![](05_Results/screenshots/01_POWER_INPUT_KiCad.png) |
| 02 INPUT_PROTECTION | ![](05_Results/screenshots/02_INPUT_PROTECTION_KiCad.png) |
| 03 VOLTAGE_REGULATION | ![](05_Results/screenshots/03_VOLTAGE_REGULATION_KiCad.png) |
| 04 POWER_DISTRIBUTION | ![](05_Results/screenshots/04_POWER_DISTRIBUTION_KiCad.png) |

## Key components

Each semiconductor's pinout was checked against the manufacturer datasheet, the KiCad symbol and the KiCad footprint pad numbering.

| Ref | Part | Key ratings | Footprint |
|---|---|---|---|
| U1 | TI LM2937IMP-5.0/NOPB | 5.0 V, 400 mA max (SOT-223), V<sub>IN</sub> 26 V, dropout 0.5 V typ / 1.0 V max | SOT-223-3_TabPin2 |
| U2 | TI LM1117IMP-3.3/NOPB | 3.3 V, 800 mA, V<sub>IN</sub> 15 V rec. / 20 V abs. max, dropout 1.2 V max | SOT-223-3_TabPin2 |
| D1, D2 | Vishay SS34-E3/57T | 40 V, 3 A Schottky | **D_SMC** (the KiCad default D_SMA does not match the Vishay package) |
| D3 | Littelfuse SMAJ10A | 400 W TVS, V<sub>R</sub> 10 V, V<sub>C</sub> 17 V @ 23.5 A | D_SMA |
| Q1 | Diodes Inc. DMP3099L-7 | P-ch, –30 V, ±20 V V<sub>GS</sub>, 65 mΩ | SOT-23 |
| F1 | Littelfuse 0466002.NR | 2 A very fast-acting, 1206 | Fuse_1206 |
| J1–J5 | JST B2B-XH-A | 2-pin, 2.50 mm, 3 A | JST_XH vertical |
| D4, D5 | Kingbright APT2012SGC | Green 0805 LED | LED_0805 |

Full BOM: [`04_Exports/CubeSat_PDU_BOM.csv`](04_Exports/CubeSat_PDU_BOM.csv).

## Power budget (v1.0 allocation)

| Load | Rail | Current | Power |
|---|---|---|---|
| Payload (J3) | +5V_MAIN | 250 mA | 1.25 W |
| Onboard computer (J4) | +3V3_MAIN | 150 mA | 0.50 W |
| Sensors (J5) | +3V3_MAIN | 50 mA | 0.17 W |
| LEDs D4, D5 | both | 2 × 2.1 mA | 0.02 W |
| **Bus input at 7.4 V** | | **≈ 0.47 A** | **≈ 3.5 W** |

Overall efficiency is about 55 % because both rails are linear. Losses at 7.4 V: diode-OR 0.19 W, U1 0.51 W,
U2 0.76 W. The fuse runs at about 24 % of its rating.

| Battery | VIN_PROTECTED | 5 V rail | 3.3 V rail |
|---|---|---|---|
| 8.4 V (full) | ≈ 7.95 V | regulated | regulated |
| 7.4 V (nominal) | ≈ 6.95 V | regulated | regulated |
| 6.45 V | ≈ 6.0 V | regulated (guaranteed limit) | regulated |
| 6.0 V (empty) | ≈ 5.55 V | **may drop out (≈ 5.0 V marginal)** | regulated |

## ERC

- `kicad-cli sch erc --severity-all`: **0 errors, 0 warnings** on all five sheets, confirmed again in the KiCad GUI.
- Two deliberate `PWR_FLAG`s: on GND (supplied through passive connectors) and on `VIN_PROTECTED` (reached only
  through passive F1/Q1). Removing the second one in a test copy correctly raised `power_pin_not_driven`.
- With every optional rule switched on, the only findings are 2 intentional `footprint_link_issues` on D1/D2
  (SMC footprint vs the symbol's SMA filter, see above).

Reports: [`05_Results/`](05_Results).

## Limitations

1. **5 V rail sags below about 6.45 V battery.** Regulation of +5V_MAIN is guaranteed only above that; between
   6.45 V and 6.0 V it can drop out. A buck or buck-boost stage in v2 removes this.
2. Linear regulation: ≈ 55 % efficient, ≈ 1.3 W of heat to conduct away in vacuum.
3. No battery charging, MPPT or BMS (assumed on a separate battery board).
4. No per-output current limit, load switch or latch-up protection, and no telemetry.
5. Solar panel V<sub>OC</sub> must stay ≤ 10 V (SMAJ10A stand-off) at the coldest temperature.
6. JST XH connectors and commercial tantalums are not flight-grade choices.
7. No PCB layout or DRC yet.

The full reasoning is in the [design report](03_Documentation/CubeSat_PDU_Design_Report.md).

## Repository layout

| Folder | Contents |
|---|---|
| `00_Project` | KiCad project `CubeSat_PDU.kicad_pro`, root sheet + 4 hierarchical sheets (symbols embedded, so it opens without extra libraries) |
| `01_Libraries` | No custom symbols/footprints needed; all from standard KiCad 9.0 libraries |
| `03_Documentation` | Design report, datasheet references with source URLs, generator scripts |
| `04_Exports` | Schematic PDF, per-sheet SVGs, BOM CSV, netlist |
| `05_Results` | ERC reports (text + JSON), KiCad screenshots |

Manufacturer datasheets are not included in this repository (they are the manufacturers' copyrighted documents);
[`03_Documentation/Datasheet_References.md`](03_Documentation/Datasheet_References.md) lists the exact source for each.

## Open / rebuild

Open `00_Project/CubeSat_PDU.kicad_pro` in KiCad 9.0. The schematics were generated by
`03_Documentation/scripts/gen_pdu.py` from the official KiCad library symbols and then verified with kicad-cli
(netlist compared net by net, ERC, exports):

```
cd 03_Documentation/scripts
python gen_pdu.py ../../00_Project
kicad-cli sch erc --severity-all ../../00_Project/CubeSat_PDU.kicad_sch
```

Regenerating overwrites manual edits; once you edit in KiCad, treat the KiCad files as the master.

## Progress log

- 2026-12-10 v1.0: parts chosen and checked against datasheets; schematic generated (5 sheets, 44 parts) and
  verified with kicad-cli netlist + ERC (0/0); footprints assigned; PDF/BOM/netlist/SVG exported; opened in the
  KiCad GUI, GUI ERC 0/0, screenshots of all 5 sheets saved.
- Next: PCB layout + DRC, or v2 (buck regulators, per-channel eFuses, telemetry).

## License

MIT, see [LICENSE](LICENSE).
