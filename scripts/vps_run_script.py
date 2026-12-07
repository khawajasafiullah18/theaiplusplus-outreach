"""Upload a local script and run it with bash on the VPS.

Usage:
    python scripts/vps_run_script.py scripts/_remote_check.sh

This avoids PowerShell quoting problems: the file is sent byte-for-byte over
SFTP and executed remotely, so `$`, quotes and heredocs stay intact.

The host occasionally drops a fresh channel when it is busy, so the whole
put+exec pair is retried a few times with backoff.
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import vps

RETRIES = 4


def attempt(local: Path, remote: str) -> tuple[int, str]:
    text = local.read_text(encoding="utf-8").replace("\r\n", "\n")
    tmp = local.with_suffix(".lf.sh")
    tmp.write_text(text, encoding="utf-8", newline="\n")
    try:
        vps.put(str(tmp), remote)
    finally:
        tmp.unlink(missing_ok=True)
    return vps.run("bash " + remote, timeout=600.0)


def main() -> int:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if not args:
        print("usage: vps_run_script.py <local-script>")
        return 2
    local = Path(args[0]).resolve()
    remote = "/tmp/" + local.stem + ".sh"
    last: Exception | None = None
    for i in range(1, RETRIES + 1):
        try:
            code, out = attempt(local, remote)
        except Exception as exc:            # transient transport failure
            last = exc
            print(f"[transport] attempt {i} failed: {type(exc).__name__}: {exc}")
            time.sleep(3 * i)
            continue
        print(out.rstrip())
        print("[exit {}]".format(code))
        return code
    print(f"[transport] gave up after {RETRIES} attempts: {last}")
    return 1


if __name__ == "__main__":
    raise SystemExit(0 if main() == 0 else 1)
