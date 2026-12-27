"""Shared engineering data model.

One ``Project`` holds every input. Modules read the parts they need and the
workflow passes results downstream, so a change to any input propagates to
every dependent calculation on the next run. Fields left as ``None`` are
estimated by the relevant module and the estimate is reported.

Units are carried in field names (bara, degC, mm, kg, rpm ...).
"""

from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, Field, PrivateAttr, field_validator, model_validator


class Checked(BaseModel):
    """Physical limits per field ({name: (low, high, meaning)}); a value outside them is rejected with a clear message."""
    _LIMITS: dict = {}

    @model_validator(mode="after")
    def _limits(self):
        bad = []
        for k, (lo, hi, what) in self._LIMITS.items():
            v = getattr(self, k, None)
            if v is not None and not (lo <= v <= hi):
                bad.append(f"{k} = {v} is outside {lo} to {hi} ({what})")
        if bad:
            raise ValueError("; ".join(bad))
        return self

    @classmethod
    def __get_pydantic_json_schema__(cls, core_schema, handler):
        """0.7.13 (audit CF-013): the limits go into the JSON schema (minimum / maximum), so the input forms show and enforce
        the same range the server checks. A lower limit of 1e-6 means 'positive' and is published as exclusiveMinimum 0."""
        js = handler(core_schema)
        tgt = handler.resolve_ref_schema(js)
        pa = cls.__private_attributes__.get("_LIMITS")
        for k, (lo, hi, _what) in (getattr(pa, "default", None) or {}).items():
            p = tgt.get("properties", {}).get(k)
            if p is None:
                continue
            t = next((x for x in p.get("anyOf", []) if x.get("type") != "null"), p)
            if lo == 1e-6:
                t.setdefault("exclusiveMinimum", 0)
            else:
                t.setdefault("minimum", lo)
            t.setdefault("maximum", hi)
        return js


def unknown_fields(data: Any, model: type[BaseModel], path: str = "") -> list[str]:
    """0.7.13 (audit CF-012): the keys of an input dict that the model does not have (they would be dropped silently), as
    dotted paths, recursing into nested models and lists of models."""
    import typing
    if not isinstance(data, dict):
        return []
    out = []
    fields = model.model_fields
    alias = {f.alias: k for k, f in fields.items() if f.alias}
    for key, val in data.items():
        name = alias.get(key, key)
        if name not in fields:
            out.append(f"{path}{key}")
            continue
        ann = fields[name].annotation
        stack, models = [ann], []
        while stack:      # unwrap Optional / list / dict to the model classes inside
            a = stack.pop()
            if isinstance(a, type) and issubclass(a, BaseModel):
                models.append(a)
            else:
                stack.extend(typing.get_args(a))
        if not models:
            continue
        sub = models[0]
        if isinstance(val, dict) and typing.get_origin(ann) is not dict:
            out += unknown_fields(val, sub, f"{path}{key}.")
        elif isinstance(val, list):
            for i, v in enumerate(val):
                out += unknown_fields(v, sub, f"{path}{key}[{i}].")
    return out


FlowUnit = Literal["kg/s", "kg/h", "Am3/h", "Nm3/h", "Sm3/h", "MMSCFD"]


class PseudoComponent(BaseModel):
    """A petroleum fraction from a process simulation report (e.g. "C7*"); it appears in the composition as "PS:<name>"."""
    name: str
    mw: float = Field(description="Molecular weight kg/kmol")
    liquid_density_kg_m3: Optional[float] = Field(None, description="Liquid density at standard conditions")
    tb_c: Optional[float] = Field(None, description="Normal boiling point; blank = estimated from MW and density")


class GasComposition(BaseModel):
    components: dict[str, float] = Field(
        default_factory=lambda: {"CH4": 85.0, "C2H6": 6.0, "C3H8": 3.0, "iC4H10": 0.6, "nC4H10": 0.9,
                                 "nC5H12": 0.3, "N2": 1.2, "CO2": 2.5, "H2S": 0.5},
        description="Mole fractions or percentages (normalised internally)")
    backend: Literal["pr", "coolprop"] = "pr"
    pseudo: list[PseudoComponent] = Field(default_factory=list, description="Pseudo-components used in the composition (key PS:<name>)")

    @field_validator("components")
    @classmethod
    def _valid_components(cls, v):
        from compsuite.thermo.components import check_composition
        check_composition(v)          # 0.7.13 (audit CF-003): rejected before anything is normalised
        return v

    # 0.7.13 (audit CF-002): validating a gas no longer registers its pseudo-components in the shared table (a second gas
    # with the same name but other properties overwrote the first); they travel with the gas to make_gas(pseudo=...).


class OperatingCase(Checked):
    _LIMITS = {"suction_pressure_bara": (0.05, 1000, "absolute pressure, bara"), "suction_temperature_c": (-200, 400, "deg C"),
                "discharge_pressure_bara": (0.06, 1500, "absolute pressure, bara"), "flow_value": (1e-6, 1e8, "must be positive"),
                "polytropic_efficiency": (0.3, 0.98, "fraction, not %")}

    name: str = "Rated"
    is_design: bool = False
    suction_pressure_bara: float = 30.0
    suction_temperature_c: float = 35.0
    discharge_pressure_bara: float = 90.0
    flow_value: float = 60.0
    flow_unit: FlowUnit = "kg/s"
    polytropic_efficiency: Optional[float] = Field(None, description="None = estimated from the stage design")
    measured_discharge_temperature_c: Optional[float] = Field(None, description="Test/plant data: back-calculate efficiency")
    gas: Optional[GasComposition] = Field(None, description="Gas at the inlet of this case (of the section analysed); None = the project gas")
    gas_note: str = Field("", description="Where the case's gas comes from (e.g. inherited from another case of the bundle)")


    @model_validator(mode="after")
    def _pressures(self):
        if self.discharge_pressure_bara <= self.suction_pressure_bara:
            raise ValueError(f"discharge pressure {self.discharge_pressure_bara} bara must be above suction pressure {self.suction_pressure_bara} bara")
        return self

class DesignBasis(Checked):
    _LIMITS = {"max_tip_speed_m_s": (50, 600, "m/s"), "max_machine_mach": (0.2, 1.6, "-"), "head_coefficient": (0.2, 0.8, "psi"),
                "first_stage_flow_coefficient": (0.005, 0.2, "phi"), "max_impellers_per_casing": (1, 12, "-"), "mechanical_loss_fraction": (0, 0.2, "fraction"),
                "driver_rating_margin": (1.0, 2.0, "factor"), "min_operating_speed_pct": (10, 100, "%"), "max_continuous_speed_pct": (90, 130, "%"),
                "trip_speed_pct": (95, 140, "%"), "speed_rpm_override": (100, 100000, "rpm"), "impeller_diameter_mm_override": (50, 3000, "mm"),
                "stages_override": (1, 40, "impellers; blank = automatic"), "intercooler_pressure_drop_bar": (0, 50, "bar")}

    driver_type: Literal["vfd_motor", "fixed_speed_motor_gearbox", "steam_turbine", "gas_turbine"] = "vfd_motor"
    max_tip_speed_m_s: float = 300.0
    max_machine_mach: float = 0.95
    head_coefficient: float = Field(0.50, description="Polytropic head coefficient psi = Hp / U2^2")
    first_stage_flow_coefficient: float = Field(0.09, description="phi = Q / (pi/4 D2^2 U2)")
    max_impellers_per_casing: int = 9
    max_discharge_temperature_c: float = 175.0
    intercooler_outlet_temperature_c: float = 40.0
    intercooler_pressure_drop_bar: float = 0.5
    mechanical_loss_fraction: float = 0.015
    surge_control_margin: float = Field(0.10, ge=0, le=0.5, description="Anti-surge control line: flow margin from surge (fraction of the "
                                        "machine flow) that the recycle valve keeps; a case left of it runs on the control line with the "
                                        "excess recycled (power includes the recycle)")
    driver_rating_margin: float = 1.10
    min_operating_speed_pct: float = 70.0
    max_continuous_speed_pct: float = 105.0
    trip_speed_pct: float = 110.0
    speed_rpm_override: Optional[float] = None
    stages_override: Optional[int] = None
    impeller_diameter_mm_override: Optional[float] = None

    @model_validator(mode="after")
    def _speed_order(self):
        """0.7.13 (audit CF-010): minimum <= rated (100 %) <= maximum continuous < trip."""
        mn, mc, tr = self.min_operating_speed_pct, self.max_continuous_speed_pct, self.trip_speed_pct
        if not (mn <= 100.0 <= mc < tr):
            raise ValueError(f"speeds must be ordered minimum <= 100 % (rated) <= maximum continuous < trip; "
                             f"got minimum {mn:g} %, maximum continuous {mc:g} %, trip {tr:g} %")
        return self


