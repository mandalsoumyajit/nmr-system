"""Single source of truth for the streamlined 4-piece MAGSYS HGM09 transverse-probe Br harness.

Printed parts (all JLC3DP MJF PA12-HP, 4 pieces total, zero loose gauges):
1. ``br_base``      — Monolithic T-rail base (pinned stops at S = 0, 6, 10, 16, 25 mm),
                      zero-spacer anvil, integral cruciform (0 deg BX / 90 deg BZ) blade slot,
                      and pentagonal V-bottomed Ø11 mm probe tunnel (1 x M3*4*5 insert: B1).
2. ``br_carriage``  — Sliding magnet carriage with 1.55 mm front pole-face datum wall (Ø4 mm
                      center bore), integral rear pusher wall, side clamp, and rail lock
                      (5 x M3*4*5 inserts: C1..C5).
3. ``br_z_shelf``   — Height-adjustable vertical magnet platform (2 x blind M3*4*5 inserts: Z1, Z2).
4. ``br_y_fence``   — Top-locking +Y lateral batch reference fence (0 inserts).

Coordinate frame (global assembly):
* ``X``: measurement axis. ``X = 0`` is ``br_base``'s front anvil face (+X side).
  Probe sits at ``X < 0``; magnet carriage sits at ``X >= S``.
* ``Y``: probe insertion axis (+Y -> -Y). ``Y = 0`` is the symmetry plane.
* ``Z``: vertical height above the benchtop (``Z = 0`` is ``br_base`` bottom).
  ``Z_AXIS = 48.0 mm`` is the magnetic / optical measurement centerline.
"""

from __future__ import annotations

from dataclasses import dataclass

# ---------------------------------------------------------------------------
# JLC3DP MJF PA12-HP & Factory Brass Insert (M3*4*5) Design Rules
# ---------------------------------------------------------------------------
MATERIAL = "PA12-HP (MJF Nylon 12; JLC3DP surface finish: Sandblasting, or Dyeing)"
PART_NAMES = ("br_base", "br_carriage", "br_z_shelf", "br_y_fence")
JLC_BED = (370.0, 276.0, 360.0)     # mm: JLC3DP MJF PA12-HP build envelope
MIN_WALL = 0.80                      # mm: JLC3DP minimum wall, stroke, and gap width
ENGRAVE_DEPTH = 1.00                 # mm: surface engraving depth

JLC_INSERT = "M3*4*5"                # C36000 brass, M3 thread, 4.0 mm OD x 5.0 mm length
INSERT_HOLE_D = 3.60                 # mm: JLC3DP entry bore diameter for M3*4*5
INSERT_HOLE_DEPTH = 7.00             # mm: JLC3DP required bore depth for M3*4*5
INSERT_CLEAR_D = 3.40                # mm: M3 screw clearance continuation bore
INSERT_WALL = 3.00                   # mm: minimum solid boss wall around 3.6 mm bore
INSERT_FLAT = 14.00                  # mm: 14 x 14 mm unengraved coplanar press flat
M5_BENCH_SLOT_W = 5.50               # mm: M5 / 1/4-20 breadboard mounting slot width

# ---------------------------------------------------------------------------
# MAGSYS HGM09 Transversal Standard Probe (40.10.0010, drawing 2026-10)
# ---------------------------------------------------------------------------
PROBE_PART_NO = "40.10.0010"
PROBE_HANDLE_D = 11.00               # mm: aluminum handle diameter
PROBE_HANDLE_L = 100.00              # mm: rigid handle length
PROBE_BLADE_L = 50.00                # mm: isolated FR-4 carrier free length
PROBE_BLADE_W = 3.80                 # mm: +-0.10 mm carrier width
PROBE_BLADE_T = 1.30                 # mm: +-0.10 mm carrier thickness
PROBE_HALL_D = 0.30                  # mm: active Hall element diameter
PROBE_TIP_TO_HALL = 2.40             # mm: +-0.20 mm from blade tip to Hall center
PROBE_MESS_TO_HALL = 0.60            # mm: +-0.10 mm from unmarked Messseite to Hall center

