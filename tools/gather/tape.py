"""What was read, kept word for word, so that nobody has to be asked twice while the rest of this is being worked on.

Tape:  what every calendar said in one reading, to try the rules in sift.py and pick.py on
Shelf: the pages themselves, to write readers for
"""
import gzip
import hashlib
import json
import re
import threading
import zipfile
from dataclasses import astuple
from datetime import date, datetime

from .readers import Event
from .web import Broken, Closed


class Tape:
    def __init__(self, play=None):
        self.playing, self.said = bool(play), json.loads(gzip.decompress(play.read_bytes())) if play else {}

    def window(self, first, last):
        """The days this reading is about."""
        if self.playing:
            return tuple(map(date.fromisoformat, self.said["window"]))
        self.said["window"] = [str(first), str(last)]
        return first, last

    def hear(self, mark, ask):
        """What a calendar says or, when the tape plays, what it said then."""
        if self.playing:
            said = self.said.get(mark, "not on the tape")
            if isinstance(said, str):
                raise Broken(said)
            return [Event(*e[:2], datetime.fromisoformat(e[2]), datetime.fromisoformat(e[3]) if e[3] else None, *e[4:]) for e in said]
        try:
            got = ask()
        except (Broken, Closed) as e:
            self.said[mark] = f"{type(e).__name__}: {e}"
            raise
        self.said[mark] = [[t, v, s.isoformat("T", "minutes"), e and e.isoformat("T", "minutes"), *more] for t, v, s, e, *more in map(astuple, got)]
        return got

    def save(self, file):
        file.write_bytes(gzip.compress(json.dumps(self.said, ensure_ascii=False, separators=(",", ":")).encode(), 6))


class Shelf:
    """Pages as they were answered. Give it a file to keep them in, or a folder of such files to play them back."""

    def __init__(self, path):
        self.playing, self.lock, self.index, self.ends, self.files = path.is_dir(), threading.Lock(), {}, {}, []
        for f in sorted(path.glob("*.zip")) if self.playing else []:
            z = zipfile.ZipFile(f)
            self.files.append(z)
            for url, said in json.loads(z.read("index.json")).items():
                if not isinstance(said, str):
                    self.index.setdefault(url, (*said, z))
                    self.ends.setdefault(said[1], (*said, z))
        self.size = 0
        if not self.playing:
            self.files.append(zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED))

    def read(self, url):
        """A page as it was answered then: (status, address it ended at, kind, bytes)."""
        said = self.index.get(url) or self.ends.get(url)
        if not said:
            raise Broken("not on the shelf")
        status, at, kind, name, z = said
        with self.lock:
            return status, at, kind, z.read(name)

    def put(self, url, status, at, kind, body):
        name = hashlib.sha256(url.encode()).hexdigest()[:20]
        body = lean(body) if "html" in kind else body[:3_000_000]
        with self.lock:
            if url not in self.index:
                self.files[0].writestr(name, body)
                self.index[url], self.size = [status, at, kind, name], self.files[0].fp.tell()

    def close(self):
        self.files[0].writestr("index.json", json.dumps(self.index))
        self.files[0].close()


def lean(body):
    """A page without what no reader looks at: styles, drawings, and programs that do not mention an event."""
    body = re.sub(rb"<(style|svg)\b.*?</\1\s*>", b"", body, flags=re.S | re.I)
    body = re.sub(rb"<script\b[^>]*>(?:(?!</script).)*</script\s*>", lambda m: m[0] if re.search(rb"event|calendar|20(26|27)-", m[0], re.I) else b"", body, flags=re.S | re.I)
    return re.sub(rb"data:[a-z]+/[\w.+-]+;base64,[\w+/=]{200,}", b"", body)[:1_500_000]