class ShaftSection(BaseModel):
    label: str = ""
    length_mm: float = Field(gt=0)
    od_mm: float = Field(gt=0)
    id_mm: float = Field(0.0, ge=0)

    @model_validator(mode="after")
    def _bore(self):
        """0.7.13 (audit CF-008): a hollow section's bore is smaller than its outside diameter."""
        if self.id_mm >= self.od_mm:
            raise ValueError(f"shaft section {self.label or ''}: bore {self.id_mm:g} mm must be smaller than the outside diameter {self.od_mm:g} mm".replace("  ", " "))
        return self


class AttachedMass(BaseModel):
    label: str
    kind: Literal["impeller", "coupling", "thrust_collar", "balance_piston", "sleeve", "other"] = "other"
    position_mm: float
    mass_kg: float = Field(ge=0)
    ip_kgm2: float = Field(ge=0)
    it_kgm2: float = Field(ge=0)


class ShaftDesign(BaseModel):
    material: str = "AISI 4140 Q&T"
    impeller_material: str = "17-4PH H1150"
    shaft_diameter_at_impellers_mm: Optional[float] = None
    shaft_diameters_at_impellers_mm: list[float] = Field(default_factory=list, description="Shaft diameter at the impellers per location "
                                                        "along the rotor, coupling end first (e.g. the vendor datasheet): one per section, "
                                                        "sections and the zones between them, or one per impeller; empty = one diameter")
    journal_diameter_mm: Optional[float] = None
    balance_piston_diameter_mm: Optional[float] = Field(None, gt=0, description="Balance-piston (drum) diameter, e.g. from the vendor datasheet; "
                                                        "blank = sized for the target residual thrust")
    balance_piston_area_m2: Optional[float] = Field(None, gt=0, description="Balance-piston pressurised area (annulus between the piston land and "
                                                    "the shaft-end seal sleeve), e.g. from the vendor datasheet; used when no diameter is given")
    bearing_span_mm: Optional[float] = Field(None, gt=0, description="Journal bearing centre distance, e.g. from the vendor datasheet; blank = "
                                             "from the stage pitches, seal zones and journals")
    coupling_diameter_mm: Optional[float] = Field(None, gt=0, description="Shaft diameter at the coupling; blank = from the torque")
    coupling_overhang_mm: float = 260.0
    fillet_radius_ratio: float = Field(0.06, description="Shoulder fillet radius / smaller diameter")
    surface_finish: Literal["ground", "machined", "hot_rolled", "forged"] = "machined"
    reliability: float = 0.99
    torque_transient_factor: float = Field(1.5, description="Peak / rated torque for yield check")
    sections_override: Optional[list[ShaftSection]] = None
    masses_override: Optional[list[AttachedMass]] = None
    bearing_positions_mm_override: Optional[list[float]] = None


class BearingCoefficients(BaseModel):
    kxx: float = 2e8
    kxy: float = 0.0
    kyx: float = 0.0
    kyy: float = 2e8
    cxx: float = 2e5
    cxy: float = 0.0
    cyx: float = 0.0
    cyy: float = 2e5


class BearingDesign(Checked):
    _LIMITS = {"length_to_diameter": (0.1, 2.0, "L/D"), "radial_clearance_ratio": (0.0003, 0.006, "Cr / R"), "pads": (2, 12, "-"),
                "preload": (0.0, 0.9, "m"), "pivot_offset": (0.3, 0.8, "fraction of arc"), "oil_supply_temperature_c": (10, 90, "deg C"),
                "hot_oil_carryover": (0.0, 1.0, "-"), "pad_arc_deg": (20.0, 120.0, "deg"), "thrust_pads": (3, 16, "-"),
                "thrust_pivot_offset": (0.4, 0.8, "fraction of arc"), "thrust_pad_coverage": (0.5, 0.95, "-"), "thrust_axial_float_mm": (0.05, 2.0, "mm")}

    journal_type: Literal["tilting_pad", "plain_cylindrical", "user"] = "tilting_pad"
    length_to_diameter: float = 0.4
    radial_clearance_ratio: float = Field(0.0018, description="Radial clearance / journal radius")
    pads: int = 5
    preload: float = Field(0.20, description="Tilting-pad preload m = 1 - Cb/Cp")
    pivot_offset: float = Field(0.5, description="Pivot location as a fraction of pad arc")
    pivot_stiffness_n_m: Optional[float] = Field(None, description="Pivot stiffness per pad (series with film); blank = rigid")
    clearance_tolerance_fraction: float = Field(0.11, description="Bearing clearance range +/- fraction (min/max cases)")
    oil_supply_tolerance_c: float = Field(5.0, description="Oil supply temperature range +/- (min/max cases)")
    load_between_pads: bool = True
    pad_arc_deg: Optional[float] = Field(None, gt=0, description="Arc of one tilting pad; blank = 300/pads (83 % of the circumference)")
    pivot_type: Literal["rocker", "spherical", "flexure"] = Field("rocker", description="Pad pivot: rocker-back (line contact), spherical "
                                                                 "(ball and socket) or flexure; a stated pivot stiffness acts in series with the film")
    hot_oil_carryover: float = Field(0.7, description="Fraction of each pad's trailing-edge oil carried into the next pad (THD mixing coefficient; "
                                     "0.6-0.8 flooded, lower with directed lubrication)")
    pad_thickness_mm: Optional[float] = Field(None, gt=0, description="Tilting-pad thickness (pad inertia); blank = 0.15 x journal diameter")
    oil_grade: Literal["ISO VG 32", "ISO VG 46", "ISO VG 68"] = "ISO VG 32"
    oil_supply_temperature_c: float = 50.0
    oil_temperature_rise_c: float = 17.0
    user_coefficients: Optional[BearingCoefficients] = None
    thrust_allowable_unit_load_mpa: float = 2.4
    thrust_target_residual_kn: float = 10.0
    thrust_pads: int = Field(8, description="Tilting pads per thrust face (active side)")
    thrust_inactive_pads: Optional[int] = Field(None, ge=3, le=16, description="Pads on the inactive (reverse) face; blank = as the active face")
    thrust_inner_diameter_mm: Optional[float] = Field(None, gt=0, description="Thrust pad inner diameter; blank = 1.1 x journal diameter")
    thrust_outer_diameter_mm: Optional[float] = Field(None, gt=0, description="Thrust pad outer diameter; blank = the collar sized for the design load")
    thrust_pad_coverage: float = Field(0.8, description="Pad arc / pad pitch (fraction of the annulus covered by pads)")
    thrust_pivot_offset: float = Field(0.6, description="Thrust pad pivot from the leading edge, fraction of the arc (0.5 = centre pivot, "
                                       "bidirectional; 0.6 typical for one direction)")
    thrust_axial_float_mm: float = Field(0.35, description="Total axial float of the rotor between the two thrust faces")
    lateral_cases: Literal["min_avg_max", "all"] = Field("min_avg_max", description="Bearing cases: min / average / max clearance with min / nominal / max oil "
                                                         "inlet temperature; 'all' adds min clearance + max oil and max clearance + min oil")
    support_model: Optional[Literal["estimated", "stated", "rigid"]] = Field(None, description="Bearing supports (pedestal / casing) in the rotor "
                                                                              "model: stated values, an estimate from the journal size, or rigid; "
                                                                              "blank = stated when a support stiffness is given, else estimated")
    support_stiffness_n_m: float = Field(0.0, description="Bearing support (pedestal / casing) stiffness in series with the oil film, stated "
                                         "(e.g. vendor or test); 0 = not stated")
    support_damping_n_s_m: float = 0.0
    support_mass_kg: Optional[float] = Field(None, ge=0, description="Effective (modal) mass of each bearing support, stated; blank = estimated "
                                             "(bearing housing ring) when the supports are flexible")
    include_seals_in_lateral: bool = Field(True, description="Labyrinth / balance-drum seal stiffness and damping in the lateral response model")
    bearing_make_model: str = ""
    rotor_weight_drawing_kg: Optional[float] = Field(None, description="Rotor weight from the rotor assembly drawing (consistency check)")


