"""Automated tests for the streamlined 4-piece MAGSYS HGM09 Br measurement harness (geometry,
physics, multi-stop fitting, 90-deg transverse tilt estimation, JLC3DP factory M3*4*5 inserts,
and CAD outputs)."""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path

import numpy as np
import pytest

from br_harness import fit_br as fb
from br_harness import geometry as g

ROOT = Path(__file__).resolve().parent.parent


def test_four_piece_bom_and_insert_registry():
    assert g.PART_NAMES == ("br_base", "br_carriage", "br_z_shelf", "br_y_fence")
    inserts = g.factory_inserts()
    assert len(inserts) == 8
    codes = [i.code for i in inserts]
    assert codes == ["B1", "C1", "C2", "C3", "C4", "C5", "Z1", "Z2"]
    assert g.JLC_INSERT == "M3*4*5"
    assert g.INSERT_HOLE_D == pytest.approx(3.60)
    assert g.INSERT_HOLE_DEPTH == pytest.approx(7.00)
    assert g.INSERT_WALL >= 3.00
    assert g.INSERT_FLAT >= 14.00
    for ins in inserts:
        assert ins.part in g.PART_NAMES
        assert math.isclose(sum(v * v for v in ins.normal), 1.0, rel_tol=1e-9)

    # All 4 staggered T-rail stop-pin holes must be >= 10.0 mm apart center-to-center
    pts = [(hx, hy) for _, hx, hy in g.PIN_STOP_HOLES]
    for i in range(len(pts)):
        for j in range(i + 1, len(pts)):
            dist = math.hypot(pts[i][0] - pts[j][0], pts[i][1] - pts[j][1])
            assert dist >= 10.0 - 1e-9


def test_coaxial_bx_and_bz_hall_center_coincide():
    x_hall_bx = g.BX_DATUM_X - g.PROBE_MESS_TO_HALL
    assert x_hall_bx == pytest.approx(g.X_HALL_NOM, abs=1e-9)
    assert abs(x_hall_bx - g.X_PROBE) <= 0.051
    z_hall_bz = g.BZ_DATUM_Z - g.PROBE_MESS_TO_HALL
    assert abs(z_hall_bz - g.Z_AXIS) <= 0.051
    assert g.D0_NOM == pytest.approx(5.00, abs=1e-9)


def test_cuboid_3d_field_matches_on_axis_formula_and_dipole_far_field():
    for m in g.CATALOG_MAGNETS[:5]:
        for d in (4.0, 11.0, 22.0):
            b3 = fb.cuboid_field_3d((d, 0.0, 0.0), m.tx, m.ly, m.hz, (m.br_nom_t, 0.0, 0.0))
            bx_ax = m.br_nom_t * float(fb.axial_geom_factor(d, m.tx, m.ly, m.hz))
            assert b3[0] == pytest.approx(bx_ax, rel=1e-11)
            assert abs(b3[1]) < 1e-14 and abs(b3[2]) < 1e-14

    tx, ly, hz, br = 12.7, 12.7, 12.7, 1.10
    r = 500.0
    d = r - tx / 2.0
    bx_exact = fb.cuboid_field_3d((d, 0.0, 0.0), tx, ly, hz, (br, 0.0, 0.0))[0]
    bx_dipole = br * (tx * ly * hz) / (2.0 * math.pi * (r ** 3))
    assert bx_exact == pytest.approx(bx_dipole, rel=5e-4)

    pts_1d, wts_1d = np.polynomial.legendre.leggauss(16)
    xs = -0.5 * tx + 0.5 * tx * pts_1d
    ys = 0.5 * ly * pts_1d
    zs = 0.5 * hz * pts_1d
    wx = 0.5 * tx * wts_1d
    wy = 0.5 * ly * wts_1d
    wz = 0.5 * hz * wts_1d
    X, Y, Z = np.meshgrid(xs, ys, zs, indexing="ij")
    W = wx[:, None, None] * wy[None, :, None] * wz[None, None, :]
    obs = np.array([9.5, 3.2, -2.4])
    m_vec = np.array([1.12, -0.24, 0.31])
    rx, ry, rz = obs[0] - X, obs[1] - Y, obs[2] - Z
    rmag = np.sqrt(rx * rx + ry * ry + rz * rz)
    mdotr = m_vec[0] * rx + m_vec[1] * ry + m_vec[2] * rz
    b_quad = np.array([
        np.sum(W * (3.0 * mdotr * rx / (rmag ** 5) - m_vec[0] / (rmag ** 3))),
        np.sum(W * (3.0 * mdotr * ry / (rmag ** 5) - m_vec[1] / (rmag ** 3))),
        np.sum(W * (3.0 * mdotr * rz / (rmag ** 5) - m_vec[2] / (rmag ** 3))),
    ]) / (4.0 * math.pi)
    b_exact = fb.cuboid_field_3d(obs, tx, ly, hz, tuple(m_vec))
    np.testing.assert_allclose(b_exact, b_quad, rtol=1e-7, atol=1e-9)


def test_s6_stop_places_all_nmr_and_esr_magnets_in_100mt_hgm09_range():
    """Verify that pinned stop S = 6 mm puts every NMR and ESR piece inside Range 2 (10..100 mT)."""
    for m in g.CATALOG_MAGNETS[:6]:
        bx_mt = m.br_nom_t * 1e3 * float(fb.axial_geom_factor(6.0 + g.D0_NOM, m.tx, m.ly, m.hz))
        assert 15.0 < bx_mt < 95.0, f"{m.name}: {bx_mt:.2f} mT outside 100 mT sweet spot"


