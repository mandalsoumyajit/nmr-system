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
from webui import runs, server
from webui.experiments import EXPERIMENTS
from webui.instrument import Instrument
from webui.session import Refused, Session
from webui.simulator import SimDWF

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
    s.start(key, raw or SMALL[key], **kw)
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
    ("cpmg", dict(recovery_s=2), "Wait between scans"),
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
        session.check_instrument()


def test_the_real_instrument_needs_a_confirmation(tmp_path):
    i = Instrument(hardware=True, thermometer=False)
    i.submit = lambda *a: pytest.fail("must not start")          # so that no hardware can be touched here
    s = Session(i, runs.Library(tmp_path))
    with pytest.raises(Refused, match="confirmed"):
        s.start("cpmg", {})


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
    assert {e["key"] for e in web("GET", "/api/experiments")[1]["experiments"]} == set(EXPERIMENTS)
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


def test_paths_cannot_leave_the_folders(web):
    for p in ("/../server.py", "/..%2fserver.py", "/api/file?id=bringup/../../README&name=README.md",
              "/api/file?id=bringup/x&name=../../../pyproject.toml", "/api/run?id=../../pyproject"):
        assert web("GET", p)[0] == 404, p


def test_bad_requests_are_refused(web):
    assert web("POST", "/api/start", dict(experiment="cpmg", values=[1]), **UI)[0] == 400
    assert web("POST", "/api/start", dict(experiment="nothing"), **UI)[0] == 409
    assert web("POST", "/api/start", dict(experiment="cpmg", values=dict(recovery_s=1)), **UI)[0] == 409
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
    assert v["mappable"] and abs(main_number(v) - 2.4) < 0.05, j


def test_the_program_is_ascii():
    for f in [*(ROOT / "webui").glob("*.py"), pathlib.Path(__file__)]:
        f.read_bytes().decode("ascii")