class SealDesign(Checked):
    _LIMITS = {"labyrinth_teeth": (1, 60, "-"), "balance_piston_teeth": (1, 80, "-"), "pre_swirl_ratio": (0.0, 1.0, "-")}

    shaft_end_seal: Literal["dry_gas_tandem", "dry_gas_double", "oil_film", "labyrinth"] = "dry_gas_tandem"
    labyrinth_teeth: int = 8
    labyrinth_clearance_mm: Optional[float] = Field(None, description="Radial; None = (0.0025 x D + 0.1 mm) / 2")
    labyrinth_pitch_mm: float = 4.0
    balance_piston_teeth: int = 20
    balance_piston_clearance_mm: Optional[float] = Field(None, gt=0, description="Balance piston labyrinth, radial; None = as the other labyrinths")
    seal_vent_pressure_bara: float = 1.3
    dgs_reference_leakage_nm3_h: float = Field(5.0, description="Vendor leakage at reference pressure (per seal)")
    dgs_reference_pressure_bara: float = 50.0
    seal_gas_superheat_margin_c: float = Field(20.0, description="Required margin above dew point (API 692 practice)")
    pre_swirl_ratio: float = Field(0.5, description="Labyrinth inlet swirl ratio (stability Level II)")
    swirl_brakes: bool = Field(False, description="Eye seals fitted with swirl brakes (pre-swirl 0)")
    balance_piston_swirl_brake: bool = True
    labyrinth_clearance_tolerance_mm: float = Field(0.1, description="Seal clearance range (min/max cases)")
    labyrinth_tooth_height_mm: float = 3.5
    gas_viscosity_pa_s: float = 1.3e-5
    seal_cross_coupling_n_m: float = Field(0.0, description="User-supplied total seal cross-coupling (if known)")
    # 0.7.10: labyrinth construction, damper seals and the reading of a vendor's balance piston
    labyrinth_type: Literal["teeth_on_stator", "teeth_on_rotor", "abradable"] = Field(
        "teeth_on_stator", description="Labyrinths: teeth on the stator (rotor land smooth), teeth on the rotor, or teeth on the rotor cutting an "
                                       "abradable stator (clearance rule halved)")
    balance_piston_seal: Literal["labyrinth", "hole_pattern", "honeycomb", "pocket_damper"] = Field(
        "labyrinth", description="Seal of the balance piston and the division wall: labyrinth or a damper seal")
    interstage_seal: Literal["labyrinth", "hole_pattern", "honeycomb"] = Field("labyrinth", description="Interstage (diaphragm shaft) seals")
    damper_clearance_mm: Optional[float] = Field(None, gt=0, description="Damper seals, radial (mean) clearance; None = as the labyrinth it replaces")
    damper_length_mm: Optional[float] = Field(None, gt=0, description="Damper seal length; None = teeth x pitch of the labyrinth it replaces")
    damper_cell_depth_mm: float = Field(3.3, gt=0, description="Hole / cell depth of hole-pattern and honeycomb seals")
    damper_hole_area_ratio: Optional[float] = Field(None, gt=0, lt=1, description="Hole (cell) area over the stator surface; None = 0.69 hole-pattern, 0.90 honeycomb")
    damper_taper_ratio: float = Field(1.0, gt=0.2, lt=5.0, description="Inlet over exit clearance of hole-pattern / honeycomb seals; > 1 convergent")
    pocket_count: int = Field(4, ge=1, le=20, description="Pocket damper seal: active pockets along the seal")
    pocket_clearance_ratio: float = Field(2.0, gt=0.2, lt=5.0, description="Pocket damper seal: exit over inlet blade clearance; > 1 diverging (positive damping)")
    pocket_depth_mm: float = Field(10.0, gt=0, description="Pocket damper seal: pocket depth")
    balance_piston_role: Literal["auto", "separate_piston", "centre_drum"] = Field(
        "auto", description="Which seal a stated balance piston is: a separate piston at the rotor end, or the centre drum (division wall) of a "
                            "back-to-back rotor; auto = centre drum on a back-to-back rotor, else the separate piston")


class TorsionalElement(BaseModel):
    """One torsional shaft element (vendor station table row); added inertia acts at its start station."""
    length_mm: float
    od_mm: float = Field(..., description="Stiffness outside diameter")
    id_mm: float = 0.0
    od_mass_mm: Optional[float] = Field(None, description="Mass outside diameter (default = stiffness OD)")
    id_mass_mm: Optional[float] = None
    added_ip_kgm2: float = 0.0
    core: bool = Field(False, description="Start station is part of the motor core (electrical torque)")
    mesh: bool = Field(False, description="Start station is the gear mesh point")
    label: str = ""


class TorsionalCoupling(BaseModel):
    ip_kgm2: Optional[float] = None
    stiffness_nm_rad: Optional[float] = None
    max_transient_torque_nm: Optional[float] = Field(None, description="Default 5 x rated torque")
    allowable_alternating_torque_nm: Optional[float] = Field(None, description="API 671 Goodman endurance intercept; default 0.15 x max transient")


class ShortCircuitTerm(BaseModel):
    """M(t) term Mk exp(-alpha t) sin(omega t + phi); Mk as multiple of rated torque unless mk_knm is set."""
    mk_pu: float = 0.0
    mk_knm: Optional[float] = None
    alpha_1_s: float = 20.0
    omega_x_line: float = Field(0.0, description="omega as multiple of 2 pi x line frequency")
    omega_rad_s: Optional[float] = None
    phase_rad: float = 0.0


def _sc3() -> list:
    return [ShortCircuitTerm(mk_pu=-0.5, alpha_1_s=18.0, omega_x_line=0.0, phase_rad=1.5708),
            ShortCircuitTerm(mk_pu=-8.0, alpha_1_s=21.0, omega_x_line=1.0, phase_rad=0.0)]


def _sc2() -> list:
    return [ShortCircuitTerm(mk_pu=0.1, alpha_1_s=1000.0, omega_x_line=0.0, phase_rad=1.5708),
            ShortCircuitTerm(mk_pu=-7.0, alpha_1_s=22.0, omega_x_line=1.0, phase_rad=0.0),
            ShortCircuitTerm(mk_pu=4.5, alpha_1_s=12.0, omega_x_line=2.0, phase_rad=0.0)]


def _vfd_harmonics() -> dict:
    # Generic illustration of a multi-level drive; replace with the drive vendor's table.
    return {5: 1.2, 7: 0.8, 11: 0.6, 13: 0.5, 17: 0.3, 19: 0.3, 23: 0.2, 25: 0.2, 29: 0.1, 31: 0.1, 35: 0.1, 37: 0.1,
            41: 0.1, 43: 0.1, 47: 0.05, 49: 0.05}


class TrainDesign(BaseModel):
    driver_inertia_kgm2: Optional[float] = None
    coupling_type: Literal["disc", "diaphragm", "gear"] = Field("disc", description="Gear couplings transmit friction thrust")
    coupling_torsional_stiffness_nm_rad: Optional[float] = None
    coupling_inertia_kgm2: Optional[float] = None
    gear_ratio: float = Field(1.0, description="Compressor speed / driver speed (1 = direct drive)")
    gear_inertia_low_kgm2: float = 5.0
    gear_inertia_high_kgm2: float = 0.5
    gear_mesh_stiffness_nm_rad: float = 5e7
    line_frequency_hz: float = 50.0
    motor_poles: int = 2
    modal_damping_ratio: float = 0.02
    synchronous_motor_startup: bool = False
    # --- API 617 / 684 / 671 torsional report inputs (all optional, estimated when absent) ---
    motor_rated_power_kw: Optional[float] = Field(None, description="Rated torque M = 9549 P / N (default: driver rating)")
    pinion_teeth: Optional[int] = None
    bull_gear_teeth: Optional[int] = None
    gear_module_mm: Optional[float] = None
    gear_pressure_angle_deg: float = 20.0
    gear_helix_angle_deg: float = 10.0
    gear_face_width_mm: Optional[float] = None
    gear_mesh_stiffness_n_mm: Optional[float] = Field(None, description="Default 20 N/(mm um) x face width (ISO 6336 c_gamma)")
    ls_coupling: Optional[TorsionalCoupling] = Field(None, description="Driver - bull gear coupling (geared trains)")
    hs_coupling: Optional[TorsionalCoupling] = Field(None, description="Coupling at the compressor")
    coupling_penetration_factor: float = Field(1 / 3, description="API 671 shaft penetration into hubs for estimated couplings")
    motor_elements: Optional[list[TorsionalElement]] = None
    bull_gear_elements: Optional[list[TorsionalElement]] = None
    pinion_elements: Optional[list[TorsionalElement]] = None
    driveline_shaft_yield_mpa: Optional[float] = Field(None, description="Motor / gear shaft material (default compressor shaft)")
    driveline_shaft_uts_mpa: Optional[float] = None
    torsional_modes: int = 12
    steady_state_damping_ratio: float = 0.01
    steady_excitation_pct: float = Field(1.0, description="Exciting torque, % of rated torque")
    shaft_surface_factor: float = 0.8
    shaft_size_factor: float = 0.75
    shaft_stress_concentration: float = 2.0
    shaft_fatigue_safety: float = 2.0
    transient_yield_fraction: float = Field(0.7, description="Transient allowable shear = f Sy / sqrt(3)")
    coupling_goodman_mean_factor: float = Field(1.1, description="Mean torque on the coupling Goodman diagram / rated torque")
    coupling_min_safety: float = 1.25
    breaker_clearing_time_s: Optional[float] = Field(None, description="Protection (breaker) clearing time: short-circuit torque removed after it")
    short_circuit_events: int = Field(1000, description="Short-circuit / start events over the life for the cumulative fatigue (Miner) check")
    danger_strain_energy_share: float = Field(0.10, description="Exciting shaft line share of modal strain energy that makes a resonance dangerous")
    vfd_harmonics_pct: dict[int, float] = Field(default_factory=_vfd_harmonics, description="Torque harmonic content, % of rated, by order of motor electrical frequency")
    vfd_acceleration_time_s: float = 60.0
    short_circuit_analysis: bool = True
    short_circuit_3ph: list[ShortCircuitTerm] = Field(default_factory=_sc3)
    short_circuit_2ph: list[ShortCircuitTerm] = Field(default_factory=_sc2)
    short_circuit_duration_s: float = 1.0


