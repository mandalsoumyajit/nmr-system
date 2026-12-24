"""The web page's program, on the simulated instrument: every experiment end to end, stopping, limits, one owner, the
server's refusals, and the past runs."""

import http.client
import json
import pathlib
import threading
import time

import numpy as np
import pytest

from nmr_ad3 import cpmg
from webui import analysis, runs, server, tuning
from webui.experiments import EXPERIMENTS
from webui.instrument import Instrument
from webui.session import EXPERIMENTS as ALL
from webui.session import Refused, Session
from webui.simulator import Sample, SimDWF

ROOT = pathlib.Path(__file__).resolve().parents[1]
BRINGUP = ROOT / "measurements" / "v1_bringup"

# smaller than the defaults, to be quick
SMALL = {
    "cpmg": dict(n_echoes=200, n_scans=8),
    "freq": dict(from_mhz=17.36, to_mhz=17.56, step_khz=40, n_scans=2, n_echoes=60),
    "nutation": dict(from_us=3, to_us=6, step_us=1, n_scans=2),
    "t1": dict(passes=2, n_echoes=200),
    "gradient": dict(passes=2, n_echoes=300),
}


@pytest.fixture
def session(tmp_path):
    s = Session(Instrument(speed=0, sim=SimDWF(seed=3)), runs.Library(tmp_path / "runs"))
    yield s
    assert s.close()


def finish(s, key, raw=None, **kw):
    s.start(key, SMALL[key] if raw is None else raw, **kw)
    assert s.instrument.join(120)
    return s.run


def until(what, timeout=30.0):
    end = time.monotonic() + timeout
    while not what():
        assert time.monotonic() < end, "timed out"
        time.sleep(0.01)


def main_number(r):
    return next(float(n["text"].split()[0]) for n in r["numbers"] if n["main"])


@pytest.mark.parametrize("key, lo, hi", [("cpmg", 100, 2000), ("freq", 17.36, 17.56), ("nutation", 4, 6), ("t1", 2.0, 2.8), ("gradient", 1.7, 2.7)])
def test_each_experiment_end_to_end(session, key, lo, hi):
    r = finish(session, key, name="my run!", note="tap water")
    assert r["state"] == "done", r["message"]
    assert lo <= main_number(r) <= hi, r["numbers"]
    assert r["scans_done"] >= r["scans"] > 0
    assert session.instrument.describe()["safe"] is True and session.instrument.status["state"] == "closed"
    assert r["simulated"] and r["id"].startswith("simulated/")
    v = session.library.view(r["id"])
    assert v["simulated"] is True and v["status"] == "done" and v["note"] == "tap water" and v["name"] == "my_run"
    assert v["plots"] == r["plots"] and any(f.endswith(".npz") for f in v["files"])
    json.dumps(v, allow_nan=False)


def test_nutation_by_voltage_and_saturation_recovery(session):
    r = finish(session, "nutation", dict(mode="amplitude", from_v=1.4, to_v=3.8, step_v=0.8, n_scans=2))
    assert r["state"] == "done", r["message"]
    r = finish(session, "t1", dict(kind="saturation", passes=1, n_echoes=200))
    assert r["state"] == "done" and 1.8 < main_number(r) < 3.2, r


def test_saved_files_have_all_that_the_bringup_files_have(session):
    r = finish(session, "gradient")
    new = np.load(next(session.library.get(r["id"]).folder.glob("*.npz")))
    old = np.load(next(BRINGUP.glob("*_gradient/grad1.npz")))
    assert set(old.files) <= set(new.files)


def test_ctrl_c_during_a_run_leaves_the_safe_state(tmp_path, monkeypatch):
    from webui import __main__ as program
    kept = []

    def serve(self):
        kept.append(self.session)
        self.session.start("cpmg", {})
        until(lambda: self.session.instrument.status.get("state") == "open")
        raise KeyboardInterrupt

    monkeypatch.setattr(server.Server, "serve_forever", serve)
    assert program.main(["--no-browser", "--port", "0", "--data", str(tmp_path)]) == 0
    i = kept[0].instrument
    assert not i.busy and i.status["safe"] is True and i.status["state"] == "closed" and kept[0].run["state"] == "stopped"


def test_runs_are_never_overwritten(session):
    a, b = (finish(session, "cpmg", name="same")["id"] for _ in range(2))
    assert a != b and session.library.get(a) and session.library.get(b)


def test_stop_between_scans_leaves_the_safe_state_and_keeps_the_data(session):
    session.instrument.speed = 5
    session.start("cpmg", dict(n_echoes=100, cycle="pap", n_scans=40))
    until(lambda: session.run.get("scans_done", 0) >= 3)
    session.instrument.stop()
    t = time.monotonic()
    assert session.instrument.join(10) and time.monotonic() - t < 3
    r = session.run
    assert r["state"] == "stopped" and session.instrument.status["safe"] is True and session.instrument.status["state"] == "closed"
    assert r["files"] and session.library.view(r["id"])["status"] == "stopped"
    assert finish(session, "cpmg")["state"] == "done"            # and the next run works


