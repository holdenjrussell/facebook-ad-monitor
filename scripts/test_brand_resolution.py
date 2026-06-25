#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10"
# dependencies = []
# ///
"""Test suite for brand resolution and ad downloading.

Run: python3 scripts/test_brand_resolution.py
Prints PASS/FAIL for each test, exits 0 if all pass.
"""

from __future__ import annotations

import json
import sys
import os
import pathlib
from urllib.parse import urlparse, parse_qs

# IMPORTANT: Do NOT use .resolve() -- breaks profile isolation via symlinks
_script_dir = pathlib.Path(__file__).parent
if str(_script_dir) not in sys.path:
    sys.path.insert(0, str(_script_dir))

from brand_resolver import build_ad_library_url, _fb_suggestions_resolve, resolve_brand
from ad_library_dl import sanitize_brand, scroll_and_discover

passed = 0
failed = 0


def test(name: str, condition: bool, detail: str = ""):
    global passed, failed
    if condition:
        passed += 1
        print(f"  PASS: {name}")
    else:
        failed += 1
        msg = f"  FAIL: {name}"
        if detail:
            msg += f" -- {detail}"
        print(msg)


# -------------------------------------------------------------------------
# Test 1: build_ad_library_url always uses ad_type=all
# -------------------------------------------------------------------------
print("\n--- Test 1: build_ad_library_url defaults ---")
url1 = build_ad_library_url("TestBrand")
p1 = parse_qs(urlparse(url1).query)
test("ad_type defaults to all", p1.get("ad_type") == ["all"], f"got {p1.get('ad_type')}")
test("active_status defaults to all", p1.get("active_status") == ["all"], f"got {p1.get('active_status')}")
test("search_type is page", p1.get("search_type") == ["page"], f"got {p1.get('search_type')}")
test("q param present", p1.get("q") == ["TestBrand"], f"got {p1.get('q')}")
test("no political ad_type", "political" not in url1.lower())

# -------------------------------------------------------------------------
# Test 2: build_ad_library_url with page_id uses id= instead of q=
# -------------------------------------------------------------------------
print("\n--- Test 2: build_ad_library_url with page_id ---")
url2 = build_ad_library_url("TestBrand", page_id="123456789")
p2 = parse_qs(urlparse(url2).query)
test("id param present", p2.get("id") == ["123456789"], f"got {p2.get('id')}")
test("q param absent when page_id given", "q" not in p2, f"q={p2.get('q')}")
test("ad_type still all", p2.get("ad_type") == ["all"])

# -------------------------------------------------------------------------
# Test 3: sanitize_brand
# -------------------------------------------------------------------------
print("\n--- Test 3: sanitize_brand ---")
test("simple name", sanitize_brand("Nike") == "Nike")
test("spaces to underscore", sanitize_brand("My Brand") == "My_Brand")
test("special chars removed", sanitize_brand("B&B's!") == "B_B_s_")
test("empty fallback", sanitize_brand("") == "UnknownBrand")

# -------------------------------------------------------------------------
# Test 4: Facebook suggestions API (live, may fail without network)
# -------------------------------------------------------------------------
print("\n--- Test 4: Facebook suggestions API (live) ---")
try:
    fb_result = _fb_suggestions_resolve("Nike")
    if fb_result is None:
        test("FB suggestions returned result", False, "returned None (network issue or API changed)")
    else:
        test("FB suggestions returned result", True)
        test("has page_id", bool(fb_result.get("page_id")), f"got {fb_result.get('page_id')}")
        test("has page_name", bool(fb_result.get("page_name")), f"got {fb_result.get('page_name')}")
        test("URL contains id=", "id=" in fb_result.get("url", ""), f"got {fb_result.get('url')}")
except Exception as e:
    test("FB suggestions API callable", False, str(e))

# -------------------------------------------------------------------------
# Test 5: resolve_brand returns URL with id= param (or at least correct query)
# -------------------------------------------------------------------------
print("\n--- Test 5: resolve_brand for Bedsure ---")
try:
    resolved = resolve_brand("Bedsure")
    test("resolve_brand returns dict", isinstance(resolved, dict))
    test("has url key", "url" in resolved)
    test("has confidence_score", "confidence_score" in resolved)
    test("URL is facebook ad library", "facebook.com/ads/library" in resolved.get("url", ""))

    # The key fix: URL should contain id= if resolution succeeded
    url_has_id = "id=" in resolved.get("url", "")
    confidence = resolved.get("confidence_score", "low")
    if url_has_id:
        test("URL contains id= (page-specific)", True)
    else:
        test("URL contains id= (page-specific)", False,
             f"confidence={confidence}, source={resolved.get('source')}, url={resolved.get('url', '')[:80]}")

    # Should never be "political"
    test("no political in URL", "political" not in resolved.get("url", "").lower())
except Exception as e:
    test("resolve_brand callable", False, str(e))

# -------------------------------------------------------------------------
# Test 6: Limit enforcement logic
# -------------------------------------------------------------------------
print("\n--- Test 6: Limit enforcement ---")

# Simulate the limit trimming logic from ad_library_dl.py main()
def simulate_limit(media_type: str, limit: int, n_images: int, n_videos: int):
    """Simulate the limit trimming and return (img_count, vid_count)."""
    images = list(range(n_images))
    videos = list(range(n_videos))

    if media_type == "images":
        images = images[:limit]
        videos = []
    elif media_type == "videos":
        images = []
        videos = videos[:limit]
    else:
        # "both" -- limit applies per type
        images = images[:limit]
        videos = videos[:limit]

    return len(images), len(videos)

# --type images --limit 2: should get 2 images, 0 videos
img_c, vid_c = simulate_limit("images", 2, 10, 10)
test("type=images limit=2 -> 2 imgs", img_c == 2, f"got {img_c}")
test("type=images limit=2 -> 0 vids", vid_c == 0, f"got {vid_c}")

# --type videos --limit 2: should get 0 images, 2 videos
img_c, vid_c = simulate_limit("videos", 2, 10, 10)
test("type=videos limit=2 -> 0 imgs", img_c == 0, f"got {img_c}")
test("type=videos limit=2 -> 2 vids", vid_c == 2, f"got {vid_c}")

# --type both --limit 2: should get 2 images, 2 videos (limit per type)
img_c, vid_c = simulate_limit("both", 2, 10, 14)
test("type=both limit=2 -> 2 imgs", img_c == 2, f"got {img_c}")
test("type=both limit=2 -> 2 vids", vid_c == 2, f"got {vid_c}")

# --type both --limit 2 with fewer available
img_c, vid_c = simulate_limit("both", 2, 1, 14)
test("type=both limit=2 few imgs -> 1 img", img_c == 1, f"got {img_c}")
test("type=both limit=2 few imgs -> 2 vids", vid_c == 2, f"got {vid_c}")

# -------------------------------------------------------------------------
# Summary
# -------------------------------------------------------------------------
print(f"\n{'='*40}")
total = passed + failed
print(f"Results: {passed}/{total} passed, {failed}/{total} failed")
if failed:
    print("SOME TESTS FAILED")
    sys.exit(1)
else:
    print("ALL TESTS PASSED")
    sys.exit(0)
