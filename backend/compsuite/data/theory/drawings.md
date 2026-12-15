# Machine geometry, drawings and 3D model

## What this module does
The design results (sizing, impellers, rotor, bearings and seals) are turned into one parametric description of the machine: the stator (diffusers, return channels, discharge collectors), the casing, the end covers and the nozzles. From it, the machine is split into its parts (next section). The 2D drawings, the 3D model and the FEA meshes all read these parts, so they always agree with the calculations.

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

## Machine types
The geometry and the drawings cover three types. The type is chosen on the Inputs tab.

| Type | Layout |
|---|---|
| Between-bearing | In-line or back-to-back impellers on one shaft between two bearings; barrel or horizontally split casing (the sections above) |
| Overhung | One impeller on the end of the shaft, axial suction, vaneless diffuser and volute with a tangential discharge; both journal bearings and the thrust bearing in one housing on the drive side |
| Integrally geared | A bull gear at the driver speed and up to four pinions. Each pinion carries one or two overhung impellers with their own volutes, and runs at its own speed |

### Volute
The volute follows the vaneless diffuser. Its circular section grows linearly with the angle $\theta$ from the tongue. The throat runs at the swirl velocity left after the diffuser (free vortex, $c_{u2} \approx 0.65\,U_2$):

$$c_{u3} = c_{u2}\,\frac{r_2}{r_3}, \qquad A_{th} = \frac{Q_d}{c_{u3}}, \qquad A(\theta) = A_{th}\,\frac{\theta}{360^\circ}$$

A discharge cone then slows the gas to the nozzle velocity. The volute wall is sized like the casing shell, with $R$ the volute section radius.

### Integrally geared: pinion speeds
Two impellers share a pinion. The first impeller of each pinion keeps the design tip speed $U_2$ and the flow coefficient of stage 1, so its diameter follows the inlet flow:

$$D_{2,k} = D_{2,1}\sqrt{\frac{Q_k}{Q_1}}, \qquad N_k = \frac{60\,U_2}{\pi D_{2,k}}$$

The second impeller turns at the same speed. At constant flow coefficient its diameter is

$$D_{2,k}' = D_{2,k}\left(\frac{Q_k'}{Q_k}\right)^{1/3}$$

The gear ratio of pinion $k$ is $i_k = N_k / N_{bull}$, where the bull gear turns at the motor synchronous speed $120 f / p$ unless entered.

The pinion shaft is sized for torsion: $d = 1.5\,(16 T / \pi \tau)^{1/3}$ with $\tau$ = 40 MPa. The pinion pitch diameter is at least $1.4\,d$ and at least 70 mm. The bull gear diameter is the largest $d_{p,k}\,i_k$, and the other pinions follow from it:

$$D_{bg} = \max_k (d_{p,k}\,i_k), \qquad d_{p,k} = \frac{D_{bg}}{i_k}, \qquad v_{pitch} = \frac{\pi D_{bg} N_{bull}}{60}$$

The pitch-line velocity is checked against 150 m/s.

### Analysis of these types
Each rotor of these machines is analysed with the same chain as a between-bearing rotor: journal bearings, shaft integrity, seals, lateral rotordynamics (Campbell diagram, damped modes, API 617 unbalance response, Level I stability), impeller stress and thrust. Each runs at its own speed. The rotor and pinion layouts come from the geometry above. The casing selector at the top shows the overhung rotor, or one entry per pinion.

**Overhung rotor.** The impeller sits beyond the inboard bearing. The eye faces away from the coupling, so the impeller thrust acts away from it. No balance piston is fitted, so the thrust bearing carries the full impeller thrust. Besides the API 617 mode-shape and coupling cases, the unbalance response adds a case at the overhung impeller, with $U_a = 2\,U_r$ from the load on the nearest journal. If the design has more than one impeller, only stage 1 is on the overhung rotor, and the machine type check fails.

**Pinion rotors.** The impellers keep their design shape, scaled by $s = D_{2,k}/D_2$ at the same tip speed: mass $\propto s^3$, inertia $\propto s^5$, thrust $\propto s^2$. Torque enters at the gear and flows out to the impellers on both sides. The gear mesh force acts at the gear mid-plane:

$$F_t = \frac{2T}{d_p}, \qquad F_r = F_t \tan\alpha_t, \qquad F_a = F_t \tan\beta, \qquad \tan\alpha_t = \frac{\tan\alpha_n}{\cos\beta}$$