def test_stop_inside_a_t1_delay(session):
    session.instrument.speed = 1
    session.start("t1", dict(passes=1, n_echoes=100))
    until(lambda: session.instrument.status.get("state") == "open")
    session.instrument.speed = 0                                 # past the first wait ...
    time.sleep(0.3)
    session.instrument.stop()
    assert session.instrument.join(10)
    assert session.run["state"] in ("stopped", "done") and session.instrument.status["safe"] is True


def test_an_error_in_a_run_ends_in_the_safe_state(session, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("the cable fell out")
    monkeypatch.setattr(cpmg, "run_cpmg", boom)
    r = finish(session, "cpmg")
    assert r["state"] == "failed" and "cable" in r["message"] and session.instrument.status["safe"] is True


@pytest.mark.parametrize("key, raw, word", [
    ("cpmg", dict(recovery_s=0.05), "Wait between scans"),
    ("cpmg", dict(recovery_s=0.3), "heating"),                   # over 2 % of the whole time
    ("t1", dict(recovery_s=0.3, n_echoes=4095), "heating"),
    ("cpmg", dict(w1_v=4.5), "voltage"),
    ("cpmg", dict(t90_us=10, t180_us=20), ""),                   # over the 10 % transmit limit
    ("cpmg", dict(n_scans=7), ""),
    ("cpmg", dict(n_echoes="many"), "Echoes"),
    ("cpmg", dict(f_mhz=float("nan")), "Frequency"),
    ("nutation", dict(to_us=12), ""),
    ("freq", dict(step_khz=0), "Step"),
])
def test_what_is_not_allowed_never_starts(session, key, raw, word):
    c = session.check(key, raw)
    assert c["problems"] and word in " ".join(c["problems"])
    with pytest.raises(Refused):
        session.start(key, raw)
    assert not session.instrument.busy and session.run["state"] == "none"


def test_a_sample_with_a_short_t1_needs_no_long_wait(tmp_path):
    s = Session(Instrument(speed=0, sim=SimDWF(Sample(t1_s=0.17, t2_s=0.12), seed=5)), runs.Library(tmp_path))
    c, slow = s.check("t1", dict(recovery_s=1)), s.check("t1", {})
    assert not c["problems"] and any("Tap water" in w for w in c["warnings"]) and c["seconds"] < slow["seconds"] - 150
    assert not any("Tap water" in w for w in slow["warnings"])
    assert abs(main_number(finish(s, "t1", dict(recovery_s=1))) - 0.17) < 0.01
    short, long = (finish(s, "cpmg", dict(recovery_s=w, n_echoes=400)) for w in (1, 5))
    assert abs(value(short, "First echo") / value(long, "First echo") - 1) < 0.15


def test_every_default_is_allowed():
    for e in EXPERIMENTS.values():
        assert not e.plan({})[1].problems, e.key


def test_the_transmit_limit_is_not_a_setting():
    for e in EXPERIMENTS.values():
        values, plan = e.plan(dict(max_tx_duty=0.5))
        assert "max_tx_duty" not in values and not any("duty" in f["key"] for f in e.describe()["fields"])
        assert not plan.problems and plan.steps                  # the defaults are allowed
        assert all(s[1].max_tx_duty <= 0.1 and s[1].repetition_s >= 5 for s in plan.steps)


def test_one_run_at_a_time(session):
    session.instrument.speed = 1
    session.start("cpmg", SMALL["cpmg"])
    with pytest.raises(Refused, match="busy"):
        session.start("cpmg", SMALL["cpmg"])
    with pytest.raises(Refused, match="busy"):
        session.measure_load("short", {}, False)


def test_the_real_instrument_needs_a_confirmation(tmp_path):
    i = Instrument(hardware=True, thermometer=False)
    i.submit = lambda *a: pytest.fail("must not start")          # so that no hardware can be touched here
    s = Session(i, runs.Library(tmp_path))
    with pytest.raises(Refused, match="confirmed"):
        s.start("cpmg", {})
    with pytest.raises(Refused, match="confirmed"):
        s.measure_load("short", {}, False)


# ---- phase cycles and the sequence's drawing
def test_every_experiment_offers_phase_cycles_and_is_drawn(session):
    for key, e in EXPERIMENTS.items():
        f = next(f for f in e.fields if f.key == "cycle")
        assert not f.more
        for cycle, n in (("pap", 2), ("pap_cyclops", 8)):
            c = session.check(key, dict(cycle=cycle, n_scans=n))
            assert c["problems"] == [], (key, cycle, c)
            assert len(c["sequence"]["phases"]) == n and f"{n} scans" in c["sequence"]["repeat"]
            assert any(i["k"] == "loop" for i in c["sequence"]["items"])


def test_the_phase_table_is_the_cycle_that_is_played(session):
    p = session.check("cpmg", dict(cycle="pap", n_scans=2))["sequence"]["phases"]
    assert p == [["x", "y", "x"], ["\u2212x", "y", "\u2212x"]]


@pytest.mark.parametrize("key, lo, hi", [("t1", 2.0, 2.8), ("gradient", 1.7, 2.7)])
def test_eight_scan_cycles(session, key, lo, hi):
    r = finish(session, key, dict(SMALL[key], cycle="pap_cyclops", n_echoes=310))
    assert r["state"] == "done", r["message"]
    assert lo < main_number(r) < hi


def test_a_run_can_be_started_again_as_it_was(session):
    a = finish(session, "cpmg", dict(n_echoes=100, cycle="pap", n_scans=2), name="x", note="y")
    b = finish(session, a["key"], a["values"], name=a["name"], note=a["note"])
    assert b["state"] == "done" and (b["values"], b["name"], b["note"]) == (a["values"], "x", "y") and b["id"] != a["id"]


# ---- the transmitter's leak: removed on 2026-12-24, still in the runs made before
def value(r, label):
    return float(next(n["text"] for n in r["numbers"] if n["label"] == label).split()[0])


def test_one_scan_shows_the_water(session):
    r = finish(session, "cpmg", dict(cycle="none", n_scans=1, n_echoes=400))
    assert r["state"] == "done" and abs(value(r, "First echo") - 42) < 9 and any("Without PAP" in n for n in r["notes"])


def test_the_leak_left_is_shown(session):
    r = finish(session, "cpmg")
    assert value(r, "Leak left") < 4 and not any("gate_zero" in n for n in r["notes"])
    session.instrument.sim.sample.leak_v = 0.130                 # as with a gate that does not close
    r = finish(session, "cpmg")
    assert 90 < value(r, "Leak left") < 170 and any("gate_zero" in n for n in r["notes"])


@pytest.fixture(scope="module")
def gradient_runs(tmp_path_factory):
    """The same diffusion run without and with the old leak."""
    out = []
    for leak in (0.002, 0.130):
        s = Session(Instrument(speed=0, sim=SimDWF(Sample(leak_v=leak), seed=2)), runs.Library(tmp_path_factory.mktemp("runs")))
        out.append((finish(s, "gradient", {}), dict(np.load(next(s.library.get(s.run["id"]).folder.glob("*.npz"))))))
    return out


def test_the_gradient_is_right_with_and_without_the_leak(gradient_runs):
    (new, _), (old, _) = gradient_runs
    assert abs(main_number(new) - 2.32) < 0.05 and abs(main_number(old) - 2.32) < 0.12


def test_the_gradient_is_the_bringup_scripts(tmp_path):
    lib = runs.Library(tmp_path)
    for name in ("grad1", "grad2"):
        r = lib.get(bringup_run(lib, name))
        with np.load(r.file(".npz")) as d:
            got = analysis.gradient([{k: d[k] for k in d.files}], dict(temp_c=20.0)).record["spread"]["median_g_t_per_m"]
        assert abs(got - json.loads(r.file(".json").read_text(encoding="utf-8"))["spread"]["median_g_t_per_m"]) < 0.005


def test_a_sample_that_diffuses_slowly_reads_right(tmp_path):
    s = Session(Instrument(speed=0, sim=SimDWF(Sample(d_m2_s=0.5e-9), seed=3)), runs.Library(tmp_path))
    gradient_known(s)
    r = finish(s, "gradient", dict(find="d"))
    assert r["state"] == "done" and abs(main_number(r) - 0.5) < 0.03, r
    s.analyst.start("diffusion", [r["id"]], {})
    s.analyst.join()
    assert abs(main_number(s.library.view(s.analyst.state["id"])) - 0.5) < 0.03


def gradient_known(s, g=2.32, name="cal", **more):
    """A gradient measured before, as a run of the page leaves it."""
    d = s.library.roots["simulated"] / "2026-12-20_gradient"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{name}.json").write_text(json.dumps({**dict(format="nmr_ui 1", experiment="gradient", status="done", date="2026-12-20 10:00", known="water at 20.0 \u00b0C", plots=[], numbers=[],
                                                       settings=dict(find="gradient"), pulses=[5.0, 3.8, 17.46], spread=dict(median_g_t_per_m=g, err=0.04, rms_ln_g=0.71)), **more}), encoding="utf-8")