class LubeDesign(BaseModel):
    """Lube oil console to API 614 Part 2 (special-purpose oil systems). 0.7.10: per-consumer flows and heat, twin coolers and
    filters, pressure budget, relief and control valves, reservoir capacities and heater, rundown tank / accumulator for the
    coast-down, instrument set points. Values marked 'typical' are common purchaser / vendor practice to confirm."""
    pump_margin: float = Field(1.15, description="Rated pump flow / normal required flow (typical >= 1.10)")
    supply_pressure_barg: float = Field(1.5, description="Oil header pressure at the bearings")
    pump_discharge_pressure_barg: float = Field(10.0, description="Pump rated discharge pressure (checked against the pressure budget)")
    pump_efficiency: float = Field(0.70, description="Pump overall efficiency (hydraulic and mechanical)")
    pump_type: Literal["screw", "gear", "centrifugal"] = Field("screw", description="Main and standby pump type")
    main_pump_drive: Literal["motor", "shaft", "steam_turbine"] = Field("motor", description="Main pump driver; the standby pump is motor driven")
    cooler_medium: Literal["water", "air"] = "water"
    cooling_water_inlet_c: float = 32.0
    cooling_water_rise_c: float = 8.0
    cooler_u_w_m2k: float = Field(350.0, description="Clean overall heat transfer coefficient, water cooler (on the tube outside area)")
    air_inlet_c: float = Field(40.0, description="Design air temperature, air cooler")
    air_rise_c: float = Field(15.0, description="Air temperature rise, air cooler")
    air_cooler_u_w_m2k: float = Field(30.0, description="Clean overall heat transfer coefficient, air cooler (on the bare tube area)")
    fouling_oil_m2k_kw: float = Field(0.18, description="Fouling resistance, oil side")
    fouling_coolant_m2k_kw: float = Field(0.35, description="Fouling resistance, water / air side")
    cooler_pressure_drop_bar: float = Field(0.7, description="Oil-side pressure drop of one cooler at normal flow")
    filter_pressure_drop_bar: float = Field(0.30, description="Clean filter pressure drop at normal flow and 38 °C (element sizing basis)")
    filter_dirty_pressure_drop_bar: float = Field(1.0, description="High filter differential: alarm and change-over to the clean filter")
    filter_rating_um: float = Field(10.0, description="Filtration rating (nominal, um)")
    tcv_pressure_drop_bar: float = Field(0.5, description="Temperature control valve pressure drop at normal flow")
    piping_pressure_drop_bar: float = Field(0.5, description="Supply piping, transfer valves, check valves and bearing orifices")
    reservoir_retention_min: float = Field(8.0, description="Retention time: oil below the maximum operating level / normal flow")
    reservoir_working_time_min: float = Field(5.0, description="Working capacity between the maximum and minimum operating levels / normal flow")
    reservoir_free_surface_m2_per_l_s: float = Field(0.25, description="Free oil surface per L/s of normal flow (typical)")
    reservoir_max_level_m: float = Field(1.0, description="Largest oil depth at the maximum operating level (sets the plan area)")
    system_holdup_time_min: float = Field(2.0, description="Oil in coolers, filters and piping that drains back at a stop, minutes of normal flow")
    min_ambient_c: float = Field(0.0, description="Lowest site temperature for the cold start (heater sizing)")
    startup_max_viscosity_cst: float = Field(100.0, description="Highest oil viscosity at which the pumps may start the train (start permissive)")
    heater_heatup_hours: float = Field(12.0, description="Time to heat the charge from the lowest site temperature to the start temperature")
    heater_watt_density_w_cm2: float = Field(2.3, description="Largest heater sheath watt density (mineral oil, typical)")
    coastdown_supply: Literal["rundown_tank", "accumulator", "both", "none"] = Field(
        "rundown_tank", description="Oil for the coast-down on loss of both pumps (rundown tank) and for the standby pump start (accumulator)")
    rundown_min_time_min: float = Field(3.0, description="Smallest rundown tank capacity, minutes of normal flow (typical)")
    coastdown_gas_power_fraction: float = Field(0.3, description="Gas power absorbed just after the trip (recycle open) / rated shaft power")
    standby_start_s: float = Field(4.0, description="Time for the standby pump to reach pressure after the start signal")
    gearbox_loss_fraction: float = Field(0.012, description="Separate speed-increasing gearbox: mesh, windage and bearing loss / transmitted power")
    driver_bearings_on_console: bool = Field(True, description="Motor or steam turbine bearings fed from this console (a gas turbine has its own)")
    driver_bearing_loss_fraction: float = Field(0.0006, description="Driver bearing loss / driver rating (sleeve bearings, estimate)")
    gear_coupling_oil_l_min: float = Field(5.0, description="Continuously lubricated gear coupling: oil flow per coupling")
    seal_oil_per_seal_l_min: float = Field(20.0, description="Oil-film shaft seals: seal oil flow per seal")
    control_oil_allowance_l_min: float = 0.0


class PipingDesign(BaseModel):
    suction_length_m: float = 40.0
    discharge_length_m: float = 60.0
    suction_fittings_k: float = 6.0
    discharge_fittings_k: float = 8.0
    roughness_mm: float = 0.045
    suction_velocity_limit_m_s: float = 20.0
    discharge_velocity_limit_m_s: float = 25.0
    rho_v2_limit_pa: float = 15000.0
    recycle_valve_xt: float = 0.7
    recycle_valve_fl: float = 0.9
    orifice_beta: float = 0.6
    system_static_pressure_fraction: float = Field(0.6, description="Share of rated head that is static (no flow)")


IMPLEMENTED_EDITION = "API 617 9th ed. (2022)"   # 0.7.13 (audit CF-015): the edition the lateral, stability and torsional methods follow


