from __future__ import annotations

import json
import threading
from types import SimpleNamespace
from urllib.request import Request, urlopen

from aimlab.harness.aim_server import make_server


def test_harness_accepts_commands_and_reports_state():
    server, state = make_server("127.0.0.1", 0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        url = f"http://127.0.0.1:{server.server_port}"
        payload = json.dumps({"dx_counts": 10.0, "dy_counts": -5.0, "t_capture": 1.0}).encode()
        req = Request(f"{url}/aim", data=payload, headers={"Content-Type": "application/json"}, method="POST")
        with urlopen(req, timeout=2) as response:
            body = json.loads(response.read())
        assert body["applied"] is True
        with urlopen(f"{url}/state", timeout=2) as response:
            snap = json.loads(response.read())
        assert snap["x"] == 650.0 and snap["y"] == 355.0
        assert snap["commands"] == 1
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_cli_e2e_moves_the_harness_crosshair(capsys):
    from aimlab.cli import cmd_e2e

    rc = cmd_e2e(SimpleNamespace(scenario="static", frames=40))
    report = json.loads(capsys.readouterr().out)
    assert rc == 0
    assert report["commands"] > 0
    assert report["applied"] > 0
    assert report["moved"] is True
    assert "not the game" in report["note"]
