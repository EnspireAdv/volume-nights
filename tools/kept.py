"""The same reading, with every page kept as it was answered, so that a change to the program can be tried on a whole morning without asking anybody twice.

    python -X utf8 kept.py keep FILE nights --out ...    reads as python -m gather would (everything behind FILE goes there) and writes the pages to FILE
    python -X utf8 kept.py play FOLDER nights --out ...  reads what was kept in the files of a folder, and asks nobody

A page that cannot be kept is no reason to stop: the reading then goes on as if this program were not there. The files stay on this computer.

As long as it runs, a calendar that gives no answer keeps its evenings for WAIT mornings instead of nights.KEEP: about a hundred houses have been
silent since Christmas, and on the morning of December 31 New Year's Eve would have lost them all at once.
"""
import json
import runpy
import sys
import threading
import zlib
from pathlib import Path

WAIT = 8


def named(url, send=None):
    return url if send is None else url + " " + json.dumps(send, sort_keys=True)


class Keeper:
    """One file: for each page a line about it, then the page itself, packed."""

    def __init__(self, path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.lock, self.file = threading.Lock(), open(path, "wb", buffering=0)  # nothing is lost when the reading breaks off

    def put(self, name, **said):
        body = zlib.compress(said.pop("body", b""), 6)
        head = json.dumps({"page": name, **said, "size": len(body)}).encode() + b"\n"
        with self.lock:
            if self.file:
                try:
                    self.file.write(head + body)
                except (OSError, ValueError):  # no room left, or the file is gone
                    self.file = None


class Kept:
    """What several mornings kept. The newest answer counts, but one that was refused or missing only when there is no better one."""

    def __init__(self, folder):
        self.where, self.lock, self.files = {}, threading.Lock(), []
        for path in sorted(Path(folder).glob("*.pages")):
            f = open(path, "rb")
            self.files.append(f)
            while line := f.readline():
                try:
                    said = json.loads(line)
                except ValueError:  # the morning broke off here
                    break
                at = f.tell()
                f.seek(said["size"], 1)
                if said["page"] not in self.where or said.get("status") == 200 or self.where[said["page"]][0].get("status") != 200:
                    self.where[said["page"]] = said, f, at

    def read(self, name):
        said, f, at = self.where.get(name) or (None, None, None)
        if not said:
            return None
        with self.lock:
            f.seek(at)
            body = f.read(said["size"])
        return said, zlib.decompress(body)


def keep(path):
    from gather import web
    keeper, ask = Keeper(path), web.Web._ask

    def kept(self, url, accept, cap, send=None, **more):
        try:
            status, at, kind, body = ask(self, url, accept, cap, send, **more)
        except web.Broken as e:
            keeper.put(named(url, send), broken=str(e))
            raise
        keeper.put(named(url, send), status=status, at=at, kind=kind, body=body)
        return status, at, kind, body

    web.Web._ask = kept


def play(folder):
    from gather import web
    pages, begin = Kept(folder), web.Web.__init__

    def init(self, *a, **k):
        begin(self, *a, **k)
        self.shelf, self.opener = pages, None  # nobody is asked, and nobody has to be waited for

    def read(self, url, accept, cap, send=None, **more):
        self.told["asked"] += 1
        self.own.asked = self.asked() + 1
        found = pages.read(named(url, send))
        if not found:
            self.told["not kept"] += 1
            raise web.Broken("not kept")
        said, body = found
        if "broken" in said:
            raise web.Broken(said["broken"])
        self.told["bytes"] += len(body)
        return said["status"], said["at"], said["kind"], body

    web.Web.__init__, web.Web._read = init, read


def wait():
    from gather import nights
    nights.KEEP = WAIT


if __name__ == "__main__":
    how, where = sys.argv[1:3]
    sys.argv = ["gather", *sys.argv[3:]]
    if how == "play":
        play(where)
        wait()
    else:
        try:
            keep(Path(where))
            wait()
        except Exception:  # the reading is worth more than its pages; daily.py looks whether they are there
            pass
    runpy.run_module("gather", run_name="__main__", alter_sys=True)