Z_AXIS = 48.00                       # mm: magnetic measurement axis height above Z = 0
X_PROBE = -3.50                      # mm: coaxial probe handle X

Y_BLADE_TIP = -PROBE_TIP_TO_HALL                     # -2.40 mm
Y_HANDLE_START = Y_BLADE_TIP + PROBE_BLADE_L         # +47.60 mm
Y_HANDLE_END = Y_HANDLE_START + PROBE_HANDLE_L       # +147.60 mm

# Concentric 1.30 mm blade on Ø11.00 mm handle at (-3.50, 48.00):
BX_DATUM_X = X_PROBE + PROBE_BLADE_T / 2.0           # -2.85 mm (nominal Messseite in 0 deg BX)
X_HALL_NOM = BX_DATUM_X - PROBE_MESS_TO_HALL         # -3.45 mm
BZ_DATUM_Z = Z_AXIS + PROBE_BLADE_T / 2.0            # +48.65 mm (nominal Messseite in 90 deg BZ)
Z_HALL_BZ = BZ_DATUM_Z - PROBE_MESS_TO_HALL          # +48.05 mm

# ---------------------------------------------------------------------------
# Piece 1: Monolithic Fixed Base, Cruciform Tower & Probe Tunnel (br_base)
# ---------------------------------------------------------------------------
BASE_T = 8.00                        # mm: base plate thickness Z in [0, 8]
TOWER_X0 = -20.00                    # mm: rear (-X) face of tower & probe tunnel
TOWER_ANVIL_X = 0.00                 # mm: front (+X) zero-spacer carriage anvil
RAIL_X1 = 108.00                     # mm: rear (+X) end of T-rail (supports carriage at S=25!)
RAIL_BED_HALF_Y = 42.00              # mm: Y in [-42, +42] (84 mm wide)

# Stepped 90-deg T-rail (zero acute edges)
RAIL_NECK_Z0 = BASE_T                # 8.00 mm
RAIL_NECK_Z1 = 13.00                 # 5.00 mm tall neck
RAIL_HEAD_Z1 = 18.00                 # 5.00 mm tall T-head (ways at Z = 18.00 mm)
RAIL_NECK_HALF_Y = 11.00             # 22.00 mm neck width
RAIL_HEAD_HALF_Y = 16.00             # 32.00 mm T-head width

# Integral Cruciform (+-shaped) Blade Guide Tower: X in [-20, 0], Y in [-24, +38], Z in [0, 58]
TOWER_Y0 = -24.00
TOWER_Y1 = 38.00
TOWER_TOP_Z = 58.00

# Cruciform slot clearances around (-3.50, 48.00), stopping at molded tip wall Y = -2.40 mm:
# Vertical 0-deg BX arm: X in [-4.30, -2.70] (1.60 mm), Z in [45.95, 50.05] (4.10 mm)
# Horizontal 90-deg BZ arm: X in [-5.55, -1.45] (4.10 mm), Z in [47.20, 48.80] (1.60 mm)
# Notice: front shield wall is 1.45 mm; all four +-corner steps are >= 1.25 mm (90-deg corners)!
CRUC_V_X = (-4.30, -2.70)
CRUC_V_Z = (45.95, 50.05)
CRUC_H_X = (-5.55, -1.45)
CRUC_H_Z = (47.20, 48.80)
SHIELD_WALL_T = -CRUC_H_X[1]         # 1.45 mm continuous shield wall to X = 0.00

