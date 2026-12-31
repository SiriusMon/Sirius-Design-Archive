#!/usr/bin/env python3
"""
Sirius Design Archive (시리우스 디자인 아카이브) Generator
1. Fetches 6-category Korean & global cross-disciplinary design RSS feeds.
2. Curates daily articles + Directing Tip + AI Tip via Gemini API.
3. Researches a daily Brand Deep Dive (rotating across 5 archetypes:
   Iconic Heritage, Package & Craft, New-Gen Hype -> Now, Rise & Fall,
   Cross-Industry Inspiration) using Gemini with live Google Search Grounding.
4. Verifies photos with Gemini Vision so images strictly match each story/brand.
"""

from __future__ import annotations

import argparse
import base64
import calendar
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import os
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlparse

import feedparser
import requests
from bs4 import BeautifulSoup

ROOT_DIR = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = ROOT_DIR / "scripts"
DATA_DIR = ROOT_DIR / "docs" / "data"
ISSUES_DIR = DATA_DIR / "issues"
SOURCES_FILE = SCRIPTS_DIR / "sources.json"
PREFERENCES_FILE = SCRIPTS_DIR / "preferences.md"
INDEX_FILE = DATA_DIR / "index.json"
HISTORY_FILE = DATA_DIR / "history.json"

KST = timezone(timedelta(hours=9))
DAY_NAMES_KO = ["월요일", "화요일", "수요일", "목요일", "금요일", "토요일", "일요일"]

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36 SiriusDesignArchiveBot/1.0"
)

DEFAULT_MODELS = [
    "gemini-flash-latest",
    "gemini-flash-lite-latest",
    "gemini-3-flash-preview",
    "gemini-2.5-flash",
]

SUPPORTED_VISION_MIMES = {"image/jpeg", "image/png", "image/webp"}

VALID_CATEGORIES = (
    "패키지·물성",
    "브랜딩·전략",
    "공간·로컬·전시",
    "컬러·아트·엔터",
    "제품·CMF",
    "AI·워크플로우",
)

BRAND_ARCHETYPES = [
    (
        "아이코닉 헤리티지",
        "디자인 역사에 길이 남을 아이코닉 브랜드 (예: Braun, Aesop, Rimowa, Muji, Leica, Olivetti, Vitsoe, Bang & Olufsen, Marimekko, Teenage Engineering, Hermès, Polaroid 등)",
    ),
    (
        "패키지·감도",
        "패키지 구조·지류·물성·언박싱과 브랜드 경험이 압도적으로 뛰어난 브랜드 (예: Officine Universelle Buly, Tamburins, Nonfiction, Granhand, Oatly, Liquid Death, Fishwife, Freitag, Snow Peak, Blue Bottle 등)",
    ),
    (
        "신세대 열풍 & 현재",
        "신세대 브랜드로 폭발적 열풍을 일으켰던 곳의 최근 근황과 전략 변화 (예: Gentle Monster, Nothing, Allbirds, Glossier, Supreme, Stanley, Knotted, Nudake, Matin Kim, Casetify, On Running 등)",
    ),
    (
        "흥망성쇠 해부",
        "한때 크게 성공했으나 왜 흔들렸거나 몰락했는지 — 패키지·리브랜딩·브랜드 총괄 관점의 반면교사 (예: Kodak, Nokia, Tropicana 2009 패키지 리뉴얼 참사, Gap 2010 리브랜딩, American Apparel, Tupperware, The Body Shop, Juicero, WeWork, Humane 등)",
    ),
    (
        "크로스오버 영감",
        "영화·게임·출판·호스피탈리티·로컬 등 디자인 울타리 밖에서 압도적 아트 디렉션과 컬러·세계관을 구축한 브랜드 (예: A24, Nintendo, Kojima Productions, CD Projekt Red/사이버펑크, Studio Ghibli, Monocle, Ace Hotel, Tsutaya Books, D&Department 등)",
    ),
]

DIRECTING_TIP_LENSES = [
    (
        "경영진·비디자이너 설득 & 비즈니스 언어",
        "디자인 시안이나 리뉴얼을 '예쁨/취향'이 아니라 매출·전환·브랜드 자산·리스크 언어로 설득하고 승인받는 디렉팅 기술",
    ),
    (
        "에이전시·외부 파트너 브리프 & 피드백 디렉팅",
        "외주 스튜디오·포토그래퍼·인쇄소·3D 파트너에게 모호한 감상 대신 실행 가능한 크리에이티브 브리프와 피드백을 주는 법",
    ),
    (
        "브랜드 아키텍처 & 라인업 확장 일관성",
        "신제품 SKU·서브라인·콜라보가 늘어날 때 브랜드 핵심 시각 자산(로고·그리드·컬러·구조)을 흔들리지 않게 설계하는 기준",
    ),
    (
        "제작 원가(MOQ) vs 감도 트레이드오프",
        "예산·MOQ·납기 제약 안에서 어디에 비용을 집중하고 어디를 과감히 빼야 브랜드 고급감이 살아나는지 결정하는 노하우",
    ),
    (
        "온·오프라인 옴니채널 브랜드 경험(BX) 통합",
        "패키지 언박싱에서 끝내지 않고 상세페이지·자사몰·팝업 공간·배송 박스·CS 톤까지 하나의 브랜드 경험으로 묶는 총괄 시선",
    ),
    (
        "디자인 팀 리딩·크리틱 문화 & 시스템화",
        "개인의 감각에 의존하던 디자인 퀄리티를 팀의 리뷰 기준·가이드라인·아카이브 시스템으로 자산화하는 리더십 팁",
    ),
    (
        "리브랜딩 타이밍 & 기존 고객 저항 관리",
        "브랜드 리뉴얼 시 절대 건드리면 안 되는 고유 에셋과 과감히 버려야 할 낡은 요소를 구분하고 시장 반발을 줄이는 전략",
    ),
]

AI_TIP_LENSES = [
    (
        "브랜드 리서치·경쟁사 시각 감사(Audit)",
        "NotebookLM·Perplexity·Claude 등으로 카테고리 경쟁사 시각 코드·포지셔닝 공백·소비자 리뷰 인사이트를 빠르게 구조화하는 법",
    ),
    (
        "카피라이팅·브랜드 보이스 & 패키지 문구",
        "제품 네이밍·패키지 전면 카피·성분 스토리·다국어 톤앤매너를 브랜드 가이드에 맞춰 AI와 함께 다듬고 검증하는 법",
    ),
    (
        "3D·구조·언박싱·공간 프리비즈",
        "Vizcom·Krea·Runway·Spline AI 등으로 입체 형태·매장 진열·팝업 동선·언박싱 시퀀스를 촬영 전 빠르게 시뮬레이션하는 법",
    ),
    (
        "타이포·컬러·디자인 시스템 토큰화",
        "Figma AI·LLM 스크립트로 컬러 대비 검증, 다크모드/인쇄 별색 매핑, 타이포 스케일·컴포넌트 네이밍을 체계화하는 법",
    ),
    (
        "제안서·경영진 피칭 & 시나리오 시각화",
        "실제 사용 환경 합성 컷·라이프스타일 스토리보드·인터랙티브 웹 목업을 AI로 빠르게 만들어 의사결정 설득력을 높이는 법",
    ),
    (
        "패키지 물성·지류·후가공 CMF 테스트",
        "특수지·박·형압·코팅·조명별 질감 차이를 레퍼런스 이미지로 비교해 제작처 감리 전 커뮤니케이션 오차를 줄이는 법",
    ),
    (
        "반복 실무 자동화 & 디자인 워크플로우",
        "배리에이션 대량 생성·인쇄 전 오탈자/법적 표기사항 검수 자동화·레퍼런스 태깅 등 디자이너의 단순 반복 업무를 줄이는 법",
    ),
]