def test_d_needs_a_gradient_from_a_known_sample_first(session, tmp_path):
    ask = dict(SMALL["gradient"], find="d")
    assert any("Measure the gradient first" in p for p in session.check("gradient", ask)["problems"])         # the bring-up's is real, this is simulated
    with pytest.raises(Refused, match="gradient first"):
        session.start("gradient", ask)
    r = finish(session, "gradient", SMALL["gradient"])
    c = session.check("gradient", ask)
    assert not c["problems"] and r["id"].split("/")[-1] in c["using"] and "other pulses" not in c["using"]
    assert "other pulses" in session.check("gradient", dict(ask, t90_us=4))["using"]
    got = finish(session, "gradient", ask)
    assert got["state"] == "done" and abs(main_number(got) - 2.02) < 0.3 and got["numbers"][0]["label"] == "D"
    v = session.library.view(got["id"])
    assert "gradient" not in v["can"] and {"diffusion", "dt2"} <= set(v["can"])                                 # never the other way round
    assert "gradient" in session.library.view(r["id"])["can"]
    assert [g["id"] for g in analysis.gradients(session.library, True)] == [r["id"]]


def test_the_gradient_from_another_known_sample(tmp_path):
    s = Session(Instrument(speed=0, sim=SimDWF(Sample(d_m2_s=0.5e-9, t2_s=0.12), seed=6)), runs.Library(tmp_path))
    r = finish(s, "gradient", dict(known="other", known_d=0.5))
    assert abs(main_number(r) - 2.32) < 0.08, r["numbers"]
    assert "0.5" in analysis.gradients(s.library, True)[0]["known"]


