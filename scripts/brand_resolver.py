# /// script
# requires-python = ">=3.10"
# dependencies = ["playwright>=1.40.0", "mcp>=1.0.0", "httpx-sse>=0.4.0"]
# ///
"""Brand-to-Ad-Library URL resolver.

Resolution chain:
1. Facebook page scrape (extract userID from page source) -- PROVEN WORKING
2. Brave Search API (if BRAVE_SEARCH_API_KEY set)
3. Constructed search URL (lowest confidence fallback)

Usage:
    uv run scripts/brand_resolver.py "Bedsure"
    uv run scripts/brand_resolver.py "Nike" --country US
"""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

# IMPORTANT: Do NOT use .resolve() -- breaks profile isolation via symlinks
_script_dir = pathlib.Path(__file__).parent
_skill_dir = _script_dir.parent


def _load_skill_env():
    env_file = _skill_dir / ".env"
    if not env_file.exists():
        return
    with open(env_file) as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            key, value = key.strip(), value.strip().strip("'\"")
            if key and key not in os.environ:
                os.environ[key] = value


_load_skill_env()


# ---------------------------------------------------------------------------
# URL construction
# ---------------------------------------------------------------------------

def build_ad_library_url(
    brand_name: str,
    country: str = "US",
    page_id: str | None = None,
    active_status: str = "all",
    ad_type: str = "all",
) -> str:
    """Build a Facebook Ad Library URL.

    When page_id is provided, uses ?id=PAGE_ID&search_type=page.
    Otherwise uses ?q=brand_name&search_type=page.
    ALWAYS ad_type=all, NEVER political_and_issue_ads.
    """
    params: dict[str, str] = {
        "active_status": active_status,
        "ad_type": "all",  # Force all, never political
        "country": country,
        "search_type": "page",
    }
    if page_id:
        params["id"] = page_id
    else:
        params["q"] = brand_name

    return "https://www.facebook.com/ads/library/?" + urllib.parse.urlencode(params)


# ---------------------------------------------------------------------------
# Step 1: Facebook page scrape (primary -- PROVEN WORKING)
# ---------------------------------------------------------------------------

def _fb_page_scrape(brand_name: str) -> dict | None:
    """Try Facebook page slugs and extract userID from page source.

    Uses BrightData persistent MCP client (preferred, bypasses bot detection)
    with Playwright as fallback.
    """
    slug = re.sub(r"[^a-zA-Z0-9]", "", brand_name.lower())

    variations = [
        slug,
        f"{slug}official",
        f"{slug}Home",
        f"{slug}-us",
    ]

    # Try BrightData MCP first (preferred -- bypasses bot detection)
    if os.environ.get("BRIGHTDATA_API_KEY"):
        import asyncio
        _sd = str(pathlib.Path(__file__).parent)
        if _sd not in sys.path:
            sys.path.insert(0, _sd)
        try:
            from brightdata_scraper import scrape_facebook_page
            print("[brand_resolver] Using BrightData MCP for page scrape")
            for var in variations:
                page_url = f"https://www.facebook.com/{var}/"
                try:
                    result = asyncio.run(scrape_facebook_page(page_url))
                    if result:
                        result["page_name"] = result.get("page_name") or brand_name
                        return result
                except Exception as e:
                    print(f"  [brand_resolver] BrightData failed for /{var}/: {e}")
                    continue
        except ImportError:
            print("[brand_resolver] brightdata_scraper not available, trying Playwright")

    # Playwright fallback
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("[brand_resolver] playwright not installed, skipping FB page scrape")
        return None

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            ctx_kwargs = {
                "user_agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                              "AppleWebKit/537.36 (KHTML, like Gecko) "
                              "Chrome/120.0.0.0 Safari/537.36",
            }
            context = browser.new_context(**ctx_kwargs)
            page = context.new_page()

            for var in variations:
                url = f"https://www.facebook.com/{var}/"
                try:
                    page.goto(url, timeout=15000, wait_until="domcontentloaded")
                except Exception:
                    continue

                title = page.title() or ""
                if any(skip in title for skip in ["Page Not Found", "Log in", "Error", "Log In"]):
                    continue

                html = page.content()
                match = re.search(r'"userID"\s*:\s*"(\d{8,})"', html)
                if match:
                    page_id = match.group(1)
                    page_name = title.split(" | ")[0].split(" - ")[0].strip() or brand_name
                    return {
                        "page_id": page_id,
                        "page_name": page_name,
                        "slug": var,
                    }
        finally:
            browser.close()

    return None


