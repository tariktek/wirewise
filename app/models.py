"""Pydantic models: catalog data, LLM tool outputs, validation results and API responses."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

# ---------------------------------------------------------------------------
# Enumerations
# ---------------------------------------------------------------------------

Category = Literal[
    "board", "sensor", "actuator", "display", "communication", "power", "passive_helper", "ic"
]

PinType = Literal[
    "power_in", "power_out", "ground",
    "digital_in", "digital_out", "digital_io",
    "analog_out", "analog_in", "pwm_in",
    "i2c_sda", "i2c_scl",
    "spi_mosi", "spi_miso", "spi_sck", "spi_cs",
    "uart_tx", "uart_rx",
    "onewire",
    "i2s_bclk", "i2s_ws", "i2s_data_in", "i2s_data_out",
    "csi",
    "load_plus", "load_minus",
    "passive",  # resistors, diodes, capacitors, buttons: no direction (not in spec §4.1, see PLAN.md)
    "not_connected",
]

BoardCap = Literal[
    "gpio", "input_only", "adc", "adc1", "adc2", "dac", "pwm", "touch",
    "i2c_sda_default", "i2c_scl_default",
    "spi_mosi_default", "spi_miso_default", "spi_sck_default", "spi_cs_default",
    "uart_tx", "uart_rx", "i2s_capable", "strapping", "boot_sensitive", "usb", "csi",
    # Header pins that are not GPIOs (needed so the diagram can draw the whole header):
    "power", "ground", "control", "nc",
    # Onboard camera connector (ESP32-CAM):
    "camera",
]

PriceTier = Literal["low", "medium", "high"]
Level = Literal["error", "warning", "info"]

PIN_TYPES: tuple[str, ...] = PinType.__args__  # type: ignore[attr-defined]
BOARD_CAPS: tuple[str, ...] = BoardCap.__args__  # type: ignore[attr-defined]
CATEGORIES: tuple[str, ...] = Category.__args__  # type: ignore[attr-defined]

_STRICT = ConfigDict(extra="forbid")


# ---------------------------------------------------------------------------
# Catalog
# ---------------------------------------------------------------------------

class ComponentPin(BaseModel):
    model_config = _STRICT

    name: str
    type: PinType
    number: int | None = Field(default=None, ge=1, description="Package pin number (DIP ICs), from the datasheet.")
    voltage: list[float] | None = Field(
        default=None, description="Accepted (power_in) or supplied (power_out) voltage: [v] or [min, max]."
    )
    output_v: float | None = Field(default=None, description="Logic level this pin actually drives.")
    max_current_ma: float | None = None
    required: bool = True
    needs_pullup: bool = Field(
        default=False, description="Switch to GND that relies on a pull-up (internal or external) to read high."
    )
    tie_to: Literal["GND", "VCC"] | None = Field(
        default=None, description="Configuration pin that is strapped to a rail instead of a GPIO."
    )
    alt_types: list[PinType] = Field(
        default_factory=list,
        description="Other signal types of a dual-role pin ('RXD/SDA': uart_rx, alt i2c_sda); the wiring picks one.")
    note: str | None = None


class PartSource(BaseModel):
    """Where a learned part came from (Phase 16): the pages its facts were read from, quoted."""
    model_config = _STRICT

    request: str = Field(description="What the parts designer asked for.")
    urls: list[str]
    learned_at: str = Field(description="YYYY-MM-DD")
    model: str = ""
    verified: bool = Field(default=False, description="A person checked the pins against the datasheet.")


class Component(BaseModel):
    model_config = _STRICT

    id: str
    name: str
    category: Category
    measures: list[str] = []
    interfaces: list[str] = []
    i2c_addresses: list[str] = []
    supply_v: list[float] = Field(default_factory=list, description="[v] or [min, max]")
    logic_v: float | None = None
    five_v_tolerant: bool = False
    typ_current_ma: float = 0
    peak_current_ma: float = 0
    needs: list[str] = []
    provides: list[str] = Field(
        default_factory=list,
        description="Features this part brings: wifi, ble, camera, csi, level_shift, voltage_divider, "
        "i2c_mux, pullup, flyback_diode, external_5v_supply, battery, ...",
    )
    onboard_pullups: bool = False
    capacity_mah: float | None = None
    value: str | None = None
    value_unit: Literal["ohm", "F"] | None = Field(
        default=None, description="Parametric part (generic resistor, capacitor, potentiometer): each BOM "
        "instance gives its own `value` in this unit.")
    price_tier: PriceTier
    pins: list[ComponentPin] = []
    notes: str = ""
    source: PartSource | None = Field(default=None, description="Set for parts found on the web (learned).")

    def pin(self, name: str) -> ComponentPin | None:
        return next((p for p in self.pins if p.name == name), None)


class PowerRail(BaseModel):
    model_config = _STRICT

    pin: str
    voltage: float | None = Field(
        default=None, description="Voltage this pin supplies; None for input-only pins such as VIN."
    )
    accepts: list[float] | None = Field(
        default=None, description="[min, max] an external supply may feed into this pin."
    )
    max_current_ma: float | None = None
    note: str | None = None


class BoardPin(BaseModel):
    model_config = _STRICT

    name: str
    side: str
    index: int = Field(ge=1)
    number: int | None = Field(default=None, description="Package pin number to show, when it is not `index`.")
    caps: list[BoardCap]
    alias: str | None = Field(default=None, description="MCU port name, e.g. PA5 for Nucleo D13.")
    note: str | None = None


class BoardLayout(BaseModel):
    model_config = _STRICT

    type: Literal["dual_row", "header_2x20", "arduino", "connectors"]  # connectors: flight controller sockets, grouped
    rows: list[str]
    pins_per_row: dict[str, int]

    @model_validator(mode="after")
    def _rows_match(self) -> BoardLayout:
        if set(self.rows) != set(self.pins_per_row):
            raise ValueError("pins_per_row keys must equal rows")
        return self


class BoardPinout(BaseModel):
    model_config = _STRICT

    board_id: str
    logic_v: float
    five_v_tolerant: bool
    pin_matrix: bool = Field(
        description="True if I2C/SPI/UART/I2S can be routed to most GPIOs (ESP32, RP2040)."
    )
    uart_count: int = Field(description="Hardware UARTs usable for peripherals (console excluded).")
    layout: BoardLayout
    power_rails: list[PowerRail]
    pins: list[BoardPin]
    forbidden_pins: list[str] = []
    notes: list[str] = []

    def pins_named(self, name: str) -> list[BoardPin]:
        return [p for p in self.pins if p.name == name]

    def pin(self, name: str) -> BoardPin | None:
        return next((p for p in self.pins if p.name == name), None)

    def rail(self, name: str) -> PowerRail | None:
        return next((r for r in self.power_rails if r.pin == name), None)

    def pins_with(self, cap: str) -> list[BoardPin]:
        return [p for p in self.pins if cap in p.caps]


# ---------------------------------------------------------------------------
# LLM tool outputs (spec §5.2, §5.3)
# ---------------------------------------------------------------------------

class Device(BaseModel):
    """One physical unit of a project made of separate units with no wire between them (a remote and the
    car it drives, an RF transmitter and its receiver, a sensor node and its gateway)."""
    id: str = Field(description="Short snake_case id, e.g. 'remote', 'car', 'tx', 'rx'.")
    name: str = Field("", description="Name in the user's language, e.g. 'Kumanda'.")
    purpose: str = ""


class BomComponent(BaseModel):
    instance_id: str
    id: str
    device: str = Field("", description="Multi-device plans: the id of the device this part is built into.")
    quantity: int = Field(default=1, ge=1)
    role: str = ""
    interface: str = ""
    why: str = ""
    value: str = Field("", description="Parametric parts only: the value of this unit, e.g. '47k', '10uF'.")
    # Filled in from the catalog by the pipeline, not by the model:
    name: str | None = None
    category: Category | None = None
    learned: bool = False            # found on the web by the part finder (Phase 16)
    verified: bool = False           # learned, and a person checked it against the datasheet
    source_url: str | None = None


class Alternative(BaseModel):
    replace_id: str
    with_id: str
    tradeoff: str = ""


class PartRequest(BaseModel):
    """A part the project needs that the catalog does not have: the part finder looks it up."""
    request_id: str
    what: str = Field(description="A specific, buyable part or module, e.g. 'BTS7960 43A H-bridge driver module'.")
    why: str = ""
    connects: list[str] = Field(default_factory=list, description="The wires it needs, e.g. ['VCC', 'GND', 'RPWM']. "
                                "Fewer than two: not an electrical part, not looked up.")


class Bom(BaseModel):
    project_summary: str = ""
    assumptions: list[str] = []
    clarifying_questions: list[str] = Field(default_factory=list, max_length=3)
    components: list[BomComponent]
    alternatives: list[Alternative] = []
    power_plan: str = ""
    missing_from_catalog: list[str] = []
    part_requests: list[PartRequest] = Field(default_factory=list, max_length=6)
    connectivity: list[Literal["wifi", "ble", "lora", "lte"]] = Field(
        default_factory=list, description="Wireless links the design uses (not in spec §5.2, see PLAN.md)."
    )
    devices: list[Device] = Field(default_factory=list, description="Two or more separate units; [] = one device.")


# ---------------------------------------------------------------------------
# Product spec (spec_writer node, Phase 10): what the device is, before any part is picked
# ---------------------------------------------------------------------------

Link = Literal["usb_serial", "usb_hid", "ble", "wifi", "lora", "lte"]
# mcu: a microcontroller board runs firmware. mcu_less: a plain circuit (timer, comparator, logic, switches).
Architecture = Literal["mcu", "mcu_less"]
PowerSource = Literal["usb", "adapter", "battery", "battery_solar"]
WIRELESS_LINKS = ("wifi", "ble", "lora", "lte")


class SpecAnswer(BaseModel):
    question: str
    answer: str = ""


class ProductSpec(BaseModel):
    product_type: str = ""
    summary: str = ""
    use: str = Field("", description="Who uses it, where and how.")
    environment: str = Field("", description="Indoor/outdoor, wet, moving, ...")
    inputs: list[str] = Field(default_factory=list, description="What it senses or what the user presses.")
    outputs: list[str] = Field(default_factory=list, description="What it drives, shows or sends.")
    link: list[Link] = Field(default_factory=list, description="How it talks to other devices; [] = standalone.")
    power: PowerSource = "usb"
    architecture: Architecture = Field("mcu", description="Chosen by the spec writer from the topology candidates.")
    topology: str = Field("", description="mcu_less: the id of the chosen topology record (catalog/topologies.json).")
    architecture_why: str = ""
    assumptions: list[str] = []
    clarifying_questions: list[str] = Field(default_factory=list, max_length=3)
    devices: list[Device] = Field(default_factory=list, description="Two or more separate units; [] = one device.")
    # Filled only by the user in the approval step, never by the model.
    answers: list[SpecAnswer] = []


class Feature(BaseModel):
    feature: str
    why: str = ""
    sources: list[str] = Field(default_factory=list, description="URLs from the web search results.")


class WebSource(BaseModel):
    title: str = ""
    url: str


class Research(BaseModel):
    """Researcher node output (Phase 11): features products of this kind have, with sources."""
    must_have: list[Feature] = []
    nice_to_have: list[Feature] = []
    sources: list[WebSource] = Field(default_factory=list, description="Search results the researcher saw.")
    skipped: str = Field("", description="Why no research ran: no_search_key, no_results, search_failed: ...")


class ReviewIssue(BaseModel):
    severity: Literal["major", "minor"]
    message: str
    instance_ids: list[str] = []


class FeatureCoverage(BaseModel):
    feature: str
    status: Literal["covered", "missing", "not_needed"]
    instance_ids: list[str] = []


class Review(BaseModel):
    """A reviewer node's verdict (Phase 12). `revise` sends the step back to its designer."""
    verdict: Literal["approve", "revise"] = "approve"
    summary: str = ""
    issues: list[ReviewIssue] = []
    coverage: list[FeatureCoverage] = Field(default_factory=list, description="BOM review: must-have features.")
    rounds: int = Field(0, description="How many times this reviewer sent the step back.")
    skipped: str = Field("", description="Why no review ran: offline, allocator, checks_failed, unusable, "
                         "nothing_to_wire.")

    @property
    def wants_changes(self) -> bool:
        """Only a `revise` verdict with at least one major issue sends the step back."""
        return self.verdict == "revise" and any(i.severity == "major" for i in self.issues)


