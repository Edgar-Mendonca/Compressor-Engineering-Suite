# Lube oil system and piping

## What this module does
It sizes the lube oil console of the train to API 614 (5th ed.) Part 2, special-purpose oil systems, from its consumers, and the process piping around the compressor (line size, pressure drop, recycle valve, flow meter), and compares the compressor curve with the system curve. References name the part and section topic of API 614 (reservoirs, pumps, coolers, filters, transfer valves, accumulators, rundown tanks, seal oil; Part 1 general and piping); the standard's text is not reproduced. Values called typical are common purchaser and vendor practice.

## Consumers
Each consumer has its own oil flow, heat and outlet temperature, at the maximum continuous speed (the highest demand):

- journal and thrust bearings of every casing or pinion. When the bearing model gives a thermo-hydrodynamic result for a bearing, its loss, flow and outlet temperature are used as they are. Otherwise the journal loss comes from the bearing model and the flow from the heat balance at the design rise, and the thrust loss is the shear of a thin film (30 µm) over 80 % of one collar face, $P_t = 0.8\,\mu\,\omega^2\,\frac{\pi}{2}\,\frac{r_o^4 - r_i^4}{h_f}$;
- a separate speed-increasing gearbox: a fraction of the transmitted power (typically 1–1.5 % for mesh, windage and its own bearings), or the mesh and windage loss of an integrally geared machine;
- the driver bearings when the motor or steam turbine is on the same console (a gas turbine has its own system);
- gear couplings with continuous lubrication (disc and diaphragm couplings are dry);
- seal oil only for oil-film shaft seals (dry gas seals and labyrinths need none); the seal oil system itself (overhead tank, drainers, degassing) is a separate design;
- a control-oil allowance.

$$Q_n = \sum_i Q_i, \qquad Q_i = \frac{P_i}{\rho\,c_p\,\Delta T}, \qquad T_r = \frac{\sum_i Q_i\,T_i}{\sum_i Q_i}$$

## Pumps and valves
Main and standby pumps are each rated $Q_p = k_p\,Q_n$ (a margin of at least about 10 % is usual). The discharge pressure must cover the header pressure with a dirty filter, the cooler, the temperature control valve, the piping and orifices and a control margin for the pressure control valve:

$$p_{req} = p_h + \Delta p_f + \Delta p_c + \Delta p_{tcv} + \Delta p_{pi} + \Delta p_{pcv}$$

The relief valve is set above the highest operating pressure by 10 % or 1.72 bar, whichever is more. A positive-displacement pump driver is rated for the relief setting, $P_{rv} = Q_p\,p_{rv}/\eta_p$, and a standard motor size is chosen. The back-pressure (spill-back) valve returns the excess to the reservoir on the header pressure; it must pass $2Q_p - Q_n$ when both pumps run. Valves are sized with the liquid flow coefficient $C_v = Q\sqrt{SG/\Delta p}$ (US units).

## Coolers and filters
Twin 100 % coolers and filters with transfer valves. The cooler duty is the consumers' heat plus the pump power, which ends as heat in the oil. With the oil entering at the return temperature and leaving at the supply temperature:

$$\Delta T_{lm} = \frac{\Delta T_1 - \Delta T_2}{\ln(\Delta T_1/\Delta T_2)}, \qquad U_d = \left(\frac{1}{U_c} + R_{fo} + R_{fc}\right)^{-1}, \qquad A_c = \frac{\Phi}{U_d\,F\,\Delta T_{lm}}$$

$F$ is the correction of a one shell pass, two tube pass exchanger (Bowman, Mueller and Nagle). A temperature cross fails the check; an approach below 5 K is flagged. The clean filter pressure drop is given at 38 °C and scaled with the dynamic viscosity (laminar flow through the element) to the supply and the cold-start temperatures.

## Reservoir and heater
The retention capacity below the maximum operating level is $V_{ret} = Q_n\,t_r$ (typically 8 min), so that air and water can separate. The working capacity between the maximum and minimum operating levels is $V_w = Q_n\,t_w$ (typically 5 min). Above the maximum operating level the rundown capacity takes all oil that drains back at a stop (coolers, filters, piping, rundown tank, accumulator) plus 10 %, with 10 % vapour space above. The free surface is at least a set area per L/s of normal flow. The heater brings the charge from the lowest site temperature to the start temperature (where the oil reaches the highest start viscosity) in the heat-up time, plus the wall losses, at a low sheath watt density:

