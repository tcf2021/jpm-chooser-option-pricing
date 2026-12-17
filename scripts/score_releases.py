"""Rebuild the historical JPM IR release inputs, retaining evidence but no article text."""
import argparse
import hashlib
import re
import time
from datetime import datetime
from pathlib import Path

import pandas as pd
import requests
from bs4 import BeautifulSoup

from prepare_week2 import save

SITE = "https://www.jpmorganchase.com"
RELEASE = re.compile(re.escape(SITE) + r"/ir/news/20(?:1[89]|2[0-4])/.+")
POSITIVE = {"increase", "increased", "increases", "growth", "improve", "improved",
            "improvement", "strong", "stronger", "gains", "profit", "profits", "raised"}
NEGATIVE = {"decline", "declines", "declined", "loss", "losses", "cut", "cuts", "decrease",
            "decreased", "suspend", "suspends", "suspended", "suspension", "penalty", "penalties",
            "adverse", "weak", "weaker", "reject", "downgrade"}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def extract(page, url):
    html = BeautifulSoup(page, "html.parser")
    stamp = html.select_one("p.date")
    if stamp is None or html.h1 is None:
        raise ValueError(f"Missing date or headline: {url}")
    date = datetime.strptime(stamp.get_text(strip=True), "%B %d, %Y").date()
    headline = html.h1.get_text(" ", strip=True)
    lead = next((p.get_text(" ", strip=True) for p in stamp.find_all_next("p")
                 if p.get_text(strip=True)), "")
    if not headline or not lead:
        raise ValueError(f"Empty release: {url}")
    text = " ".join((headline + " " + lead).lower().split())
    words = re.findall("[a-z]+", text)
    return {
        "published_date": date, "url": url, "text_sha256": digest(text.encode()),
        "positive_hits": sum(w in POSITIVE for w in words),
        "negative_hits": sum(w in NEGATIVE for w in words),
    }


def fetch(url):
    response = requests.get(url, timeout=(10, 45))
    response.raise_for_status()
    return response.content


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=Path("data/ir_cache"))
    parser.add_argument("--out", type=Path, default=Path("data/news.csv"))
    args = parser.parse_args()
    args.cache.mkdir(parents=True, exist_ok=True)
    sitemap = args.cache / "sitemap.xml"
    if not sitemap.exists():
        sitemap.write_bytes(fetch(SITE + "/sitemap.xml"))
    locations = BeautifulSoup(sitemap.read_bytes(), "xml").find_all("loc")
    urls = sorted({loc.text for loc in locations if RELEASE.fullmatch(loc.text)})
    if not urls:
        raise ValueError("No historical IR releases in sitemap")
    rows = []
    for url in urls:
        page = args.cache / (digest(url.encode()) + ".html")
        if not page.exists():
            time.sleep(1)
            body = fetch(url)
            row = extract(body, url)
            page.write_bytes(body)
        else:
            row = extract(page.read_bytes(), url)
        rows.append(row)
    news = pd.DataFrame(rows).sort_values(["published_date", "url"])
    news = news.drop_duplicates(["published_date", "text_sha256"])
    save(news.set_index("published_date"), args.out)
    print(f"{len(urls)} source pages, {len(news)} unique releases")


if __name__ == "__main__":
    main()
