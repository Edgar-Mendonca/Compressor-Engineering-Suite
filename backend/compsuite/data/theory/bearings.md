# Bearings and seals

## What this module does
It works out how the journal bearings carry the rotor (film thickness, losses, oil flow, temperature) and how stiff and damped they are at each speed, which feeds the rotordynamics. It also sizes the leakage of the labyrinth seals and balance piston, estimates the destabilising forces from the impellers, and checks the seal gas for the dry gas seals.

## Oil film
The journal runs off-centre in its bearing. The oil gap is

$$h(\theta) = c - x\cos\theta - y\sin\theta$$

where $c$ is the radial clearance and $(x, y)$ the journal position.

**Plain and lemon bearings** (fixed geometry) use the short-bearing solution (length up to about 0.6 of the diameter):

$$p(\theta) = -\frac{\mu\,L^3}{2\,h^3}\left(\omega\,\frac{\partial h}{\partial\theta} + 2\,\frac{\partial h}{\partial t}\right)$$

Where this gives a negative pressure the film breaks up, so those values are set to zero.

**Tilting-pad bearings** solve the finite-length Reynolds equation on each pad. In the pad frame, with the angle $\phi$ from the pivot, the pad clearance $C_p$ (assembled clearance $C_b$, preload $m = 1 - C_b/C_p$), the journal approach to the pivot $\xi$ and the tangential motion plus the pad tilt $\zeta$:

$$\bar h = 1 - (m + \bar\xi)\cos\phi - \bar\zeta\sin\phi, \qquad \frac{\partial}{\partial\phi}\Big(\bar h^3\frac{\partial\bar p}{\partial\phi}\Big) + \frac{\partial}{\partial Z}\Big(\bar h^3\frac{\partial\bar p}{\partial Z}\Big) = 6\,\frac{\partial\bar h}{\partial\phi} + 12\,\frac{\partial\bar h}{\partial\tau}$$

with $\bar p = p\,C_p^2/(\mu\,\omega\,R^2)$ and $Z = z/R$, solved by finite differences on the pad (negative pressures set to zero). Each pad turns until its film force passes through the pivot (no moment). The pad results are tabulated once per pad geometry and interpolated while the journal position and temperatures are iterated. The finite-length solution is checked against Raimondi & Boyd (full bearing, $L/D = 1$) and tends to the short-bearing (Ocvirk) result for short pads.

## Running position
The journal position is found so that the film forces exactly carry the static load $W$ (the bearing reaction from the shaft model). The results are the eccentricity ratio $\varepsilon = e/c$ and the minimum film thickness $h_{min}$. The Sommerfeld number

$$S = \frac{\mu\,n\,L\,D}{W}\left(\frac{R}{c}\right)^2$$

sums up the operating state: high $S$ means a lightly loaded, centred journal.

## Dynamic coefficients
For rotordynamics the film is replaced by springs and dampers:

$$K_{ij} = -\frac{\partial F_i}{\partial q_j}, \qquad C_{ij} = -\frac{\partial F_i}{\partial \dot q_j}$$

For tilting pads each pad has its own 2 x 2 film stiffness and damping; the pad's tilt (and, with a pivot stiffness, its radial motion) is then eliminated at the excitation frequency $\Omega$ (Lund's pad assembly method),

$$Z_{red} = Z - Z\,(Z + K_p - \Omega^2 M_p)^{-1} Z, \qquad Z = K + i\,\Omega\,C,$$

and at $\Omega = \omega$ this gives the **synchronously reduced** 8 coefficients used by the rotor model. The pad inertia comes from a steel pad 0.15 D thick unless the pad thickness is given. Free tilting pads have almost no cross-coupling, which is why they are used on high-speed compressors.

## Heat, babbitt temperature and oil flow
**Tilting pads (THD).** The heat made in the film (viscous shear and pressure flow) is carried by the oil along the pad (adiabatic film: no heat into the pads or the shaft, which errs on the hot side). Each pad has its own viscosity at its mean film temperature. The oil entering a pad mixes fresh supply oil with hot oil carried over from the pad upstream:

$$T_{in} = T_s + \kappa\,(T_{te,prev} - T_s), \qquad \kappa = \frac{\min(\lambda\,Q_{te,prev},\ Q_{le})}{Q_{le}}$$

