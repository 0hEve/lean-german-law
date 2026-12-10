#!/usr/bin/env python3
"""Download the current text of every federal law from NeuRIS.

Source: the free public API of rechtsinformationen.bund.de (test
phase), no key needed. Docs: https://docs.rechtsinformationen.bund.de/
OpenAPI: https://docs.rechtsinformationen.bund.de/v3/api-docs

Steps:
 1. List all legislation: GET /v1/legislation with
    mostRelevantOn=<today> (exactly one expression per work: the one in
    force today, else the next upcoming, else the most recent),
    sort=legislationIdentifier (stable paging), size=300 (the maximum).
 2. For each expression:
    - GET the expression JSON (metadata: standangabe, hasPart, encodings),
    - GET regelungstext-1.xml (LegalDocML.de, the main text),
    - GET every anlage-regelungstext-N.xml the main text links to
      (Anlagen / Anhänge are separate files in LegalDocML.de).
    HTML, images and PDFs are not stored.

Politeness: at most --workers (default 4) concurrent requests and at
most --rps (default 6) requests per second in total; the documented
limit is about 600 per minute per IP. A 429 is retried after its
Retry-After header; other errors with exponential backoff.

Output layout (outside the git repo, shared by every worktree):
  $DELAW_DATA/raw/neuris/listing.json        the listing, one item per work
  $DELAW_DATA/raw/neuris/docs/<key>/expression.json
  $DELAW_DATA/raw/neuris/docs/<key>/regelungstext-1.xml
  $DELAW_DATA/raw/neuris/docs/<key>/anlage-regelungstext-N.xml
  $DELAW_DATA/raw/neuris/manifest.json       key -> eli, files, sha256
<key> is the work ELI without "eli/bund/", "/" replaced by "_"
(eli/bund/bgbl-1/1975/s1760 -> bgbl-1_1975_s1760).

Usage: python3 -I tools/fetch_neuris.py [--workers 4] [--rps 6]
       [--only key,key] [--force] [--date YYYY-MM-DD] [--relist]
       [--bulk snapshot.zip] [--manifest-only]
Re-running skips files already on disk unless --force is given, so an
interrupted run resumes. --bulk fills missing XML from the snapshot ZIP
of GET /v1/bulk-zip-links (about 670 MB) instead of the API.
Each request has a socket timeout of 60 s and a total deadline of
180 s (a stalled response is cut and retried).

TLS: the macOS system Python (LibreSSL 2.8.3) fails the handshake with
the NeuRIS host. Run this script with a Python linked against OpenSSL
(e.g. Homebrew python3). The parser and the comparison use only the
files on disk and run on any Python 3.9+.
"""
import argparse
import concurrent.futures as cf
import hashlib
import json
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

BASE = "https://testphase.rechtsinformationen.bund.de"
UA = "lean-german-law/0.1 (research; open-source; stdlib urllib)"


def data_dir():
    return os.environ.get("DELAW_DATA") or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")


class Throttle:
    """Global spacing between request starts (requests per second)."""

    def __init__(self, rps):
        self.gap = 1.0 / rps
        self.lock = threading.Lock()
        self.next = 0.0

    def wait(self):
        with self.lock:
            now = time.monotonic()
            t = max(now, self.next)
            self.next = t + self.gap
        d = t - time.monotonic()
        if d > 0:
            time.sleep(d)


THROTTLE = Throttle(6)
STATS = {"requests": 0, "429": 0, "retries": 0}
DEADLINE = 180


def get(url, tries=6):
    """GET url -> bytes. None on 404. Retries 429 (Retry-After) and
    transient errors with exponential backoff."""
    if url.startswith("/"):
        url = BASE + url
    delay = 2.0
    for k in range(tries):
        THROTTLE.wait()
        STATS["requests"] += 1
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=60) as r:
                # the socket timeout bounds each read, not the whole body;
                # a trickling response is cut off after DEADLINE seconds
                t0, chunks = time.monotonic(), []
                while True:
                    b = r.read(1 << 16)
                    if not b:
                        return b"".join(chunks)
                    chunks.append(b)
                    if time.monotonic() - t0 > DEADLINE:
                        raise TimeoutError(f"body not complete after {DEADLINE}s")
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            if k == tries - 1:
                raise
            if e.code == 429:
                STATS["429"] += 1
                ra = e.headers.get("Retry-After") or "5"
                try:
                    wait = float(ra)
                except ValueError:
                    wait = 5.0
                time.sleep(max(wait, 1.0))
                continue
            STATS["retries"] += 1
            time.sleep(delay)
            delay *= 2
        except Exception:  # noqa: BLE001  (timeouts, resets)
            if k == tries - 1:
                raise
            STATS["retries"] += 1
            time.sleep(delay)
            delay *= 2
    return None


