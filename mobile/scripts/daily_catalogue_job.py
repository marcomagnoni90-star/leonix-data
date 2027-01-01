#!/usr/bin/env python3
"""Run and publish ETF catalogue updates within the existing GitHub workflow.

The workflow file cannot currently be changed with the available publishing token.
This job uses the existing update_daily.py step on leonix-data.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "mobile" / "scripts"
DAILY = ["mobile/src/data/catalogue.daily.json"]
MONTHLY = ["mobile/src/data/catalogue.json", "mobile/src/data/catalogue.meta.json"]
CATALOGUES = DAILY + MONTHLY + ["data/catalogue.daily.json", "data/catalogue.json"]
SNAPSHOT = ["data/snapshot.json"]


def enabled() -> bool:
    workflow = ROOT / ".github" / "workflows" / "daily-snapshot.yml"
    return (
        os.environ.get("GITHUB_ACTIONS") == "true"
        and os.environ.get("GITHUB_REPOSITORY") == "marcomagnoni90-star/leonix-data"
        and os.environ.get("GITHUB_WORKFLOW") == "Snapshot alla chiusura"
        and workflow.is_file()
        and "publish_catalogue.py" not in workflow.read_text(encoding="utf-8")
    )


def git(*args: str, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=ROOT, check=check, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)


def restore(files: list[str]) -> None:
    for name in files:
        tracked = git("ls-files", "--error-unmatch", "--", name, check=False).returncode == 0
        if tracked:
            git("checkout", "--", name)
        else:
            (ROOT / name).unlink(missing_ok=True)


def run_script(name: str, *args: str) -> bool:
    print(f"=== {name}", flush=True)
    result = subprocess.run([sys.executable, "-u", str(SCRIPTS / name), *args], cwd=ROOT)
    if result.returncode:
        print(f"{name} failed with exit code {result.returncode}", flush=True)
        return False
    return True


def publish(files: list[str]) -> None:
    if not files:
        return
    git("-c", "core.safecrlf=false", "add", "-f", "--", *files)
    difference = git("diff", "--cached", "--quiet", "--", *files, check=False)
    if difference.returncode == 0:
        print("No data changes to publish")
        return
    if difference.returncode != 1:
        raise RuntimeError(difference.stderr)
    git(
        "-c", "user.name=snapshot-bot",
        "-c", "user.email=snapshot-bot@users.noreply.github.com",
        "commit", "-m", "Aggiorna lo snapshot e le chiusure ETF", "--", *files,
    )
    pushed = git("push", check=False)
    if pushed.returncode:
        git("pull", "--rebase", "origin", "main")
        git("push")
    print(git("rev-parse", "HEAD").stdout.strip())


def run(snapshot_main) -> None:
    failed = []
    try:
        snapshot_main()
        snapshot_ok = True
    except Exception:
        traceback.print_exc()
        snapshot_ok = False
        failed.append("snapshot")
        restore(SNAPSHOT)

    with tempfile.TemporaryDirectory(prefix="leonix-catalogue-") as temporary:
        stale = Path(temporary) / "stale.json"
        daily_ok = run_script("fetch_daily_prices.py", "--stale-file", str(stale))
        monthly_ok = run_script("fetch_catalogue.py")
        if not daily_ok:
            failed.append("daily")
            restore(DAILY)
        if not monthly_ok:
            failed.append("monthly")
            restore(MONTHLY)

        publish_ok = False
        if daily_ok or monthly_ok:
            if not daily_ok:
                catalogue = json.loads((ROOT / MONTHLY[0]).read_text(encoding="utf-8"))
                stale.write_text(json.dumps([item["id"] for item in catalogue["instruments"]]), encoding="utf-8")
            publish_ok = run_script("publish_catalogue.py", "--stale-file", str(stale))
        if not publish_ok:
            failed.append("catalogue publication")
            restore(CATALOGUES)

    files = (SNAPSHOT if snapshot_ok else []) + (CATALOGUES if publish_ok else [])
    # A partial failure may have restored data files that did not previously exist.
    files = [name for name in files if (ROOT / name).exists()]
    publish(files)
    if failed:
        raise SystemExit("Daily update failed: " + ", ".join(failed))
