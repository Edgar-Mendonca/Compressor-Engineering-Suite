# Machine geometry, drawings and 3D model

## What this module does
The design results (sizing, impellers, rotor, bearings and seals) are turned into one parametric description of the machine: the stator (diffusers, return channels, discharge collectors), the casing, the end covers and the nozzles. The 2D drawings (general arrangement, cross-section, rotor and stator), the 3D model and the FEA meshes all read this one description, so they always agree with the calculations.

Lengths are in mm. $z$ runs along the shaft from the coupling end and $r$ is the radius. The cross-section is drawn as an upper half and mirrored.

The geometry is preliminary: it sizes the main parts for proposals, layout and checks. It is not a substitute for the vendor's detailed design.

## Stator
After each impeller, a vaneless diffuser runs out to

$$D_3 = k\,D_2, \qquad b_3 = 0.95\,b_2$$

with $k$ = 1.55 by default (1.4–1.8 is usual). Inside a section, a 180° crossover bend of radius $b_3$ and a return channel lead the gas back to the eye of the next impeller. The last impeller of a section discharges into a collector of square section, sized for a mean velocity $v_c$ (25 m/s by default):

$$a = \sqrt{\frac{Q_d}{v_c}}$$

The casing bore follows from the largest stator diameter plus a 10 mm radial gap, rounded up to 10 mm.

### Back-to-back sections
The second section faces the other way. Its first impeller is at the non-drive end, and it discharges toward the division wall in the middle of the rotor, where the discharge of the first section also sits.

## Design pressure and temperature
Unless entered:

$$P_d = 1.1\,\max\left(P_{d,\max},\ P_{settle}\right), \qquad T_d = T_{d,\max} + 15\ ^\circ\mathrm{C}$$

$P_{d,\max}$ is the highest discharge pressure of any case and $P_{settle}$ is the settle-out pressure from the datasheet.

## Casing
The allowable stress of the casing material at the design temperature is

$$S = \min\left(\frac{S_u}{3.5},\ \frac{S_y}{1.5}\right)$$

The shell is a cylinder under internal pressure (ASME VIII Div. 1, UG-27, circumferential stress), with weld joint efficiency $E$ and corrosion allowance $c$:

$$t = \frac{P\,R}{S\,E - 0.6\,P} + c$$

The flat end covers follow UG-34 with $C$ = 0.30:

$$t_h = d\,\sqrt{\frac{0.30\,P}{S\,E}} + c$$

Thicknesses are rounded up to 5 mm, and the shell is at least 15 mm. The check recomputes the hoop stress with the corroded wall:

$$\sigma = \frac{P\,(R + 0.6\,(t - c))}{E\,(t - c)} \le S$$

### Casing type
"Automatic" chooses a radially split (barrel) casing when the datasheet says radial split, when the design pressure is above 70 bara, or when the hydrogen partial pressure is above 13.8 bar (API 617). Otherwise it chooses a horizontally split casing.

## Nozzles
Each section has a suction and a discharge nozzle. The required bore for a target velocity $v$ is

$$d_n = \sqrt{\frac{4\,Q}{\pi\,v}}$$

The smallest standard nozzle size (NPS) whose bore covers $d_n$ is chosen. The targets are 20 m/s at the suction and 30 m/s at the discharge. The flange class is the lowest ASME B16.5 class (material group 1.1) whose rating at the design temperature covers the design pressure. Nozzles given on the datasheet are checked at the same flow.

## Masses and dimensions
The masses are estimates:
- rotor: shaft plus the attached masses;
- stator: diaphragms at 35 % solid;
- casing: shell plus covers, with 8 % for bosses;
- total: adds 10 % of the casing mass for supports.

Use them for foundation and lifting estimates only.

## Checks
- shell stress against the allowable;
- casing bore against what the stator needs;
- design pressure against the settle-out pressure;
- diffuser ratio;
- casing type against the hydrogen partial pressure;
- nozzle velocities, both ours and the datasheet's.

## Inputs
Every value can be set on this page: casing type, diffuser ratio, design pressure and temperature, corrosion allowance, weld efficiency, nozzle and collector velocities, and casing bore and length. A blank value is calculated.

## Drawings
The drawing set is made from the geometry above, so it always matches the calculations:

| Drawing | Content |
|---|---|
| General arrangement | Elevation, plan and end view: overall dimensions, nozzles (mark, size, class, position from the casing drive-end face), shaft centre height, bearing housings, baseplate and anchor bolts, lifting points, centre of gravity, bundle withdrawal space (barrel casings), data and nozzle tables |
| Cross-section | Longitudinal section, hatched by part (shafts are not hatched, as ISO 128 asks), item balloons and parts list with materials |
| Rotor | Shaft steps with every length and diameter, impellers, thrust collar, journals, probe locations, balance planes, mass table and centre of gravity |
| Stator | Flow path and diaphragms per stage, stage table (D2, b2, eye, D3, b3, exit, return channel, stator diameter) |
| Nozzle schedule | Size, class, facing, orientation, bore, flow, velocity against the target, position, datasheet size |

### Sheets and scale
Sheets follow ISO 5457 (A0–A4, landscape or portrait, 20 mm filing margin). The views are drawn at an ISO 5455 scale $1:s$, and every dimension carries the factor $s$, so it shows the true size in mm:

$$\ell_{paper} = \frac{\ell}{s}, \qquad s \in \{1, 2, 2.5, 5, 10, 15, 20, 25, 50, 75, 100, \ldots\}$$

"Automatic" chooses the smallest standard $s$ at which the views and tables fit the free area of the sheet (above or left of the title block). The automatic sheet size is the smallest from A3 to A0 that reaches the target scale: 1:20 for the general arrangement, 1:5 for the cross-section, rotor and stator.

The projection is first angle (ISO, default) or third angle. In first angle the plan sits below the elevation and the view from the right sits to its left. The title block shows the projection symbol.

### Title block and templates
The built-in title block follows ISO 7200, with a revision table above it. Your own template is a DXF holding the frame and title block. Its fields can be:
- block attributes;
- attribute definitions;
- placeholders in texts, such as `{{DWG_NO}}`, `{{REV}}`, `{{TITLE}}`, `{{SCALE}}`, `{{DATE}}`, `{{CLIENT}}`, `{{PROJECT}}`.

Tags with other names are mapped once (for example DRAWING_NO → drawing number). The views keep clear of the title-block area.

### File formats
- **DXF** (AutoCAD 2018 format), units mm. It has layers by line type (VISIBLE, THIN, HIDDEN, CENTRE, HATCH, DIM, TEXT, TABLE, FRAME, TITLE, MARK), real dimension entities and hatches.
- **PDF**: vector, at true paper size, one page per drawing.
- **DWG**: converted from the same DXF by the free ODA File Converter, which you install once.

Until the drawings are checked and approved, they carry the mark "Preliminary – not for construction".
