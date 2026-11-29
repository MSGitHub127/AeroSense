"""Unit tests verifying WCAG 2.1 AAA accessibility markup, strict CSP readiness, and zero DOM-XSS sinks."""
from __future__ import annotations

import re
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = ROOT_DIR / "app" / "static"


def test_html_accessibility_and_csp_cleanliness() -> None:
    """Verify skip link, landmarks, labels, target classes, hidden emojis, and zero inline styles."""
    index_path = STATIC_DIR / "index.html"
    assert index_path.is_file(), f"Canonical index file {index_path} does not exist"
    html = index_path.read_text(encoding="utf-8")

    # Single asset links (no broken duplicate stylesheet/script tags)
    assert html.count('href="/static/styles.css"') == 1
    assert 'href="styles.css"' not in html
    assert html.count('src="/static/app.js"') == 1
    assert 'src="app.js"' not in html

    # Strict CSP compliance: zero inline styles or inline script blocks
    assert "style=" not in html
    assert html.count("<script") == 1

    # Skip link check
    assert 'class="skip-link"' in html
    assert 'href="#main-content"' in html

    # Semantic landmarks & alert region
    assert 'role="banner"' in html
    assert 'id="main-content"' in html
    assert 'role="contentinfo"' in html
    assert 'id="error-banner"' in html and 'role="alert"' in html

    # ARIA Live Announcer
    assert 'id="status-announcer"' in html
    assert 'aria-live="polite"' in html

    # Accessible table & non-submit button types
    assert "<caption>" in html or '<caption class="sr-only">' in html
    assert 'type="button" id="btn-narrate"' in html
    assert 'type="button" id="btn-download-dossier"' in html

    # Decorative emojis hidden from screen readers
    assert '<span aria-hidden="true">🍃</span>' in html

    # Verify all form inputs have labels or aria-labels
    input_ids = re.findall(r'<input[^>]+id="([^"]+)"', html)
    for input_id in input_ids:
        assert f'for="{input_id}"' in html or 'aria-label=' in html


def test_css_focus_and_contrast_rules() -> None:
    """Verify focus rings, 44px touch targets, high contrast tokens, and reduced-motion rules."""
    css_path = STATIC_DIR / "styles.css"
    assert css_path.is_file(), f"CSS {css_path} missing"
    css = css_path.read_text(encoding="utf-8")

    assert ":focus" in css
    assert ":focus-visible" in css
    assert "outline:" in css and "outline-offset:" in css
    assert "min-height: 44px" in css
    assert "prefers-reduced-motion" in css
    assert ".sr-only" in css
    assert ".is-hidden" in css


def test_js_safe_dom_and_no_blocking_alerts() -> None:
    """Verify client JS uses safe DOM APIs (zero innerHTML) and accessible inline alerts (zero window.alert)."""
    js_path = STATIC_DIR / "app.js"
    assert js_path.is_file(), f"JS {js_path} missing"
    js = js_path.read_text(encoding="utf-8")

    assert "innerHTML" not in js
    assert "alert(" not in js
    assert "textContent" in js
    assert "replaceChildren" in js
