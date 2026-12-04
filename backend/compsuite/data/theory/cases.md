# Datasheet import and cases

## What this module does
It reads the operating cases from the client's datasheet (a PDF with a text layer, or Excel) on this PC, shows every value next to the place it came from, and keeps all cases in one case book: bundles (rotors) × cases × sections (stages), each section with its own gas. One bundle and section at a time is handed to the analysis.

## How the datasheet is read
The reader looks for a row that names the sections of each case ("Stage 1  Stage 2  Stage 1 …"). The case names are the words written above each group of section columns, and the bundle is named in a title line. Each row below is a quantity: its label and unit are on the left, one value per column. "Inlet conditions" and "Discharge conditions" headings say which pressure or temperature a row is. Gas analysis tables use the same columns; pseudo-components ("PSEUDO C7*") take their molecular weight and liquid density from the pseudo-component property table.

Nothing is guessed silently: a row the reader does not recognise is listed, and the meaning you give it is remembered for that client. Values whose unit had to be assumed (for example "bar" without a or g) are marked for checking. Scanned PDFs have no text and cannot be read.

## Gauge pressure
Gauge pressures are made absolute with the site barometric pressure from the datasheet (1.01325 bara if none is given):

$$p_{abs} = p_g + p_{baro}$$

## Dry standard flow
A standard flow on a dry basis excludes the water in the gas. The flow the compressor sees includes it:

$$\dot V_{wet} = \frac{\dot V_{dry}}{1 - y_{H_2O}}$$

where $y_{H_2O}$ is the water mole fraction of that section's gas. When the datasheet gives the mass flow, the mass flow is used instead, because it does not depend on the basis or the standard conditions.

## Molecular weight check
The molecular weight of each section's gas is worked out from its composition and compared with the value printed on the datasheet:

$$M = \frac{\sum_i y_i M_i}{\sum_i y_i}$$

A difference over 1 % usually means a mis-read row, a missing component or a pseudo-component with the wrong molecular weight.

## Pseudo-components
A pseudo-component is a petroleum fraction with only its molecular weight $M$ and liquid density (specific gravity $SG = \rho_{liq}/999$) known. The equation of state needs its critical constants, estimated in three steps.

Normal boiling point (Riazi–Daubert 1980), $T_b$ in K:

$$M = 1.6607\times10^{-4}\, T_b^{2.1962}\, SG^{-1.0164}$$

Critical temperature and pressure (Kesler–Lee 1976), $T_b$ in °R, $p_c$ in psia:

$$T_c = 341.7 + 811\,SG + (0.4244 + 0.1174\,SG)\,T_b + (0.4669 - 3.2623\,SG)\,\frac{10^5}{T_b}$$

$$\ln p_c = 8.3634 - \frac{0.0566}{SG} - \left(0.24244 + \frac{2.2898}{SG} + \frac{0.11857}{SG^2}\right)10^{-3}T_b + \left(1.4685 + \frac{3.648}{SG} + \frac{0.47227}{SG^2}\right)10^{-7}T_b^2 - \left(0.42019 + \frac{1.6977}{SG^2}\right)10^{-10}T_b^3$$

Acentric factor (Lee–Kesler), with $T_{br} = T_b/T_c$:

$$\omega = \frac{-\ln(p_c/14.696) - 5.92714 + 6.09648/T_{br} + 1.28862\ln T_{br} - 0.169347\,T_{br}^6}{15.2518 - 15.6875/T_{br} - 13.4721\ln T_{br} + 0.43577\,T_{br}^6}$$

For heavy fractions ($T_{br} > 0.8$) the Kesler–Lee form with the Watson factor $K_w = T_b^{1/3}/SG$ is used. The ideal-gas heat capacity is taken from the n-alkane with the same molecular weight. Pseudo-components are usually a few per cent of a compressor gas, so these estimates move the heat capacity ratio by well under 1 %.

## Limits
- The analysis uses one gas for all cases of the chosen bundle and section (taken from the first complete case); cases whose molecular weight differs by more than 1 % are listed.
- Standard conditions of the datasheet (for example 1.013 bar and 15 °C) are taken as the analysis standard conditions.
- Weight-% gas analyses are not converted; enter mole %.