def test_which_gradient_is_used(tmp_path):
    s = Session(Instrument(speed=0, sim=SimDWF(Sample(), seed=2)), runs.Library(tmp_path))
    gradient_known(s, 2.3, "short")
    gradient_known(s, 2.1, "long", pulses=[10.0, 2.11, 17.46], date="2026-12-21 10:00")
    gradient_known(s, 0.21, "oil_taken_for_water", known=None)
    gradient_known(s, 9.0, "stopped", status="stopped")
    have = analysis.gradients(s.library, True)
    assert [g["name"] for g in have] == ["long", "short"]
    assert analysis.choose(have, [5, 3.8, 17.46])["name"] == "short" and analysis.choose(have, [7, 3, 17.46])["name"] == "long"
    real = analysis.gradients(s.library, False)
    assert {g["where"] for g in real} == {"bringup"} and analysis.choose(real, [5, 3.8, 17.46])["name"] in ("grad1", "grad2")


def test_an_older_run_on_an_oil_gives_no_gradient(tmp_path, gradient_runs):
    (_, a), _ = gradient_runs
    d = tmp_path / "2026-12-24_gradient"
    d.mkdir()
    for name, sample in (("oil", "Cocoa butter oil"), ("water", "Tap water"), ("unsaid", "")):
        about = dict(format="nmr_ui 1", experiment="gradient", sample=sample, settings=dict(passes=4), plots=[], numbers=[], notes=[])
        np.savez(d / f"{name}.npz", **{**a, "metadata": np.array(json.dumps(about))})
        (d / f"{name}.json").write_text(json.dumps(about), encoding="utf-8")
    lib = runs.Library(tmp_path)
    can = {n: lib.view(f"measured/2026-12-24_gradient/{n}") for n in ("oil", "water", "unsaid")}
    assert ["gradient" in can[n]["can"] for n in can] == [False, True, True]
    assert "means nothing" in can["oil"]["notes"][0] and not can["water"]["notes"]
    with pytest.raises(ValueError, match="cannot be used"):
        analysis.Analyst(lib).start("gradient", ["measured/2026-12-24_gradient/oil"], {})


def test_an_oils_t2_does_not_pass_for_diffusion(tmp_path):
    s = Session(Instrument(speed=0, sim=SimDWF(Sample(d_m2_s=0.015e-9, t1_s=0.17, t2_s=0.118), seed=4)), runs.Library(tmp_path))
    gradient_known(s)
    r = finish(s, "gradient", dict(find="d", te_max_ms=15, recovery_s=1))
    assert abs(main_number(r) - 0.015) < 0.002 and not any("Repeat" in n for n in r["notes"])
    r = finish(s, "gradient", dict(find="d", te_max_ms=5, recovery_s=1))
    assert any("Repeat with a longest first echo" in n for n in r["notes"])


def test_runs_from_before_and_after_are_not_put_together(gradient_runs):
    (_, new), (_, old) = gradient_runs
    for f in (analysis.gradient, analysis.diffusion):
        with pytest.raises(ValueError, match="leak"):
            f([new, old], dict(temp_c=20.0, g=2.32, spread=0.71))
    assert analysis.gradient([new, new], dict(temp_c=20.0)).numbers


def test_the_bringup_run_without_leak_reads_right(tmp_path):
    lib = runs.Library(tmp_path)
    assert abs(main_number(lib.view(bringup_run(lib, "ir_trim"))) - 2.47) < 0.03


# ---- noise and the hardware check
def test_receiver_noise(session):
    r = finish(session, "noise", dict(repeats=3))
    n = {q["label"]: float(q["text"]) for q in r["numbers"]}
    assert r["state"] == "done" and abs(n["Probe connected"] - 2.6) < 0.2 and abs(n["Input clamped"] - 1.95) < 0.2
    assert r["scans_done"] == 3 and {p["id"] for p in session.library.view(r["id"])["plots"]} == {"noise", "repeats"}


def rows(r):
    return {c["name"]: c for c in r["checks"]}