# ---------------------------------------------------------------------------
# Step 2: Brave Search
# ---------------------------------------------------------------------------

def brave_search(query: str, count: int = 10) -> list[dict]:
    """Search using Brave Search API. Returns list of {title, url, description}."""
    api_key = os.environ.get("BRAVE_SEARCH_API_KEY")
    if not api_key:
        return []

    params = urllib.parse.urlencode({"q": query, "count": count})
    url = f"https://api.search.brave.com/res/v1/web/search?{params}"
    req = urllib.request.Request(url, headers={
        "Accept": "application/json",
        "Accept-Encoding": "gzip",
        "X-Subscription-Token": api_key,
    })

    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            import gzip
            data = resp.read()
            if resp.headers.get("Content-Encoding") == "gzip":
                data = gzip.decompress(data)
            body = json.loads(data)
    except Exception as e:
        print(f"[brand_resolver] Brave search failed: {e}")
        return []

    results = []
    for item in body.get("web", {}).get("results", []):
        results.append({
            "title": item.get("title", ""),
            "url": item.get("url", ""),
            "description": item.get("description", ""),
        })
    return results


def _brave_resolve(brand_name: str) -> dict | None:
    """Use Brave Search to find the brand's Facebook page slug or ID.

    Strategy:
    1. Search for the brand's actual Facebook page (not Ad Library URLs) to get the slug.
    2. Only fall back to Ad Library URLs if the slug in the URL contains the brand name
       (to avoid picking up random advertisers whose ID appears near the brand name).
    """
    if not os.environ.get("BRAVE_SEARCH_API_KEY"):
        return None

    brand_lower = brand_name.lower().replace(" ", "").replace("-", "")

    # Step 1: Look for actual Facebook page URLs (facebook.com/slug, not /ads/library)
    results = brave_search(f'"{brand_name}" site:facebook.com', count=15)
    for r in results:
        url = r.get("url", "")
        # Match facebook.com/someSlug (skip ads/library, /events, /photos, etc.)
        slug_match = re.match(
            r'https?://(?:www\.)?facebook\.com/([A-Za-z0-9._-]+)/?(?:\?.*)?$', url
        )
        if slug_match:
            slug = slug_match.group(1)
            # Skip generic/non-page paths
            if slug.lower() in ("ads", "pages", "groups", "events", "marketplace", "watch"):
                continue
            # Only accept if the slug looks like this brand
            if brand_lower[:5] in slug.lower().replace("-", "").replace(".", ""):
                return {
                    "page_id": None,
                    "page_name": brand_name,
                    "slug": slug,
                }

    # Step 2: Fall back to Ad Library URLs -- but ONLY if the URL's advertiser name
    # matches the brand (check page title/description in search result snippet)
    for r in results:
        url = r.get("url", "")
        snippet = (r.get("description", "") + " " + r.get("title", "")).lower()
        if "ads/library" not in url:
            continue
        match = re.search(r'[?&]id=(\d+)', url)
        if match and brand_lower[:5] in snippet:
            return {
                "page_id": match.group(1),
                "page_name": brand_name,
                "slug": None,
            }

    return None


# ---------------------------------------------------------------------------
# Facebook suggestions API (kept for backwards compat, usually returns 400)
# ---------------------------------------------------------------------------

def _fb_suggestions_resolve(brand_name: str) -> dict | None:
    """Try the Facebook suggestions API. Usually blocked (HTTP 400)."""
    url = (
        "https://www.facebook.com/ads/library/api/?"
        + urllib.parse.urlencode({"q": brand_name, "fields": "id,name"})
    )
    req = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                      "AppleWebKit/537.36 (KHTML, like Gecko) "
                      "Chrome/120.0.0.0 Safari/537.36",
    })
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read())
        if isinstance(data, list) and data:
            entry = data[0]
            return {
                "page_id": str(entry.get("id", "")),
                "page_name": entry.get("name", brand_name),
                "slug": None,
            }
    except Exception:
        pass
    return None


# ---------------------------------------------------------------------------
# Main resolver
# ---------------------------------------------------------------------------