def key_of(work_eli):
    return re.sub(r"^eli/bund/", "", work_eli).replace("/", "_")


def list_all(date):
    items, page, total = [], 0, None
    while True:
        q = urllib.parse.urlencode({"mostRelevantOn": date, "sort": "legislationIdentifier",
                                    "size": 300, "pageIndex": page})
        d = json.loads(get(f"/v1/legislation?{q}"))
        total = d["totalItems"]
        items.extend(m["item"] for m in d["member"])
        print(f"  listing page {page}: {len(items)}/{total}", file=sys.stderr)
        if not d.get("view", {}).get("next") or not d["member"]:
            break
        page += 1
    return items, total


def xml_url(item):
    for e in item.get("encoding") or []:
        if e.get("encodingFormat") == "application/xml":
            return e["contentUrl"]
    return None


ANLAGE_HREF = re.compile(r'href="[^"]*/([a-z-]*anlage[a-z-]*-\d+\.xml)"')


def save(path, b):
    tmp = path + ".part"
    with open(tmp, "wb") as f:
        f.write(b)
    os.replace(tmp, path)


def fetch_one(item, outdir, force):
    work = item["exampleOfWork"]["legislationIdentifier"]
    key = key_of(work)
    d = os.path.join(outdir, key)
    os.makedirs(d, exist_ok=True)
    files = {}

    def need(name):
        return force or not os.path.exists(os.path.join(d, name))

    # expression metadata
    if need("expression.json"):
        b = get(item["@id"])
        if b is None:
            raise RuntimeError("expression 404")
        save(os.path.join(d, "expression.json"), b)
    # main text
    url = xml_url(item)
    if url is None:
        raise RuntimeError("no xml encoding")
    base = url.rsplit("/", 1)[0]
    if need("regelungstext-1.xml"):
        b = get(url)
        if b is None:
            raise RuntimeError("regelungstext 404")
        save(os.path.join(d, "regelungstext-1.xml"), b)
    with open(os.path.join(d, "regelungstext-1.xml"), "rb") as f:
        main = f.read()
    files["regelungstext-1.xml"] = main
    # Anlagen linked from the main text
    missing = []
    for name in sorted(set(ANLAGE_HREF.findall(main.decode("utf-8", "replace")))):
        if need(name):
            b = get(f"{base}/{name}")
            if b is None:
                missing.append(name)
                continue
            save(os.path.join(d, name), b)
        with open(os.path.join(d, name), "rb") as f:
            files[name] = f.read()
    return key, {
        "work": work,
        "expression": item["legislationIdentifier"],
        "manifestation": base.replace("/v1/legislation/", ""),
        "abbreviation": item.get("abbreviation"),
        "files": {n: {"sha256": hashlib.sha256(b).hexdigest(), "bytes": len(b)}
                  for n, b in files.items()},
        "missing": missing,
    }


def fill_from_bulk(items, outdir, zpath):
    """Fill missing regelungstext/Anlage XML from the bulk snapshot ZIP
    (GET /v1/bulk-zip-links, dataset "legislation"). Used when the API is
    too slow. Takes the manifestation the listing names; if the snapshot
    holds another manifestation of the same expression, the latest one.
    expression.json is not in the snapshot; it still comes from the API."""
    import zipfile
    z = zipfile.ZipFile(zpath)
    by_dir = {}
    for n in z.namelist():
        if n.endswith(".xml"):
            dpath, name = n.rsplit("/", 1)
            by_dir.setdefault(dpath, []).append(name)
    by_expr = {}
    for dpath in by_dir:
        by_expr.setdefault(dpath.rsplit("/", 1)[0], []).append(dpath)
    filled = notfound = 0
    for item in items:
        d = os.path.join(outdir, key_of(item["exampleOfWork"]["legislationIdentifier"]))
        if os.path.exists(os.path.join(d, "regelungstext-1.xml")):
            continue
        url = xml_url(item) or ""
        mdir = url.rsplit("/", 1)[0].replace("/v1/legislation/", "")
        if mdir not in by_dir:
            alts = sorted(by_expr.get(item["legislationIdentifier"], []))
            if not alts:
                notfound += 1
                continue
            mdir = alts[-1]
        names = by_dir[mdir]
        if "regelungstext-1.xml" not in names:
            notfound += 1
            continue
        os.makedirs(d, exist_ok=True)
        for name in names:
            if name == "regelungstext-1.xml" or "anlage" in name:
                save(os.path.join(d, name), z.read(f"{mdir}/{name}"))
        with open(os.path.join(d, "bulk-source.txt"), "w") as f:
            f.write(f"{os.path.basename(zpath)}:{mdir}\n")
        filled += 1
    print(f"bulk: filled {filled}, not in snapshot {notfound}", file=sys.stderr)


