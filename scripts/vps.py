"""Run a command on the deployment VPS over SSH (password auth).

Credentials come from the environment so they never live in a file:

    $env:VPS_HOST="..."; $env:VPS_USER="root"; $env:VPS_PASS="..."
    .\\.venv\\Scripts\\python.exe scripts/vps.py "uptime; free -m"

This is only a transport. Nothing here changes the remote host by itself, so a
read-only command stays read-only.
"""
from __future__ import annotations

import os
import sys

import paramiko


def run(command: str, *, timeout: float = 120.0) -> tuple[int, str]:
    host = os.environ["VPS_HOST"]
    user = os.environ["VPS_USER"]
    password = os.environ["VPS_PASS"]

    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(hostname=host, username=user, password=password,
                   timeout=20, banner_timeout=30, auth_timeout=30,
                   allow_agent=False, look_for_keys=False)
    try:
        _, stdout, stderr = client.exec_command(command, timeout=timeout)
        out = stdout.read().decode("utf-8", "replace")
        err = stderr.read().decode("utf-8", "replace")
        status = stdout.channel.recv_exit_status()
        return status, (out + (("\n[stderr]\n" + err) if err.strip() else ""))
    finally:
        client.close()


def main() -> None:
    if len(sys.argv) < 2:
        print("usage: vps.py '<remote command>'", file=sys.stderr)
        raise SystemExit(2)
    status, out = run(" ".join(sys.argv[1:]))
    print(out.rstrip())
    raise SystemExit(status)


if __name__ == "__main__":
    main()