Lever arms split $F_t$ and $F_r$ between the two journals, and each journal's share is added as a vector to its weight load. The direction depends on where the pinion sits round the bull gear. The mesh force also adds a bending moment between the bearings, taken at right angles to the weight moment. The axial force $F_a$ goes to the thrust collars. The pinion journals use $L/D = 0.8$. Their diameter is the largest of three values: $1.1\,d$, 40 mm, and the diameter that keeps 55 % of the mesh force at 75 % of the allowable unit load.

**Gear.** Each mesh is checked with the K-factor and the unit load:

$$K = \frac{F_t}{b\,d_p}\,\frac{u+1}{u}, \qquad w = \frac{F_t}{b}$$

Here $u$ is the pinion ratio and $b$ the face width. $K$ is compared with 3.5 N/mm², a usual limit for high-speed hardened gears (preliminary). The mesh and windage loss, taken as 1 % of the transmitted power, is added to the oil heat load.

**Torsional.** The train has one branch per pinion. The driver, the low-speed coupling and the bull gear form shaft line 1. Each pinion is its own shaft line, coupled to the bull gear through the mesh stiffness on the base circles. Everything is referred to the speed of pinion 1. Each line's 1X and 2X excitations enter the interference diagram and the separation checks.

## Parts and rotor–stator fit
Every part of the machine is one closed polygon in $(z, r)$, the upper half of its section: shaft, impellers, sleeves, balance piston, thrust collar and nut, coupling hub, labyrinths, diaphragms, seal housings, dry gas seals, bearings, bearing housings, casing, heads and nozzles. The flow path is a separate area. Polygon operations (Shapely) build the stator from it:

$$\text{stator} = \text{annulus} - \text{flow path} - (\text{rotor} \oplus s) - \text{seals and bearings}$$

Here $\oplus s$ grows the rotor outline by the side gap $s$. The stator is then cut into diaphragms at the impeller exits, and into the division wall and the seal housings at the section ends. The side gap between rotor and diaphragms is

$$s = \max(0.010\,D_{2,max},\ 2.5\ \mathrm{mm})$$

**Labyrinths** sit on the stationary side. Their teeth stand the seal module's radial clearance above the rotating land. When no value is computed, the rule is

$$c_s = \frac{0.0025\,D_s + 0.1\ \mathrm{mm}}{2}$$

**Fits.** Impellers, sleeves and the thrust collar are shrunk on the shaft. The interference on the diameter and the assembly temperature are

$$\delta = k_i\,d_b, \qquad T_a = T_0 + \frac{\delta + k_a\,d_b}{\alpha\,d_b}$$

with $k_i$ = 1.2 ‰, a slide-on clearance $k_a$ = 0.5 ‰ and $\alpha$ = 12·10⁻⁶ 1/K. The coupling hub sits on a 1:30 taper, pulled up hydraulically, or on a cylindrical seat with a key.

**Clearance check.** Every clearance is measured, not assumed:
- each radial clearance is the Shapely distance from a stationary part (labyrinth, separation seal, bearing) to its rotating land;
- each axial gap is the free travel of an impeller toward the stator. It is found cold and at both ends of the rotor float (0.4 mm in the thrust bearing);
- the overlap area of the rotating and stationary parts must be 0.

A clearance passes when it lies within 0.01 mm of its design value and stays above its minimum at both float ends. The results form the clearance table of the rotor–stator assembly drawing and the check "Rotor-stator fit".

## Drawings
The drawing set is made from the parts, so it always matches the calculations:

| Drawing | Content |
|---|---|
| General arrangement | Elevation, plan and end view: overall dimensions, nozzles as flanged branches (mark, size, class, position from the casing drive-end face), split-flange bolts, shaft centre height, bearing housings, baseplate and anchor bolts, lifting points, centre of gravity, bundle withdrawal space (barrel casings), data and nozzle tables |
| Cross-section | Both halves of the longitudinal section, each part hatched in its own way, item balloons and parts list. Detail views at 2:1 or 5:1 show the eye seal, the balance piston (or division wall seal), the gas seal and the thrust bearing |
| Rotor, sheet 1 | Rotor assembly: axial positions of the impellers, balance planes, probe areas and keyphasor, fits table, masses and inertia |
| Rotor, sheet 2 | Shaft for manufacture: diameters with ISO 286 grades and deviations, lengths from the coupling-end face, datums A and B at the journals, ISO 1101 runout and cylindricity frames, ISO 1302 surface texture, API 617 runout note |
| Stator | Diaphragm stack with the impellers in phantom lines, view A-A of the return vanes, labyrinth table |
| Rotor–stator assembly | Rotor in the diaphragm stack, axial positions from the thrust collar, clearance table (cold and at both float ends) |
| Impeller | One sheet per distinct impeller: meridional section with the main dimensions, front view with the blades, blade-angle table, shrink fit and balance notes |
| Nozzle schedule | Size, class, facing, orientation, bore, flow, velocity against the target, position, datasheet size |