$$P_h = \frac{m\,c_p\,(T_{st} - T_a)}{t_{hu}} + U_{res}\,A_{res}\,\frac{T_{st} - T_a}{2}$$

## Coast-down, rundown tank and accumulator
After a trip the train inertia (driver, couplings, gear and rotors referred to the compressor speed, $J = \sum J_k (n_k/n_0)^2$) is slowed by the gas (a fraction of the rated power with the anti-surge valve open, falling with speed cubed) and the mechanical losses (falling with speed squared). With $T = a\,\omega^2 + b\,\omega$, $a = P_{g0}/\omega_0^3$, $b = P_{m0}/\omega_0^2$:

$$t_{cd} = \frac{J}{b}\,\ln\frac{\omega_0\,(a\,\omega_1 + b)}{\omega_1\,(a\,\omega_0 + b)}, \qquad \omega_1 = 0.05\,\omega_0$$

The rundown tank feeds the bearings by gravity for the longer of this time and a minimum time at the normal flow. A bladder accumulator on the pump discharge bridges the standby pump start, $\Delta V = Q_n\,t_{st}$, discharging adiabatically from the pump pressure to the least pressure that still holds the header at the alarm setting:

$$V_0 = \frac{\Delta V}{(p_0/p_2)^{1/n} - (p_0/p_1)^{1/n}}, \qquad p_0 = 0.9\,p_2$$

## Alarms and trips
Low header pressure: alarm and standby pump start well above the trip; trip at the least pressure for a full film, with two-out-of-three voting. High filter differential: alarm and change-over. High supply and drain temperatures: alarms. Reservoir: low temperature start permissive and heater control, low level alarm at the minimum operating level, heater cut-out at low-low level, high level alarm. Rundown tank level as a start permissive.

## Pipe size
Each line takes the smallest standard pipe in which both the gas velocity and the momentum flux $\rho v^2$ stay within their limits:

$$v = \frac{\dot m}{\rho\,\pi d^2/4}$$

High velocity causes noise and pressure loss; high $\rho v^2$ causes vibration and fatigue at branches. The Mach number $v/a$ is shown as a check.

## Pressure drop
The friction factor follows from the Colebrook–White equation, solved by repeated substitution:

$$\frac{1}{\sqrt f} = -2\log_{10}\left(\frac{\varepsilon/d}{3.7} + \frac{2.51}{Re\,\sqrt f}\right)$$

Gas expands as its pressure falls, so the line is treated as constant-temperature compressible flow, and the outlet pressure is found from

$$p_1^2 - p_2^2 = G^2\,\frac{Z R_u T}{M}\left(f\frac{L}{d} + K + 2\ln\frac{p_1}{p_2}\right)$$

where $G$ is the mass flux and $K$ the sum of the fitting losses.

## Recycle valve
The anti-surge recycle valve is sized for the design flow from discharge back to suction. The pressure drop ratio $x = (P_1 - P_2)/P_1$ is limited at choking to $F_\gamma\,x_T$, and the expansion factor allows for the gas expanding in the valve:

$$Y = 1 - \frac{x}{3\,F_\gamma\,x_T}, \qquad C_v = \frac{W}{27.3\,Y\sqrt{x\,P_1\,\rho_1}}$$

## Flow meter
A flange-tap orifice in the suction line measures the flow. Its discharge coefficient $C$ depends on the diameter ratio $\beta$ and the Reynolds number (a standard fitted equation). The differential pressure at design flow is found from

$$\dot m = \frac{C}{\sqrt{1-\beta^4}}\,\epsilon\,\frac{\pi}{4}d_o^2\sqrt{2\,\Delta p\,\rho_1}$$

with the expansibility $\epsilon$ updated with $\Delta p$. The permanent pressure loss is also given.

## System curve
The system needs a fixed share of the rated head (static pressure difference) plus a friction part that grows with flow squared:

$$H_{sys} = H_r\left(s + (1-s)\,(Q/Q_r)^2\right)$$

Where this curve crosses the 100 % speed line is where the compressor will run without control.

## Limits
- Oil properties are typical mineral oil values; the seal oil system of oil-film seals is not designed (only its flow and heat are added).
- The console sizing is preliminary: gearbox, driver and coupling oil, the coast-down and the hold-up are estimates that the vendors' data replace.
- Line flow is taken at constant temperature over the whole length; heat exchange and elevation are ignored.
- The valve and orifice sizing are first estimates; final sizing uses the vendor's valve data and the full meter run design.
