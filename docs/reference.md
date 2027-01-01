# Reference figures

<!-- Written by dev/reference.py from reference.json. Do not edit by hand. -->

The published figures that the integration and the card use, and where each came from. They are kept in `custom_components/circuit_impedance/reference.json`, and were collected on 2026-12-28.

> **These sources do not replace BS 7671.** None of the figures has been checked against the text of the standard. Leave decisions about wiring to a qualified electrician.

| Status | Meaning |
| --- | --- |
| Published | Stated by the source |
| Derived | Calculated from figures stated by the source |
| Superseded | From a document that has been replaced, so only good enough for a marked guess |
| Partly published | Part of it has no published source, as the note says |

## Resistance of copper conductors at 20 °C, by size in mm²

`copper_resistance` · **Published** · [Prysmian](https://datasheet.prysmian.com/pdf/datasheet/en-GB/312416/GB00_6242Y) and [Prysmian](https://datasheet.prysmian.com/pdf/datasheet/en-GB/312407/GB00_6181Y)

| | Value (mΩ/m) |
| --- | --- |
| 1 | 18.1 |
| 1.5 | 12.1 |
| 2.5 | 7.41 |
| 4 | 4.61 |
| 6 | 3.08 |
| 10 | 1.83 |
| 16 | 1.15 |
| 25 | 0.727 |
| 35 | 0.524 |

1 to 16 mm² are from the 6242Y datasheet, 25 and 35 mm² from the 6181Y one. Sizes up to 2.5 mm² are solid, larger ones stranded.

## Earth size in flat twin and earth cable, by line size in mm²

`twin_and_earth` · **Published** · [Prysmian](https://datasheet.prysmian.com/pdf/datasheet/en-GB/312416/GB00_6242Y) and [Doncaster Cables](https://www.expertelectrical.co.uk/media/catalog/product/h/6/h624-y_data_sheet.pdf)

| | Value (mm²) |
| --- | --- |
| 1 | 1 |
| 1.5 | 1 |
| 2.5 | 1.5 |
| 4 | 1.5 |
| 6 | 2.5 |
| 10 | 4 |
| 16 | 6 |

Applies only to this type of cable. Older cable may differ.

## A ring is (r1 + r2) divided by this, with r1 and r2 measured end to end

`ring_divisor` · **Published** · [IET, 2022](https://electrical.theiet.org/wiring-matters/years/2022/89-march-2022/resistance-readings-for-step-3-of-the-ring-final-circuit-test/)

| | Value |
| --- | --- |
| divisor | 4 |

The IET calls it a rule of thumb, and says it remains valid for 2.5/1.5 mm² rings. It is less exact for 4/1.5 mm².

## Increase in resistance from 20 °C to operating temperature

`warming` · **Derived** · [IET, 2024](https://electrical.theiet.org/wiring-matters/years/2024/100-may-2024/why-are-the-values-of-maximum-earth-fault-loop-impedance-different/)

| | Value |
| --- | --- |
| per degree | 0.004 |
| operating | 70 |
| factor | 1.2 |

The IET gives 0.004 per °C for copper as used by BS 7671, and 70 °C as common at full load. The factor is 1 + 0.004 × (70 - 20).

## Breaker rating on standard socket circuits, by shape and line size in mm²

`common_socket_breakers` · **Published** · [NAPIT, 2006](https://www.voltimum.co.uk/news/standard-circuit-arrangements-socket) and [IET, 2024](https://electrical.theiet.org/wiring-matters/years/2024/103-november-2024/mythbuster-11-adapting-for-change/)

| | Value (A) |
| --- | --- |
| radial, 2.5 | 20 |
| radial, 4 | 32 |
| ring, 2.5 | 32 |

NAPIT gives all three, but in 2006, before the current edition of BS 7671. The IET confirms only the 2.5 mm² ring. 30 A devices are also used where 32 A is given. Standard arrangements, not limits for every circuit.

## Ze often quoted as the maximum for a single-phase supply up to 100 A

`ze_by_earthing` · **Superseded** · [IET, 2018](https://electrical.theiet.org/wiring-matters/years/2018/72-september-2018/earth-fault-loop-impedance-revision-of-ena-engineering-recommendation-p23/)

| | Value (Ω) |
| --- | --- |
| TN-S | 0.8 |
| TN-C-S | 0.35 |

From ENA ER P23/1:1991, which has been replaced. The TN-C-S figure was quoted for both PME and PNB. Never guaranteed: network operators do not have to provide a particular maximum, and BS 7671 requires Ze to be verified. The 21 Ω for TT is left out, because it does not include the consumer's own earth electrode.

## Ze that a share of existing single-phase supplies up to 100 A are below

`ze_existing_supplies` · **Published** · [IET, 2018](https://electrical.theiet.org/wiring-matters/years/2018/72-september-2018/earth-fault-loop-impedance-revision-of-ena-engineering-recommendation-p23/)

| | Value (Ω) |
| --- | --- |
| 90% | 0.34 |
| 98% | 0.64 |

From ENA ER P23/2:2018, which gives one set of figures for every type of earthing. The 98% figure is the guess when the type of earthing is not known.

## The 1991 figure for TN-C-S, which can still be used

`ze_tn_c_s` · **Published** · [NICEIC, 2026](https://niceic.com/amendment-four/) and [IET, 2018](https://electrical.theiet.org/wiring-matters/years/2018/72-september-2018/earth-fault-loop-impedance-revision-of-ena-engineering-recommendation-p23/)

| | Value (Ω) |
| --- | --- |
| TN-C-S | 0.35 |

NICEIC says so in its answers on Amendment 4, about PNB supplies. It is not guaranteed for any one supply.

## How far the voltage of a low voltage supply may be from the declared 230 V

`supply_voltage` · **Published** · [ESQCR, 2002](https://www.legislation.gov.uk/uksi/2002/2665/regulation/27)

| | Value (%) |
| --- | --- |
| above | 10 |
| below | 6 |

216.2 to 253 V, at the supply terminals. Further along a circuit, the voltage is lower while it is loaded. The regulation's page was offline on 2027-01-01, so the figures are from extracts of it in search results and still have to be checked against the page. The network operators have proposed a lower limit of 207 V, which was not in force as far as could be found.

## Whether the network operator has to state the maximum Ze in writing

`ze_statement` · **Published** · [ESQCR, 2002](https://www.legislation.gov.uk/uksi/2002/2665/regulation/28)

| | Value |
| --- | --- |
| on request | yes |

To anyone who can show a reasonable cause. The statement also covers the type of earthing, the highest fault current, and the type and rating of the operator's fuse.

## Highest instantaneous trip current of a BS EN 60898-1 breaker, as a multiple of its rating

`trip_multiple` · **Published** · [BEAMA, 2022](https://www.beama.org.uk/static/2a6f44a3-2e72-4870-870fb0958c63c470/BEAMA-Guide-Low-Voltage-Circuit-breaker-Standards.pdf)

| | Value |
| --- | --- |
| B | 5 |
| C | 10 |
| D | 20 |

The top of each range: B 3 to 5, C 5 to 10, D 10 to 20.

## Cmin, for the maximum Zs of a breaker

`minimum_voltage_factor` · **Published** · [IET, 2024](https://electrical.theiet.org/wiring-matters/years/2024/100-may-2024/why-are-the-values-of-maximum-earth-fault-loop-impedance-different/)

| | Value |
| --- | --- |
| c min | 0.95 |

With 230 V and a multiple of 5, this gives 1.37 Ω for a 32 A type B breaker, as in the article.

## Share of the maximum Zs that a cold reading is compared with

`measured_zs_factor` · **Published** · [IET, 2024](https://electrical.theiet.org/wiring-matters/years/2024/100-may-2024/why-are-the-values-of-maximum-earth-fault-loop-impedance-different/)

| | Value |
| --- | --- |
| factor | 0.8 |

Allows for conductors warming under load.

## Recommended maximum voltage drop on a public supply

`voltage_drop` · **Published** · [IET, 2020](https://electrical.theiet.org/media/2466/wiring-matters-issue-81-july-2020.pdf) and [IET, 2023](https://electrical.theiet.org/wiring-matters/years/2023/96-july-2023/how-voltage-drop-can-affect-ev-charging-point-open-pen-detection-devices/)

| | Value (%) |
| --- | --- |
| lighting | 3 |
| other | 5 |

The 2023 article confirms the 5% and says that the values are informative.

## Sizes of meter tails

`meter_tails` · **Partly published** · [Electrical Safety First](https://www.electricalsafetyfirst.org.uk/media/k2bf2kbh/best_practice-guide-1_issue-52.pdf) and [Electrical Safety First](https://www.electricalsafetyfirst.org.uk/resources-for-electricians/wiring-regulations-help/)

| | Value (mm²) |
| --- | --- |
| mentioned | 16 or 25 |
| possible | 10 |

The guide says that 16 mm² tails with a 100 A fuse could be adequate under conditions, and mentions 25 mm² line conductors. No source was found for 10 mm², which comes from the owner. Never used to assume a size.

## Sources

- Prysmian: [6242Y datasheet](https://datasheet.prysmian.com/pdf/datasheet/en-GB/312416/GB00_6242Y)
- Prysmian: [6181Y datasheet](https://datasheet.prysmian.com/pdf/datasheet/en-GB/312407/GB00_6181Y)
- Doncaster Cables: [H6242Y datasheet](https://www.expertelectrical.co.uk/media/catalog/product/h/6/h624-y_data_sheet.pdf)
- IET: [Wiring Matters 72, Earth fault loop impedance: revision of ENA Engineering Recommendation P23](https://electrical.theiet.org/wiring-matters/years/2018/72-september-2018/earth-fault-loop-impedance-revision-of-ena-engineering-recommendation-p23/), 2018
- NICEIC: [Understanding BS 7671:2018 + Amendment 4:2026](https://niceic.com/amendment-four/), 2026
- ESQCR: [Electricity Safety, Quality and Continuity Regulations 2002, regulation 28](https://www.legislation.gov.uk/uksi/2002/2665/regulation/28), 2002
- ESQCR: [Electricity Safety, Quality and Continuity Regulations 2002, regulation 27](https://www.legislation.gov.uk/uksi/2002/2665/regulation/27), 2002
- IET: [Wiring Matters 81, Amps per pound](https://electrical.theiet.org/media/2466/wiring-matters-issue-81-july-2020.pdf), 2020
- IET: [Wiring Matters 89, Resistance readings for step 3 of the ring final circuit test](https://electrical.theiet.org/wiring-matters/years/2022/89-march-2022/resistance-readings-for-step-3-of-the-ring-final-circuit-test/), 2022
- IET: [Wiring Matters 96, How voltage drop can affect EV charging point open PEN detection devices](https://electrical.theiet.org/wiring-matters/years/2023/96-july-2023/how-voltage-drop-can-affect-ev-charging-point-open-pen-detection-devices/), 2023
- IET: [Wiring Matters 100, Why are the values of maximum earth fault loop impedance different?](https://electrical.theiet.org/wiring-matters/years/2024/100-may-2024/why-are-the-values-of-maximum-earth-fault-loop-impedance-different/), 2024
- IET: [Wiring Matters 103, Mythbuster 11: Adapting for change](https://electrical.theiet.org/wiring-matters/years/2024/103-november-2024/mythbuster-11-adapting-for-change/), 2024
- NAPIT: [Standard circuit arrangements for socket-outlet circuits](https://www.voltimum.co.uk/news/standard-circuit-arrangements-socket), 2006
- BEAMA: [Guide to low voltage circuit-breaker standards](https://www.beama.org.uk/static/2a6f44a3-2e72-4870-870fb0958c63c470/BEAMA-Guide-Low-Voltage-Circuit-breaker-Standards.pdf), 2022
- Electrical Safety First: [Best Practice Guide 1, issue 5.2](https://www.electricalsafetyfirst.org.uk/media/k2bf2kbh/best_practice-guide-1_issue-52.pdf)
- Electrical Safety First: [Wiring Regulations help](https://www.electricalsafetyfirst.org.uk/resources-for-electricians/wiring-regulations-help/)
