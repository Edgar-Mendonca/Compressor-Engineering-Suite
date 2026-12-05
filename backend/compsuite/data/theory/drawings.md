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