def test_the_hardware_check_passes(session):
    r = finish(session, "check", {})
    assert r["state"] == "done" and not [c for c in r["checks"] if c["state"] == "bad"], r["checks"]
    assert rows(r)["Safe state at the end"]["state"] == "good"
    assert session.library.view(r["id"])["checks"] == r["checks"]


def test_the_hardware_check_finds_an_unplugged_board(session, monkeypatch):
    sim = session.instrument.sim
    sim.USB_VPLUS_LOAD_A = 0.0
    real = sim._coloured
    monkeypatch.setattr(sim, "_coloured", lambda n, fs: real(n, fs) * 0.05)
    c = rows(finish(session, "check", {}))
    assert c["Current from the AD3"]["state"] == "warn" and "column" in c["Current from the AD3"]["advice"]
    assert c["Receiver amplifies"]["state"] == "bad" and c["Receiver amplifies"]["advice"]


def test_steady_pickup_is_pointed_out_and_a_burst_is_not(session, monkeypatch):
    sim, real, n = session.instrument.sim, session.instrument.sim._FDwfDigitalOutConfigure, [0]

    def configure(bursts):
        def f(hdwf, start):
            ok = real(hdwf, start)
            n[0] += 1
            sim._burst = 4.0 if bursts(n[0]) else 1.0
            return ok
        return f
    monkeypatch.setattr(sim, "_FDwfDigitalOutConfigure", configure(lambda k: True))
    c = rows(finish(session, "check", {}))
    assert c["Little noise besides the receiver's"]["state"] == "warn" and c["Receiver switch opens"]["state"] == "good"
    assert any("Every repeat" in q for q in finish(session, "noise", dict(repeats=3))["notes"])
    monkeypatch.setattr(sim, "_FDwfDigitalOutConfigure", configure(lambda k: False))
    assert rows(finish(session, "check", {}))["Little noise besides the receiver's"]["state"] == "good"
    assert not any("quiet the probe" in q for q in finish(session, "noise", dict(repeats=3))["notes"])


def test_the_hardware_check_reports_an_ad3_that_does_not_open(session, monkeypatch):
    def session_(*a, **k):
        raise RuntimeError("device is in use")
    monkeypatch.setattr(session.instrument, "session", session_)
    r = finish(session, "check", {})
    c = rows(r)["Opens and powers the board"]
    assert r["state"] == "done" and r["files"] and c["state"] == "bad" and "in use" in c["value"] and "WaveForms" in c["advice"]


# ---- tuning
def calibrate(s, names=("short", "open", "50"), span=2.0):
    for k in names:
        s.measure_load(k, dict(f_mhz=17.46, span_mhz=span), False)
        assert s.instrument.join(60) and not s.tuning.error, s.tuning.error


def test_calibrate_and_tune(session):
    with pytest.raises(Refused, match="Calibrate"):
        session.start("s11", {})
    calibrate(session)
    d = session.tuning.describe()
    assert d["cal"]["worst"] < 0.01 and not any(q["warning"] for q in d["loads"].values()), d
    session.start("s11", {})
    until(lambda: session.run.get("scans_done", 0) >= 1 and session.run["key"] == "s11")
    low = main_number(session.run)
    session.instrument.sim.trimmer = 0.2                         # less capacitance: a higher dip
    until(lambda: main_number(session.run) > low + 0.05)
    session.instrument.stop()
    assert session.instrument.join(20)
    r = session.run
    assert r["state"] == "done" and r["files"] and session.instrument.status["safe"] is True
    text = session.library.export(r["id"], "s1p")[0].decode().splitlines()
    assert "# HZ S RI R 50" in text
    q = np.array([[float(x) for x in t.split()] for t in text if t[:1] not in "!#"])
    f = np.load(next(session.library.get(r["id"]).folder.glob("s11_*.npz")))
    assert np.allclose(q[:, 0], f["freqs_hz"]) and np.allclose(q[:, 1] + 1j * q[:, 2], f["s11"], atol=1e-6)
    with pytest.raises(Refused, match="outside"):
        session.start("s11", dict(f_mhz=19.0))


def test_no_pulse_while_the_cables_are_set_for_tuning(session):
    calibrate(session, ("short",))
    for key in [*EXPERIMENTS, "noise"]:
        assert "cables" in " ".join(session.check(key, {})["problems"])
        with pytest.raises(Refused, match="cables"):
            session.start(key, {})
    again = Session(Instrument(speed=0, sim=SimDWF(seed=1)), session.library)      # the program started again: still refused
    with pytest.raises(Refused, match="cables"):
        again.start("cpmg", {})
    assert rows(finish(session, "check", {}))["Receiver"]["value"] == "not checked"
    session.cables_back()
    assert session.check("cpmg", {})["problems"] == []


def test_a_load_that_was_not_changed_is_noticed(session, monkeypatch):
    monkeypatch.setattr(session.tuning, "attach", lambda what: setattr(session.instrument.sim, "attached", "short"))
    calibrate(session, ("short", "open"))
    assert "same" in session.tuning.describe()["loads"]["open"]["warning"]
    calibrate(session, ("50",))
    assert session.tuning.cal is None