def load_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def save_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)


def clean_html_text(raw_html: str, max_len: int = 600) -> str:
    if not raw_html:
        return ""
    soup = BeautifulSoup(raw_html, "html.parser")
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()
    text = re.sub(r"\s+", " ", soup.get_text(" ", strip=True)).strip()
    if len(text) > max_len:
        text = text[: max_len - 1].rstrip() + "…"
    return text


def is_valid_image_url(url: str) -> bool:
    if not url or not url.startswith(("http://", "https://")):
        return False
    lower = url.lower()
    skip_tokens = (
        "gravatar",
        "pixel",
        "tracking",
        "1x1",
        "spacer",
        "logo",
        ".svg",
        "avatar",
        "icon-",
        "favicon",
        "lh3.googleusercontent.com/j6_cof",
    )
    return not any(tok in lower for tok in skip_tokens)


def extract_image_url(entry: Any) -> str:
    for field in ("media_content", "media_thumbnail"):
        items = entry.get(field) or []
        for item in items:
            url = item.get("url", "")
            if is_valid_image_url(url):
                return url

    for link in entry.get("links") or []:
        if str(link.get("type", "")).startswith("image/"):
            href = link.get("href", "")
            if is_valid_image_url(href):
                return href

    html_blobs = []
    for content_item in entry.get("content") or []:
        html_blobs.append(content_item.get("value", ""))
    html_blobs.append(entry.get("summary", ""))

    for blob in html_blobs:
        if not blob or "<img" not in blob:
            continue
        soup = BeautifulSoup(blob, "html.parser")
        for img in soup.find_all("img"):
            for attr in ("src", "data-src", "data-lazy-src"):
                candidate = (img.get(attr) or "").strip()
                if is_valid_image_url(candidate):
                    return candidate
    return ""


def parse_entry_datetime(entry: Any) -> datetime | None:
    for key in ("published_parsed", "updated_parsed"):
        parsed = entry.get(key)
        if parsed:
            try:
                ts = calendar.timegm(parsed)
                return datetime.fromtimestamp(ts, tz=timezone.utc)
            except Exception:
                continue
    return None


def normalize_url(url: str) -> str:
    if not url:
        return ""
    parsed = urlparse(url.strip())
    clean_path = parsed.path.rstrip("/")
    return f"{parsed.scheme}://{parsed.netloc}{clean_path}".lower()


def normalize_key(text: str) -> str:
    return re.sub(r"[^a-z0-9가-힣]+", "", (text or "").lower())


def extract_json_object(raw_text: str) -> dict[str, Any]:
    cleaned = raw_text.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start != -1 and end > start:
            return json.loads(cleaned[start : end + 1])
        raise


def fetch_article_details(page_url: str) -> tuple[str, str, list[dict[str, str]]]:
    if not page_url or "news.google.com/rss/articles/" in page_url:
        return "", "", []
    try:
        resp = requests.get(
            page_url,
            headers={
                "User-Agent": USER_AGENT,
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            },
            timeout=9,
        )
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text[:300000], "html.parser")

        og_image = ""
        for attr_name, attr_val in (
            ("property", "og:image"),
            ("name", "twitter:image"),
            ("property", "og:image:secure_url"),
        ):
            tag = soup.find("meta", attrs={attr_name: attr_val})
            if tag and tag.get("content"):
                candidate = tag["content"].strip()
                if is_valid_image_url(candidate):
                    og_image = candidate
                    break

        for noisy in soup(["script", "style", "noscript", "nav", "footer", "header", "aside", "form"]):
            noisy.decompose()

        container = soup.find("article") or soup.find("main") or soup.body
        if not container:
            return og_image, "", []

        article_images: list[dict[str, str]] = []
        seen_img_urls: set[str] = set()
        for img in container.find_all("img"):
            src = ""
            for attr in ("src", "data-src", "data-lazy-src", "data-original"):
                val = (img.get(attr) or "").strip()
                if is_valid_image_url(val):
                    src = val
                    break
            if not src or src in seen_img_urls:
                continue
            seen_img_urls.add(src)
            alt = (img.get("alt") or img.get("title") or "").strip()
            article_images.append({"url": src, "alt": alt})
            if len(article_images) >= 24:
                break

        paragraphs = [
            re.sub(r"\s+", " ", el.get_text(" ", strip=True)).strip()
            for el in container.find_all(["p", "h2", "h3", "li"])
        ]
        paragraphs = [p for p in paragraphs if len(p) >= 18]
        if not paragraphs:
            return og_image, "", article_images

        detail_pattern = re.compile(
            r"(studio|agency|designed by|architect|packaging|typography|palette|color|colour|material|cmf|finish|paper|brand|identity|ai|workflow|figma|adobe|스튜디오|에이전시|패키지|리브랜딩|브랜딩|공간|소재|컬러|타이포)",
            re.IGNORECASE,
        )
        selected: list[str] = []
        seen_p: set[str] = set()
        for p in paragraphs[:6]:
            if p not in seen_p:
                selected.append(p)
                seen_p.add(p)
        for p in paragraphs[-3:]:
            if p not in seen_p:
                selected.append(p)
                seen_p.add(p)
        for p in paragraphs[6:-3] if len(paragraphs) > 9 else []:
            if detail_pattern.search(p) and p not in seen_p:
                selected.append(p)
                seen_p.add(p)
            if sum(len(x) for x in selected) >= 2200:
                break

        joined = " ".join(selected)
        if len(joined) > 2200:
            joined = joined[:2199].rstrip() + "…"
        return og_image, joined, article_images
    except Exception:
        return "", "", []


WIKIMEDIA_USER_AGENT = "SiriusDesignArchive/1.0 (https://github.com/SiriusMon/Sirius-Design-Archive)"


def search_wikimedia_commons_images(query: str, limit: int = 4) -> list[dict[str, str]]:
    """Search Wikimedia Commons for high-resolution real photographs (bitmap only, no SVG logos)."""
    if not query or not query.strip():
        return []
    try:
        resp = requests.get(
            "https://commons.wikimedia.org/w/api.php",
            params={
                "action": "query",
                "generator": "search",
                "gsrsearch": f"{query.strip()} filetype:bitmap",
                "gsrnamespace": 6,
                "gsrlimit": limit,
                "prop": "imageinfo",
                "iiprop": "url|mime|size",
                "iiurlwidth": 1200,
                "format": "json",
            },
            headers={"User-Agent": WIKIMEDIA_USER_AGENT},
            timeout=10,
        )
        if not resp.ok:
            return []
        pages = resp.json().get("query", {}).get("pages", {})
        results: list[dict[str, str]] = []
        for page in sorted(pages.values(), key=lambda x: x.get("index", 99)):
            title = (page.get("title") or "").removeprefix("File:")
            info_list = page.get("imageinfo") or []
            if not info_list:
                continue
            info = info_list[0]
            mime = (info.get("mime") or "").lower()
            width = int(info.get("width") or 0)
            height = int(info.get("height") or 0)
            if mime not in SUPPORTED_VISION_MIMES:
                continue
            if width < 480 or height < 320:
                continue
            if any(tok in title.lower() for tok in ("logo", "wordmark", "icon", "flag", "map", "signature")):
                continue
            img_url = info.get("thumburl") or info.get("url") or ""
            if img_url.startswith("https://"):
                results.append({"url": img_url, "title": title})
        return results
    except Exception:
        return []


