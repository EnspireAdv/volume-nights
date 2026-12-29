"""The daily reading, on a computer of our own: fetches the latest program and the last reading, reads every calendar, and puts the new
nights on the branch "nights", where the app looks for them.

    python -X utf8 tools/daily.py         stops at once before five in the morning, when today's reading is there already, or after the last morning
    python -X utf8 tools/daily.py --try   reads only Monterey and keeps it on this computer, to see whether everything is in place

On Windows, tools/daily.ps1 sets it all up and lets it start by itself. Elsewhere it takes pip install -r tools/requirements.txt and a git
that may push here. Its own things lie in work/. How every morning went is in work/log.txt, and in mornings.txt beside the nights. Once
everything is sent, the rules look at tonight's evenings (tools/check). What they say stays on this computer, in work/notes.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
ROOT = TOOLS.parent
WORK = ROOT / "work"
PAGE, OUT, RAW = WORK / "nights", WORK / "out", WORK / "raw"  # the branch "nights" as it is, what this morning finds, and that before anything is put right
NOTES = WORK / "notes"  # what the rules say about tonight, for whoever mends them
PAGES = WORK / "pages"  # the pages of the last four mornings, as they were answered, to try a change to the program on (kept.py)
KEPT = date(2027, 1, 2)  # the last morning whose pages are kept: on that day the program changes
LAST = date(2027, 1, 24)  # the last morning that was agreed on
OWN = Path(__file__).read_bytes()  # this very program, as it was started
BY = ["-c", "user.name=Morning reading", "-c", "user.email=reading@volume-nights.invalid"]  # nobody's own name on a public page


class Failed(Exception):
    pass


def plain(text):
    """The end of what a program said, on one line and without the folders of this computer, because it goes on a public page."""
    for place in (ROOT, Path.home()):
        text = text.replace(str(place), "...")
    return re.sub(r"//[^/@\s]+@", "//", " ".join(text.split()))[-300:]


def run(*command, at=ROOT, minutes=10):
    """Runs a program without a window or a question to anybody, and returns what it said."""
    try:
        done = subprocess.run([str(x) for x in command], cwd=at, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=60 * minutes, encoding="utf-8", errors="replace",
                              env={**os.environ, "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never"}, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired) as e:
        raise Failed(plain(f"{type(e).__name__}: {e}")) from None
    if done.returncode:
        raise Failed(plain(done.stdout) or f"{command[0]} ended with {done.returncode}")
    return done.stdout


def online(*command, at=ROOT):
    """Git over a line that may still be waking up together with the computer."""
    for wait in (10, 30, 60, 120, 240, 0):
        try:
            return run("git", *command, at=at)
        except Failed:
            if not wait:
                raise
            time.sleep(wait)


def fetch():
    online("fetch", "-q", "origin", "+refs/heads/main:refs/remotes/origin/main", "+refs/heads/nights:refs/remotes/origin/nights")


def stay_awake():
    """Windows puts a computer that it woke for a task back to sleep after two minutes, unless the program says that it is still at work."""
    if os.name == "nt":
        import ctypes
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)  # the system is needed, until this program ends


def things(folder):
    return sum(len(json.loads(f.read_text(encoding="utf-8"))) for f in folder.glob("*.json") if f.name != "index.json" and not f.name.startswith("more-"))


def note(line, file):
    """Adds how it went to a list of the last sixty times."""
    lines = file.read_text(encoding="utf-8").splitlines() if file.exists() else []
    file.write_text("\n".join([*lines[-59:], f"{datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC  {line}"]) + "\n", encoding="utf-8")


def ready():
    """The latest program in place, and the last reading in PAGE."""
    fetch()
    run("git", "merge", "-q", "--ff-only", "origin/main")
    if Path(__file__).read_bytes() != OWN:  # this program, too, is newer now, and the new one goes on from here
        sys.exit(subprocess.call([sys.executable, "-X", "utf8", __file__, *sys.argv[1:]], creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)))
    if not (PAGE / ".git").exists():
        run("git", "worktree", "prune")
        run("git", "worktree", "add", "-q", "--force", "--detach", PAGE, "origin/nights")
    run("git", "reset", "-q", "--hard", "origin/nights", at=PAGE)


def read(*only):
    """Reads the forecasts and the calendars, and returns the line that sums it up."""
    try:
        run(sys.executable, "-X", "utf8", "weather.py", at=TOOLS)
    except Failed as e:
        print("No new forecasts:", e)
    shutil.rmtree(OUT, ignore_errors=True)
    how = ["-m", "gather"]
    try:
        PAGES.mkdir(exist_ok=True)
        for old in PAGES.iterdir():
            if old.name[:10] <= str(date.today() - timedelta(4)):
                old.unlink()
        if date.today() <= KEPT and shutil.disk_usage(PAGES).free > 20 * 2**30:
            how = ["kept.py", "keep", PAGES / f"{date.today()}{'-try' if only else ''}.pages"]
    except OSError as e:
        print("No pages are kept:", e)
    return run(sys.executable, "-X", "utf8", *how, "nights", "--out", OUT, "--before", PAGE, "--more", 0, *only, at=TOOLS, minutes=150).splitlines()[0]


def put_right():
    """What somebody read on the places' own pages and wrote down in corrections.json is put right in the new lists as well."""
    try:
        return run(sys.executable, "-X", "utf8", "corrections.py", OUT, at=TOOLS).splitlines()[-1]
    except Failed as e:  # the reading is worth more than a correction, and half of the corrections would leave lists that no phone takes
        shutil.rmtree(OUT, ignore_errors=True)
        shutil.copytree(RAW, OUT)
        return f"no corrections: {e}"