def test_a_feed_through_left_on_is_noticed():
    m = {"open": np.full(5, 0.31 + 0j)}
    assert "feed-through" in tuning.judge(m, "open", 0.0)


# ---- standard formats
def test_exports_read_back(session):
    import csv
    import io
    import zipfile

    from scipy.io import loadmat
    r = finish(session, "cpmg", note="tap water")
    want = np.load(next(session.library.get(r["id"]).folder.glob("*.npz")))["echoes"]
    kinds = [f["key"] for f in r["formats"]]
    assert {"mat", "csv"} <= set(kinds) and "s1p" not in kinds and session.library.export(r["id"], "s1p") is None
    m = loadmat(io.BytesIO(session.library.export(r["id"], "mat")[0]), simplify_cells=True)
    data = m["data"] if "data" in m else m
    assert np.allclose(data["echoes"], want)
    z = zipfile.ZipFile(io.BytesIO(session.library.export(r["id"], "csv")[0]))
    text = [z.read(n).decode("utf-8-sig") for n in z.namelist()]
    assert "tap water" in "".join(text) and len(list(csv.reader(io.StringIO(max(text, key=len))))) >= len(want)
    h5py = pytest.importorskip("h5py")
    with h5py.File(io.BytesIO(session.library.export(r["id"], "h5")[0])) as h:
        names = []
        h.visit(names.append)
        d = h[next(n for n in names if n.split("/")[-1] == "echoes")]
        assert np.allclose(d[()], want) and d.attrs["units"] == "V"


SAMPLE = "Glycerol in water, 10 % v/v\r\n5 mm tube, 40 \u00b5L\x07\n\u00e9chantillon <b>no. 3</b>, \"quoted\", a;b,c"


def test_the_sample_details_are_in_every_file(session):
    import csv
    import io
    import zipfile

    from scipy.io import loadmat
    want = SAMPLE.replace("\r", "").replace("\x07", "")
    r = finish(session, "cpmg", sample=SAMPLE, note="a remark")
    run = session.library.get(r["id"])
    j = json.loads(run.file(".json").read_text(encoding="utf-8"))
    with np.load(run.file(".npz")) as d:                         # no pickle needed
        m = json.loads(str(d["metadata"]))
    for q in (j, m):
        assert q["sample"] == want and q["note"] == "a remark" and q["settings"]["n_echoes"] == r["values"]["n_echoes"] and q["date"]
    assert r["sample"] == want and session.library.view(r["id"])["sample"] == want
    out = {f["key"]: session.library.export(r["id"], f["key"])[0] for f in r["formats"]}
    about = loadmat(io.BytesIO(out["mat"]), simplify_cells=True)["about"]
    assert about["sample"] == want
    z = zipfile.ZipFile(io.BytesIO(out["csv"]))
    rows_ = dict(q for q in csv.reader(io.StringIO(z.read("about.csv").decode("utf-8-sig"), newline="")) if len(q) == 2)
    assert rows_["sample"] == want
    if "h5" in out:
        import h5py
        with h5py.File(io.BytesIO(out["h5"])) as h:
            assert h.attrs["sample"] == want and h["settings"].attrs["n_echoes"] == r["values"]["n_echoes"]


def test_an_analysis_keeps_the_sample_and_a_novel_is_refused(session):
    r = finish(session, "gradient", sample="doped water")
    session.analyst.start("diffusion", [r["id"]], {})
    session.analyst.join()
    assert session.library.view(session.analyst.state["id"])["sample"] == "doped water"
    with pytest.raises(Refused, match="too long"):
        session.start("cpmg", SMALL["cpmg"], sample="x" * 2001)
    assert not session.instrument.busy


def test_every_kind_of_bringup_run_exports(tmp_path):
    lib = runs.Library(tmp_path)
    done = set()
    for b in lib.list():
        if b["test"] in done or not lib.formats(b["id"]):
            continue
        done.add(b["test"])
        for f in lib.formats(b["id"]):
            assert len(lib.export(b["id"], f["key"])[0]) > 100, (b["id"], f)
    assert len(done) >= 5


# ---- the analysis page
def bringup_run(lib, name):
    return next(b["id"] for b in lib.list() if b["name"] == name)


def analyse(tmp_path, kind, name, values=None):
    a = analysis.Analyst(runs.Library(tmp_path))
    a.start(kind, [bringup_run(a.library, name)], values or {})
    a.join(100)
    assert a.state["state"] == "done", a.state
    v = a.library.view(a.state["id"])
    assert v["plots"] and v["files"] and v["formats"]
    return a, v


