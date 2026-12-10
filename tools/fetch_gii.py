#!/usr/bin/env python3
"""Download every federal law from gesetze-im-internet.de (GII).

Source: the official, free table of contents
  https://www.gesetze-im-internet.de/gii-toc.xml
which lists one xml.zip per law. Each zip holds one XML file in the
gii-norm DTD (https://www.gesetze-im-internet.de/dtd/1.01/gii-norm.dtd).

The data are published by the Bundesministerium der Justiz and juris
GmbH free of charge. Laws themselves are not protected by copyright
(Section 5 UrhG, amtliche Werke).

Output layout (outside the git repo, shared by every worktree):
  $DELAW_DATA/raw/gii/gii-toc.xml
  $DELAW_DATA/raw/gii/<slug>.xml      one file per law
  $DELAW_DATA/raw/gii/manifest.json   slug -> title, url, sha256, file

Usage: python3 tools/fetch_gii.py [--workers 4] [--only slug,slug]
Re-running skips laws already on disk unless --force is given.
"""
import argparse
import concurrent.futures as cf
import hashlib
import io
import json
import os
import re
import sys
import time
import urllib.request
import xml.etree.ElementTree as ET
import zipfile

TOC_URL = "https://www.gesetze-im-internet.de/gii-toc.xml"
UA = "lean-german-law/0.1 (research; open-source)"


def data_dir():
    d = os.environ.get("DELAW_DATA") or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")
    return d


def get(url, tries=4):
    for k in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.read()
        except Exception as e:  # noqa: BLE001
            if k == tries - 1:
                raise
            time.sleep(2 * (k + 1))
    return b""


def slug_of(link):
    m = re.search(r"gesetze-im-internet\.de/([^/]+)/xml\.zip", link)
    return m.group(1) if m else None


def fetch_one(item, outdir, force):
    slug = item["slug"]
    path = os.path.join(outdir, slug + ".xml")
    if os.path.exists(path) and not force:
        with open(path, "rb") as f:
            b = f.read()
        return slug, hashlib.sha256(b).hexdigest(), "cached"
    raw = get(item["url"].replace("http://", "https://"))
    z = zipfile.ZipFile(io.BytesIO(raw))
    xmls = [n for n in z.namelist() if n.lower().endswith(".xml")]
    if len(xmls) != 1:
        raise RuntimeError(f"{slug}: expected one xml, got {xmls}")
    b = z.read(xmls[0])
    with open(path, "wb") as f:
        f.write(b)
    time.sleep(0.1)  # be polite
    return slug, hashlib.sha256(b).hexdigest(), xmls[0]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--only", default="")
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    outdir = os.path.join(data_dir(), "raw", "gii")
    os.makedirs(outdir, exist_ok=True)
    toc = get(TOC_URL)
    with open(os.path.join(outdir, "gii-toc.xml"), "wb") as f:
        f.write(toc)
    items = []
    for it in ET.fromstring(toc).iter("item"):
        link = it.findtext("link")
        slug = slug_of(link or "")
        if slug:
            items.append({"slug": slug, "title": it.findtext("title"), "url": link})
    if a.only:
        keep = set(a.only.split(","))
        items = [i for i in items if i["slug"] in keep]
    print(f"{len(items)} laws in TOC", file=sys.stderr)
    manifest, errors = {}, {}
    with cf.ThreadPoolExecutor(a.workers) as ex:
        futs = {ex.submit(fetch_one, i, outdir, a.force): i for i in items}
        for n, fu in enumerate(cf.as_completed(futs), 1):
            i = futs[fu]
            try:
                slug, sha, name = fu.result()
                manifest[slug] = {"title": i["title"], "url": i["url"],
                                  "sha256": sha, "zipEntry": name}
            except Exception as e:  # noqa: BLE001
                errors[i["slug"]] = repr(e)
            if n % 500 == 0:
                print(f"  {n}/{len(items)}", file=sys.stderr)
    if not a.only:
        with open(os.path.join(outdir, "manifest.json"), "w") as f:
            json.dump({"source": TOC_URL, "fetched": time.strftime("%Y-%m-%d"),
                       "laws": dict(sorted(manifest.items())),
                       "errors": errors}, f, ensure_ascii=False, indent=1)
    print(f"done: {len(manifest)} ok, {len(errors)} errors", file=sys.stderr)
    for k, v in list(errors.items())[:20]:
        print(f"  ERR {k}: {v}", file=sys.stderr)


if __name__ == "__main__":
    main()
