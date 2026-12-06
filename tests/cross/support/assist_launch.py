"""Assist's voice service with Assist's own test doubles, for the cross-repository tests.

Run with the python of Assist's build and `PYTHONPATH` set to Assist's checkout. It does what
Assist's `tests/contract_launch.py` does (start Assist's fake Home Assistant, save credentials for
it, put Assist's stub audio tools first in PATH, run `plasma_assist.cli voice` until SIGTERM),
with one addition: the fake Home Assistant's behaviour comes from `CROSS_ASSIST_SCENARIO`
(JSON of `tests.fake_ha.Behaviour` fields), so a test can hold a turn open or make it fail.
Nothing records, plays or shows: the audio tools are Assist's stubs.
"""

import json
import os
import signal
import subprocess
import sys
from pathlib import Path

from plasma_assist.adapters.files import CredentialsFile, config_dir

import tests.contract_launch as contract


def main() -> int:
    root = contract.ROOT
    state = Path(os.environ["XDG_STATE_HOME"]) / "cross-assist"
    state.mkdir(parents=True, exist_ok=True)
    env = {
        **os.environ,
        "PATH": f"{root / 'tests' / 'fixtures' / 'bin'}{os.pathsep}{os.environ.get('PATH', '')}",
        "PYTHONPATH": f"{root / 'src'}{os.pathsep}{root}",
        "STUB_LOG": str(state / "stubs.jsonl"),
        "STUB_PW_STATE": str(state / "pipewire.json"),
    }
    (state / "pipewire.json").write_text(
        json.dumps({"volumes": {}, "nodes": [], "sources": ["@DEFAULT_AUDIO_SOURCE@"]})
    )
    behaviour = {"token": contract.TOKEN, **json.loads(os.environ.get("CROSS_ASSIST_SCENARIO", "{}"))}
    scenario = state / "scenario.json"
    scenario.write_text(json.dumps(behaviour))
    fake = subprocess.Popen(
        [sys.executable, "-m", "tests.fake_ha", str(scenario)],
        cwd=root,
        env=env,
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        port = int(fake.stdout.readline().split()[1])
        CredentialsFile(config_dir() / "credentials.json").save(f"http://127.0.0.1:{port}", contract.TOKEN)
        service = subprocess.Popen([sys.executable, "-m", "plasma_assist.cli", "voice"], cwd=state, env=env)
        signal.signal(signal.SIGTERM, lambda *_: service.send_signal(signal.SIGTERM))
        return service.wait()
    finally:
        fake.terminate()
        fake.wait()


if __name__ == "__main__":
    sys.exit(main())