Hatching follows ISO 128-50. Each part keeps one angle and spacing in every view, and parts that touch differ. Shafts, nuts and rings are not hatched, and thin parts get a closer hatch. Balloons stand in two rows: casing and stator parts above the view, rotor, bearings and seals below. Each leader runs straight up or down from its part to a knee line just outside the view, then straight to its balloon. The anchors and the balloons are both in the order of $z$, so the leaders never cross.

The blade camber in the front view follows the blade angle $\beta$ (from the tangent), taken as linear in $r$ from the inlet to the outlet angle:

$$\frac{d\theta}{dr} = \frac{1}{r\,\tan\beta(r)}$$

The return vanes use the same rule, from the inlet flow angle at the bend to 90° at the eye.

The probe-area runout on the shaft drawing follows API 617. $A$ is the allowed vibration (µm, peak to peak) at the maximum continuous speed $N$ (rpm):

$$A = 25.4\sqrt{\frac{12000}{N}}\ \ (\le 25.4), \qquad e_r = \max(0.25\,A,\ 6\ \mu\mathrm{m})$$

A drawing can have several pages: the rotor has two (an integrally geared machine has one per pinion), and the impeller drawing one per distinct impeller. Pages are numbered on from the drawing number (RT-001, RT-002, …), and the sheet count runs over the whole set.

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
- **DXF** (AutoCAD 2018 format), units mm. It has layers by line type (VISIBLE, THIN, HIDDEN, CENTRE, PHANTOM, HATCH, LEADER, DIM, TEXT, TABLE, FRAME, TITLE, MARK), real dimension entities and hatches with islands.
- **PDF**: vector, at true paper size, one page per sheet.
- **DWG**: converted from the same DXF by the free ODA File Converter, which you install once.

Until the drawings are checked and approved, they carry the mark "Preliminary – not for construction".

## 3D model
The 3D model is built from the same parts as the drawings. It covers all three machine types. Two kinds of body make it up:

- **Solids of revolution.** Each part's $(z, r)$ polygon is turned a full turn about its axis: the shaft, the impeller hub and cover (without the blade passage), the sleeves, labyrinths, diaphragms, bearings, seals, casing and heads. A polygon with a hole is cut through the hole into simple profiles. A nozzle is turned about its own radial axis. The STEP file stores these exactly. Each profile edge becomes one face: a plane when $\Delta z = 0$, a cylinder when $\Delta r = 0$, otherwise a cone with half-angle $\arctan(|\Delta r| / |\Delta z|)$. Circles bound each face. A sloped edge that would end in a point on the axis is moved 0.5 mm off the axis, so that no face ends in an apex. Profile points are rounded to 0.01 mm.
- **Faceted solids.** These are closed polyhedra with planar (triangular) faces:
  - impeller blades: each one spans the passage from hub to cover along its camber line, with the blade thickness;
  - return vanes;
  - the split flanges of a horizontally split casing;
  - the volutes and the gearbox.

  A volute is a tube round the shaft. Its circular section grows with the angle $\theta$ from the tongue:

$$\rho(\theta) = \max\left(r_c\sqrt{\theta/360^\circ},\ 0.12\,r_c\right), \qquad R(\theta) = r_3 + \rho(\theta)$$

  The body radius is $\rho + t$, with $t$ the volute wall. The largest section is at the top, where the discharge nozzle leaves.

The STEP file is ISO 10303-21, AP214 (automotive design schema), in millimetres. It is an assembly with one product per part, named as in the parts list (item and name). Each product holds that part's bodies, coloured. Every CAD program opens them as solids that can be measured and edited. The viewer groups the parts into rotor, stator, casing, and bearings and seals. The axes are:

- $z$ along the shaft, from the coupling end. For an integrally geared machine, $z$ is the bull gear axis, and each pinion sits at its own $(x, y)$.
- $y$ points up.
- $x$ is horizontal.

The tests read every body back in OpenCASCADE, check that it is a valid solid, and compare its volume with Pappus's theorem, $V = 2\pi \bar r A$ (for the faceted solids, with the divergence theorem). STL gives the same model as triangles, for viewers and 3D printing.

The model shows the layout, not the detailed design. Bolting, supports and the baseplate are not modelled.
