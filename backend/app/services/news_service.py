"""Real RSS/Atom News Ingestion Service.

Never fabricates headlines. Surfaces honest source_status:
- live: fetched successfully from real RSS feeds
- stale_cache: remote feeds failed/unreachable, returning previously cached articles with original dates
- unavailable: no live fetch succeeded and no cached articles exist
"""
from __future__ import annotations

import html
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

import httpx
from sqlalchemy.orm import Session

from app.models.ecosystem_models import NewsArticle, NewsSource


def _strip_html(raw: str) -> str:
    clean = re.sub(r"<[^>]+>", " ", raw or "")
    return re.sub(r"\s+", " ", html.unescape(clean)).strip()[:500]


def _parse_date(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        dt = parsedate_to_datetime(value)
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except Exception:
        try:
            dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
            return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
        except Exception:
            return None


def _parse_feed_xml(xml_bytes: bytes, source: NewsSource) -> list[dict]:
    if len(xml_bytes) > 5 * 1024 * 1024:
        raise ValueError("Feed payload exceeds 5 MB safety limit.")
    head_l = xml_bytes[:4096].lower()
    if b"<!doctype" in head_l or b"<!entity" in head_l:
        raise ValueError("Rejected XML feed containing disallowed DTD/ENTITY declarations.")
    root = ET.fromstring(xml_bytes)
    items: list[dict] = []
    # RSS 2.0
    for item in root.findall(".//item")[:10]:
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        desc = _strip_html(item.findtext("description") or "")
        pub = _parse_date(item.findtext("pubDate"))
        if title and link:
            items.append({
                "publisher": source.name,
                "headline": title[:340],
                "summary": desc,
                "source_url": link[:590],
                "category": source.category,
                "domain_tags": source.domain_tags or [],
                "why_it_matters": f"Relevant to {source.category.replace('_', ' ')} awareness — verify details in the original publication.",
                "published_at": pub,
            })
    # Atom fallback
    if not items:
        for entry in root.findall(".//{http://www.w3.org/2005/Atom}entry")[:10]:
            title = (entry.findtext("{http://www.w3.org/2005/Atom}title") or "").strip()
            link_el = entry.find("{http://www.w3.org/2005/Atom}link")
            link = (link_el.attrib.get("href") if link_el is not None else "") or ""
            summary = _strip_html(entry.findtext("{http://www.w3.org/2005/Atom}summary") or "")
            pub = _parse_date(entry.findtext("{http://www.w3.org/2005/Atom}updated"))
            if title and link:
                items.append({
                    "publisher": source.name,
                    "headline": title[:340],
                    "summary": summary,
                    "source_url": link[:590],
                    "category": source.category,
                    "domain_tags": source.domain_tags or [],
                    "why_it_matters": f"Relevant to {source.category.replace('_', ' ')} awareness — read original publisher.",
                    "published_at": pub,
                })
    return items


def _norm_headline(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (title or "").lower()).strip()


async def refresh_news_feeds(db: Session) -> dict:
    sources = db.query(NewsSource).filter_by(is_active=True).all()
    inserted = 0
    succeeded = 0
    errors: list[str] = []

    existing_urls = {r[0] for r in db.query(NewsArticle.source_url).all()}
    existing_headlines = {_norm_headline(r[0]) for r in db.query(NewsArticle.headline).all()}

    async with httpx.AsyncClient(timeout=httpx.Timeout(12.0, connect=6.0), follow_redirects=True) as client:
        for src in sources:
            try:
                resp = await client.get(
                    src.feed_url,
                    headers={"User-Agent": "ZENO-Education-RSS/1.0 (+https://zeno.education)"},
                )
                resp.raise_for_status()
                parsed = _parse_feed_xml(resp.content, src)
                for row in parsed:
                    nh = _norm_headline(row["headline"])
                    if row["source_url"] in existing_urls or (nh and nh in existing_headlines):
                        continue
                    db.add(NewsArticle(source_id=src.id, **row))
                    existing_urls.add(row["source_url"])
                    if nh:
                        existing_headlines.add(nh)
                    inserted += 1
                src.last_fetched_at = datetime.now(timezone.utc)
                src.last_error = ""
                succeeded += 1
            except Exception as exc:
                err_msg = f"{src.name}: {str(exc)[:140]}"
                src.last_error = err_msg
                errors.append(err_msg)

    db.commit()
    total_cached = db.query(NewsArticle).count()
    if succeeded > 0:
        status = "live"
    elif total_cached > 0:
        status = "stale_cache"
    else:
        status = "unavailable"
    return {
        "source_status": status,
        "feeds_succeeded": succeeded,
        "feeds_total": len(sources),
        "new_articles": inserted,
        "total_cached": total_cached,
        "errors": errors,
    }
