"""Minimal SSH/SFTP transport for the deployment VPS (password auth).

Credentials come from the environment so they never live in a file:

    $env:VPS_HOST="..."; $env:VPS_USER="root"; $env:VPS_PASS="..."

    .\\.venv\\Scripts\\python.exe scripts/vps.py run "uptime; free -m"
    .\\.venv\\Scripts\\python.exe scripts/vps.py put release.tar.gz /tmp/release.tar.gz
    .\\.venv\\Scripts\\python.exe scripts/vps.py get /var/log/nginx/error.log ./err.log

This is only a transport. Nothing here changes the remote host by itself, so a
read-only command stays read-only. The automated pipeline uses SSH keys through
GitHub Actions; this helper is for bootstrap and manual recovery.
"""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

import paramiko


def _connect() -> paramiko.SSHClient:
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(
        hostname=os.environ["VPS_HOST"],
        username=os.environ["VPS_USER"],
        password=os.environ["VPS_PASS"],
        timeout=20, banner_timeout=30, auth_timeout=30,
        allow_agent=False, look_for_keys=False,
    )
    return client


def run(command: str, *, timeout: float = 300.0) -> tuple[int, str]:
    """Run a command and never block past ``timeout``.

    Reading ``stdout.read()`` blocks until EOF, which never arrives if the
    command leaves a background child holding the pipe open. Here the channel
    is polled instead, so a stuck command raises instead of hanging forever.
    """
    client = _connect()
    try:
        transport = client.get_transport()
        assert transport is not None
        transport.set_keepalive(15)
        chan = transport.open_session()
        chan.settimeout(timeout)
        chan.exec_command(command)
        # Close stdin: without this, commands that read stdin (sudo, passwd,
        # sshd helpers) block forever and the channel looks "hung".
        chan.shutdown_write()
        out: list[bytes] = []
        err: list[bytes] = []
        deadline = time.monotonic() + timeout
        while True:
            drained = False
            while chan.recv_ready():
                out.append(chan.recv(65536))
                drained = True
            while chan.recv_stderr_ready():
                err.append(chan.recv_stderr(65536))
                drained = True
            if drained:
                continue
            if chan.exit_status_ready():
                break
            if time.monotonic() > deadline:
                chan.close()
                raise TimeoutError(
                    f"remote command exceeded {timeout:.0f}s: {command[:120]}")
            time.sleep(0.05)
        code = chan.recv_exit_status()
        text = b"".join(out).decode("utf-8", "replace")
        errtext = b"".join(err).decode("utf-8", "replace")
        return code, text + (("\n[stderr]\n" + errtext) if errtext.strip() else "")
    finally:
        client.close()


def put(local: str, remote: str) -> None:
    client = _connect()
    try:
        sftp = client.open_sftp()
        try:
            sftp.put(str(Path(local).resolve()), remote)
        finally:
            sftp.close()
    finally:
        client.close()


def get(remote: str, local: str) -> None:
    client = _connect()
    try:
        sftp = client.open_sftp()
        try:
            sftp.get(remote, str(Path(local).resolve()))
        finally:
            sftp.close()
    finally:
        client.close()


def main() -> None:
    args = sys.argv[1:]
    if not args:
        print(__doc__, file=sys.stderr)
        raise SystemExit(2)

    action, rest = args[0], args[1:]
    if action == "run":
        status, out = run(" ".join(rest))
        print(out.rstrip())
        raise SystemExit(status)
    if action == "put" and len(rest) >= 2:
        put(rest[0], rest[1])
        print(f"uploaded {rest[0]} -> {rest[1]}")
        return
    if action == "get" and len(rest) >= 2:
        get(rest[0], rest[1])
        print(f"downloaded {rest[0]} -> {rest[1]}")
        return
    print(__doc__, file=sys.stderr)
    raise SystemExit(2)


if __name__ == "__main__":
    main()
