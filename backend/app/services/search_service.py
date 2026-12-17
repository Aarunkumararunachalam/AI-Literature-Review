import asyncio
import logging
import re
import time
import xml.etree.ElementTree as ET
from typing import Any, Dict, List, Optional, Tuple

import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)


def normalize_title(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (title or "").lower()).strip()


def normalize_doi(doi: Optional[str]) -> Optional[str]:
    if not doi:
        return None
    cleaned = doi.strip().lower()
    cleaned = re.sub(r"^https?://(dx\.)?doi\.org/", "", cleaned)
    return cleaned or None


class AcademicSearchService:
    """Integrates Semantic Scholar, arXiv, and Crossref with caching and deduplication."""

    def __init__(self, cache_ttl_seconds: int = 300) -> None:
        self._cache: Dict[str, Tuple[float, Dict[str, Any]]] = {}
        self._cache_ttl = cache_ttl_seconds

    async def search(
        self,
        query: str,
        limit: int = 10,
        sources: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        clean_query = query.strip()
        if not clean_query:
            return {"results": [], "sources_status": {}, "total": 0}

        active_sources = sources or ["semantic_scholar", "arxiv", "crossref"]
        cache_key = f"{clean_query.lower()}::{limit}::{','.join(sorted(active_sources))}"
        now = time.time()
        cached = self._cache.get(cache_key)
        if cached and (now - cached[0]) < self._cache_ttl:
            return cached[1]

        per_source = max(4, min(limit, 15))
        tasks = []
        source_names = []
        async with httpx.AsyncClient(timeout=12.0, follow_redirects=True) as client:
            if "semantic_scholar" in active_sources:
                source_names.append("semantic_scholar")
                tasks.append(self._search_semantic_scholar(client, clean_query, per_source))
            if "arxiv" in active_sources:
                source_names.append("arxiv")
                tasks.append(self._search_arxiv(client, clean_query, per_source))
            if "crossref" in active_sources:
                source_names.append("crossref")
                tasks.append(self._search_crossref(client, clean_query, per_source))

            responses = await asyncio.gather(*tasks, return_exceptions=True)

        merged: List[Dict[str, Any]] = []
        sources_status: Dict[str, Dict[str, Any]] = {}

        for name, res in zip(source_names, responses):
            if isinstance(res, Exception):
                logger.warning("Academic source '%s' failed: %s", name, res)
                sources_status[name] = {"ok": False, "count": 0, "error": str(res)}
            else:
                sources_status[name] = {"ok": True, "count": len(res), "error": None}
                merged.extend(res)

        deduped = self._deduplicate(merged)
        # Interleave sources round-robin after ranking within each source so peer-reviewed Crossref/S2
        # results appear alongside arXiv preprints instead of being pushed past the limit.
        by_source: Dict[str, List[Dict[str, Any]]] = {}
        for item in deduped:
            by_source.setdefault(item.get("source") or "Other", []).append(item)
        for items in by_source.values():
            items.sort(
                key=lambda p: (
                    1 if p.get("abstract") else 0,
                    1 if p.get("pdf_available") else 0,
                    p.get("citation_count") or 0,
                ),
                reverse=True,
            )
        interleaved: List[Dict[str, Any]] = []
        buckets = list(by_source.values())
        idx = 0
        while len(interleaved) < limit:
            progressed = False
            for bucket in buckets:
                if idx < len(bucket):
                    interleaved.append(bucket[idx])
                    progressed = True
                    if len(interleaved) >= limit:
                        break
            if not progressed:
                break
            idx += 1

        limited = interleaved[:limit]
        payload = {
            "query": clean_query,
            "total": len(limited),
            "total_before_limit": len(deduped),
            "results": limited,
            "sources_status": sources_status,
        }
        if limited:
            self._cache[cache_key] = (now, payload)
        return payload

    async def _search_semantic_scholar(
        self, client: httpx.AsyncClient, query: str, limit: int
    ) -> List[Dict[str, Any]]:
        url = "https://api.semanticscholar.org/graph/v1/paper/search"
        params = {
            "query": query,
            "limit": limit,
            "fields": "paperId,title,authors,abstract,year,venue,publicationVenue,externalIds,openAccessPdf,url,citationCount",
        }
        headers = {"User-Agent": "ScholarForge-LiteratureReviewTool/1.0"}
        if settings.SEMANTIC_SCHOLAR_API_KEY:
            headers["x-api-key"] = settings.SEMANTIC_SCHOLAR_API_KEY

        resp = await client.get(url, params=params, headers=headers)
        if resp.status_code == 429:
            await asyncio.sleep(1.2)
            resp = await client.get(url, params=params, headers=headers)
        resp.raise_for_status()
        data = resp.json()
        papers: List[Dict[str, Any]] = []
        for item in data.get("data", []):
            title = (item.get("title") or "").strip()
            if not title:
                continue
            ext_ids = item.get("externalIds") or {}
            doi = normalize_doi(ext_ids.get("DOI"))
            oa_pdf = item.get("openAccessPdf") or {}
            pdf_url = oa_pdf.get("url")
            venue_obj = item.get("publicationVenue") or {}
            venue = item.get("venue") or venue_obj.get("name") or ""
            authors = [a.get("name", "").strip() for a in (item.get("authors") or []) if a.get("name")]
            papers.append(
                {
                    "title": title,
                    "authors": authors,
                    "abstract": (item.get("abstract") or "").strip(),
                    "publication_year": item.get("year"),
                    "venue": venue.strip(),
                    "doi": doi,
                    "external_id": item.get("paperId"),
                    "source": "Semantic Scholar",
                    "url": item.get("url") or (f"https://doi.org/{doi}" if doi else None),
                    "pdf_url": pdf_url,
                    "pdf_available": bool(pdf_url),
                    "citation_count": item.get("citationCount"),
                    "volume": None,
                    "issue": None,
                    "pages": None,
                }
            )
        return papers

    async def _search_arxiv(
        self, client: httpx.AsyncClient, query: str, limit: int
    ) -> List[Dict[str, Any]]:
        url = "https://export.arxiv.org/api/query"
        params = {
            "search_query": f"all:{query}",
            "start": 0,
            "max_results": limit,
            "sortBy": "relevance",
            "sortOrder": "descending",
        }
        headers = {"User-Agent": "ScholarForge-LiteratureReviewTool/1.0"}
        resp = await client.get(url, params=params, headers=headers)
        if resp.status_code == 429:
            await asyncio.sleep(1.2)
            resp = await client.get(url, params=params, headers=headers)
        resp.raise_for_status()

        ns = {
            "atom": "http://www.w3.org/2005/Atom",
            "arxiv": "http://arxiv.org/schemas/atom",
        }
        root = ET.fromstring(resp.text)
        papers: List[Dict[str, Any]] = []
        for entry in root.findall("atom:entry", ns):
            title_el = entry.find("atom:title", ns)
            title = re.sub(r"\s+", " ", (title_el.text or "")).strip() if title_el is not None else ""
            if not title:
                continue
            summary_el = entry.find("atom:summary", ns)
            abstract = re.sub(r"\s+", " ", (summary_el.text or "")).strip() if summary_el is not None else ""
            authors = []
            for author_el in entry.findall("atom:author", ns):
                name_el = author_el.find("atom:name", ns)
                if name_el is not None and name_el.text:
                    authors.append(name_el.text.strip())
            published_el = entry.find("atom:published", ns)
            year = None
            if published_el is not None and published_el.text:
                m = re.match(r"(\d{4})", published_el.text.strip())
                if m:
                    year = int(m.group(1))
            id_el = entry.find("atom:id", ns)
            entry_url = id_el.text.strip() if id_el is not None and id_el.text else None
            arxiv_id = entry_url.rstrip("/").split("/")[-1] if entry_url else None
            pdf_url = None
            for link_el in entry.findall("atom:link", ns):
                if link_el.attrib.get("title") == "pdf" or link_el.attrib.get("type") == "application/pdf":
                    pdf_url = link_el.attrib.get("href")
            if not pdf_url and arxiv_id:
                pdf_url = f"https://arxiv.org/pdf/{arxiv_id}.pdf"
            doi_el = entry.find("arxiv:doi", ns)
            doi = normalize_doi(doi_el.text) if doi_el is not None and doi_el.text else None
            journal_el = entry.find("arxiv:journal_ref", ns)
            venue = journal_el.text.strip() if journal_el is not None and journal_el.text else "arXiv Preprint"
            papers.append(
                {
                    "title": title,
                    "authors": authors,
                    "abstract": abstract,
                    "publication_year": year,
                    "venue": venue,
                    "doi": doi,
                    "external_id": f"arxiv:{arxiv_id}" if arxiv_id else None,
                    "source": "arXiv",
                    "url": entry_url,
                    "pdf_url": pdf_url,
                    "pdf_available": bool(pdf_url),
                    "citation_count": None,
                    "volume": None,
                    "issue": None,
                    "pages": None,
                }
            )
        return papers

    async def _search_crossref(
        self, client: httpx.AsyncClient, query: str, limit: int
    ) -> List[Dict[str, Any]]:
        url = "https://api.crossref.org/works"
        params = {
            "query": query,
            "rows": limit,
            "select": "DOI,title,author,abstract,published-print,published-online,created,container-title,URL,link,volume,issue,page,is-referenced-by-count",
        }
        ua = "ScholarForge-LiteratureReviewTool/1.0"
        if settings.CROSSREF_MAILTO:
            ua += f" (mailto:{settings.CROSSREF_MAILTO})"
        resp = await client.get(url, params=params, headers={"User-Agent": ua})
        resp.raise_for_status()
        items = (resp.json().get("message") or {}).get("items") or []
        papers: List[Dict[str, Any]] = []
        for item in items:
            titles = item.get("title") or []
            title = titles[0].strip() if titles else ""
            if not title:
                continue
            authors = []
            for a in item.get("author") or []:
                given = (a.get("given") or "").strip()
                family = (a.get("family") or "").strip()
                full = f"{given} {family}".strip()
                if full:
                    authors.append(full)
            raw_abs = item.get("abstract") or ""
            abstract = re.sub(r"<[^>]+>", " ", raw_abs)
            abstract = re.sub(r"\s+", " ", abstract).strip()
            year = None
            for date_field in ("published-print", "published-online", "created"):
                parts = ((item.get(date_field) or {}).get("date-parts") or [[]])[0]
                if parts and isinstance(parts[0], int):
                    year = parts[0]
                    break
            containers = item.get("container-title") or []
            venue = containers[0].strip() if containers else ""
            doi = normalize_doi(item.get("DOI"))
            pdf_url = None
            for link in item.get("link") or []:
                if (link.get("content-type") or "").lower() == "application/pdf":
                    pdf_url = link.get("URL")
                    break
            papers.append(
                {
                    "title": title,
                    "authors": authors,
                    "abstract": abstract,
                    "publication_year": year,
                    "venue": venue,
                    "doi": doi,
                    "external_id": f"crossref:{doi}" if doi else None,
                    "source": "Crossref",
                    "url": item.get("URL") or (f"https://doi.org/{doi}" if doi else None),
                    "pdf_url": pdf_url,
                    "pdf_available": bool(pdf_url),
                    "citation_count": item.get("is-referenced-by-count"),
                    "volume": item.get("volume"),
                    "issue": item.get("issue"),
                    "pages": item.get("page"),
                }
            )
        return papers

    @staticmethod
    def _deduplicate(papers: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        seen_dois = set()
        seen_ids = set()
        seen_titles = set()
        result: List[Dict[str, Any]] = []

        for paper in papers:
            doi = normalize_doi(paper.get("doi"))
            ext_id = (paper.get("external_id") or "").strip().lower()
            norm_title = normalize_title(paper.get("title") or "")

            if doi and doi in seen_dois:
                continue
            if ext_id and ext_id in seen_ids:
                continue
            if norm_title and norm_title in seen_titles:
                continue

            if doi:
                seen_dois.add(doi)
            if ext_id:
                seen_ids.add(ext_id)
            if norm_title:
                seen_titles.add(norm_title)
            result.append(paper)
        return result


academic_search_service = AcademicSearchService()