def test_multi_spacer_fit_recovers_br_and_sensor_offset_with_noise():
    rng = np.random.default_rng(42)
    stops = np.array((0.0,) + g.SPACERS_MM)
    true_br = 1.3620
    true_d0 = 5.135
    m = g.CATALOG_MAGNETS[1]

    clean_mt = true_br * 1e3 * fb.axial_geom_factor(stops + true_d0, m.tx, m.ly, m.hz)
    noisy_mt = clean_mt + rng.normal(0.0, 0.015, size=len(stops))
    fit = fb.fit_multi_spacer_br(stops, noisy_mt, m.tx, m.ly, m.hz)

    assert fit.br_t == pytest.approx(true_br, rel=3e-3)
    assert fit.d0_mm == pytest.approx(true_d0, abs=0.04)
    assert fit.rms_residual_ut < 40.0

    br_single = fb.single_spacer_br(float(clean_mt[1]), 6.0, fit.d0_mm, m.tx, m.ly, m.hz)
    assert br_single == pytest.approx(true_br, rel=3e-3)


def test_transverse_tilt_180_flip_cancels_probe_roll_and_recovers_angle():
    m = g.CATALOG_MAGNETS[3]
    br = 1.10
    true_tilt_deg = 1.75
    s_mm, d0_mm = 6.0, 5.00
    mx = br * math.cos(math.radians(true_tilt_deg))
    mz = br * math.sin(math.radians(true_tilt_deg))

    b_pos = fb.cuboid_field_3d((s_mm + d0_mm, 0.0, 0.0), m.tx, m.ly, m.hz, (mx, 0.0, +mz)) * 1e3
    b_neg = fb.cuboid_field_3d((s_mm + d0_mm, 0.0, 0.0), m.tx, m.ly, m.hz, (mx, 0.0, -mz)) * 1e3
    spurious = math.sin(math.radians(0.8)) * float(b_pos[0])
    est_deg = fb.estimate_magnetization_tilt_deg(
        float(b_pos[2]) + spurious, float(b_neg[2]) + spurious,
        br, s_mm, d0_mm, m.tx, m.ly, m.hz,
    )
    assert est_deg == pytest.approx(true_tilt_deg, abs=0.02)


def test_exported_cad_and_boolean_fit_report_pass():
    fit_json = ROOT / "results" / "br_harness_fit.json"
    assert fit_json.exists(), "Run br_harness/check_harness.py first"
    data = json.loads(fit_json.read_text(encoding="utf-8"))
    assert data["failed"] == 0, [c for c in data["checks"] if not c["ok"]]
    assert len(data["checks"]) >= 80

    assert sum("Stop pin Ø3.0x20" in c["check"] for c in data["checks"]) == 4    # the ordered pin's length

    out_dir = ROOT / "br_harness" / "out"
    assert (out_dir / "br_harness_assembly.step").exists()
    stls = sorted(p.stem for p in out_dir.glob("*.stl"))
    assert stls == sorted(g.PART_NAMES)


def test_every_printed_part_has_passed_the_wall_check():
    """Run br_harness/check_walls.py after building a part."""
    record = json.loads((ROOT / "results" / "br_harness_walls.json").read_text(encoding="utf-8"))
    assert sorted(record) == sorted(f"br_harness/out/{n}.stl" for n in g.PART_NAMES)
    for name, r in record.items():
        assert r["sha256"] == hashlib.sha256((ROOT / name).read_bytes()).hexdigest(), f"{name} changed since its scan"
        assert r["limit_mm"] >= 0.9 and r["thin_spots"] == []


class FakeHGM09:
    """Answers as the real gaussmeter did on 2026-12-27."""

    def __init__(self):
        self.sent, self.range, self.reply = [], "3", b""
        self.pending = []           # a range change shows only at the third question, as on the instrument
        self.now = self.mode_at = 0.0

    def sleep(self, s):
        self.now += s

    def write(self, data):
        cmd = data.decode("ascii")
        assert cmd.endswith("\r\n")
        self.sent.append(cmd.strip())
        if cmd.startswith(":MODE "):                    # goes back to the largest range 0.35 s later
            self.mode_at = self.now + 0.35
        if self.mode_at and self.now >= self.mode_at:
            self.range, self.pending, self.mode_at = "3", [], 0.0
        if cmd.startswith(":RANG:SET "):
            self.pending = [self.range, self.range, cmd.split()[1]]
        if cmd.startswith(":RANG?") and self.pending:
            self.range = self.pending.pop(0)
        self.reply = {"*IDN?": b"MAGSYS-MAGNET-SYSTEME,HGM09,0,150310,VI\r\n", ":RANG?": self.range.encode() + b"\r\n",
                      ":MEAS?": b"4.931000e-02\r\n"}.get(cmd.strip(), b"")

    def readline(self):
        return self.reply


def test_usb_range_holds(monkeypatch):
    """The instrument numbers its ranges 0 to 3, and :MODE undoes a range set too soon after it."""
    m = fb.HGM09SerialClient.__new__(fb.HGM09SerialClient)
    m._ser = FakeHGM09()
    monkeypatch.setattr(fb.time, "sleep", m._ser.sleep)
    assert m.configure_dc_tesla(100).startswith("MAGSYS")
    m._ser.sleep(1)
    assert m.query(":RANG?") == "1"                     # still there after the mode change has finished
    m.zero_null()
    assert m.read_mt() == pytest.approx(49.31)
    others = [c for c in m._ser.sent if c not in (":RANG?", ":MEAS?")]
    assert others == ["*IDN?", ":MODE DC", ":UNIT TESL", ":RANG:SET 1", ":NULL"]
    with pytest.raises(ValueError):
        m.configure_dc_tesla(2)
    m._ser.write = lambda data: setattr(m._ser, "reply", b"3\r\n")      # an instrument that stays on its range
    with pytest.raises(RuntimeError):
        m.configure_dc_tesla(100)
