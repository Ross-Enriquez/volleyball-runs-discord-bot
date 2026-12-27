"""Installed as a root-owned file outside the checkout. Run via systemd."""
import os
from pathlib import Path
import re
import shutil
import subprocess
import time

ROOT = Path("/opt/volleyball-deploy")
BASE = Path("/home/ubuntu/volleyball")
REPO = "https://github.com/Ross-Enriquez/volleyball-runs-discord-bot.git"
CURRENT = ROOT / "current"
PENDING = ROOT / "pending"
FAILED = ROOT / "failed"


def worker(*args, cwd=BASE, timeout=60):
    # Never run a checkout, Python dependency or Git hook as root.
    return subprocess.run(
        args, cwd=cwd, user="ubuntu", group="ubuntu", extra_groups=[],
        env={"HOME": "/home/ubuntu", "PATH": "/usr/bin:/bin",
             "GIT_TERMINAL_PROMPT": "0", "GIT_CONFIG_GLOBAL": "/dev/null"},
        check=True, timeout=timeout, stdout=subprocess.PIPE, text=True
    ).stdout.strip()


def stage(slot, sha):
    # Only the two deployment slots are disposable. Keep secrets outside Git.
    if slot.exists():
        shutil.rmtree(slot)
    slot.mkdir(mode=0o755)
    app = slot / "app"
    app.mkdir()
    shutil.chown(app, user="ubuntu", group="ubuntu")
    worker("git", "clone", "--depth=1", "--branch=main", "--single-branch",
           "--quiet", REPO, ".", cwd=app, timeout=150)
    if worker("git", "rev-parse", "HEAD", cwd=app) != sha:
        raise RuntimeError("main moved during checkout; retry next poll")
    if worker("git", "ls-files", "--", ".env", ".venv", cwd=app):
        raise RuntimeError("Reserved deployment paths present")
    worker("ln", "-s", str(BASE / ".env"), ".env", cwd=app)
    requirements = "deploy/requirements.txt"
    if (worker("sha256sum", requirements, cwd=app).split()[0] ==
            worker("sha256sum", requirements).split()[0]):
        worker("ln", "-s", str(BASE / ".venv"), ".venv", cwd=app)
    else:
        worker("python3", "-m", "venv", ".venv", cwd=app, timeout=180)
        worker(".venv/bin/pip", "install", "--only-binary=:all:", "-r",
               "deploy/requirements.txt", cwd=app, timeout=600)
    worker(".venv/bin/pip", "check", cwd=app)
    worker(".venv/bin/python", "deploy/launch.py", "check", cwd=app)
    (slot / "revision").write_text(sha)


def switch(target):
    link = ROOT / "next"
    link.unlink(missing_ok=True)
    link.symlink_to(target)
    link.replace(CURRENT)
    subprocess.run(["systemctl", "restart", "volleyball.service"], check=True, timeout=120)


def ready():
    # Require a healthy watchdog signal more than 30 seconds after startup.
    start = time.monotonic()
    while time.monotonic() - start < 150:
        time.sleep(5)
        status = subprocess.check_output([
            "systemctl", "show", "volleyball.service", "-p", "ActiveState",
            "-p", "WatchdogTimestampMonotonic", "-p", "ActiveEnterTimestampMonotonic"
        ], text=True)
        props = dict(line.split("=", 1) for line in status.splitlines())
        if props["ActiveState"] in ("failed", "activating", "inactive"):
            return False
        pulse = int(props["WatchdogTimestampMonotonic"] or 0)
        entered = int(props["ActiveEnterTimestampMonotonic"] or 0)
        if (props["ActiveState"] == "active" and pulse > entered + 30_000_000
                and 0 <= time.monotonic() - pulse / 1e6 < 45):
            return True
    return False


def rollback():
    previous, sha = PENDING.read_text().splitlines()
    print("Restoring previous release after unsuccessful deployment", sha, flush=True)
    switch(Path(previous))
    FAILED.write_text(sha)
    PENDING.unlink()


def deploy():
    if PENDING.exists():
        rollback()
        return
    sha = worker("git", "ls-remote", "--exit-code", REPO, "refs/heads/main").split()[0]
    if not re.fullmatch("[a-f0-9]{40}", sha):
        raise ValueError("Invalid commit ID")
    previous = CURRENT.readlink()
    if previous != BASE and (previous.parent / "revision").read_text() == sha:
        return
    if FAILED.exists() and FAILED.read_text() == sha:
        return
    slot = ROOT / ("green" if previous == ROOT / "blue/app" else "blue")
    print("Preparing main", sha, flush=True)
    stage(slot, sha)
    temporary = ROOT / "pending.new"
    temporary.write_text(f"{previous}\n{sha}\n")
    temporary.replace(PENDING)
    try:
        switch(slot / "app")
        if not ready():
            raise RuntimeError("Discord watchdog did not confirm the new release")
    except Exception:
        rollback()
        raise
    PENDING.unlink()
    FAILED.unlink(missing_ok=True)
    print("Healthy deployment", sha, flush=True)


if __name__ == "__main__":
    deploy()
