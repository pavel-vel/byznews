import hashlib
import json
import re
import unicodedata
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit


DATA = Path(__file__).resolve().parents[1] / "data"
CATEGORIES = ("lecture", "conference", "publication", "call", "announcement", "podcast")
TRACKERS = {"fbclid", "gclid", "mc_cid", "mc_eid"}


def plain(text):
    return " ".join(text.split())


def canonical(url):
    if not url or re.search(r"[\s\\]", url):
        raise ValueError(f"Invalid source URL: {url!r}")
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname or parts.username is not None or parts.port is not None:
        raise ValueError(f"Expected a public HTTPS source URL: {url!r}")
    query = [
        (key, value) for key, value in parse_qsl(parts.query, keep_blank_values=True)
        if key.casefold() not in TRACKERS and not key.casefold().startswith("utm_")
    ]
    return urlunsplit((parts.scheme, parts.netloc.lower(), parts.path or "/", urlencode(sorted(query)), parts.fragment))


def validate_date(value):
    if not re.fullmatch(r"\d{4}(?:-\d{2}(?:-\d{2})?)?", value):
        raise ValueError(f"Invalid ISO date: {value!r}")
    date.fromisoformat(value + {4: "-01-01", 7: "-01", 10: ""}[len(value)])


@dataclass(frozen=True)
class Entry:
    source: str
    title: str
    category: str
    url: str
    description: str
    published: str | None = None
    event: str | None = None

    def clean(self, sources):
        if self.source not in sources or self.category not in CATEGORIES:
            raise ValueError(f"Unknown source or category for {self.title!r}")
        title, description = plain(self.title), plain(self.description)
        if not title or len(title) > 400 or not description or len(description) > 400:
            raise ValueError(f"Invalid title or description for {self.source}")
        for value in (self.published, self.event):
            if value is not None:
                validate_date(value)
        return Entry(self.source, title, self.category, canonical(self.url), description, self.published, self.event)


def url_key(url):
    parts = urlsplit(url)
    return (parts.netloc.removeprefix("www."), parts.path.rstrip("/"), parts.query, parts.fragment)


def dated_title(item):
    title = unicodedata.normalize("NFKC", item["title"]).casefold()
    return (tuple(re.findall(r"\w+", title)), item["event"] or item["published"])


def merge(archive, entries, sources, today):
    by_id = {}
    by_url = {}
    by_title = {}
    refreshed = set()

    def index(item):
        by_id[item["id"]] = item
        by_url[url_key(item["url"])] = item["id"]
        if dated_title(item)[1]:
            by_title[dated_title(item)] = item["id"]

    for item in archive:
        record = dict(item)
        key, first_seen = record.pop("id"), record.pop("first_seen")
        validate_date(first_seen)
        if key in by_id:
            raise ValueError(f"Duplicate ID in archive: {key}")
        clean = asdict(Entry(**record).clean(sources))
        index({**clean, "id": key, "first_seen": first_seen})

    for entry in entries:
        new = asdict(entry.clean(sources))
        address = url_key(new["url"])
        key = by_url.get(address) or by_title.get(dated_title(new))
        if key is not None:
            old = by_id[key]
            direct = urlsplit(old["url"]).hostname == "bsky.app" and urlsplit(new["url"]).hostname != "bsky.app"
            same_record = old["source"] == new["source"] and address == url_key(old["url"])
            current = new if direct or (same_record and key not in refreshed) else old
            index({
                **current, "id": key, "first_seen": old["first_seen"],
                "published": current["published"] or old["published"] or new["published"],
                "event": current["event"] or old["event"] or new["event"],
            })
            by_url[address] = key
            refreshed.add(key)
            continue
        key = hashlib.sha256(repr(address).encode()).hexdigest()[:20]
        index({**new, "id": key, "first_seen": today})
        refreshed.add(key)

    return sorted(by_id.values(), key=lambda item: item["id"])


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path, value):
    text = json.dumps(value, ensure_ascii=False, indent=2) + "\n"
    if path.exists() and path.read_text(encoding="utf-8") == text:
        return False
    temporary = path.with_suffix(".tmp")
    temporary.write_text(text, encoding="utf-8", newline="\n")
    temporary.replace(path)
    return True