def scan_manifest(items, outdir):
    """manifest from what is on disk, one entry per listing item."""
    docs, missing = {}, []
    for item in items:
        k = key_of(item["exampleOfWork"]["legislationIdentifier"])
        d = os.path.join(outdir, k)
        if not os.path.exists(os.path.join(d, "regelungstext-1.xml")):
            missing.append(k)
            continue
        files = {}
        for name in sorted(os.listdir(d)):
            if name.endswith(".part"):
                continue
            with open(os.path.join(d, name), "rb") as f:
                b = f.read()
            files[name] = {"sha256": hashlib.sha256(b).hexdigest(), "bytes": len(b)}
        src = "api"
        if "bulk-source.txt" in files:
            with open(os.path.join(d, "bulk-source.txt")) as f:
                src = "bulk " + f.read().strip()
        docs[k] = {"expression": item["legislationIdentifier"],
                   "abbreviation": item.get("abbreviation"), "xmlFrom": src,
                   "hasExpressionJson": "expression.json" in files, "files": files}
    return docs, missing


def main():
    global THROTTLE
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--rps", type=float, default=6.0)
    ap.add_argument("--only", default="")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--date", default=time.strftime("%Y-%m-%d"))
    ap.add_argument("--relist", action="store_true", help="re-download the listing")
    ap.add_argument("--manifest-only", action="store_true",
                    help="fetch nothing; rewrite manifest.json from the files on disk")
    ap.add_argument("--bulk", default="", help="fill missing XML from this bulk ZIP, then "
                    "fetch only what is still missing from the API")
    a = ap.parse_args()
    a.workers = min(a.workers, 4)
    THROTTLE = Throttle(min(a.rps, 9.0))
    root = os.path.join(data_dir(), "raw", "neuris")
    outdir = os.path.join(root, "docs")
    os.makedirs(outdir, exist_ok=True)
    lp = os.path.join(root, "listing.json")
    if os.path.exists(lp) and not a.relist:
        with open(lp, encoding="utf-8") as f:
            listing = json.load(f)
    else:
        items, total = list_all(a.date)
        listing = {"source": BASE + "/v1/legislation", "mostRelevantOn": a.date,
                   "fetched": time.strftime("%Y-%m-%dT%H:%M:%S"),
                   "totalItems": total, "items": items}
        with open(lp, "w", encoding="utf-8") as f:
            json.dump(listing, f, ensure_ascii=False)
    items = listing["items"]
    works = [i["exampleOfWork"]["legislationIdentifier"] for i in items]
    if len(set(works)) != len(works):
        print(f"WARNING: {len(works) - len(set(works))} duplicate works in listing",
              file=sys.stderr)
    if a.only:
        keep = set(a.only.split(","))
        items = [i for i in items if key_of(i["exampleOfWork"]["legislationIdentifier"]) in keep]
    if a.bulk:
        fill_from_bulk(items, outdir, a.bulk)
    if a.manifest_only:
        items = []
    print(f"{len(items)} expressions to fetch", file=sys.stderr)
    manifest, errors = {}, {}
    t0 = time.time()
    with cf.ThreadPoolExecutor(a.workers) as ex:
        futs = {ex.submit(fetch_one, i, outdir, a.force): i for i in items}
        for n, fu in enumerate(cf.as_completed(futs), 1):
            i = futs[fu]
            try:
                k, m = fu.result()
                manifest[k] = m
            except Exception as e:  # noqa: BLE001
                errors[i["legislationIdentifier"]] = repr(e)
            if n % 250 == 0:
                print(f"  {n}/{len(items)}  {STATS}  {time.time() - t0:.0f}s", file=sys.stderr)
    if not a.only:
        docs, missing = scan_manifest(listing["items"], outdir)
        size = sum(f["bytes"] for m in docs.values() for f in m["files"].values())
        with open(os.path.join(root, "manifest.json"), "w", encoding="utf-8") as f:
            json.dump({"source": BASE, "mostRelevantOn": listing["mostRelevantOn"],
                       "fetched": time.strftime("%Y-%m-%d"), "bytesStored": size,
                       "docs": docs, "missing": missing, "errors": errors},
                      f, ensure_ascii=False, indent=1)
    print(f"done: {len(manifest)} ok, {len(errors)} errors, {STATS}", file=sys.stderr)
    for k, v in list(errors.items())[:20]:
        print(f"  ERR {k}: {v}", file=sys.stderr)


if __name__ == "__main__":
    main()
