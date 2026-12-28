"""The timers of a page run late on a busy computer, all of them and in order. No model."""

import pytest
from conftest import needs_browser
from test_waits import site, t30, t46  # noqa: F401  `site` is a fixture.

LATE = "const real = window.setTimeout; window.setTimeout = (f, ms, ...a) => real(f, (ms || 0) + 150, ...a);"


@needs_browser
@pytest.mark.parametrize("check", [t30, t46], ids=lambda f: f.__name__)
def test_a_page_whose_timers_run_late(check, page, site):  # noqa: F811
    script = page.call("Page.addScriptToEvaluateOnNewDocument", source=LATE)["identifier"]
    try:
        ok, detail = check(page, site)
    finally:
        page.call("Page.removeScriptToEvaluateOnNewDocument", identifier=script)
    assert ok, detail