class Criteria(Checked):
    """Acceptance criteria. Values reflect common API 617 practice but MUST be
    checked against the licensed edition named here before relying on them."""
    # 0.7.13 (audit CF-011): an impossible limit never enters an acceptance calculation
    _LIMITS = {"lateral_logdec_min": (0.0, 1.0, "-"), "lateral_logdec_level2_min": (0.0, 1.0, "-"), "unbalance_ua_over_ur": (0.5, 10, "-"),
               "unbalance_g_mm_factor": (1e-6, 1e6, "must be positive"), "unbalance_multiplier": (1e-6, 50, "must be positive"),
               "amplitude_limit_um_cap": (1e-6, 1000, "um, must be positive"), "clearance_ratio_limit": (1e-6, 1.0, "fraction of the clearance"),
               "torsional_separation_margin": (0.0, 0.5, "fraction"), "impeller_yield_fraction": (1e-6, 1.0, "fraction of yield"),
               "shaft_fatigue_safety_min": (1.0, 10, "-"), "shaft_yield_safety_min": (1.0, 10, "-"), "bearing_min_film_um": (1e-6, 1000, "um"),
               "bearing_max_babbitt_c": (40, 250, "degC"), "bearing_max_unit_load_mpa": (1e-6, 20, "MPa"), "thrust_min_film_um": (1e-6, 1000, "um"),
               "thrust_max_babbitt_c": (40, 250, "degC"), "thrust_load_fraction_max": (1e-6, 1.0, "fraction"), "surge_margin_min": (0.0, 0.5, "flow fraction"),
               "impeller_burst_margin_min": (1.0, 5.0, "-"), "seal_balance_piston_leakage_max_pct": (1e-6, 50, "%"),
               "seal_centre_drum_leakage_max_pct": (1e-6, 50, "%")}
    edition: str = Field(IMPLEMENTED_EDITION + " - criteria as implemented, to be verified against the licensed edition",
                         description="The edition the project is checked to. The calculations implement " + IMPLEMENTED_EDITION
                                     + "; naming another edition does not change them (the checklist then asks for a review)")
    lateral_logdec_min: float = 0.1

    @field_validator("edition")
    @classmethod
    def _old_default(cls, v):
        """The default text of earlier versions (never a user's choice) becomes the current default."""
        return cls.model_fields["edition"].default if v == "API 617 8th ed. (2014) - criteria to be verified by user" else v
    lateral_logdec_level2_min: Optional[float] = Field(None, description="Level II log dec limit when a purchaser specification sets one (e.g. 0.2), blank = API")
    unbalance_ua_over_ur: float = 2.0
    unbalance_g_mm_factor: float = Field(6350.0, description="Ub = factor x W / N (W kg, N rpm)")
    unbalance_multiplier: float = 4.0
    amplitude_limit_um_cap: float = 25.4
    clearance_ratio_limit: float = 0.75
    torsional_separation_margin: float = 0.10
    impeller_yield_fraction: float = 0.8
    shaft_fatigue_safety_min: float = 1.5
    shaft_yield_safety_min: float = 1.5
    bearing_min_film_um: float = 15.0
    bearing_max_babbitt_c: float = 110.0
    bearing_max_unit_load_mpa: float = 2.8
    thrust_min_film_um: float = Field(10.0, description="Thrust bearing minimum film thickness (load capacity limit)")
    thrust_max_babbitt_c: Optional[float] = Field(None, description="Thrust pad babbitt temperature limit at the 75/75 RTD; blank = the journal limit")
    thrust_load_fraction_max: float = Field(0.5, description="Thrust load / load capacity (API 617: at most 50 % of the ultimate rating)")
    surge_margin_min: float = Field(0.10, description="Minimum surge margin at each operating case (flow fraction)")
    impeller_burst_margin_min: float = 1.3
    seal_balance_piston_leakage_max_pct: float = Field(3.0, description="Separate balance piston: leakage as a share of the compressor flow "
                                                                         "(it returns to the first suction and passes every stage again)")
    # 0.7.11: the centre drum of a back-to-back rotor leaks from the high-pressure section discharge into the low-pressure one and
    # passes only the high-pressure section again, so its share is of that section's flow. The loss of a recirculating leak is
    # about its share times the power of the impellers it passes again: 3 % of the casing flow through every stage (the piston
    # limit) costs about 3 % of the casing power; the same loss through a high-pressure section taking 50-60 % of the casing
    # power is 5-6 % of that section's flow. 5 % is the lower end, and equals the per-stage eye + interstage leakage target.
    seal_centre_drum_leakage_max_pct: float = Field(5.0, description="Centre drum (division wall) of a back-to-back rotor: leakage as a share "
                                                                      "of the flow of the section it passes again (the high-pressure section)")


class MaterialRecord(BaseModel):
    """Documented service limits for one component's wetted material (None = not recorded)."""
    component: str
    material: str
    wetted_surface: str = ""
    evidence_reference: str = ""
    verified: bool = False
    component_class: Optional[Literal["casing", "diaphragm", "impeller", "shaft"]] = Field(
        None, description="Corrosion acceptance class; None = from the component name")
    overlay: Optional[str] = Field(None, description="Weld overlay alloy on the wetted surface (e.g. Alloy 625)")
    min_temp_c: Optional[float] = None
    max_temp_c: Optional[float] = None
    max_hardness_hrc: Optional[float] = None
    measured_hardness_hrc: Optional[float] = None
    max_wet_ph2s_bar: Optional[float] = None
    max_dry_ph2s_bar: Optional[float] = None
    max_pco2_bar: Optional[float] = None
    min_ph: Optional[float] = None
    max_chloride_ppm: Optional[float] = None
    corrosion_allowance_mm: float = 3.0
    corrosion_resistant: bool = False


class StageOverride(BaseModel):
    """Service condition at one location. Matches a computed location by name (e.g. "Suction", "Stage 2",
    "SOP design"); other names are added as new locations. None = keep the computed value."""
    location: str
    P_bara: Optional[float] = None
    T_c: Optional[float] = None
    h2o_pct: Optional[float] = Field(None, description="Water, mol %")
    co2_pct: Optional[float] = Field(None, description="CO2, mol %")
    h2s_pct: Optional[float] = Field(None, description="H2S, mol %")
    ph: Optional[float] = Field(None, description="Measured / vendor pH")
    cr_mm_y: Optional[float] = Field(None, description="Vendor carbon-steel corrosion rate")


class CorrosionCriterion(BaseModel):
    """Allowed corrosion rate and total loss for one component class (impellers by blade thickness)."""
    component_class: Literal["casing", "diaphragm", "impeller", "shaft"]
    blade_min_mm: Optional[float] = Field(None, description="Impellers: blade thickness > this")
    blade_max_mm: Optional[float] = Field(None, description="Impellers: blade thickness <= this")
    max_cr_mm_y: float
    max_total_mm: float


def _default_criteria() -> list[CorrosionCriterion]:
    C = CorrosionCriterion
    return [C(component_class="impeller", blade_min_mm=4, blade_max_mm=6, max_cr_mm_y=0.05, max_total_mm=1.0),
            C(component_class="impeller", blade_min_mm=6, blade_max_mm=10, max_cr_mm_y=0.075, max_total_mm=1.5),
            C(component_class="impeller", blade_min_mm=10, max_cr_mm_y=0.125, max_total_mm=2.5),
            C(component_class="shaft", max_cr_mm_y=0.05, max_total_mm=1.0),
            C(component_class="diaphragm", max_cr_mm_y=0.15, max_total_mm=3.0),
            C(component_class="casing", max_cr_mm_y=0.2, max_total_mm=4.0)]


class SSCPoint(BaseModel):
    ph2s_bar: float
    ph: float


class SSCDomains(BaseModel):
    """Severity-domain boundaries in the pH2S-pH plane (straight lines in log pH2S). Defaults are
    illustrative of the ISO 15156-2 Figure 1 shape, NOT the standard's values: enter them from the licensed copy."""
    sour_threshold_bar: float = Field(0.003, description="Domain 0 below this pH2S")
    d1_d2: list[SSCPoint] = Field(default_factory=lambda: [SSCPoint(ph2s_bar=0.003, ph=4.0), SSCPoint(ph2s_bar=0.949, ph=6.5),
                                                           SSCPoint(ph2s_bar=100, ph=6.5)])
    d2_d3: list[SSCPoint] = Field(default_factory=lambda: [SSCPoint(ph2s_bar=0.003, ph=3.5), SSCPoint(ph2s_bar=0.01, ph=3.5),
                                                           SSCPoint(ph2s_bar=1.0, ph=5.5), SSCPoint(ph2s_bar=100, ph=5.5)])


class WeldOverlay(BaseModel):
    enabled: Literal["auto", "yes", "no"] = Field("auto", description="auto = where the selection requires it")
    alloy: str = "IN625"
    min_undiluted_mm: float = Field(3.0, description="Minimum thickness with undiluted alloy chemistry")
    max_fe_dilution_pct: float = Field(7.0, description="Fe at 1 mm below the overlay surface (alloy 625: 5-7 % max)")
    measured_undiluted_mm: Optional[float] = None
    measured_fe_dilution_pct: Optional[float] = None


class SOPSettings(BaseModel):
    standstill_hours_max: float = Field(4.0, description="Maximum pressurised standstill at SOP the MOC is suitable for")
    expected_standstill_hours: Optional[float] = None
    tt_margin_c: float = Field(10.0, description="Trip setpoint above the SOP water dew point")
    depressurise_to_psig: float = 5.0
    protected: bool = Field(True, description="Dew-point trip / standstill limit in place: settle-out excluded from component "
                                              "corrosion and wet limits (False = counted with sop_exposure_fraction)")