def fetch_brand_gallery_images(
    brand_study: dict[str, Any],
    grounding_refs: list[dict[str, str]],
    api_key: str = "",
    gemini_endpoint: str = "",
) -> tuple[str, list[dict[str, str]]]:
    """
    Collect 1 hero image + up to 3 iconic gallery images for the Brand Study.
    Combines Wikimedia Commons bitmap search, Wikipedia summary image, and grounding
    reference og:images, then verifies & captions them with Gemini Vision when available.
    """
    brand_name = brand_study.get("brand_name", "")
    queries: list[str] = []
    for q in brand_study.get("visual_search_queries") or []:
        if isinstance(q, str) and q.strip() and q.strip() not in queries:
            queries.append(q.strip())
    fallback_q = brand_study.get("wikipedia_search_query", "") or re.sub(r"\(.*?\)", "", brand_name).strip()
    if fallback_q and fallback_q not in queries:
        queries.append(fallback_q)

    candidates: list[dict[str, str]] = []
    seen_urls: set[str] = set()

    def add_cand(url: str, hint: str) -> None:
        if url and is_valid_image_url(url) and url not in seen_urls:
            seen_urls.add(url)
            candidates.append({"url": url, "hint": hint})

    # 1. Wikimedia Commons searches (with polite pacing)
    for idx, q in enumerate(queries[:4]):
        if idx > 0:
            time.sleep(0.55)
        for hit in search_wikimedia_commons_images(q, limit=3):
            add_cand(hit["url"], f"{q} — {hit['title']}")
        if len(candidates) >= 8:
            break

    # 2. Wikipedia article summary image fallback
    wiki_title = (brand_study.get("wikipedia_title") or "").strip().replace(" ", "_")
    if wiki_title and len(candidates) < 6:
        try:
            resp = requests.get(
                f"https://en.wikipedia.org/api/rest_v1/page/summary/{quote(wiki_title)}",
                headers={"User-Agent": WIKIMEDIA_USER_AGENT},
                timeout=8,
            )
            if resp.ok:
                data = resp.json()
                for field in ("originalimage", "thumbnail"):
                    src = (data.get(field) or {}).get("source", "")
                    if src and not src.lower().endswith(".svg"):
                        add_cand(src, f"Wikipedia — {wiki_title}")
                        break
        except Exception:
            pass

    # 3. Grounding reference og:images (great for modern/Korean brands not on Wikimedia)
    if len(candidates) < 5 and grounding_refs:
        for ref in grounding_refs[:3]:
            og_img, _, _ = fetch_article_details(ref.get("url", ""))
            if og_img:
                add_cand(og_img, ref.get("title", brand_name))

    if not candidates:
        return "", []

    # 4. Vision verification & Korean captioning if Gemini API is available
    if api_key and gemini_endpoint:
        downloaded: dict[str, tuple[str, str]] = {}
        with ThreadPoolExecutor(max_workers=5) as pool:
            fmap = {pool.submit(download_image_for_vision, c["url"]): c["url"] for c in candidates[:7]}
            for fut in as_completed(fmap):
                u = fmap[fut]
                res = fut.result()
                if res:
                    downloaded[u] = res

        parts: list[dict[str, Any]] = [
            {
                "text": (
                    f"You are curating photos for a Korean design magazine Brand Study about '{brand_name}' "
                    f"({brand_study.get('industry', '')}).\n"
                    "Inspect the candidate images below and select:\n"
                    "1. `hero`: The single best, sharpest, most iconic product/packaging/space photograph (code like 'A', 'B') "
                    "or 'none' if none fit.\n"
                    "2. `gallery`: Up to 3 distinct photographs showing iconic products, packaging, spaces, or design details "
                    "of this brand (excluding logos, text banners, unrelated objects, or duplicate angles), each with a concise "
                    "Korean caption (`caption_ko`, max 28 chars).\n"
                    "Return ONLY pure JSON:\n"
                    '{"hero": "A" or "none", "gallery": [{"code": "B", "caption_ko": "1956년 SK 4 포노슈퍼"}]}'
                )
            }
        ]
        code_map: dict[str, str] = {}
        for idx, c in enumerate(candidates[:7]):
            if c["url"] not in downloaded:
                continue
            code = chr(65 + idx)
            code_map[code] = c["url"]
            mime, b64 = downloaded[c["url"]]
            parts.append({"text": f"Candidate {code} (hint: {c['hint']}):"})
            parts.append({"inline_data": {"mime_type": mime, "data": b64}})

        if code_map:
            try:
                print(f"[INFO] Running Gemini Vision selection for {brand_name} ({len(code_map)} candidate photos)...")
                resp = requests.post(
                    gemini_endpoint,
                    headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
                    json={
                        "contents": [{"parts": parts}],
                        "generationConfig": {"temperature": 0.1, "responseMimeType": "application/json"},
                    },
                    timeout=60,
                )
                if resp.ok:
                    vparts = resp.json()["candidates"][0]["content"]["parts"]
                    chunks = [p.get("text", "") for p in vparts if not p.get("thought") and p.get("text")]
                    parsed = extract_json_object("".join(chunks) or vparts[-1].get("text", ""))
                    hero_code = str(parsed.get("hero", "")).strip()
                    hero_url = code_map.get(hero_code, "")
                    gallery_out: list[dict[str, str]] = []
                    used = {hero_url} if hero_url else set()
                    for g in parsed.get("gallery") or []:
                        gc = str(g.get("code", "")).strip()
                        gu = code_map.get(gc, "")
                        cap = str(g.get("caption_ko", "")).strip()
                        if gu and gu not in used:
                            used.add(gu)
                            gallery_out.append({"url": gu, "caption_ko": cap})
                        if len(gallery_out) >= 3:
                            break
                    if hero_url or gallery_out:
                        if not hero_url and gallery_out:
                            hero_url = gallery_out.pop(0)["url"]
                        print(f"[IMG-VISION] Selected 1 hero + {len(gallery_out)} gallery photo(s) for {brand_name}")
                        return hero_url, gallery_out
            except Exception as exc:
                print(f"[WARN] Brand gallery Vision check skipped: {exc}", file=sys.stderr)

    # Fallback without Vision
    hero_url = candidates[0]["url"]
    gallery = [
        {"url": c["url"], "caption_ko": c["hint"].split("—")[0].strip()}
        for c in candidates[1:4]
    ]
    return hero_url, gallery


def enrich_candidates(candidates: list[dict[str, Any]], max_fetch: int = 24) -> None:
    targets = candidates[:max_fetch]
    if not targets:
        return
    print(f"[INFO] Enriching {len(targets)} candidate articles with full text & images...")
    enriched = 0
    with ThreadPoolExecutor(max_workers=6) as pool:
        fmap = {pool.submit(fetch_article_details, c["url"]): c for c in targets}
        for fut in as_completed(fmap):
            cand = fmap[fut]
            try:
                og_img, body_text, article_imgs = fut.result()
                if og_img:
                    cand["image_url"] = og_img
                if article_imgs:
                    cand["article_images"] = article_imgs
                if body_text and len(body_text) > len(cand.get("summary", "")):
                    cand["summary"] = body_text
                    enriched += 1
            except Exception:
                continue
    print(f"[INFO] Enriched {enriched}/{len(targets)} articles")


