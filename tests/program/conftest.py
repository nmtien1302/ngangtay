import shutil

import pytest

from ngangtay.adapters import devtools
from ngangtay.adapters.web import Browser


def _browser_here() -> bool:
    try:
        return bool(shutil.which(devtools.find_browser()))
    except devtools.DevToolsError:
        return False


needs_browser = pytest.mark.skipif(not _browser_here(), reason="needs Chrome, Edge or Chromium")


@pytest.fixture(scope="session")
def browser():
    browser = Browser(headless=True, local_only=True)
    yield browser
    browser.close()


@pytest.fixture(scope="module")
def page(browser):
    return browser.page()
