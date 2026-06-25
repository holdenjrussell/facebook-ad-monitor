# /// script
# requires-python = ">=3.10"
# dependencies = ["mcp>=1.0.0", "httpx-sse>=0.4.0"]
# ///
"""Facebook Ad Library scraper using BrightData Scraping Browser via persistent MCP client.

Connects to BrightData's SSE MCP endpoint and holds the session open across
multiple tool calls, keeping the browser session alive for navigate -> scroll ->
get_html chaining.

Usage:
    from brightdata_scraper import scrape_ad_library
    result = asyncio.run(scrape_ad_library(url, media_type="both", limit=20))
    # result = {"images": [...], "videos": [...], "brand": "...", "landing_pages": [...]}
"""

from __future__ import annotations

import asyncio
import datetime
import hashlib
import json
import os
import pathlib
import re
from html.parser import HTMLParser


# IMPORTANT: Do NOT use .resolve() -- breaks profile isolation via symlinks
_script_dir = pathlib.Path(__file__).parent
_skill_dir = _script_dir.parent


def _load_env_file(path: pathlib.Path):
    if not path.exists():
        return
    with open(path) as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            key, value = key.strip(), value.strip().strip("'\"")
            if key and key not in os.environ:
                os.environ[key] = value


def _load_skill_env():
    # Try skill-level .env first, then scripts-level .env as fallback
    _load_env_file(_skill_dir / ".env")
    _load_env_file(_script_dir / ".env")


_load_skill_env()

# ---------------------------------------------------------------------------
# SSE endpoint
# ---------------------------------------------------------------------------

_SSE_GROUPS = "advanced_scraping,ecommerce,social,browser,finance,business,research,app_stores"


def _build_sse_url() -> str:
    """Build the BrightData MCP SSE endpoint URL from env."""
    token = os.environ.get("BRIGHTDATA_API_KEY", "")
    if not token:
        raise RuntimeError("BRIGHTDATA_API_KEY not set in .env")
    return f"https://mcp.brightdata.com/sse?token={token}&groups={_SSE_GROUPS}"


# ---------------------------------------------------------------------------
# HTML parsing for media URLs
# ---------------------------------------------------------------------------

class _MediaExtractor(HTMLParser):
    """Extract image and video URLs from Facebook Ad Library HTML."""

    def __init__(self):
        super().__init__()
        self.images: list[str] = []
        self.videos: list[str] = []
        self.landing_pages: list[str] = []
        self._in_video = False

    def handle_starttag(self, tag, attrs):
        attr_dict = dict(attrs)

        if tag == "img":
            src = attr_dict.get("src", "")
            if src and ("scontent" in src or "fbcdn" in src or "lookaside.fbsbx.com" in src):
                if self._is_large_enough(src):
                    self.images.append(src)

        if tag == "video":
            self._in_video = True
            src = attr_dict.get("src", "")
            if src and ("video" in src or "fbcdn" in src):
                self.videos.append(src)

        if tag == "source" and self._in_video:
            src = attr_dict.get("src", "")
            if src:
                self.videos.append(src)

        if tag == "a":
            href = attr_dict.get("href", "")
            if "l.facebook.com/l.php" in href:
                try:
                    from urllib.parse import urlparse, parse_qs
                    parsed = urlparse(href)
                    params = parse_qs(parsed.query)
                    dest = params.get("u", [""])[0]
                    if dest:
                        self.landing_pages.append(dest)
                except Exception:
                    pass
            elif href.startswith("http") and "facebook.com" not in href and "fb.com" not in href:
                self.landing_pages.append(href)

    def handle_endtag(self, tag):
        if tag == "video":
            self._in_video = False

    def _is_large_enough(self, url: str) -> bool:
        """Heuristic: skip images that are likely icons/avatars based on URL params."""
        m = re.search(r'[/ps](\d+)x(\d+)', url)
        if m:
            w, h = int(m.group(1)), int(m.group(2))
            if w < 100 or h < 100:
                return False
        return True