def fetch_feed_articles(
    sources: list[dict[str, Any]],
    lookback_hours: int,
    seen_urls: set[str],
) -> tuple[list[dict[str, Any]], int]:
    now_utc = datetime.now(timezone.utc)
    cutoff = now_utc - timedelta(hours=lookback_hours)
    fallback_cutoff = now_utc - timedelta(hours=max(lookback_hours * 3, 168))

    primary: list[dict[str, Any]] = []
    fallback: list[dict[str, Any]] = []
    ok_sources = 0

    session = requests.Session()
    session.headers.update(
        {
            "User-Agent": USER_AGENT,
            "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml, */*",
        }
    )

    for source in sources:
        name = source["name"]
        url = source["url"]
        category = source.get("category", "패키지·물성")
        region = source.get("region", "global")
        try:
            resp = session.get(url, timeout=18)
            resp.raise_for_status()
            parsed = feedparser.parse(resp.content)
            entries = parsed.entries or []
            if not entries:
                print(f"[WARN] {name}: 0 entries returned", file=sys.stderr)
                continue
            ok_sources += 1
            print(f"[OK] {name} ({category}/{region}): {len(entries)} entries fetched")
        except Exception as exc:
            print(f"[WARN] Failed to fetch {name} ({url}): {exc}", file=sys.stderr)
            continue

        for entry in entries[:15]:
            link = (entry.get("link") or "").strip()
            title = clean_html_text(entry.get("title") or "", max_len=200)
            if not link or not title:
                continue

            if normalize_url(link) in seen_urls:
                continue

            published_dt = parse_entry_datetime(entry)
            if published_dt and published_dt < fallback_cutoff:
                continue

            summary_raw = ""
            if entry.get("content"):
                summary_raw = entry["content"][0].get("value", "")
            if not summary_raw:
                summary_raw = entry.get("summary", "") or entry.get("description", "")

            article = {
                "title": title,
                "url": link,
                "source_name": name,
                "category": category,
                "region": region,
                "published_kst": (
                    published_dt.astimezone(KST).strftime("%Y-%m-%d %H:%M")
                    if published_dt
                    else "최근"
                ),
                "published_ts": published_dt.timestamp() if published_dt else now_utc.timestamp(),
                "summary": clean_html_text(summary_raw, max_len=650),
                "image_url": extract_image_url(entry),
            }

            if published_dt is None or published_dt >= cutoff:
                primary.append(article)
            else:
                fallback.append(article)

    def dedup(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        seen: set[str] = set()
        out: list[dict[str, Any]] = []
        for item in sorted(items, key=lambda x: x["published_ts"], reverse=True):
            k = normalize_url(item["url"])
            if k not in seen:
                seen.add(k)
                out.append(item)
        return out

    pool_all = dedup(primary)
    existing = {normalize_url(a["url"]) for a in pool_all}
    for item in dedup(fallback):
        if normalize_url(item["url"]) not in existing:
            pool_all.append(item)
            existing.add(normalize_url(item["url"]))

    selected: list[dict[str, Any]] = []
    used_urls: set[str] = set()

    def take_matching(predicate, limit: int) -> None:
        count = 0
        for a in pool_all:
            u = normalize_url(a["url"])
            if u in used_urls:
                continue
            if predicate(a):
                selected.append(a)
                used_urls.add(u)
                count += 1
                if count >= limit:
                    break

    take_matching(lambda a: a["region"] == "kr", 10)
    for cat in VALID_CATEGORIES:
        take_matching(lambda a, c=cat: a["category"] == c, 6)
    take_matching(lambda _: True, max(0, 48 - len(selected)))

    return sorted(selected, key=lambda x: x["published_ts"], reverse=True), ok_sources


def download_image_for_vision(url: str) -> tuple[str, str] | None:
    if not is_valid_image_url(url):
        return None
    try:
        resp = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=8, stream=True)
        resp.raise_for_status()
        raw_ct = (resp.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        if raw_ct == "image/jpg":
            raw_ct = "image/jpeg"
        if raw_ct not in SUPPORTED_VISION_MIMES:
            return None
        chunks = []
        total = 0
        for chunk in resp.iter_content(chunk_size=32768):
            if not chunk:
                continue
            chunks.append(chunk)
            total += len(chunk)
            if total > 2_500_000:
                return None
        data = b"".join(chunks)
        if len(data) < 2500:
            return None
        return raw_ct, base64.b64encode(data).decode("ascii")
    except Exception:
        return None


def verify_article_images_with_vision(
    articles: list[dict[str, Any]],
    candidates: list[dict[str, Any]],
    api_key: str,
    gemini_endpoint: str,
) -> None:
    if not api_key or not gemini_endpoint or not articles:
        return

    by_url = {normalize_url(c["url"]): c for c in candidates}
    vision_tasks: list[dict[str, Any]] = []
    for idx, item in enumerate(articles):
        src_url = item.get("source_url", "")
        cand = by_url.get(normalize_url(src_url))
        article_imgs: list[dict[str, str]] = (cand.get("article_images") if cand else None) or []

        cand_urls: list[str] = []
        cur_img = item.get("image_url", "")
        if is_valid_image_url(cur_img):
            cand_urls.append(cur_img)
        for img_entry in article_imgs:
            u = img_entry.get("url", "")
            if is_valid_image_url(u) and u not in cand_urls:
                cand_urls.append(u)
            if len(cand_urls) >= 2:
                break

        if not cand_urls:
            item["image_url"] = ""
            continue
        item["image_url"] = cand_urls[0]
        vision_tasks.append(
            {
                "item_id": idx,
                "item": item,
                "title": item.get("title", ""),
                "studio": item.get("studio_or_creator", ""),
                "category": item.get("category", ""),
                "cand_urls": cand_urls,
            }
        )

    if not vision_tasks:
        return

    all_urls = list({u for t in vision_tasks for u in t["cand_urls"]})
    downloaded: dict[str, tuple[str, str]] = {}
    with ThreadPoolExecutor(max_workers=6) as pool:
        fmap = {pool.submit(download_image_for_vision, u): u for u in all_urls}
        for fut in as_completed(fmap):
            u = fmap[fut]
            res = fut.result()
            if res:
                downloaded[u] = res

    parts: list[dict[str, Any]] = [
        {
            "text": (
                "You are a design magazine photo editor. For each article below, inspect the candidate image(s) "
                "and choose the SINGLE best candidate code (e.g., '0A', '0B') that genuinely depicts the design work, "
                "packaging, space, CMF product, or artwork described. Reject site logos, author portraits, ads, or "
                "mismatched images (return 'none'). Return ONLY pure JSON:\n"
                '{"results": [{"item_id": 0, "best_candidate": "0A" or "none", "reason": "short reason"}]}'
            )
        }
    ]

    code_to_url: dict[str, str] = {}
    active_ids: set[int] = set()
    for task in vision_tasks:
        iid = task["item_id"]
        valid = [u for u in task["cand_urls"] if u in downloaded]
        if not valid:
            continue
        active_ids.add(iid)
        parts.append(
            {"text": f"\n--- Item #{iid}: Title='{task['title']}', Creator='{task['studio']}', Category='{task['category']}' ---"}
        )
        for c_idx, u in enumerate(valid):
            code = f"{iid}{chr(65 + c_idx)}"
            code_to_url[code] = u
            mime, b64 = downloaded[u]
            parts.append({"text": f"Candidate {code}:"})
            parts.append({"inline_data": {"mime_type": mime, "data": b64}})

    if not active_ids:
        return

    print(f"[INFO] Running Gemini Vision photo check for {len(active_ids)} articles ({len(code_to_url)} images)...")
    try:
        resp = requests.post(
            gemini_endpoint,
            headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
            json={
                "contents": [{"parts": parts}],
                "generationConfig": {"temperature": 0.1, "responseMimeType": "application/json"},
            },
            timeout=60,
        )
        if not resp.ok:
            print(f"[WARN] Vision check HTTP {resp.status_code}", file=sys.stderr)
            return
        vparts = resp.json()["candidates"][0]["content"]["parts"]
        chunks = [p.get("text", "") for p in vparts if not p.get("thought") and p.get("text")]
        parsed = extract_json_object("".join(chunks) or vparts[-1].get("text", ""))

        task_map = {t["item_id"]: t for t in vision_tasks}
        for row in parsed.get("results", []):
            iid = row.get("item_id")
            chosen = str(row.get("best_candidate", "")).strip()
            reason = str(row.get("reason", "")).strip()
            task = task_map.get(iid)
            if not task:
                continue
            if chosen.lower() == "none":
                print(f"[IMG-VISION] Rejected image for '{task['title']}': {reason}")
                task["item"]["image_url"] = ""
            elif chosen in code_to_url:
                task["item"]["image_url"] = code_to_url[chosen]
                print(f"[IMG-VISION] Verified '{task['title']}' -> {chosen} ({reason})")
    except Exception as exc:
        print(f"[WARN] Vision check skipped: {exc}", file=sys.stderr)


def discover_available_flash_models(api_key: str) -> list[str]:
    url = "https://generativelanguage.googleapis.com/v1beta/models"
    try:
        resp = requests.get(url, headers={"x-goog-api-key": api_key}, timeout=20)
        if not resp.ok:
            print(f"[WARN] ListModels HTTP {resp.status_code}: {resp.text[:200]}", file=sys.stderr)
            return []
        raw_models = resp.json().get("models", [])
    except Exception as exc:
        print(f"[WARN] ListModels failed: {exc}", file=sys.stderr)
        return []

    candidates: list[str] = []
    skip_tokens = ("image", "audio", "tts", "embedding", "aqa", "robotics", "computer-use", "live")
    for m in raw_models:
        if "generateContent" not in (m.get("supportedGenerationMethods") or []):
            continue
        name = (m.get("name") or "").removeprefix("models/")
        lower = name.lower()
        if "flash" not in lower or any(tok in lower for tok in skip_tokens):
            continue
        candidates.append(name)

    def rank_model(name: str) -> tuple[int, float, int, str]:
        lower = name.lower()
        if lower == "gemini-flash-latest":
            return (0, 999.0, 0, lower)
        if lower == "gemini-flash-lite-latest":
            return (2, 999.0, 1, lower)
        match = re.search(r"gemini-(\d+(?:\.\d+)?)", lower)
        ver = float(match.group(1)) if match else 0.0
        is_lite = 1 if "lite" in lower else 0
        is_preview = 1 if ("preview" in lower or "exp" in lower) else 0
        return (1, -ver, is_lite * 2 + is_preview, lower)

    ranked = sorted(set(candidates), key=rank_model)
    if ranked:
        print(f"[INFO] Discovered active Flash models: {ranked[:6]}")
    return ranked


def call_gemini_json(
    prompt: str,
    api_key: str,
    preferred_model: str | None = None,
    use_google_search: bool = False,
) -> tuple[dict[str, Any], str, list[dict[str, str]]]:
    discovered = discover_available_flash_models(api_key)
    models: list[str] = []
    for m in ([preferred_model] if preferred_model else []) + discovered + DEFAULT_MODELS:
        if m and m not in models:
            models.append(m)

    headers = {"Content-Type": "application/json", "x-goog-api-key": api_key}
    payload: dict[str, Any] = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.45},
    }
    if use_google_search:
        payload["tools"] = [{"google_search": {}}]
    else:
        payload["generationConfig"]["responseMimeType"] = "application/json"

    endpoints_to_try = [
        ("Gemini API", "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"),
        ("Vertex AI Express", "https://aiplatform.googleapis.com/v1/publishers/google/models/{model}:generateContent"),
    ]

    last_error = "No models attempted"
    for provider_name, template in endpoints_to_try:
        if provider_name == "Vertex AI Express" and discovered:
            break
        for model in models[:6]:
            endpoint = template.format(model=model)
            try:
                mode_label = "Google Search Grounded" if use_google_search else "JSON"
                print(f"[INFO] Calling {provider_name} ({mode_label}): {model}")
                resp = requests.post(endpoint, headers=headers, json=payload, timeout=90)
                if not resp.ok:
                    last_error = f"{provider_name} {model} HTTP {resp.status_code}: {resp.text[:220]}"
                    print(f"[WARN] {last_error}", file=sys.stderr)
                    continue
                data = resp.json()
                cand0 = data["candidates"][0]
                parts = cand0["content"]["parts"]
                chunks = [p.get("text", "") for p in parts if not p.get("thought") and p.get("text")]
                raw_text = "".join(chunks) or parts[-1].get("text", "")
                parsed = extract_json_object(raw_text)

                # Extract grounding references if present
                refs: list[dict[str, str]] = []
                gmeta = cand0.get("groundingMetadata") or {}
                for chunk in gmeta.get("groundingChunks") or []:
                    web = chunk.get("web") or {}
                    uri = (web.get("uri") or "").strip()
                    title = (web.get("title") or "").strip()
                    if uri and uri.startswith("http"):
                        refs.append({"title": title or uri, "url": uri})
                return parsed, endpoint, refs[:4]
            except Exception as exc:
                last_error = f"{provider_name} {model} error: {exc}"
                print(f"[WARN] {last_error}", file=sys.stderr)

    # If Google Search Grounded call failed across all models, fallback once without tool
    if use_google_search:
        print("[WARN] Grounded search failed; retrying Brand Study without live search tool...", file=sys.stderr)
        return call_gemini_json(prompt, api_key, preferred_model=preferred_model, use_google_search=False)

    raise RuntimeError(f"All Gemini models failed. Last error: {last_error}")