def resolve_brand(brand_name: str, country: str = "US") -> dict:
    """Resolve a brand name to an Ad Library URL.

    Returns: {brand_name, page_id, page_name, url, confidence_score, source}
    """
    # Step 1: Facebook page scrape (primary)
    result = _fb_page_scrape(brand_name)
    if result:
        return {
            "brand_name": brand_name,
            "page_id": result["page_id"],
            "page_name": result["page_name"],
            "url": build_ad_library_url(brand_name, country=country, page_id=result["page_id"]),
            "confidence_score": "high",
            "source": "facebook_page_scrape",
        }

    # Step 1b: FB suggestions API (usually blocked but try)
    result = _fb_suggestions_resolve(brand_name)
    if result and result.get("page_id"):
        return {
            "brand_name": brand_name,
            "page_id": result["page_id"],
            "page_name": result["page_name"],
            "url": build_ad_library_url(brand_name, country=country, page_id=result["page_id"]),
            "confidence_score": "high",
            "source": "facebook_suggestions_api",
        }

    # Step 2: Brave Search
    result = _brave_resolve(brand_name)
    if result:
        if result.get("page_id"):
            return {
                "brand_name": brand_name,
                "page_id": result["page_id"],
                "page_name": result["page_name"],
                "url": build_ad_library_url(brand_name, country=country, page_id=result["page_id"]),
                "confidence_score": "medium",
                "source": "brave_search",
            }
        elif result.get("slug"):
            # Found a Facebook page slug -- use keyword search by brand name
            # which is safer than a potentially wrong numeric ID
            url = build_ad_library_url(brand_name, country=country)
            return {
                "brand_name": brand_name,
                "page_id": None,
                "page_name": result["page_name"],
                "url": url,
                "confidence_score": "medium",
                "source": "brave_search_slug",
                "slug": result["slug"],
            }

    # Step 3: Constructed search URL (DANGER -- may pull wrong brand)
    print(f"[WARNING] Could not resolve {brand_name!r} to a specific page ID.")
    print("[WARNING] Falling back to search URL -- this may show ads from the WRONG brand!")
    return {
        "brand_name": brand_name,
        "page_id": None,
        "page_name": brand_name,
        "url": build_ad_library_url(brand_name, country=country),
        "confidence_score": "danger",
        "source": "constructed_search_url",
    }


# ---------------------------------------------------------------------------
# Competitor discovery
# ---------------------------------------------------------------------------

def discover_competitors(
    brand_name: str,
    category: str | None = None,
    limit: int = 10,
    use_brave: bool = True,
) -> list[dict]:
    """Discover competitor brands using Brave Search.

    Returns list of {brand_name, page_id, page_name, url, confidence_score, source}.
    """
    if not use_brave or not os.environ.get("BRAVE_SEARCH_API_KEY"):
        print("[brand_resolver] Brave Search API key not set, cannot discover competitors")
        return []

    # Generic terms to exclude
    exclude = {
        "amazon", "walmart", "target", "google", "facebook", "instagram",
        "tiktok", "youtube", "pinterest", "reddit", "twitter", "ebay",
        "etsy", "shopify", "alibaba", "aliexpress", "costco",
    }

    queries = [f"{brand_name} competitors"]
    if category:
        queries.append(f"best {category} brands")
        queries.append(f"brands like {brand_name} {category}")
    else:
        queries.append(f"brands like {brand_name}")

    seen: set[str] = set()
    candidates: list[str] = []

    for query in queries:
        results = brave_search(query, count=10)
        for r in results:
            text = f"{r.get('title', '')} {r.get('description', '')}".lower()
            # Extract capitalized brand-like words (2+ chars)
            words = re.findall(r'\b[A-Z][a-zA-Z]{2,}\b', f"{r.get('title', '')} {r.get('description', '')}")
            for w in words:
                wl = w.lower()
                if wl not in exclude and wl != brand_name.lower() and wl not in seen:
                    seen.add(wl)
                    candidates.append(w)

    # Deduplicate and limit
    candidates = candidates[:limit * 2]  # Over-fetch since some won't resolve

    # Resolve each candidate
    competitors: list[dict] = []
    for name in candidates:
        if len(competitors) >= limit:
            break
        try:
            resolved = resolve_brand(name)
            if resolved.get("confidence_score") != "danger":
                competitors.append(resolved)
        except Exception:
            continue

    return competitors


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description="Resolve brand name to Ad Library URL")
    parser.add_argument("brand", help="Brand name to resolve")
    parser.add_argument("--country", default="US", help="Country code (default: US)")
    parser.add_argument("--json", action="store_true", help="Output as JSON")
    args = parser.parse_args()

    result = resolve_brand(args.brand, country=args.country)

    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(f"Brand:      {result['brand_name']}")
        print(f"Page ID:    {result.get('page_id', 'N/A')}")
        print(f"Page Name:  {result.get('page_name', 'N/A')}")
        print(f"URL:        {result['url']}")
        print(f"Confidence: {result['confidence_score']}")
        print(f"Source:     {result['source']}")


if __name__ == "__main__":
    main()