with the hot-oil carry-over coefficient $\lambda$ (input, default 0.7). The babbitt temperature is reported at the usual RTD position, 75 % of the pad arc from the leading edge on the axial centre line ("75/75", the position API 670 uses for bearing temperature sensors), together with the pad's peak. The oil flow is the larger of the fresh oil the pads draw and $P_f/(\rho\,c_p\,\Delta T)$ for the design oil temperature rise; the drain temperature follows from the loss and that flow.

**Plain bearings** keep one effective temperature, $T_{eff} = T_s + 0.8\,\Delta T$; their babbitt temperature is a screening value only.

The film Reynolds number $Re = \rho\,\omega\,R\,C_b/\mu$ is reported: above about 1000 the film turns turbulent and the laminar losses and temperatures are not representative.

## Thrust bearing
The tilting-pad thrust bearing is solved the same way on a sector pad in polar coordinates: each pad pitches about its pivot line until the pressure has no moment about it, and its load scales as $W = n\,\mu\,\omega\,r_o^4\,w'/h_p^2$. Both faces share the axial float, so the inactive face runs on the remaining gap and adds loss. The film temperature rise of a face depends only on its load, $T^* = W/(n\,\rho\,c_p\,r_o^2\,w')$. The capacity of a face is the lower of the load at the minimum film limit and the load at the babbitt temperature limit (75/75 position); API 617 asks that the thrust load stays within 50 % of the ultimate capacity. Both directions are checked: the normal thrust on the active face and the reverse (surge, start-up) thrust on the inactive face. When the bearing size is not given, the collar is the smallest pad ring (outer / inner radius 1.3 up to square pads) that carries the design load within that fraction.

## Labyrinth seals
A labyrinth is a row of sharp teeth with a small gap to the shaft. Gas throttles at each tooth, so leakage falls as teeth are added:

$$\dot m = C_d\,\gamma\,A\,\frac{p_u}{\sqrt{Z R_s T_u}}\sqrt{\frac{1 - (p_d/p_u)^2}{N - \ln(p_d/p_u)}}$$

$A = \pi D c$ is the gap area, $N$ the number of teeth and $C_d = 0.71$. The carry-over factor $\gamma$ corrects for gas that jets straight through to the next tooth without slowing down; it grows with a larger gap compared to the tooth pitch. Clearances default to about $(0.0025\,D + 0.1\ \text{mm})/2$.

Eye seals leak from the impeller shroud back to the eye (lost flow, shown as a share of the compressor flow), interstage seals from one stage outlet to its inlet, and the balance piston from discharge to suction. Piston leakage above about 3 % is flagged.

## Cross-coupling from the impellers
Swirling gas around the impellers and in the seals pushes the rotor sideways, like the cross terms of a plain bearing. Each stage adds a cross-coupled stiffness estimated as

$$q = B_c\,\frac{T}{D_c\,H_c}\,\frac{\rho_d}{\rho_s}$$

with $T$ the stage torque, $D_c$ and $H_c$ the impeller tip diameter and width, the density ratio across the stage and $B_c = 3$. Their sum $Q_a$ (plus any seal value given) is the load used in the stability check: the log decrement must stay positive with it applied.

## Dry gas seals
The shaft ends are sealed with dry gas seals held at suction pressure behind the balance line. Primary leakage is scaled from the vendor's reference point, $Q_l = Q_{ref}\,(p/p_{ref})^{1.5}$. Clean seal gas must be supplied for both seals: their leakage plus a flow of 5 m/s inward through the process-side labyrinth so that dirty process gas never reaches the faces.

Seal gas expands across the faces at constant enthalpy and cools (Joule–Thomson). Liquid dropping out on the faces destroys them, so the gas temperature is followed along the expansion from supply to vent pressure and compared with the hydrocarbon and water dew points. The smallest gap is the superheat margin; if it is below the required margin a seal gas heater is needed.

## Limits
- Plain bearings: short-bearing theory loses accuracy for $L/D$ above about 0.6.
- Tilting pads: laminar, adiabatic film; no pad or pivot flexibility unless a pivot stiffness is given, no thermal or elastic pad crowning; pad inertia estimated.
- Hot-oil carry-over is a mixing coefficient (default 0.7): measured values depend on the oil feed (flooded, directed lube).
- Labyrinth leakage uses a simple formula with a fixed discharge coefficient; honeycomb and hole-pattern seals are not modelled.
- The cross-coupling estimate is a screening value; detailed seal and impeller-cavity models give better numbers.
- Dry gas seal leakage should be replaced by vendor curves for design.