def build_curation_prompt(
    today_kst: datetime,
    preferences_text: str,
    candidates: list[dict[str, Any]],
    directing_lens: tuple[str, str],
    ai_lens: tuple[str, str],
    recent_tips: list[str],
) -> str:
    date_str = today_kst.strftime("%Y-%m-%d")
    day_ko = DAY_NAMES_KO[today_kst.weekday()]
    recent_tips_block = "\n".join(f"- {t}" for t in recent_tips[:30]) or "- (아직 없음)"
    compact = [
        {
            "id": idx + 1,
            "source_name": c["source_name"],
            "category_hint": c["category"],
            "region": "국내" if c["region"] == "kr" else "해외",
            "published_kst": c["published_kst"],
            "title": c["title"],
            "url": c["url"],
            "image_url": c["image_url"],
            "summary": c["summary"],
        }
        for idx, c in enumerate(candidates)
    ]

    return f"""당신은 개인 디자인 매거진 '시리우스 디자인 아카이브(Sirius Design Archive)'의 수석 에디터입니다.
오늘은 {date_str} ({day_ko})입니다.

아래 [독자 프로필]을 기준으로 [수집된 기사 후보]에서 오늘 읽을 만한 6대 분야 감도 브리핑 6~8편과, 실무에 바로 적용할 디렉팅 팁 1개 + AI 팁 1개를 작성해 주세요.

[독자 프로필]
{preferences_text}

[오늘의 팁 필수 테마 (매일 순환 — 반드시 아래 지정 테마에 맞춰 작성)]
- 디렉팅·브랜딩 팁 테마: **{directing_lens[0]}** ({directing_lens[1]})
- AI × 디자인 팁 테마: **{ai_lens[0]}** ({ai_lens[1]})

[최근 이미 다룬 실무·AI 팁 목록 (유사한 주제·소재·툴 조합 절대 반복 금지!)]
{recent_tips_block}

[작성 규칙]
1. `articles`의 모든 사례는 반드시 [수집된 기사 후보]에 실제 존재하는 기사만 사용하세요. `source_url`과 `image_url`은 후보 값을 그대로 복사하세요.
2. `articles`에는 총 6~8편을 선별하되, 6대 카테고리(`패키지·물성`, `브랜딩·전략`, `공간·로컬·전시`, `컬러·아트·엔터`, `제품·CMF`, `AI·워크플로우`)가 폭넓게 골고루 담기도록 하고, 국내 기사도 좋은 글이 있으면 1~2편 이상 포함하세요.
3. `daily_tips`:
   - 반드시 위 **[오늘의 팁 필수 테마]**에 맞춰 작성하고, **[최근 이미 다룬 실무·AI 팁 목록]**과 겹치는 소재(예: 지류·엠보스 프롬프트 반복 등)는 절대 피하세요.
   - `ai_tip.tool_or_keyword`는 배지 1줄에 깔끔하게 들어가도록 **18자 이내의 짧은 툴명/키워드 1~2개**만 적고 괄호 부연설명은 쓰지 마세요 (예: `NotebookLM`, `Figma AI`, `Vizcom`, `Claude Artifacts`).
4. AI 특유의 상투어("따뜻한 모닝 커피", "~의 정수", "~를 선사합니다", "눈길을 사로잡는", "완벽한 조화")는 절대 쓰지 말고, 담백하고 밀도 높은 크리에이티브 디렉터 문체로 작성하세요.
5. 순수 JSON 객체 하나만 반환하세요.

{{
  "headline": "오늘 디자인 씬의 핵심 흐름을 짚는 담백한 한국어 헤드라인 (25자 이내)",
  "editorial_note": "인사치레 없이 오늘 선별된 사례들의 흐름을 1~2문장으로 간결하게 정리",
  "daily_tips": {{
    "directing_tip": {{
      "title": "명확한 디렉팅·브랜딩 팁 제목",
      "body": "왜 중요한지, 실무에서 어떻게 판단·디렉팅하는지 2~3문장",
      "action_item": "오늘 실무에서 바로 써볼 한 줄 체크포인트"
    }},
    "ai_tip": {{
      "title": "실용적인 AI × 디자인 팁 제목",
      "tool_or_keyword": "짧은 툴명 또는 키워드 (18자 이내, 괄호 설명 금지)",
      "body": "오늘 지정된 AI 테마를 실무에 바로 적용하는 구체적 방법 2~3문장",
      "action_item": "바로 시도해 볼 구체적인 활용법 또는 워크플로우 한 줄"
    }}
  }},
  "articles": [
    {{
      "title": "기사/프로젝트 핵심 제목 (한국어)",
      "studio_or_creator": "담당 스튜디오·에이전시·브랜드",
      "category": "패키지·물성 | 브랜딩·전략 | 공간·로컬·전시 | 컬러·아트·엔터 | 제품·CMF | AI·워크플로우 중 택1",
      "region": "해외 | 국내 중 택1",
      "key_lens": "핵심 감도 태그 (예: 지류·구조, 컬러 팔레트, 로컬 리뉴얼, CMF, AI 목업)",
      "summary_ko": "누가 어떤 의도로 어떻게 디자인했는지 2문장으로 구체적 요약",
      "takeaway_one_line": "디자이너 관점 핵심 포인트 한 줄 (25자 이내)",
      "image_url": "후보의 image_url 그대로",
      "source_name": "후보의 source_name 그대로",
      "source_url": "후보의 url 그대로"
    }}
  ]
}}

[수집된 기사 후보]
{json.dumps(compact, ensure_ascii=False, indent=2)}
"""