def test_the_gradient_from_water_and_back_to_the_diffusion_coefficient(tmp_path):
    a, v = analyse(tmp_path, "gradient", "grad2")
    j = json.loads(next(BRINGUP.glob("*_gradient/grad2.json")).read_text(encoding="utf-8"))
    got = a.state["record"]["spread"]
    d_run = j["d_m2_s"]
    assert abs(got["median_g_t_per_m"] ** 2 * 2.02e-9 / (j["spread"]["median_g_t_per_m"] ** 2 * d_run) - 1) < 0.02
    b, v = analyse(tmp_path, "diffusion", "grad2", dict(gradient=a.state["id"]))
    assert abs(main_number(v) - 2.02) < 0.05 and b.state["id"] and v["settings"]["gradient_from"] == a.state["id"]
    x = dict(g_err=0.0, spread=got["rms_ln_g"], temp_c=20.0)
    with np.load(a.library.get(bringup_run(a.library, "grad2")).file(".npz")) as d:
        half, full = (analysis.diffusion([{k: d[k] for k in d.files}], dict(x, g=got["median_g_t_per_m"] * q)).record["d_m2_s"] for q in (2, 1))
    assert abs(half / full - 1 / 4) < 0.01                       # D goes with 1 / G^2


@pytest.mark.skipif(not analysis.maps_available(), reason="MR Spin Dynamics is not installed")
def test_maps(tmp_path):
    from nmr_ad3 import twod
    _, v = analyse(tmp_path, "dt2", "grad2")
    p = v["plots"][0]
    assert p["kind"] == "heat" and 1.7 < main_number(v) < 2.6
    assert value(v, "Its share of the signal") > 90              # water is one peak: the gradient's spread does not pass for one of D
    assert len(p["z"]) == len(p["y"]) and len(p["z"][0]) == len(p["x"])       # what the page needs to put a map on other axes
    assert all(np.all(np.diff(p[k]) > 0) and p[k][0] > 0 for k in "xy")
    tau, t = np.geomspace(0.01, 3, 12), np.arange(1, 301) * 1e-3
    s = np.outer(1 - 2 * np.exp(-tau / 0.3), np.exp(-t / 0.05)) + np.random.default_rng(1).normal(0, 0.003, (12, 300))
    (tmp_path / "2026-12-24_t1t2").mkdir()
    twod.Dataset2D("T1-T2 (inversion)", "inversion", tau, "tau_s", tau, "tau_s", t, s, np.full(12, 0.003)).save(str(tmp_path / "2026-12-24_t1t2" / "set1.npz"))
    _, v = analyse(tmp_path, "stored", "set1")
    n = v["numbers"]
    assert abs(float(n[0]["text"]) - 300) < 60 and abs(float(n[1]["text"]) - 50) < 10


@pytest.mark.skipif(not analysis.maps_available(), reason="MR Spin Dynamics is not installed")
def test_a_map_of_two_liquids(tmp_path):
    """A D-T2 map tells two diffusion coefficients apart, each with its own T2."""
    got = []
    for d, t2 in ((0.5e-9, 0.5), (0.015e-9, 0.06)):
        s = Session(Instrument(speed=0, sim=SimDWF(Sample(d_m2_s=d, t1_s=0.17, t2_s=t2), seed=4)), runs.Library(tmp_path / f"{d:g}"))
        finish(s, "gradient", dict(te_max_ms=15, recovery_s=1))
        got.append(dict(np.load(s.library.get(s.run["id"]).file(".npz"))))
    both = dict(got[0], scans=got[0]["scans"] + got[1]["scans"], scan_trains=got[0]["scan_trains"] + got[1]["scan_trains"])
    o = analysis.dt2([both], dict(g=2.32, g_err=0.04, spread=0.71, temp_c=20.0))
    fast, slow = sorted(o.record["peaks"][:2], key=lambda p: -p["x1"])
    assert 0.3 < fast["x1"] * 1e9 < 0.8 and 0.008 < slow["x1"] * 1e9 < 0.03, o.record["peaks"]
    assert 0.3 < fast["x2"] < 0.9 and 0.04 < slow["x2"] < 0.09, o.record["peaks"]


def test_an_analysis_that_does_not_fit_the_run_is_refused(tmp_path, monkeypatch):
    a = analysis.Analyst(runs.Library(tmp_path))
    run = bringup_run(a.library, "grad2")
    for kind, ids, x in (("t1t2", [run], {}), ("diffusion", [], {}), ("diffusion", ["no/such"], {}), ("diffusion", [run], dict(gradient="no/such")), ("diffusion", [run], dict(temp_c="hot")), ("gradient", [run], dict(known="other", known_d=0)),
                         ("other", [run], {})):
        with pytest.raises(ValueError):
            a.start(kind, ids, x)
    monkeypatch.setattr(analysis, "maps_available", lambda: False)
    with pytest.raises(ValueError, match="MR Spin Dynamics"):
        a.start("dt2", [run], {})


