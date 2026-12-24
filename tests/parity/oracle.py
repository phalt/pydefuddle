"""Client for ``parity/oracle.mjs``, which runs the pinned upstream Defuddle."""

import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

PARITY_DIR = Path(__file__).resolve().parents[2] / "parity"


def is_available() -> bool:
    return shutil.which("node") is not None and (PARITY_DIR / "node_modules" / "defuddle").is_dir()


class OracleError(Exception):
    """Upstream threw an error."""


class Oracle:
    def __init__(self) -> None:
        self._process = subprocess.Popen(
            ["node", str(PARITY_DIR / "oracle.mjs")],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            # Dates without a zone depend on the zone of the computer.
            env={**os.environ, "TZ": "UTC"},
        )

    def __enter__(self) -> "Oracle":
        return self

    def __exit__(self, *exc: object) -> None:
        assert self._process.stdin and self._process.stdout
        self._process.stdin.close()
        self._process.wait(timeout=10)
        self._process.stdout.close()

    def request(self, op: str, **fields: Any) -> Any:
        assert self._process.stdin and self._process.stdout
        self._process.stdin.write(json.dumps({"op": op, **fields}) + "\n")
        self._process.stdin.flush()
        line = self._process.stdout.readline()
        if not line:
            raise RuntimeError("the oracle process exited")
        response = json.loads(line)
        if "error" in response:
            raise OracleError(response["error"])
        return response["result"]

    def markdown(self, html: str) -> str:
        return self.request("markdown", html=html)

    def parse(self, html: str, url: str = "", **options: Any) -> dict[str, Any]:
        return self.request("parse", html=html, url=url, options=options)