def build_brand_study_prompt(
    today_kst: datetime,
    archetype_name: str,
    archetype_desc: str,
    recent_brands: list[str],
    preferences_text: str,
) -> str:
    date_str = today_kst.strftime("%Y-%m-%d")
    recent_block = "\n".join(f"- {b}" for b in recent_brands[-90:]) or "- (아직 없음)"

    return f"""당신은 매거진 B 수준의 깊이 있는 브랜드 분석을 집필하는 크리에이티브 디렉터입니다.
오늘은 {date_str}이며, 오늘의 '브랜드 스터디' 테마 유형은 **[{archetype_name}]** 입니다.
테마 설명: {archetype_desc}

[독자 프로필]
{preferences_text}

[이미 다룬 브랜드 목록 (절대 중복 선정 금지)]
{recent_block}

[브랜드 스터디 작성 지침]
1. Google 검색을 활용해 **[{archetype_name}]** 유형에 가장 걸맞고, 패키지·브랜딩·전사 디자인 총괄(CD)을 꿈꾸는 디자이너에게 강렬한 영감 또는 냉철한 교훈을 줄 **브랜드 1곳**을 선정하고 최신 사실관계를 직접 확인하세요.
2. 단순 위키 요약이 아니라 다음 내용을 사실 기반으로 구체적으로 담아 주세요:
   - 설립 연도, 창립자/핵심 디자이너, 브랜드가 탄생한 배경과 결정적 전환점
   - 후대에 남을 아이코닉한 제품·패키지·공간·시각 언어(타이포, 컬러, 소재, 구조)
   - **현재 이 브랜드가 어떻게 되어가고 있는지** (또는 **잘 나갔지만 왜 흔들렸거나 망했는지** — 2025~2026년 최신 현황까지 반영!)
   - 패키지 디자이너 → 브랜딩·디자인 총괄(CD) 관점에서 내 일과 브랜드에 어떻게 적용할 수 있는지
3. **가독성 & 문체 규칙 (중요!)**:
   - AI 상투어 없이, 담백하고 날카로운 아카이브 리포트 문체로 작성하세요.
   - 긴 덩어리 문단(벽돌 텍스트)을 절대 만들지 마세요! `history_and_story`, `design_dna`, `current_status_or_lesson`, `cd_takeaway` 모두 **1~2문장마다 반드시 `\n\n`으로 문단을 나누어** 한눈에 쭉 읽히게 작성하세요.
4. `visual_search_queries`에는 Wikimedia Commons에서 해당 브랜드의 **실제 대표 제품·패키지·매장 사진**을 잘 찾을 수 있는 짧고 구체적인 영문 검색어 3개(각 2~3단어, 로고 제외 — 예: `["Braun SK4", "Braun T3", "Braun ET66"]`, `["Aesop store", "Aesop bottle", "Aesop interior"]`)를 반드시 넣어 주세요.
5. 반드시 아래 스키마의 순수 JSON 객체 하나만 출력하세요 (다른 설명 텍스트 금지).

{{
  "brand_name": "브랜드명 (예: Aesop (이솝))",
  "archetype": "{archetype_name}",
  "industry": "분야 (예: 코스메틱 · 패키지 · 공간)",
  "founded_origin": "설립 연도 및 국가 (예: 1987년 · 호주 멜버른)",
  "key_figure": "창립자 또는 핵심 디렉터/디자이너 (핵심 2명 이내로 간결하게)",
  "iconic_signature": "이 브랜드를 상징하는 디자인·패키지·시각 아이콘 한 줄",
  "history_and_story": "브랜드의 탄생 배경과 결정적 전환점 (1~2문장씩 \\n\\n으로 2문단 구성)",
  "design_dna": "패키지·물성·타이포·컬러·공간 등 디자인 DNA 분석 (1~2문장씩 \\n\\n으로 2문단 구성)",
  "current_status_or_lesson": "2025~2026년 기준 현재 근황 또는 몰락/정체 원인 분석 (1~2문장씩 \\n\\n으로 2문단 구성)",
  "cd_takeaway": "패키지·브랜딩 총괄(CD) 관점에서 우리 브랜드/실무에 바로 적용할 핵심 인사이트 (1~2문장씩 \\n\\n으로 2문단 구성)",
  "iconic_works": [
    "대표 아이코닉 제품/패키지/프로젝트 1 (간단 설명 포함)",
    "대표 아이코닉 제품/패키지/프로젝트 2 (간단 설명 포함)",
    "대표 아이코닉 제품/패키지/프로젝트 3 (간단 설명 포함)"
  ],
  "visual_search_queries": ["대표 제품/패키지 영문 검색어 1", "대표 제품/공간 영문 검색어 2", "대표 아이콘 영문 검색어 3"],
  "wikipedia_title": "영문 Wikipedia 문서 제목 (예: Braun_(company))",
  "wikipedia_search_query": "영문 Wikipedia 검색어 (예: Braun Dieter Rams)"
}}
"""