# Integral Pentagonal V-Bottomed Probe Handle Tunnel: X in [-20, +13], Y in [+56, +110], Z in [0, 62]
TUNNEL_X0 = TOWER_X0                 # -20.00 mm
TUNNEL_X1 = 13.00                    # +13.00 mm (33 mm wide, centered on X_PROBE = -3.50!)
TUNNEL_Y0 = 56.00                    # 9.0 mm Y clearance past carriage Y_max = +47.0!
TUNNEL_Y1 = 110.00                   # 54.0 mm tunnel support length
TUNNEL_TOP_Z = 62.50                 # 8.75 mm solid roof above tunnel ceiling (53.75 mm)
TUNNEL_HALF_W = 5.75                 # 11.50 mm width (0.25 mm/side slip clear on Ø11.0 handle)
TUNNEL_CEIL_Z = Z_AXIS + 5.75        # 53.75 mm
TUNNEL_FLAT_W = 3.00                 # mm: flat bottom relief at V-apex
B1_XY = (X_PROBE, 83.00)             # M3*4*5 probe clamp insert on Z = 62.50 roof

# Pinned Stop Holes in T-Rail for S in {6, 10, 16, 25} mm (Ø3.00 x 20 mm stop pin):
# Center placed at X = S - 1.50 mm so the +X side of a Ø3.00 mm pin stops carriage at X = S!
# Staggered at Y = +-7.00 mm so all holes are >= 10 mm apart (zero thin walls!).
SPACERS_MM = (6.0, 10.0, 16.0, 25.0)
PIN_STOP_D = 3.15                    # mm: slip fit for a Ø3 pin
PIN_STOP_SHANK_R = 1.50              # mm: nominal pin radius
PIN_STOP_L = 20.00                   # mm: 10 mm in the rail, 10 mm standing above it
PIN_STOP_HOLES: tuple[tuple[float, float, float], ...] = (
    (6.0,  6.0 - PIN_STOP_SHANK_R, -7.00),   # S =  6 mm -> hole at ( 4.50, -7.00)
    (10.0, 10.0 - PIN_STOP_SHANK_R, +7.00),  # S = 10 mm -> hole at ( 8.50, +7.00)
    (16.0, 16.0 - PIN_STOP_SHANK_R, -7.00),  # S = 16 mm -> hole at (14.50, -7.00)
    (25.0, 25.0 - PIN_STOP_SHANK_R, +7.00),  # S = 25 mm -> hole at (23.50, +7.00)
)

# ---------------------------------------------------------------------------
# Piece 2: Monolithic Sliding Magnet Carriage (br_carriage)
# ---------------------------------------------------------------------------
CARR_LEN_X = 70.00                   # mm: X in [0.0, 70.0] (53.5 mm open top bay!)
CARR_FRONT_WALL_T = 1.55             # mm: X in [0.00, 1.55] front pole-face datum wall
CARR_REAR_WALL_T = 11.00             # mm: X in [59.00, 70.00] integral rear pusher wall
CARR_REAR_X0 = CARR_LEN_X - CARR_REAR_WALL_T   # 59.00 mm (clears Tx up to 56 mm!)
WINDOW_D = 4.00                      # mm: optical sighting bore at (Y=0, Z=48)

D0_NOM = CARR_FRONT_WALL_T - X_HALL_NOM        # 5.00 mm nominal Hall stand-off at S = 0

RAIL_SLIDE_CLEAR = 0.15              # mm
CARR_CLAW_Z0 = RAIL_NECK_Z0 + 0.20   # 8.20 mm
CARR_FLOOR_Z0 = RAIL_HEAD_Z1 + RAIL_SLIDE_CLEAR  # 18.15 mm
CARR_FLOOR_Z1 = 25.00                # mm: 6.85 mm solid deck
CARR_CLAW_OUTER_Y = 21.00            # mm

CARR_BAY_HALF_Y = 32.00              # mm: interior magnet bay Y in [-32.0, +32.0] (64 mm)
CARR_OUTER_Y_NEG = -47.00            # mm: 15.0 mm thick -Y cheek
CARR_OUTER_Y_POS = 47.00             # mm: 15.0 mm thick +Y cheek
CARR_TOP_Z = 66.00                   # mm: global top deck of carriage
CARR_BRIDGE_Z0 = 61.30               # mm: top front stiffener bar Z in [61.3, 66.0]
CARR_BRIDGE_X1 = 5.50                # mm: X in [0.0, 5.5]