def _extract_fbcdn_urls_from_text(text: str) -> dict[str, list[str]]:
    """Fallback: extract fbcdn URLs directly from raw HTML/text via regex."""
    images = []
    videos = []

    url_pattern = re.compile(r'https?://[^\s"\'<>]+(?:scontent|fbcdn|lookaside\.fbsbx\.com)[^\s"\'<>]+')
    for url in url_pattern.findall(text):
        url = url.replace("\\u0025", "%").replace("&amp;", "&")
        if any(ext in url.lower() for ext in (".mp4", ".mov", "video")):
            videos.append(url)
        elif any(ext in url.lower() for ext in (".jpg", ".jpeg", ".png", ".webp", "dst-jpg")):
            images.append(url)
        elif "scontent" in url:
            images.append(url)

    return {"images": images, "videos": videos}


def extract_media_from_html(html: str) -> dict[str, list[str]]:
    """Extract media URLs from Ad Library HTML using both parser and regex."""
    parser = _MediaExtractor()
    try:
        parser.feed(html)
    except Exception:
        pass

    regex_results = _extract_fbcdn_urls_from_text(html)

    seen_images = set()
    images = []
    for url in parser.images + regex_results["images"]:
        if url not in seen_images:
            seen_images.add(url)
            images.append(url)

    seen_videos = set()
    videos = []
    for url in parser.videos + regex_results["videos"]:
        if url not in seen_videos:
            seen_videos.add(url)
            videos.append(url)

    return {
        "images": images,
        "videos": videos,
        "landing_pages": list(dict.fromkeys(parser.landing_pages)),
    }


# ---------------------------------------------------------------------------
# Brand detection from HTML
# ---------------------------------------------------------------------------

def detect_brand_from_html(html: str) -> str:
    """Try to extract brand name from Ad Library HTML."""
    m = re.search(r'<img[^>]+class="[^"]*_8nqq[^"]*"[^>]+alt="([^"]+)"', html)
    if m:
        return m.group(1).strip()

    m = re.search(r'<title>([^<]+)</title>', html)
    if m:
        title = m.group(1).strip()
        for sep in (" - ", " | ", " \u2014 "):
            parts = title.split(sep)
            for part in parts:
                part = part.strip()
                if part and "Ad Library" not in part and "Facebook" not in part:
                    return part

    return ""


# ---------------------------------------------------------------------------
# Persistent MCP client session
# ---------------------------------------------------------------------------

async def _call_tool(session, tool_name: str, args: dict | None = None, timeout_s: float = 120) -> str:
    """Call a BrightData MCP tool and return the text content."""
    result = await session.call_tool(
        tool_name,
        arguments=args or {},
        read_timeout_seconds=datetime.timedelta(seconds=timeout_s),
    )
    # Extract text from result content
    texts = []
    for block in result.content:
        if hasattr(block, "text"):
            texts.append(block.text)
    return "\n".join(texts)


async def scrape_ad_library(
    url: str,
    media_type: str = "both",
    limit: int = 50,
    max_scrolls: int = 20,
) -> dict:
    """Scrape Facebook Ad Library using BrightData persistent MCP session.

    Args:
        url: Facebook Ad Library URL
        media_type: "images", "videos", or "both"
        limit: Max media items to collect
        max_scrolls: Max scroll iterations

    Returns:
        {"images": [...], "videos": [...], "brand": "...", "landing_pages": [...]}
    """
    from mcp import ClientSession
    from mcp.client.sse import sse_client

    sse_url = _build_sse_url()
    print(f"[brightdata] Connecting to BrightData MCP endpoint...")

    async with sse_client(sse_url, timeout=30, sse_read_timeout=600) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            print("[brightdata] Session initialized")

            # Navigate
            print(f"[brightdata] Navigating to Ad Library...")
            await _call_tool(session, "scraping_browser_navigate", {
                "url": url,
                "country": "US",
            }, timeout_s=60)
            await asyncio.sleep(5)  # wait for JS to load

            # Get initial HTML and detect brand
            print("[brightdata] Getting initial page HTML...")
            html = await _call_tool(session, "scraping_browser_get_html", timeout_s=60)
            brand = detect_brand_from_html(html)
            if brand:
                print(f"[brightdata] Brand detected: {brand}")

            # Collect media through scrolling
            seen_images: set[str] = set()
            seen_videos: set[str] = set()
            ordered_images: list[str] = []
            ordered_videos: list[str] = []
            all_landing_pages: list[str] = []
            no_new_count = 0
            max_no_new = 5

            def _count() -> int:
                if media_type == "both":
                    return max(len(ordered_images), len(ordered_videos))
                return len(ordered_images) + len(ordered_videos)

            def _collect(page_html: str):
                nonlocal no_new_count
                before = _count()
                found = extract_media_from_html(page_html)

                if media_type in ("images", "both"):
                    for img_url in found["images"]:
                        if img_url not in seen_images:
                            seen_images.add(img_url)
                            ordered_images.append(img_url)

                if media_type in ("videos", "both"):
                    for vid_url in found["videos"]:
                        if vid_url not in seen_videos:
                            seen_videos.add(vid_url)
                            ordered_videos.append(vid_url)

                for lp in found.get("landing_pages", []):
                    if lp not in all_landing_pages:
                        all_landing_pages.append(lp)

                after = _count()
                if after > before:
                    no_new_count = 0
                    print(f"  [scroll] Found {after - before} new -- total {after}")
                else:
                    no_new_count += 1

            # Initial collection
            _collect(html)

            # Scroll loop
            scroll_count = 0
            while _count() < limit and no_new_count < max_no_new and scroll_count < max_scrolls:
                print(f"  [scroll] Scrolling ({scroll_count + 1}/{max_scrolls})...")
                await _call_tool(session, "scraping_browser_scroll", timeout_s=30)
                await asyncio.sleep(3)  # wait for lazy-loading

                html = await _call_tool(session, "scraping_browser_get_html", timeout_s=60)
                _collect(html)
                scroll_count += 1

                if _count() >= limit:
                    break

            total = _count()
            lp_count = len(all_landing_pages)
            lp_note = f", {lp_count} landing pages" if lp_count else ""
            print(f"  [scroll] Discovery complete -- {len(ordered_images)} images, {len(ordered_videos)} videos ({total} total{lp_note})")

            return {
                "images": ordered_images,
                "videos": ordered_videos,
                "brand": brand,
                "landing_pages": all_landing_pages,
            }