def build_offline_sample(candidates: list[dict[str, Any]], archetype_name: str) -> tuple[dict[str, Any], dict[str, Any]]:
    brand_study = {
        "brand_name": "Braun (브라운) — 프리뷰 샘플",
        "archetype": archetype_name,
        "industry": "산업디자인 · CMF · 패키지",
        "founded_origin": "1921년 · 독일 프랑크푸르트",
        "key_figure": "막스 브라운 / 디터 람스 (Dieter Rams)",
        "iconic_signature": "불필요한 장식을 제거한 기능적 그리드, 무채색 바디 + 단일 포인트 컬러 버튼",
        "history_and_story": "이 섹션은 Gemini API 연동 후 매일 실시간 웹 검색을 통해 새로운 브랜드의 역사·아이콘·현재 근황(또는 실패 원인)을 깊게 조사해 자동 작성됩니다.",
        "design_dna": "실제 실행 시 패키지·물성·타이포·컬러·공간 관점의 디자인 DNA가 구체적으로 분석됩니다.",
        "current_status_or_lesson": "신세대 브랜드의 현재 성적표나 과거 거대 브랜드의 몰락 원인까지 5가지 유형으로 매일 순환합니다.",
        "cd_takeaway": "패키지 디자이너에서 전사 디자인 총괄(CD)로 확장할 때 바로 참고할 실무 인사이트가 담깁니다.",
        "iconic_works": [
            "SK 4 포노슈퍼 (1956) — '백설공주의 관'이라 불린 아크릴 투명 덮개",
            "T3 포켓 라디오 (1958) — 훗날 아이팟에 영감을 준 미니멀 인터페이스",
        ],
        "image_url": "",
        "reference_urls": [],
    }
    curated = {
        "headline": "실제 6대 분야 디자인 RSS 수집 프리뷰",
        "editorial_note": "Gemini API 키 등록 후 첫 실행을 완료하면 실시간 브랜드 스터디와 6대 분야 감도 브리핑으로 자동 발행됩니다.",
        "daily_tips": {
            "directing_tip": {
                "title": "패키지 시안 리뷰 전 '진열 3초 룰' 점검하기",
                "body": "API 연동 후 매일 아침 브랜딩·디자인 총괄 관점의 실무 팁이 제공됩니다.",
                "action_item": "첫 실행 후 실제 팁을 확인해 보세요.",
            },
            "ai_tip": {
                "title": "패키지 지류·CMF 시뮬레이션에 AI 활용하기",
                "tool_or_keyword": "AI 워크플로우",
                "body": "API 연동 후 매일 아침 실무에 교차 적용할 AI 팁이 제공됩니다.",
                "action_item": "첫 실행 후 실제 AI 팁을 확인해 보세요.",
            },
        },
        "articles": [
            {
                "title": item["title"],
                "studio_or_creator": item["source_name"],
                "category": item["category"],
                "region": "국내" if item["region"] == "kr" else "해외",
                "key_lens": item["category"],
                "summary_ko": item["summary"] or "원문 링크에서 자세한 내용을 확인하세요.",
                "takeaway_one_line": f"{item['source_name']} ({item['published_kst']})",
                "image_url": item["image_url"],
                "source_name": item["source_name"],
                "source_url": item["url"],
            }
            for item in candidates[:7]
        ],
    }
    return brand_study, curated