# Carriage Factory Inserts (C1..C5)
C1_XZ = (11.00, 16.00)               # on Y = -47.00 (-Y normal): T-rail axial gib lock
C2_XZ = (25.00, 48.00)               # on Y = -47.00 (-Y normal): -Y lateral magnet snug screw
C3_XY = (16.00, 39.50)               # on Z = 66.00 (+Z normal): +Y fence lock screw 1
C4_XY = (42.00, 39.50)               # on Z = 66.00 (+Z normal): +Y fence lock screw 2
C5_YZ = (0.00, Z_AXIS)               # on X = 70.00 (+X normal): central rear axial pusher screw

# ---------------------------------------------------------------------------
# Piece 3: Adjustable Z-Shelf (br_z_shelf) — local Z in [0, 8.50]
# ---------------------------------------------------------------------------
ZSHELF_X0 = 1.80                     # mm: clears front wall X = 1.55
ZSHELF_X1 = 58.60                    # mm: 56.8 mm long (clears rear wall X = 59.00)
ZSHELF_HALF_Y = 31.80                # mm: 63.6 mm wide
ZSHELF_T = 8.50                      # mm: 7.0 mm blind M3*4*5 leaves 1.50 mm unbroken top!
ZSHELF_SCREW_X = 35.00               # mm: well clear of C1 block X <= 22.0
ZSHELF_SCREW_Y = 24.80               # mm: 14x14 flat [17.8, 31.8] inside +-31.8

# ---------------------------------------------------------------------------
# Piece 4: Sliding +Y Batch Reference Fence (br_y_fence)
# ---------------------------------------------------------------------------
FENCE_X0 = 5.80                      # mm: clears front bridge X = 5.50
FENCE_X1 = 52.00                     # mm: 46.2 mm long reference face (covers C3=16, C4=42)
FENCE_Z0 = 45.20                     # mm: clears Z-shelf for all Hz >= 5.8 mm (6.35..26 mm!)
FENCE_ARM_Z1 = 71.50                 # mm: 5.5 mm thick top slide plate (Z in [66.0, 71.5])
FENCE_PLATE_T = 6.00                 # mm: Y thickness of vertical fence plate

# Supported Magnet Envelope & NMR / ESR Magnet Catalog
MAGNET_MIN = (4.0, 5.0, 6.0)         # (Tx_min, Ly_min, Hz_min) mm
MAGNET_MAX = (55.0, 60.0, 26.0)      # (Tx_max, Ly_max, Hz_max) mm


@dataclass(frozen=True)
class MagnetSpec:
    name: str
    tx: float
    ly: float
    hz: float
    br_nom_t: float
    system: str


CATALOG_MAGNETS: tuple[MagnetSpec, ...] = (
    MagnetSpec("NMR_Rev3_BX044_N52", 6.35, 25.40, 6.35, 1.48, "NMR Rev 3"),
    MagnetSpec("NMR_Rev4_NB051_N45_side", 6.35, 50.80, 6.35, 1.35, "NMR Rev 4 / ESR 4-bar"),
    MagnetSpec("NMR_Rev4_NB051_N45_endon", 50.80, 6.35, 6.35, 1.35, "NMR Rev 4 axial check"),
    MagnetSpec("ESR_M12CU_SmCo30_cube", 12.70, 12.70, 12.70, 1.10, "ESR Hybrid Cube"),
    MagnetSpec("ESR_SmCo26_12x12x50", 12.00, 50.00, 12.00, 1.05, "ESR SmCo Block"),
    MagnetSpec("ESR_M11414_SmCo30_bar", 25.40, 6.35, 6.35, 1.10, "ESR Axial Bar"),
    MagnetSpec("Envelope_Max_60x26x55", 55.00, 60.00, 26.00, 1.20, "Max Capacity"),
)