async def scrape_facebook_page(page_url: str) -> dict | None:
    """Scrape a Facebook page to extract userID for brand resolution.

    Returns {"page_id": str, "page_name": str, "slug": str} or None.
    """
    from mcp import ClientSession
    from mcp.client.sse import sse_client

    sse_url = _build_sse_url()

    async with sse_client(sse_url, timeout=30, sse_read_timeout=120) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()

            await _call_tool(session, "scraping_browser_navigate", {
                "url": page_url,
                "country": "US",
            }, timeout_s=30)
            await asyncio.sleep(3)

            html = await _call_tool(session, "scraping_browser_get_html", timeout_s=30)

            # Check for error pages
            title_m = re.search(r'<title>([^<]+)</title>', html)
            title = title_m.group(1).strip() if title_m else ""
            if any(skip in title for skip in ["Page Not Found", "Log in", "Error", "Log In"]):
                return None

            # Extract userID
            match = re.search(r'"userID"\s*:\s*"(\d{8,})"', html)
            if match:
                page_id = match.group(1)
                page_name = title.split(" | ")[0].split(" - ")[0].strip()
                return {
                    "page_id": page_id,
                    "page_name": page_name,
                    "slug": page_url.rstrip("/").split("/")[-1],
                }

    return None


def is_available() -> bool:
    """Check if BrightData MCP scraping is available (BRIGHTDATA_API_KEY set)."""
    return bool(os.environ.get("BRIGHTDATA_API_KEY"))


# ---------------------------------------------------------------------------
# CLI for standalone testing
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="BrightData Ad Library scraper (persistent MCP client)")
    parser.add_argument("url", help="Facebook Ad Library URL")
    parser.add_argument("--type", choices=["images", "videos", "both"], default="both")
    parser.add_argument("--limit", type=int, default=20)
    parser.add_argument("--max-scrolls", type=int, default=15)
    args = parser.parse_args()

    if not is_available():
        print("[error] BRIGHTDATA_API_KEY not set", file=__import__("sys").stderr)
        __import__("sys").exit(1)

    result = asyncio.run(scrape_ad_library(args.url, args.type, args.limit, args.max_scrolls))
    print(f"\nBrand: {result['brand']}")
    print(f"Images: {len(result['images'])}")
    print(f"Videos: {len(result['videos'])}")
    print(f"Landing pages: {len(result['landing_pages'])}")

    if result["images"]:
        print("\nFirst 3 images:")
        for u in result["images"][:3]:
            print(f"  {u[:120]}...")
    if result["videos"]:
        print("\nFirst 3 videos:")
        for u in result["videos"][:3]:
            print(f"  {u[:120]}...")
