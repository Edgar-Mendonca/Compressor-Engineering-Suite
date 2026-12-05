# All cases, datasheet and vendor comparison

## What this module does
Every case of the case book is run: each bundle (rotor) and each section (stage) of it, every case marked "use", each with its own gas, suction conditions, discharge pressure and flow. The result is one table of operating points per section, the performance curves of every case, a combined map, a comparison with the vendor's values and a datasheet in the CentriForge layout.

## One machine per bundle
A bundle is one rotor in one casing: every section sits on the same shaft and turns at the same speed. The bundle is built once, on its design case, and the geometry is then fixed:

1. The design case is the one named on the bundle. Otherwise it is the case with the highest vendor speed (the rated point of API 617 covers every specified case), then a case called rated, design or guarantee, then the first complete case.
2. **Vendor machine** (rating): the impeller count comes from the datasheet. The vane list gives one entry per impeller. The rated speed is the vendor speed of the design case. **CentriForge design**: the impeller count follows from the total head and the tip-speed limit.
3. Impeller counts that are not set are shared between the sections in proportion to their polytropic head $H_i$ (at least one each). Every count can be edited.
4. With the speed $N$ and the impeller count fixed, the tip speed follows from the head, and the head coefficient of each section shows how well the vendor's machine fits:

$$U_2 = \sqrt{\frac{\sum_i H_i}{z\,\psi}}, \qquad D_2 = \frac{60\,U_2}{\pi N}, \qquad \psi_i = \frac{H_i}{z_i\,U_2^2}$$

Values of $\psi_i$ outside 0.30–0.70 are flagged: the split, the diameter or the speed needs checking.

## Back-to-back sections
In a back-to-back bundle the second section faces the other way, with a division wall between the sections. Its impeller thrust is opposite to the first section's, so the gross thrust is largely balanced and the balance piston can be small or absent:

$$F_{gross} = \sum_k d_k\,F_k, \qquad d_k = \pm 1$$

## One speed per case
Every case is first solved section by section, giving the speed each section would need alone, $s_i$. On one shaft the bundle runs at

$$s = \max_i s_i$$

The section with the highest need sets the speed. The other sections run at that speed and make more head than required. The excess pressure is throttled at the discharge, and a section that would drop below the surge control line recycles. The total shaft power is the sum over the sections.

## Vendor construction data
The mechanical page of the datasheet is read along with the conditions:
- impeller count (from the vane list), impeller and shaft diameters;
- critical speeds, casing split, maximum casing capacity, settle-out pressure;
- nozzles.

Each value can be traced to its source. The checks are:
- each datasheet critical speed against the nearest CentriForge critical (±10 %);
- the highest inlet flow of any case against the maximum casing capacity;
- the settle-out pressure against the casing design pressure.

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