class Contaminants(BaseModel):
    mercury_ng_nm3: Optional[float] = None
    mercury_limit_ng_nm3: float = 1.0
    chloride_entrainment_ppmv: Optional[float] = Field(None, description="Chloride from liquid carry-over")
    chloride_saturation_ppmv: Optional[float] = Field(None, description="Chloride with saturation water")
    o2_ingress_ppmv: Optional[float] = Field(None, description="Max O2 ingress (e.g. via seal N2)")
    n2_purity_pct: Optional[float] = None
    o2_threshold_ppb: float = Field(50.0, description="API RP 581: CS/LAS corrosion rate doubled above this O2")
    o2_rate_multiplier: float = 2.0
    scrubber_efficiency_pct: Optional[float] = None
    scrubber_min_efficiency_pct: float = Field(99.9, description="Removal of droplets >= 10 um")
    carryover_l_mmscfd: Optional[float] = None
    carryover_max_l_mmscfd: float = 13.4
    max_droplet_um: Optional[float] = None
    max_droplet_limit_um: float = 200.0


class MaterialAssessment(BaseModel):
    water_content_ppmv: float = Field(500.0, description="Used when H2O is not in the gas composition")
    liquid_water_assumed: bool = Field(False, description="Treat every location as wet (conservative)")
    measured_ph: Optional[float] = Field(None, description="None = estimated condensed-water pH")
    chloride_ppm: Optional[float] = None
    mdmt_c: float = Field(-46.0, description="Minimum design metal temperature (pressure parts and internals)")
    shaft_mdmt_c: float = -29.0
    service_life_years: float = Field(25.0, description="Design life for cumulative corrosion loss")
    sop_pressure_bara: Optional[float] = Field(None, description="Settle-out pressure; None = estimated")
    sop_temperature_c: float = 15.0
    sop_exposure_fraction: float = Field(0.05, description="Share of service life spent at settle-out (corrosion)")
    dew_margin_c: float = Field(10.0, description="Wet when T < water dew point + margin")
    corrosion_factor: float = Field(1.0, description="Multiplier on the de Waard-Milliams rate (scale, inhibition, calibration)")
    impeller_blade_thickness_mm: Optional[float] = Field(None, description="None = from impeller results / 6 mm")
    stage_overrides: list[StageOverride] = Field(default_factory=list, description="Empty = conditions from the process results")
    overrides_only: bool = Field(False, description="Use only the override locations (plus SOP rows)")
    acceptance_criteria: list[CorrosionCriterion] = Field(default_factory=_default_criteria)
    ssc_domains: SSCDomains = Field(default_factory=SSCDomains)
    weld_overlay: WeldOverlay = Field(default_factory=WeldOverlay)
    sop: SOPSettings = Field(default_factory=SOPSettings)
    contaminants: Contaminants = Field(default_factory=Contaminants)
    records: list[MaterialRecord] = Field(default_factory=list, description="Empty = defaults from the automatic selection")


class ImpellerVendor(BaseModel):
    """Vendor data for one impeller (1-based number across the train). None = keep the app estimate."""
    impeller: int = 1
    D2_mm: Optional[float] = None
    bore_mm: Optional[float] = None
    b2_mm: Optional[float] = None
    blades: Optional[int] = None
    mass_kg: Optional[float] = None
    cg_mm: Optional[float] = Field(None, description="Axial CG from the impeller back face")
    ip_kgm2: Optional[float] = None
    it_kgm2: Optional[float] = None
    yield_mpa: Optional[float] = None
    uts_mpa: Optional[float] = None
    E_gpa: Optional[float] = None
    poisson: Optional[float] = None
    density_kg_m3: Optional[float] = None
    temperature_c: Optional[float] = Field(None, description="Operating (metal) temperature")
    min_radial_interference_mm: Optional[float] = Field(None, description="Minimum radial shrink-fit interference")


PressureUnit = Literal["bara", "barg", "kPa(a)", "kPa(g)", "MPa(a)", "MPa(g)", "psia", "psig"]
TemperatureUnit = Literal["°C", "°F", "K"]
BookFlowUnit = Literal["kg/s", "kg/h", "Am3/h", "Nm3/h", "Sm3/h", "MMSCFD", "MMSCMD", "lb/h"]


class SectionCase(BaseModel):
    """One compressor section (stage) of one operating case, as given on the client datasheet."""
    components: dict[str, float] = Field(default_factory=dict, description="Mol % (engine keys or PS:<pseudo name>)")
    flow_value: Optional[float] = None

    @field_validator("components")
    @classmethod
    def _valid_components(cls, v):
        from compsuite.thermo.components import check_composition
        check_composition(v, known=False, allow_empty=True)   # 0.7.13 (audit CF-003): no negative / NaN amounts
        return v

    flow_unit: BookFlowUnit = "MMSCFD"
    flow_basis: Literal["wet", "dry"] = Field("wet", description="Dry = standard flow excludes the water in the gas")
    mass_flow_kg_h: Optional[float] = None
    suction_pressure: Optional[float] = None
    suction_pressure_unit: PressureUnit = "bara"
    suction_temperature: Optional[float] = None
    discharge_pressure: Optional[float] = None
    discharge_pressure_unit: PressureUnit = "bara"
    temperature_unit: TemperatureUnit = "°C"
    discharge_temperature: Optional[float] = Field(None, description="Expected discharge temperature from the datasheet")
    mw: Optional[float] = Field(None, description="Molecular weight stated on the datasheet (cross-check)")
    gas_from: Optional[str] = Field(None, description="Case of the same bundle whose composition this section uses while its own is blank; "
                                    "None = automatic (closest stated MW, else the rated case)")
    z1: Optional[float] = None
    k1: Optional[float] = None
    inlet_flow_am3_h: Optional[float] = None
    vendor: dict[str, float] = Field(default_factory=dict, description="Vendor values: power_kw, head_kj_kg, eta_p_pct, speed_rpm, surge_flow_m3_h, turndown_pct, train_power_kw")


class BookCase(BaseModel):
    name: str = "Case 1"
    group: str = Field("", description="e.g. MW+3, Summer")
    use: bool = Field(True, description="Include in run-all")
    sections: list[SectionCase] = Field(default_factory=list)


class SectionMachine(BaseModel):
    """The impellers of one section of a bundle (editable; None = from the section head)."""
    impellers: Optional[int] = Field(None, ge=1, le=12)
    impeller_diameters_mm: list[float] = Field(default_factory=list)
    vanes: list[int] = Field(default_factory=list)


class Nozzle(BaseModel):
    service: str = ""
    size: str = ""
    rating: str = ""
    facing: str = ""
    orientation: str = ""


class Construction(BaseModel):
    """Construction data of the vendor's machine as read from the datasheet (all optional, editable)."""
    impellers_total: Optional[int] = None
    vanes: list[int] = Field(default_factory=list)
    impeller_diameters_mm: list[float] = Field(default_factory=list, description="Impeller tip diameters, when the datasheet states them")
    shaft_diameters_impellers_mm: list[float] = Field(default_factory=list, description="Shaft diameter at the impellers (vibration / probe data)")
    shaft_diameter_coupling_mm: Optional[float] = None
    casing_split: str = ""
    casing_material: str = ""
    impeller_material: str = ""
    critical_speeds_rpm: list[float] = Field(default_factory=list)
    max_casing_capacity_am3_h: Optional[float] = None
    settle_out_pressure_bara: Optional[float] = None
    nozzles: list[Nozzle] = Field(default_factory=list)
    # 0.7.5 – mechanical construction, pressure design and service (None / "" = not stated; the app uses its own estimate)
    shaft_material: str = ""
    diaphragm_material: str = ""
    balance_piston_material: str = ""
    balance_piston_diameter_mm: Optional[float] = None
    materials: dict[str, str] = Field(default_factory=dict, description="Other component -> material as stated (e.g. bolting, labyrinths, sleeves)")
    end_seal_type: str = Field("", description="Shaft end seal as stated, e.g. tandem dry gas seal")
    bearing_journal_type: str = ""
    bearing_thrust_type: str = ""
    mcs_rpm: Optional[float] = Field(None, description="Maximum continuous speed stated by the vendor")
    trip_rpm: Optional[float] = None
    mawp_barg: Optional[float] = Field(None, description="Casing maximum allowable working pressure")
    max_design_temperature_c: Optional[float] = Field(None, description="Casing maximum design temperature")
    mdmt_c: Optional[float] = Field(None, description="Minimum design metal temperature")
    hydrotest_barg: Optional[float] = None
    relief_set_barg: Optional[float] = Field(None, description="Relief valve set pressure, when stated")
    sour_service: Optional[bool] = Field(None, description="Datasheet marks sour (wet H2S) service; None = not stated")
    h2s_mol_pct: Optional[float] = Field(None, description="H2S content stated for the material selection")
    chlorides_ppm: Optional[float] = None
    weights_kg: dict[str, float] = Field(default_factory=dict, description="e.g. rotor, upper casing half, bundle, compressor, maximum for maintenance")
    source: dict[str, Any] = Field(default_factory=dict, description="field -> {page, box, label} for click-to-source")