@dataclass(frozen=True)
class InsertSpec:
    part: str
    code: str
    role: str
    center: tuple[float, float, float]
    normal: tuple[float, float, float]
    thru_depth: float
    face_desc: str


def factory_inserts() -> list[InsertSpec]:
    """Every JLC3DP factory-installed M3*4*5 brass insert (8 total across 3 parts)."""
    return [
        # --- Piece 1: br_base (1 vertical insert on probe tunnel roof) ---
        InsertSpec(
            part="br_base", code="B1", role="probe handle V-tunnel clamp screw",
            center=(B1_XY[0], B1_XY[1], TUNNEL_TOP_Z), normal=(0.0, 0.0, 1.0),
            thru_depth=TUNNEL_TOP_Z - TUNNEL_CEIL_Z + 1.0,
            face_desc=f"probe tunnel top flat (Z = {TUNNEL_TOP_Z:.1f} mm)",
        ),
        # --- Piece 2: br_carriage (5 inserts: 2 on -Y, 2 on +Z, 1 on +X rear wall) ---
        InsertSpec(
            part="br_carriage", code="C1", role="T-rail axial gib lock screw",
            center=(C1_XZ[0], CARR_OUTER_Y_NEG, C1_XZ[1]), normal=(0.0, -1.0, 0.0),
            thru_depth=abs(CARR_OUTER_Y_NEG) - RAIL_NECK_HALF_Y + 1.0,
            face_desc="-Y exterior wall (Y = -47.0 mm)",
        ),
        InsertSpec(
            part="br_carriage", code="C2", role="-Y lateral magnet snug screw",
            center=(C2_XZ[0], CARR_OUTER_Y_NEG, C2_XZ[1]), normal=(0.0, -1.0, 0.0),
            thru_depth=abs(CARR_OUTER_Y_NEG) - CARR_BAY_HALF_Y + 1.0,
            face_desc="-Y exterior wall (Y = -47.0 mm)",
        ),
        InsertSpec(
            part="br_carriage", code="C3", role="+Y batch fence lock screw 1",
            center=(C3_XY[0], C3_XY[1], CARR_TOP_Z), normal=(0.0, 0.0, 1.0),
            thru_depth=14.0, face_desc=f"+Y top deck (Z = {CARR_TOP_Z:.1f} mm)",
        ),
        InsertSpec(
            part="br_carriage", code="C4", role="+Y batch fence lock screw 2",
            center=(C4_XY[0], C4_XY[1], CARR_TOP_Z), normal=(0.0, 0.0, 1.0),
            thru_depth=14.0, face_desc=f"+Y top deck (Z = {CARR_TOP_Z:.1f} mm)",
        ),
        InsertSpec(
            part="br_carriage", code="C5", role="rear axial magnet pusher screw",
            center=(CARR_LEN_X, C5_YZ[0], C5_YZ[1]), normal=(1.0, 0.0, 0.0),
            thru_depth=CARR_REAR_WALL_T + 1.0,
            face_desc=f"+X rear wall (X = {CARR_LEN_X:.1f} mm)",
        ),
        # --- Piece 3: br_z_shelf (2 blind inserts on flat Z = 0 underside) ---
        InsertSpec(
            part="br_z_shelf", code="Z1", role="Z-shelf height lock screw (-Y)",
            center=(ZSHELF_SCREW_X, -ZSHELF_SCREW_Y, 0.0), normal=(0.0, 0.0, -1.0),
            thru_depth=0.0, face_desc="underside flat (Z = 0.0 mm)",
        ),
        InsertSpec(
            part="br_z_shelf", code="Z2", role="Z-shelf height lock screw (+Y)",
            center=(ZSHELF_SCREW_X, +ZSHELF_SCREW_Y, 0.0), normal=(0.0, 0.0, -1.0),
            thru_depth=0.0, face_desc="underside flat (Z = 0.0 mm)",
        ),
    ]