def take(folder):
    """The lists of a folder in place of the ones on the branch, also where a city has no big night any more."""
    for old in (*PAGE.glob("more-*.json"), *PAGE.glob("corrections.txt")):
        old.unlink()
    shutil.rmtree(PAGE / "beside", ignore_errors=True)
    shutil.copytree(folder, PAGE, dirs_exist_ok=True)


def keep(what):
    run("git", "add", "-A", at=PAGE)
    run("git", *BY, "commit", "-q", "-m", what, at=PAGE)


def publish(line, new):
    """What this morning found, on top of whatever has come to the branch since: first as it was read, so that everything put right can be taken back, then as it is shown."""
    fetch()
    run("git", "reset", "-q", "--soft", "origin/nights", at=PAGE)
    at = f"{datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC"
    if new:
        take(RAW)
        keep(f"Read on {at}")
        take(OUT)
    note(line, PAGE / "mornings.txt")
    keep("What the places' own pages say, put right in the reading of this morning" if new else f"No reading on {at}")
    online("push", "-q", "origin", "HEAD:refs/heads/nights", at=PAGE)


def due():
    """Whether this morning still needs its reading."""
    now = datetime.now().astimezone()
    five = now.replace(hour=5, minute=0, second=0, microsecond=0)
    index = json.loads((PAGE / "index.json").read_text(encoding="utf-8"))
    at = datetime.fromisoformat(index.get("read", index["at"]).replace("Z", "+00:00"))  # a correction since then is no reading (corrections.py)
    return at < five <= now


def morning():
    ready()
    if not due():
        return "nothing to do, it is not five yet or today's reading is there"
    before, new = things(PAGE), False
    try:
        line = read()
        if things(OUT) * 2 < before:
            line = f"far less than last time, so the last reading stays: {line}"
        else:
            shutil.rmtree(RAW, ignore_errors=True)
            shutil.copytree(OUT, RAW)
            line, new = f"{line}, {put_right()}", True
    except Failed as e:
        line = f"no reading: {e}"
    publish(line, new)
    return line


def judge():
    """The rules on tonight's evenings, as they are shown. They change nothing. The pages behind what isn't right are kept for a week, the notes for a month."""
    try:
        NOTES.mkdir(exist_ok=True)
        for old in NOTES.iterdir():
            if old.name[:10] < str(date.today() - timedelta(7 if old.suffix == ".zip" else 30)):
                old.unlink()
        return run(sys.executable, "-X", "utf8", "-m", "check", PAGE, NOTES, "--keep", at=TOOLS, minutes=30).splitlines()[-1]
    except (Failed, OSError, IndexError) as e:
        return f"no notes: {e}"


def trial():
    ready()
    line = read("--only", "monterey")
    online("push", "-q", "--dry-run", "origin", "HEAD:refs/heads/nights", at=PAGE)
    return f"a try, nothing sent: {line}, and git may push"


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--try", dest="trial", action="store_true", help="only Monterey, and nothing leaves this computer")
    a = p.parse_args()
    WORK.mkdir(exist_ok=True)
    stay_awake()
    try:
        line = trial() if a.trial else morning() if date.today() <= LAST else f"nothing to do, the last morning was {LAST}"
    except Failed as e:
        line = f"stopped: {e}"
    note(line, WORK / "log.txt")
    print(line)
    if line.startswith(("stopped", "no reading", "far less")):
        return True
    if not line.startswith(("nothing to do", "a try")):
        if (pages := PAGES / f"{date.today()}.pages").exists():
            note(f"pages kept: {pages.stat().st_size >> 20} MB", WORK / "log.txt")
        note(f"the rules on tonight: {judge()}", WORK / "log.txt")


if __name__ == "__main__":
    sys.exit(main())