class ConstructionDetail(BaseModel):
    """Construction data a datasheet states that Construction has no field for (kept beside it, shown and checked)."""
    torsional_critical_speeds_rpm: list[float] = Field(default_factory=list, description="Train torsional natural frequencies as stated")
    relief_set_barg_per_section: list[float] = Field(default_factory=list, description="Relief valve set pressure of each section, in order")
    journal_diameter_mm: Optional[float] = Field(None, description="Shaft diameter at the journal bearings")
    journal_length_mm: Optional[float] = Field(None, description="Journal bearing (pad) length")
    bearing_span_mm: Optional[float] = Field(None, description="Journal bearing centre distance")
    coupling_hub_mass_kg: Optional[float] = None
    balance_piston_clearance_diametral_mm: Optional[float] = Field(None, description="Balance piston labyrinth clearance on the diameter")
    balance_piston_leakage_kg_h: list[float] = Field(default_factory=list, description="Stated piston leakage: normal, then 2x clearance")
    balance_piston_area_m2: Optional[float] = Field(None, description="Balance-piston area as stated (taken as the pressurised annulus)")
    balance_piston_role: Optional[Literal["separate_piston", "centre_drum"]] = Field(
        None, description="What the datasheet's balance piston is: a separate piston at the rotor end, or the centre drum (division wall) of a "
                          "back-to-back rotor; None = from the arrangement (back-to-back: centre drum, in-line: separate piston)")
    source: dict[str, Any] = Field(default_factory=dict, description="field -> {page, box, label} for click-to-source")


class Bundle(BaseModel):
    """One rotor in one casing: its sections share the shaft and the speed."""
    name: str = "Bundle 1"
    section_names: list[str] = Field(default_factory=lambda: ["Stage 1"])
    cases: list[BookCase] = Field(default_factory=list)
    arrangement: Optional[Literal["in_line", "back_to_back"]] = Field(None, description="None = in-line for one section, back-to-back for two")
    mode: Literal["vendor", "design"] = Field("design", description="vendor = rate the machine on the datasheet; design = CentriForge sizes it")
    machine: list[SectionMachine] = Field(default_factory=list, description="One per section")
    speed_rated_rpm: Optional[float] = Field(None, description="Rated speed of the bundle; None = vendor speed of the design case, else from sizing")
    design_case: Optional[str] = Field(None, description="Case the machine is sized on; None = highest vendor speed, else rated / design / guarantee, else the first")
    machine_fixed: bool = Field(False, description="The machine decision is fixed; later stages are no longer provisional")
    surge_control_pct: Optional[float] = Field(None, ge=0, le=50, description="Anti-surge control margin of this bundle, % of flow from surge; "
                                               "None = the vendor's turndown in its recycle cases, else the design basis")
    recycle: Optional[Literal["section", "overall"]] = Field(None, description="Anti-surge loops: section = one per section (its discharge back "
                                                             "to its suction); overall = one loop from the last discharge to the first suction "
                                                             "(the same recycle through every section); None = from the datasheet, else per section")
    fixed_inputs: str = Field("", description="Fingerprint of the inputs when the machine was fixed (out-of-date marking)")
    construction: Construction = Field(default_factory=Construction)
    construction_detail: ConstructionDetail = Field(default_factory=ConstructionDetail)

    def layout(self) -> str:
        return self.arrangement or ("back_to_back" if len(self.section_names) == 2 else "in_line")


class CaseBook(BaseModel):
    """Every case of the project: bundles (rotors) x cases x sections, each section with its own gas.
    The active bundle and section drive the single-machine analysis."""
    barometer_bara: float = Field(1.01325, description="Site barometric pressure, used for gauge pressures")
    bundles: list[Bundle] = Field(default_factory=list)
    active_bundle: int = 0
    active_section: int = 0
    active_case: int = 0
    bundle_analysis: bool = Field(False, description="True = the detailed analysis uses the whole bundle (all sections on one shaft)")
    pseudo: list[PseudoComponent] = Field(default_factory=list)
    source: dict[str, Any] = Field(default_factory=dict, description="Imported file name, client template, date")

    @model_validator(mode="after")
    def _register_pseudo(self):
        if self.pseudo:
            from compsuite.thermo.pseudo import register
            register(self.pseudo)
        return self


class ProjectTargets(BaseModel):
    """Project targets (0.7.2): the project's own design targets, stricter than the acceptance criteria. The check bar and the
    checklist flag a value as attention once it reaches ``attention_fraction`` of its limit."""
    surge_margin_target_pct: float = Field(15.0, ge=0, le=60, description="Surge-margin target at every operating case (% of flow); below it the case needs attention")
    leakage_limit_pct: float = Field(5.0, gt=0, le=20, description="Eye + interstage seal leakage limit per stage, worst stage (% of mass flow); the stages' leakages recirculate separately, so they are not added")
    attention_fraction: float = Field(0.9, gt=0, le=1, description="A value at this fraction of its limit or beyond is flagged for attention")
    vendor_tolerances: dict[str, float] = Field(default_factory=dict, description="Vendor comparison: tolerance per quantity key "
                                                "(casebook.vendorcmp.TOLERANCES), overriding the default; empty = the defaults")


class DatasheetLine(BaseModel):
    """A line the user adds to the datasheet (label, SI unit, group heading)."""
    key: str = ""
    label: str = "New line"
    unit: str = ""
    group: str = "Additional"


class Datasheet(BaseModel):
    """The performance datasheet in the CentriForge layout: a standard line set plus custom lines, our values and up to four
    vendor columns per bundle / section / case. Vendor values are stored in SI (text for non-numeric lines)."""
    units: Literal["SI", "US"] = "SI"
    vendors: list[str] = Field(default_factory=list, max_length=4)
    custom: list[DatasheetLine] = Field(default_factory=list)
    hidden: list[str] = Field(default_factory=list, description="Standard lines left out")
    values: dict[str, list[Optional[str]]] = Field(default_factory=dict, description="'bundle|section|case|line' -> one value per vendor")
    notes: str = ""


class PressureDesign(BaseModel):
    """0.7.5 pressure, temperature and MDMT checks of the casing (mechanical/pressure.py). Datasheet values in the case book's
    construction data take precedence; these are the app's own assumptions."""
    min_ambient_c: Optional[float] = Field(None, description="Lowest site ambient temperature; None = not stated (left out of the MDMT basis)")
    design_temperature_margin_c: float = Field(15.0, ge=0, le=100, description="Margin of the max design temperature over the highest discharge temperature")
    relief_margin_pct: float = Field(10.0, ge=0, le=50, description="Relief set above the highest discharge pressure (gauge), at least relief_margin_min_bar")
    relief_margin_min_bar: float = Field(1.7, ge=0, le=20, description="Smallest relief margin above the highest discharge pressure (about 25 psi)")
    hydrotest_factor: float = Field(1.5, ge=1.0, le=2.0, description="Hydrotest pressure over MAWP (API 617: 1.5), times the allowable-stress ratio")
    blowdown_model: Literal["isenthalpic", "isentropic"] = Field("isenthalpic", description="Autorefrigeration basis of the MDMT: isenthalpic "
                                                                 "(through the blowdown valve) or isentropic (gas left in the casing, a lower bound)")
    blowdown_to_bara: Optional[float] = Field(None, gt=0, description="Blowdown end pressure; None = the site barometer")
    blowdown_start_c: Optional[float] = Field(None, description="Gas temperature at the start of the blowdown; None = the lower of the "
                                                                "settle-out temperature and the minimum ambient")


