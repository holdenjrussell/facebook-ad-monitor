from pathlib import Path
import sys


SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

from analyze_competitor import _md_to_html  # noqa: E402


def test_md_to_html_formats_tables_numbered_lists_and_inline_styles() -> None:
    html = _md_to_html(
        """# Report

| Rank | Hook |
| --- | --- |
| 1 | **Soft sheets** |

1. First action
2. Second action with [doc](https://example.com)
"""
    )

    assert "<table>" in html
    assert "<th>Rank</th>" in html
    assert "<td><b>Soft sheets</b></td>" in html
    assert "<ol>" in html
    assert '<a href="https://example.com">doc</a>' in html