# ---- the server
@pytest.fixture
def web(session):
    srv = server.Server(session, 0)
    threading.Thread(target=srv.serve_forever, kwargs=dict(poll_interval=0.02), daemon=True).start()
    port = srv.server_address[1]

    def ask(method, path, body=None, host=None, **headers):
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
        c.request(method, path, None if body is None else json.dumps(body), {"Host": host or f"127.0.0.1:{port}", **headers})
        r = c.getresponse()
        data = r.read()
        c.close()
        return r.status, json.loads(data) if "json" in r.headers["Content-Type"] else data

    yield ask
    srv.shutdown()
    srv.server_close()


UI = {"X-NMR-UI": "1"}


def test_the_page_can_run_an_experiment(web, session):
    assert b"Desktop NMR" in web("GET", "/")[1]
    assert {e["key"] for e in web("GET", "/api/experiments")[1]["experiments"]} == set(ALL)
    assert web("POST", "/api/check", dict(experiment="cpmg", values={}), **UI)[1]["problems"] == []
    assert web("POST", "/api/start", dict(experiment="cpmg", values=SMALL["cpmg"]), **UI)[0] == 200
    assert session.instrument.join(60)
    s = web("GET", "/api/state?seen=-1")[1]
    assert s["run"]["state"] == "done" and s["run"]["plots"]
    assert web("GET", f"/api/state?seen={s['run']['version']}")[1]["run"]["unchanged"]
    rid = s["run"]["id"]
    assert rid in [r["id"] for r in web("GET", "/api/runs")[1]]
    name = next(f for f in s["run"]["files"] if f.endswith(".npz"))
    assert web("GET", f"/api/file?id={rid}&name={name}")[1][:2] == b"PK"


def test_other_web_sites_are_refused(web, session):
    start = dict(experiment="cpmg", values={})
    assert web("POST", "/api/start", start)[0] == 403                                       # without the page's header
    assert web("POST", "/api/start", start, Origin="http://evil.example", **UI)[0] == 403
    assert web("POST", "/api/start", start, host="evil.example", **UI)[0] == 403            # DNS rebinding
    assert web("GET", "/api/runs", host="evil.example")[0] == 403
    assert session.run["state"] == "none"


def test_the_page_can_export_and_analyse(web, session):
    r = finish(session, "cpmg")
    code, body = web("GET", f"/api/export?id={r['id']}&format=mat")
    assert code == 200 and body[:6] == b"MATLAB"
    assert web("GET", f"/api/export?id={r['id']}&format=exe")[0] == 404
    assert web("GET", "/api/export?id=nothing&format=mat")[0] == 404
    choices = web("GET", "/api/analysis")[1]
    run = next(b["id"] for b in choices["runs"]["diffusion"] if b["name"] == "grad2")
    assert web("POST", "/api/analyse", dict(kind="diffusion", runs=[run], values={}), **UI)[0] == 200
    session.analyst.join()
    assert web("GET", "/api/state?seen=-1")[1]["analysis"]["state"] == "done"
    assert web("POST", "/api/analyse", dict(kind="t1t2", runs=[run]), **UI)[0] == 409
    assert web("POST", "/api/load", dict(load="banana"), **UI)[0] == 409
    assert web("POST", "/api/trimmer", dict(turn=7), **UI)[0] == 200 and session.instrument.sim.trimmer == 1.0


def test_paths_cannot_leave_the_folders(web):
    for p in ("/../server.py", "/..%2fserver.py", "/api/file?id=bringup/../../README&name=README.md",
              "/api/file?id=bringup/x&name=../../../pyproject.toml", "/api/run?id=../../pyproject"):
        assert web("GET", p)[0] == 404, p


def test_bad_requests_are_refused(web):
    assert web("POST", "/api/start", dict(experiment="cpmg", values=[1]), **UI)[0] == 400
    assert web("POST", "/api/start", dict(experiment="nothing"), **UI)[0] == 409
    assert web("POST", "/api/start", dict(experiment="cpmg", values=dict(recovery_s=0.01)), **UI)[0] == 409
    assert web("POST", "/api/start", dict(x="y" * 70000), **UI)[0] == 403


# ---- past runs
def test_every_bringup_run_opens(tmp_path):
    lib = runs.Library(tmp_path)
    found = lib.list()
    assert len(found) > 20
    for b in found:
        v = lib.view(b["id"])
        json.dumps(v, allow_nan=False)
        assert not any("could not be drawn" in n for n in v.get("notes", [])), (b["id"], v["notes"])
        assert v["plots"] or any(f.endswith(".png") for f in v["files"]), b["id"]


def test_the_recovery_test_reads_as_the_bringup_read_it(tmp_path):
    lib = runs.Library(tmp_path)
    b = next(b for b in lib.list() if b["name"] == "ir_4pass")
    v = lib.view(b["id"])
    j = json.loads(next(BRINGUP.glob("*_t1/ir_4pass.json")).read_text(encoding="utf-8"))
    assert v["can"] == ["t1t2"] and abs(main_number(v) - 2.4) < 0.05, j


def test_the_program_is_ascii():
    for f in [*(ROOT / "webui").glob("*.py"), pathlib.Path(__file__)]:
        f.read_bytes().decode("ascii")