class GeometryInputs(BaseModel):
    """Inputs of the machine geometry (stator, casing, nozzles); blank values are worked out from the design."""
    casing_type: Literal["auto", "barrel", "horizontal_split"] = Field("auto", description="auto = barrel when the datasheet says radial split or the pressure is high")
    diffuser_ratio: float = Field(1.55, ge=1.2, le=2.2, description="Vaneless diffuser outlet / impeller tip diameter D3/D2")
    diffuser_wall_roughness_um: float = Field(10.0, ge=0, le=500, description="Equivalent sand-grain roughness of the vaneless diffuser walls "
                                              "(CFD-lite wall friction); 10 µm suits machined walls (Ra about 1.6–3.2 µm)")
    design_pressure_bara: Optional[float] = Field(None, description="Blank = 1.1 x the highest of settle-out and every case's discharge pressure")
    design_temperature_c: Optional[float] = Field(None, description="Blank = highest discharge temperature + 15 °C")
    corrosion_allowance_mm: float = Field(3.0, ge=0, le=12)
    weld_efficiency: float = Field(1.0, ge=0.6, le=1.0)
    suction_nozzle_velocity_m_s: float = Field(20.0, ge=5, le=60)
    discharge_nozzle_velocity_m_s: float = Field(30.0, ge=5, le=80)
    volute_velocity_m_s: float = Field(25.0, ge=5, le=80)
    casing_id_mm: Optional[float] = Field(None, description="Blank = from the stator")
    casing_length_mm: Optional[float] = Field(None, description="Blank = from the rotor")
    machine_type: Literal["between_bearing", "overhung", "integrally_geared"] = Field(
        "between_bearing", description="Between-bearing (in-line / back-to-back), overhung (single stage) or integrally geared")
    pinions: Optional[int] = Field(None, ge=1, le=4, description="Integrally geared: pinions; blank = two impellers per pinion")
    bull_gear_rpm: Optional[float] = Field(None, gt=0, description="Integrally geared: bull gear (driver) speed; blank = motor synchronous speed")
    coupling_fit: Literal["taper", "key"] = Field("taper", description="Coupling hub on the shaft end: 1:30 taper with hydraulic fit, or cylindrical with a key")


SheetSize = Literal["auto", "A0", "A1", "A2", "A3", "A4"]


class DrawingRevision(BaseModel):
    rev: str = "A"
    date: str = ""
    description: str = "First issue"
    by: str = ""


class DrawingSheet(BaseModel):
    """One drawing of the set. Blank fields are filled automatically."""
    kind: Literal["gad", "section", "rotor", "stator", "assembly", "impeller", "nozzles"]
    include: bool = True
    number: str = ""                      # blank = <prefix>-<kind code>
    title: str = ""                       # blank = default title
    size: SheetSize = "auto"
    orientation: Literal["landscape", "portrait"] = "landscape"
    scale: Optional[float] = Field(None, gt=0, description="Scale denominator (10 = 1:10); blank = automatic")
    template: str = ""                    # template id; blank = the project's default
    status: str = ""                      # blank = Preliminary / For information
    revisions: list[DrawingRevision] = Field(default_factory=lambda: [DrawingRevision()])


DRAWING_KINDS = ("gad", "section", "rotor", "stator", "assembly", "impeller", "nozzles")


def _default_sheets() -> list:
    return [DrawingSheet(kind=k) for k in DRAWING_KINDS]


class DrawingSettings(BaseModel):
    """Title-block data and options for the drawing set (0.6.4)."""
    company: str = ""
    client: str = ""
    project_no: str = ""
    equipment_tag: str = ""
    drawn_by: str = ""
    checked_by: str = ""
    approved_by: str = ""
    number_prefix: str = "CF"
    projection: Literal["first", "third"] = "first"
    preliminary_mark: bool = True
    template: str = "builtin"             # default template id for every sheet
    dwg_version: Literal["R2000", "R2004", "R2007", "R2010", "R2013", "R2018"] = "R2018"
    sheets: list[DrawingSheet] = Field(default_factory=_default_sheets)

    @model_validator(mode="after")
    def _all_kinds(self):
        """Projects saved before 0.7.1 gain the new drawings (rotor-stator assembly, impellers) in the set order."""
        have = {s.kind for s in self.sheets}
        if have and not set(DRAWING_KINDS) <= have:
            new = {k: DrawingSheet(kind=k) for k in DRAWING_KINDS if k not in have}
            self.sheets = sorted(self.sheets + list(new.values()), key=lambda s: DRAWING_KINDS.index(s.kind))
        return self


class ReportInfo(BaseModel):
    """Title block of the printouts (File › Print, 0.7.3). Blank fields fall back to the drawing title block
    (company, client, drawn / checked / approved by) and the print date."""
    document_no: str = Field("", description="Document (calculation) number")
    doc_revision: str = Field("A", description="Revision of the printout")
    title: str = Field("", description="Title; blank = the printed views")
    client: str = ""
    company: str = ""
    prepared_by: str = ""
    checked_by: str = ""
    approved_by: str = ""
    date: str = Field("", description="Issue date; blank = the day it is printed")


class Project(BaseModel):
    _unknown: list = PrivateAttr(default_factory=list)
    name: str = "Example export gas compressor"
    description: str = "Single-casing centrifugal compressor, preliminary study"
    revision: int = 0
    gas: GasComposition = Field(default_factory=GasComposition)
    cases: list[OperatingCase] = Field(default_factory=lambda: [
        OperatingCase(name="Rated", is_design=True),
        OperatingCase(name="Normal", flow_value=52.0, discharge_pressure_bara=85.0),
        OperatingCase(name="Turndown", flow_value=40.0, suction_pressure_bara=28.0, discharge_pressure_bara=80.0),
    ])
    design_basis: DesignBasis = Field(default_factory=DesignBasis)
    shaft: ShaftDesign = Field(default_factory=ShaftDesign)
    bearings: BearingDesign = Field(default_factory=BearingDesign)
    seals: SealDesign = Field(default_factory=SealDesign)
    train: TrainDesign = Field(default_factory=TrainDesign)
    lube: LubeDesign = Field(default_factory=LubeDesign)
    piping: PipingDesign = Field(default_factory=PipingDesign)
    criteria: Criteria = Field(default_factory=Criteria)
    casing_material: str = "ASTM A350 LF2"
    material_assessment: MaterialAssessment = Field(default_factory=MaterialAssessment)
    pressure_design: PressureDesign = Field(default_factory=PressureDesign, description="Casing pressure, temperature and MDMT checks")
    impeller_vendor: list[ImpellerVendor] = Field(default_factory=list, description="Optional vendor impeller data (overrides estimates)")
    test_tags: dict[str, Any] = Field(default_factory=dict, description="User instrument tags for the shop test pages and reports (key -> tag or {tag, description})")
    test_doc: dict[str, Any] = Field(default_factory=dict, description="Test report document data: number, revision, client, equipment tag, sign-off names")
    case_book: CaseBook = Field(default_factory=CaseBook, description="Bundles, cases and sections from the datasheet")
    geometry: GeometryInputs = Field(default_factory=GeometryInputs, description="Machine geometry: stator, casing and nozzles")
    drawings: DrawingSettings = Field(default_factory=DrawingSettings, description="Drawing set: title block data, sheets, templates")
    datasheet: Datasheet = Field(default_factory=Datasheet, description="Performance datasheet: vendor columns and custom lines")
    targets: ProjectTargets = Field(default_factory=ProjectTargets, description="Project targets: surge margin, seal leakage, attention threshold")
    dynamics: dict[str, Any] = Field(default_factory=dict, description="Dynamic simulation set-up: edited network (P&ID) and scenario; empty = built from the design")
    report: ReportInfo = Field(default_factory=ReportInfo, description="Title block of the printouts: document number, revision, client, sign-off names")

    @model_validator(mode="after")
    def _migrate_case_gas(self):
        """Old files: per-case gas and case labels from the case book (casebook.convert.migrate)."""
        if self.case_book.bundles:
            from compsuite.casebook.convert import migrate
            migrate(self)
        return self

    @model_validator(mode="wrap")
    @classmethod
    def _collect_unknown(cls, data, handler):
        """0.7.13 (audit CF-012): input keys the model does not know are kept as a list (shown in the checklist and returned by
        the run) instead of disappearing without a word."""
        obj = handler(data)
        if isinstance(data, dict):
            obj._unknown = unknown_fields(data, cls)
        return obj

    @model_validator(mode="after")
    def _case_list(self):
        """0.7.13 (audit CF-006 / CF-007): at least one case, at most one design case, unique case names (results are joined
        by name). No design case = the first case is the design case."""
        if not self.cases:
            raise ValueError("cases: at least one operating case is needed")
        d = [c.name for c in self.cases if c.is_design]
        if len(d) > 1:
            raise ValueError(f"cases: only one case can be the design case; {', '.join(d)} are all marked as design")
        names = [c.name.strip() for c in self.cases]
        dup = sorted({n for n in names if names.count(n) > 1})
        if dup:
            raise ValueError(f"cases: case names must be unique; repeated: {', '.join(dup)}")
        if any(not n for n in names):
            raise ValueError("cases: every case needs a name")
        return self

    def design_case(self) -> OperatingCase:
        for c in self.cases:
            if c.is_design:
                return c
        return self.cases[0]
