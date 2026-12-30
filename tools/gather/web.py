"""Reads public pages the polite way: what robots.txt closes stays closed, one request at a time per site, a second apart, or as long as robots.txt asks for."""
import gzip
import json
import re
import socket
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib
from collections import Counter

AGENT = "Mozilla/5.0 (compatible; EveningCalendar/1.0)"
CAP = 6_000_000
# Sites whose terms keep programs out, whoever's page leads there. (Ticketmaster has a door of its own for programs, app.ticketmaster.com.)
TERMS = re.compile(r"(^|\.)(meetup|creativeloafing|eventbrite|seatgeek|edmtrain|luma|jambase|do\d{3}|donyc|dothebay|dopdx|dosd|dolosangeles|allevents|funcheap|sporcle|themoth|salsavida|cdss|kpbs|kazu|outxout|karaokecrowd|groupmuse|pinotspalette|volosports|sierraclub|thebostoncalendar|sdvisualarts|sunsettrivia|bandsintown|geekwire|shepherdexpress|visitnaplesfl|ticketweb|livenation|atgtickets|prekindle|facebook|instagram)\.(com|org|net|in|co|ca|co\.uk)$|(^|\.)lu\.ma$|^(www\.)?ticketmaster\.", re.I)


_asked, _known, _few = socket.getaddrinfo, {}, threading.Semaphore(24)


def _where(host, *more, **how):
    """Asks for the address of a site once, and not for hundreds at the same time, which name servers do not like."""
    key = host, *more, *sorted(how.items())
    if key not in _known:
        with _few:
            for turn in range(3):
                try:
                    _known[key] = _asked(host, *more, **how)
                    break
                except socket.gaierror as e:
                    if e.errno != socket.EAI_AGAIN or turn == 2:
                        raise
                    time.sleep(1 + 2 * turn)
    return _known[key]


socket.getaddrinfo = _where


class Closed(Exception):
    """robots.txt or the terms of a site ask machines to stay out of this page."""


def trusted():
    """How a site proves who it is. Python on Windows knows only some of the authorities that vouch for sites; certifi, where it is installed, brings the rest."""
    context = ssl.create_default_context()
    try:
        import certifi
    except ImportError:
        return context
    context.load_verify_locations(certifi.where())
    return context


class Onward(urllib.request.HTTPRedirectHandler):
    """Follows where a page sends its visitors, but not to a site that keeps programs out."""

    def redirect_request(self, request, answer, code, message, headers, link):
        if TERMS.search(urllib.parse.urlsplit(link).hostname or ""):
            raise Closed(link)
        return super().redirect_request(request, answer, code, message, headers, link)


class Broken(Exception):
    """The page did not answer, or not with what was asked for."""


def rules(text):
    """What robots.txt says to everyone, as [(allowed, pattern, length)], and how long to wait between two pages."""
    agents, fresh, out, wait = [], True, [], 0
    for line in text.splitlines():
        key, _, value = line.split("#")[0].partition(":")
        key, value = key.strip().lower(), value.strip()
        if key == "user-agent":
            if not fresh:
                agents, fresh = [], True
            agents.append(value)
        elif key in ("allow", "disallow", "crawl-delay"):
            fresh = False
            if "*" not in agents or not value:
                continue
            if key == "crawl-delay":
                try:
                    wait = float(value)
                except ValueError:
                    pass
            else:
                end = value.endswith("$")
                pattern = ".*".join(re.escape(urllib.parse.unquote(p)) for p in value.rstrip("$").split("*"))
                out.append((key == "allow", re.compile(pattern + ("$" if end else "")), len(value)))
    return out, wait


def open_to(path, said):
    """The longest rule that fits decides, and a tie goes to the open door (RFC 9309)."""
    path, best = urllib.parse.unquote(path), (0, True)
    for allowed, pattern, length in said:
        if pattern.match(path):
            best = max(best, (length, allowed))
    return best[1]


