# All cases, datasheet and vendor comparison

## What this module does
Every case of the case book is run: each bundle (rotor) and each section (stage) of it, every case marked "use", each with its own gas, suction conditions, discharge pressure and flow. The result is one table of operating points per section, the performance curves of every case, a combined map, a comparison with the vendor's values and a datasheet in the CentriForge layout.

## One machine per section
A real compressor has one geometry for all its cases, so each section is sized once and the geometry is then fixed:

1. The design case is the case with the highest vendor speed (the rated point of API 617 covers every specified case). Without vendor speeds it is the case called rated, design or guarantee, else the first case.
2. When the vendor states a speed for the design case, the machine is sized at that speed, so the number of impellers and the impeller diameter follow the vendor's machine.
3. Every other case runs on that fixed machine. Its gas is marched through every stage on the real-gas model, and the speed is found where the discharge pressure meets the requirement:

$$P_d(N) = P_{d,req}$$

## Surge and recycle
At each speed the surge flow $\dot m_s$ is where the first stage reaches the surge flow ratio. The turndown (surge margin) of a case is

$$TD = \frac{\dot m - \dot m_s}{\dot m}$$

A case whose flow is below the anti-surge control line runs with recycle. The compressor flow is raised until the point sits 10 % in flow from surge, and the speed is found again at that flow:

$$\dot m_c = \frac{\dot m_s}{1 - 0.10}, \qquad \dot m_{rec} = \dot m_c - \dot m$$

Power, head and efficiency are then those of the compressor flow $\dot m_c$, which is how vendors state recycle cases.

## Shaft power
The stage stacking gives the gas power. Shaft power adds the mechanical losses (bearings, seals) as a fraction $k_m$ of the gas power:

$$P_{sh} = P_g\,(1 + k_m)$$

## Comparison with the vendor
Each vendor value given on the datasheet is compared with the same quantity of the CentriForge run:

| Quantity | Difference | Limit |
|---|---|---|
| Shaft power | relative, % | ±4 % (the API 617 power tolerance) |
| Polytropic head | relative, % | ±5 % |
| Polytropic efficiency | points | ±3 points |
| Speed | relative, % | ±5 % |
| Surge flow | relative, % | ±10 % |
| Turndown | points | ±5 points |
| Recycle flow | relative, % | ±15 % |

$$\Delta = \frac{x_{CF} - x_{V}}{x_{V}} \times 100 \quad\text{or}\quad \Delta = x_{CF} - x_{V}\ \text{(points)}$$

The stage curves here are generic. A difference of a few per cent is expected and is not an error by the vendor. Use a larger difference as a question to the vendor: about the gas, the flow basis, the stage count, or a case run on recycle.

## Combined map
The combined map of a section shows the speed lines of the design case (head against inlet volume flow, with the surge and stonewall lines) and the operating point of every case. Cases with another gas or other suction conditions have their own map, so on the combined map their points are approximate. Open a case to see its own speed lines.

## Datasheet
The datasheet uses CentriForge's own layout, not the API form, but it covers the same performance data:

- operating conditions: MW, suction and discharge conditions, flows;
- performance: speed, head, efficiency, power, discharge temperature, surge, turndown, recycle;
- machine: impellers, diameter, tip speed, design speed;
- any lines you add.

Columns are the specified value (from the case book), CentriForge, and up to four vendors. Values are kept in SI. The US view converts them as follows:

| SI | US | Factor |
|---|---|---|
| bara | psia | 14.5038 |
| °C | °F | 1.8, +32 |
| kg/h | lb/h | 2.20462 |
| kJ/kg | ft·lbf/lb | 334.553 |
| kW | hp | 1.34102 |
| Am³/h | ACFM | 0.588578 |
| mm | in | 1/25.4 |

The datasheet also checks:
- that each vendor's discharge pressure reaches the required pressure;
- vendor values against CentriForge, with the limits above;
- that each vendor has filled speed, head, efficiency, power and discharge temperature;
- the molecular weight from the composition against the datasheet value.