def spec_constraints(constraints: Constraints, spec: ProductSpec | None) -> Constraints:
    """The form's constraints, with gaps filled from the spec (the form always wins)."""
    if spec is None:
        return constraints
    out = constraints.model_copy()
    if out.battery_powered is None:
        out.battery_powered = spec.power in ("battery", "battery_solar")
    wireless = [x for x in spec.link if x in WIRELESS_LINKS]
    if out.wireless is None and len(wireless) == 1:
        out.wireless = wireless[0]
    return out


class PinRef(BaseModel):
    instance_id: str
    pin: str

    def __str__(self) -> str:
        return f"{self.instance_id}.{self.pin}"


class Via(BaseModel):
    instance_id: str
    note: str = ""


class Connection(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    from_: PinRef = Field(alias="from")
    to: PinRef
    signal: str = ""
    via: list[Via] = []
    wire_color: str | None = None
    note: str | None = None


class Bus(BaseModel):
    type: str
    name: str = ""
    sda: str | None = None
    scl: str | None = None
    mosi: str | None = None
    miso: str | None = None
    sck: str | None = None
    members: list[str] = []
    pullups: str | None = None


class PowerConnection(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    from_: PinRef = Field(alias="from")
    to: PinRef
    note: str | None = None


class Wiring(BaseModel):
    connections: list[Connection] = []
    buses: list[Bus] = []
    power_connections: list[PowerConnection] = []
    firmware_pin_map: dict[str, str] = {}
    wiring_notes: list[str] = []
    safety_warnings: list[str] = []


# ---------------------------------------------------------------------------
# Validation & API responses
# ---------------------------------------------------------------------------

class ValidationIssue(BaseModel):
    level: Level
    code: str
    message: str
    instance_ids: list[str] = []
    pins: list[str] = Field(default_factory=list, description="'instance.pin' refs, for highlighting.")


class ValidationResult(BaseModel):
    errors: list[ValidationIssue] = []
    warnings: list[ValidationIssue] = []
    info: list[ValidationIssue] = []

    @classmethod
    def from_issues(cls, issues: list[ValidationIssue]) -> ValidationResult:
        return cls(
            errors=[i for i in issues if i.level == "error"],
            warnings=[i for i in issues if i.level == "warning"],
            info=[i for i in issues if i.level == "info"],
        )

    @property
    def ok(self) -> bool:
        return not self.errors


class StepMeta(BaseModel):
    model: str = ""
    repair_rounds: int = 0
    calls: int = 0              # model requests made by this step (first answer, repairs, review rounds)
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    latency_ms: int = 0
    # Error codes of the model's first answer, before any repair (NO_TOOL_CALL / SCHEMA for unusable
    # calls). Empty when the first answer passed. Used by the evals' first-try statistics.
    initial_error_codes: list[str] = []
    # Model routing. The token counts above are totals; strong_* is the part the strong model used.
    last_model: str = ""            # model of the latest request (progress events)
    strong_model: str = ""          # set when the strong model answered at least once
    strong_reason: str = ""         # "complex" (big wiring job) or "failed" (usual model ran out of repairs)
    strong_error: str = ""          # the strong model could not be used; the usual model answered instead
    strong_calls: int = 0
    strong_input_tokens: int = 0
    strong_output_tokens: int = 0
    strong_cache_read_tokens: int = 0
    strong_cache_write_tokens: int = 0


# fast: spec, BOM and wiring with their checks; detailed adds web research and the two LLM reviewers.
Depth = Literal["fast", "detailed"]


class PartLookup(BaseModel):
    """One part finder result (Phase 16)."""
    request: str
    status: Literal["found", "known", "failed", "skipped"]
    id: str = ""          # the catalog id (found: newly learned, known: already in the catalog)
    name: str = ""
    urls: list[str] = []
    reason: str = ""      # failed / skipped: why


class TopologyHit(BaseModel):
    """A topology record found for the request (app/topology.py)."""
    id: str
    title: str
    score: float = 0
    review_status: str = "draft"


class Meta(BaseModel):
    depth: Depth = "detailed"
    steps: dict[str, StepMeta] = {}
    total_latency_ms: int = 0
    est_cost_usd: float = 0.0


class Constraints(BaseModel):
    wireless: Literal["none", "wifi", "ble", "lora", "lte"] | None = None
    battery_powered: bool | None = None
    budget: PriceTier | None = None
    board: str | None = None


class RecommendRequest(BaseModel):
    description: str = Field(min_length=10, max_length=3000)
    constraints: Constraints = Constraints()
    depth: Depth = "detailed"


class PlanRequest(RecommendRequest):
    # Steps that pause for the user's approval before the graph goes on.
    approve: list[Literal["spec", "bom"]] = ["spec"]


class ResumeRequest(BaseModel):
    spec: ProductSpec | None = Field(None, description="Stage spec: the approved (possibly edited) spec; null keeps it.")
    bom: Bom | None = Field(None, description="Stage bom: the approved (possibly edited) BOM; null keeps it.")

    @model_validator(mode="after")
    def _size(self) -> ResumeRequest:
        if self.spec is not None and len(self.spec.model_dump_json()) > 8000:
            raise ValueError("The edited spec is too long (max 8000 characters).")
        if self.bom is not None and len(self.bom.components) > 60:
            raise ValueError("The edited BOM has too many parts (max 60).")
        return self


class RecommendResponse(BaseModel):
    spec: ProductSpec | None = None
    research: Research | None = None
    reviews: dict[str, Review] = Field(default_factory=dict, description="'bom' and 'wiring' reviewer verdicts.")
    bom: Bom
    wiring: Wiring
    validation: dict[str, ValidationResult]
    meta: Meta
    sourcing: list[PartLookup] = Field(default_factory=list, description="Parts looked up on the web (Phase 16).")
    topologies: list[TopologyHit] = Field(default_factory=list, description="Circuit topologies the spec writer "
                                          "was shown (the chosen one is spec.topology).")
    layout_hub: str | None = Field(None, description="Instance the diagram draws in the middle: the board, or "
                                   "for a circuit without one its main part (an IC, else the supply).")