def update_index_and_history(issue: dict[str, Any], is_sample: bool = False) -> None:
    index_data = load_json(INDEX_FILE, {"issues": [], "brands": [], "tips": []})
    date_str = issue["date"]

    if not is_sample:
        for old_issue in index_data.get("issues", []):
            if old_issue.get("is_sample") and old_issue["date"] != date_str:
                sample_file = ISSUES_DIR / f"{old_issue['date']}.json"
                if sample_file.exists():
                    sample_file.unlink()
        for key in ("issues", "brands", "tips"):
            index_data[key] = [
                x for x in index_data.get(key, []) if x["date"] != date_str and not x.get("is_sample")
            ]
    else:
        for key in ("issues", "brands", "tips"):
            index_data[key] = [x for x in index_data.get(key, []) if x["date"] != date_str]

    brand = issue["brand_study"]
    articles = issue.get("articles", [])
    tips = issue.get("daily_tips", {})

    index_data["issues"].append(
        {
            "date": date_str,
            "day_of_week_ko": issue["day_of_week_ko"],
            "edition_number": issue["edition_number"],
            "headline": issue["headline"],
            "brand_name": brand["brand_name"],
            "brand_archetype": brand.get("archetype", ""),
            "article_count": len(articles),
            "is_sample": is_sample,
        }
    )
    index_data["issues"].sort(key=lambda x: x["date"], reverse=True)

    index_data["brands"].append(
        {
            "date": date_str,
            "day_of_week_ko": issue["day_of_week_ko"],
            "brand_name": brand["brand_name"],
            "archetype": brand.get("archetype", ""),
            "industry": brand.get("industry", ""),
            "founded_origin": brand.get("founded_origin", ""),
            "iconic_signature": brand.get("iconic_signature", ""),
            "cd_takeaway": brand.get("cd_takeaway", ""),
            "image_url": brand.get("image_url", ""),
            "is_sample": is_sample,
        }
    )
    index_data["brands"].sort(key=lambda x: x["date"], reverse=True)

    index_data["tips"].append(
        {
            "date": date_str,
            "day_of_week_ko": issue["day_of_week_ko"],
            "directing_tip": tips.get("directing_tip", {}),
            "ai_tip": tips.get("ai_tip", {}),
            "is_sample": is_sample,
        }
    )
    index_data["tips"].sort(key=lambda x: x["date"], reverse=True)
    index_data["updated_at_kst"] = issue["generated_at_kst"]
    save_json(INDEX_FILE, index_data)

    if is_sample:
        return

    history = load_json(HISTORY_FILE, {"seen_urls": [], "studied_brands": []})
    seen_urls: list[str] = history.get("seen_urls", [])
    studied_brands: list[dict[str, str]] = history.get("studied_brands", [])

    for art in articles:
        u = normalize_url(art.get("source_url", ""))
        if u and u not in seen_urls:
            seen_urls.append(u)
    history["seen_urls"] = seen_urls[-700:]

    bkey = normalize_key(brand["brand_name"])
    studied_brands = [b for b in studied_brands if b.get("key") != bkey]
    studied_brands.append(
        {
            "date": date_str,
            "key": bkey,
            "label": brand["brand_name"],
            "archetype": brand.get("archetype", ""),
        }
    )
    history["studied_brands"] = studied_brands[-250:]
    save_json(HISTORY_FILE, history)


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate daily Sirius Design Archive issue.")
    parser.add_argument("--hours", type=int, default=None, help="Lookback hours (default: 84h Mon, 36h Tue-Sun).")
    parser.add_argument("--date", type=str, default=None, help="Override date YYYY-MM-DD (KST).")
    parser.add_argument("--sample-without-llm", action="store_true", help="Test live RSS without Gemini API.")
    args = parser.parse_args()

    now_kst = datetime.now(KST)
    today_kst = (
        datetime.strptime(args.date, "%Y-%m-%d").replace(tzinfo=KST) if args.date else now_kst
    )
    lookback_hours = args.hours if args.hours is not None else (84 if today_kst.weekday() == 0 else 36)

    sources = load_json(SOURCES_FILE, [])
    preferences_text = PREFERENCES_FILE.read_text(encoding="utf-8")
    history = load_json(HISTORY_FILE, {"seen_urls": [], "studied_brands": []})
    index_data = load_json(INDEX_FILE, {"issues": [], "brands": [], "tips": []})

    seen_url_set = set(history.get("seen_urls", []))
    recent_brands = [b["label"] for b in history.get("studied_brands", [])]

    date_str = today_kst.strftime("%Y-%m-%d")
    real_issues = [i for i in index_data.get("issues", []) if not i.get("is_sample")]
    existing_dates = {i["date"]: i.get("edition_number", 1) for i in real_issues}
    edition_num = (
        existing_dates[date_str]
        if date_str in existing_dates
        else max((i.get("edition_number", 0) for i in real_issues), default=0) + 1
    )

    archetype_name, archetype_desc = BRAND_ARCHETYPES[(edition_num - 1) % len(BRAND_ARCHETYPES)]
    directing_lens = DIRECTING_TIP_LENSES[(edition_num - 1) % len(DIRECTING_TIP_LENSES)]
    ai_lens = AI_TIP_LENSES[(edition_num - 1) % len(AI_TIP_LENSES)]

    recent_tips: list[str] = []
    for entry in index_data.get("tips", []):
        if entry.get("is_sample") or entry.get("date") == date_str:
            continue
        dt = entry.get("directing_tip") or {}
        at = entry.get("ai_tip") or {}
        if dt.get("title"):
            recent_tips.append(f"[디렉팅] {dt['title']}")
        if at.get("title"):
            kw = f" ({at['tool_or_keyword']})" if at.get("tool_or_keyword") else ""
            recent_tips.append(f"[AI] {at['title']}{kw}")

    print(
        f"[INFO] Starting Sirius Design Archive #{edition_num} for {date_str} "
        f"(lookback={lookback_hours}h, brand_archetype='{archetype_name}', "
        f"directing_lens='{directing_lens[0]}', ai_lens='{ai_lens[0]}')"
    )
    candidates, ok_sources = fetch_feed_articles(sources, lookback_hours, seen_url_set)
    print(f"[INFO] Collected {len(candidates)} balanced candidates from {ok_sources}/{len(sources)} feeds")

    if not candidates:
        print("[ERROR] No candidate articles fetched.", file=sys.stderr)
        return 1

    if args.sample_without_llm:
        brand_study, curated = build_offline_sample(candidates, archetype_name)
    else:
        enrich_candidates(candidates, max_fetch=24)
        api_key = os.environ.get("GEMINI_API_KEY", "").strip()
        if not api_key:
            print("[ERROR] GEMINI_API_KEY is not set.", file=sys.stderr)
            return 1
        preferred_model = os.environ.get("GEMINI_MODEL", "").strip() or None

        # Call 1: Curate 6-category articles + Directing Tip + AI Tip
        curation_prompt = build_curation_prompt(
            today_kst, preferences_text, candidates, directing_lens, ai_lens, recent_tips
        )
        curated, gemini_endpoint, _ = call_gemini_json(
            curation_prompt, api_key, preferred_model=preferred_model, use_google_search=False
        )

        # Call 2: Research Brand Deep Dive with live Google Search Grounding
        brand_prompt = build_brand_study_prompt(
            today_kst, archetype_name, archetype_desc, recent_brands, preferences_text
        )
        brand_study, _, grounding_refs = call_gemini_json(
            brand_prompt, api_key, preferred_model=preferred_model, use_google_search=True
        )
        brand_study["archetype"] = brand_study.get("archetype") or archetype_name
        brand_study["reference_urls"] = grounding_refs
        hero_img, gallery_imgs = fetch_brand_gallery_images(
            brand_study,
            grounding_refs,
            api_key=api_key,
            gemini_endpoint=gemini_endpoint,
        )
        brand_study["image_url"] = hero_img
        brand_study["gallery_images"] = gallery_imgs

        # Call 3: Vision-verify article photos
        verify_article_images_with_vision(
            curated.get("articles", []), candidates, api_key=api_key, gemini_endpoint=gemini_endpoint
        )

    issue_payload = {
        "date": date_str,
        "day_of_week_ko": DAY_NAMES_KO[today_kst.weekday()],
        "edition_number": edition_num,
        "generated_at_kst": now_kst.strftime("%Y-%m-%d %H:%M KST"),
        "fetched_sources_count": ok_sources,
        "candidate_articles_count": len(candidates),
        "is_sample": bool(args.sample_without_llm),
        "headline": curated["headline"],
        "editorial_note": curated["editorial_note"],
        "brand_study": brand_study,
        "daily_tips": curated.get("daily_tips", {}),
        "articles": curated.get("articles", []),
    }

    issue_path = ISSUES_DIR / f"{date_str}.json"
    save_json(issue_path, issue_payload)
    update_index_and_history(issue_payload, is_sample=bool(args.sample_without_llm))

    print(f"[SUCCESS] Saved Sirius Design Archive #{edition_num} -> {issue_path}")
    print(f"[BRAND] {brand_study['brand_name']} ({brand_study['archetype']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