class Web:
    def __init__(self, gap=1.0, wait=20, shelf=None, patience=120):
        """gap: seconds between two pages of one site. wait: for one answer. patience: how long one site that asks for more than ten seconds between two pages may take in all."""
        self.gap, self.wait, self.shelf, self.patience = gap, wait, shelf, patience
        self.slow = {}  # {site: seconds}, those that ask for more than ten
        self.sites, self.lock, self.told = {}, threading.Lock(), Counter()
        self.houses, self.own = {}, threading.local()
        self.notes, self.deep = {}, 100  # what single events' pages said, and how many of them one calendar may open in a day
        self.opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=trusted()), urllib.request.HTTPCookieProcessor(), Onward())

    def asked(self):
        """How many pages the one who asks this has asked for so far, each reader of a calendar for itself."""
        return getattr(self.own, "asked", 0)

    def half(self):
        """(pages that gave no answer, pages that did) of the calendar that is being read. Each reader of a calendar has its own two."""
        if not hasattr(self.own, "half"):
            self.own.half = set(), set()
        return self.own.half

    def _site(self, url):
        p = urllib.parse.urlsplit(url)
        key = f"{p.scheme}://{p.netloc}"
        with self.lock:
            return self.sites.setdefault(key, {"root": key, "lock": threading.Lock(), "next": 0.0, "said": None, "gap": self.gap})

    def _house(self, url):
        """Many small sites live in the same few houses (Squarespace, Wix, GoDaddy), which close the door when too many knock at once. A few at a time may."""
        p = urllib.parse.urlsplit(url)
        try:
            at = socket.getaddrinfo(p.hostname, p.port or (443 if p.scheme == "https" else 80), 0, socket.SOCK_STREAM)[0][4][0]
        except (OSError, UnicodeError):
            at = p.hostname
        with self.lock:
            return self.houses.setdefault(at, threading.Semaphore(3))

    def _read(self, url, accept, cap, send=None, **more):
        """One page: (status, address it ended at, kind, bytes), or as it was on an earlier visit when a shelf plays it back (tape.py)."""
        return self.shelf.read(url) if self.shelf else self._ask(url, accept, cap, send, **more)

    def _ask(self, url, accept, cap, send=None, **more):
        """Some calendars take their question as JSON (send), with a word of their own in the headers (more)."""
        if send is not None:
            more["Content-Type"] = "application/json"
        request = urllib.request.Request(url, None if send is None else json.dumps(send).encode(), {"User-Agent": AGENT, "Accept": accept, "Accept-Encoding": "gzip", "Accept-Language": "en-US,en;q=0.8", **more})
        self.told["asked"] += 1
        self.own.asked = self.asked() + 1
        try:
            with self._house(url), self.opener.open(request, timeout=self.wait) as a:
                body = a.read(cap + 1)
                self.told["bytes"] += len(body)
                if len(body) > cap:
                    raise Broken("too big")
                if a.headers.get("Content-Encoding", "").lower() == "gzip":
                    body = zlib.decompressobj(31).decompress(body, 8 * cap)
                changed = re.search(r"\b20(?!0[0-4])\d\d\b", a.headers.get("Last-Modified", ""))
                return a.status, a.url, a.headers.get("Content-Type", "") + (f"; changed={changed[0]}" if changed else ""), body
        except urllib.error.HTTPError as e:
            with e:
                body = b""
                try:
                    body = e.read(200_000)
                    if e.headers.get("Content-Encoding", "").lower() == "gzip":
                        body = gzip.decompress(body)
                except Exception:  # what a server says beside its "no" may be cut short in as many ways as a page
                    pass
                return e.code, url, e.headers.get("Content-Type", ""), body
        except Closed:
            raise
        except (OSError, socket.timeout, ValueError, EOFError, zlib.error) as e:
            raise Broken(f"{type(e).__name__}: {str(e)[:90]}") from None
        except Exception as e:  # http.client has a dozen ways to say that a server talks nonsense
            raise Broken(f"{type(e).__name__}: {str(e)[:90]}") from None

    def _turn(self, site):
        """Waits until a site's pause is over. One that asks for ten minutes gets them, and is asked for only as many pages as our patience allows."""
        now = time.monotonic()
        if not self.shelf:
            if site["gap"] > 10 and site["next"] > site.setdefault("until", now + self.patience):
                raise Broken(f"asks for {site['gap']:.0f} seconds between two pages")
            if site["next"] > now:
                time.sleep(site["next"] - now)
        site["next"] = time.monotonic() + site["gap"]

    def _said(self, site):
        if site["said"] is None:
            try:
                status, _, _, body = self._read(site["root"] + "/robots.txt", "text/plain", 500_000)
            except Broken as e:
                site["said"] = ([] if self.shelf else e)
            else:
                site["next"] = time.monotonic() + site["gap"]
                if status >= 500 or status == 429:
                    site["said"] = Broken(f"robots.txt answered {status}")
                else:
                    said, wait = rules(body.decode("utf-8", "replace")) if status < 300 else ([], 0)
                    site["said"], site["gap"] = said, max(site["gap"], wait)
                    if wait > 10:
                        self.slow[urllib.parse.urlsplit(site["root"]).netloc] = wait
        if isinstance(site["said"], Broken):
            raise site["said"]
        return site["said"]

    def get(self, url, accept="text/html,application/xhtml+xml;q=0.9,*/*;q=0.5", cap=CAP, **ask):
        """(status, address it ended at, kind, bytes). Raises Closed or Broken."""
        url = urllib.parse.quote(url, safe=":/?&=%#,;+@!$'()*[]~|{}\"")
        url = url.replace("|", "%7C").replace("{", "%7B").replace("}", "%7D").replace('"', "%22")
        if TERMS.search(urllib.parse.urlsplit(url).hostname or ""):
            raise Closed(url)
        for turn in range(3):
            site = self._site(url)
            p = urllib.parse.urlsplit(url)
            with site["lock"]:
                if not open_to((p.path or "/") + (f"?{p.query}" if p.query else ""), self._said(site)):
                    self.told["closed"] += 1
                    raise Closed(url)
                self._turn(site)
                status, at, kind, body = self._read(url, accept, cap, **ask)
            if TERMS.search(urllib.parse.urlsplit(at).hostname or ""):
                raise Closed(at)
            if status in (429, 503) and turn < 2:
                self.told["asked to wait"] += 1
                time.sleep(0 if self.shelf else 8 * (turn + 1))
                continue
            return status, at, kind, body
        raise Broken("asked to wait")

    def text(self, url, **k):
        status, at, kind, body = self.get(url, **k)
        if status != 200:
            raise Broken(f"answered {status}")
        found, changed = re.search(r"charset=[\"']?([\w-]+)", kind), re.search(r"changed=(\d+)", kind)
        try:
            said = body.decode(found[1] if found else "utf-8", "replace")
        except LookupError:
            said = body.decode("utf-8", "replace")
        if changed and re.search(r"<html|<body", said[:5000], re.I):  # what the server knows about the page's age, where the page would say it itself
            said += f'<meta property="article:modified_time" content="{changed[1]}">'
        return said, at

    def json(self, url, missing=None, **ask):
        status, _, _, body = self.get(url, accept="application/json,*/*;q=0.5", **ask)
        if status == 404 and missing is not None:
            return missing
        if status != 200:
            raise Broken(f"answered {status}")
        try:
            return json.loads(body)
        except ValueError:
            raise Broken("not JSON: " + body[:60].decode("utf-8", "replace").replace("\n", " ")) from None


class Visit(Web):
    """One visit to one site: what was read in it once is not asked for again."""

    def __init__(self, web):
        self.__dict__.update(web.__dict__)
        self.read, self.until, self.notes, self.deep = {}, time.monotonic() + 90, {}, 3

    def get(self, url, **how):
        if url not in self.read:
            if time.monotonic() > self.until:
                raise Broken("took too long")
            self.read[url] = said = super().get(url, **how)
            self.read.setdefault(said[1], said)  # an address it was sent on to
        return self.read[url]
