"""A page that shows another site in a frame, as pages with a video or an advertisement do. On site/quyen.html, no model."""

import time

import pytest
from conftest import needs_browser
from person import Ordinary
from test_tiers import click, go, log, web  # noqa: F401  `web` is a fixture.

from ngangtay.adapters.devtools import ActionError, web_address


@needs_browser
def test_a_frame_of_another_site_is_not_waited_for(page, web):  # noqa: F811
    page.goto(web[0])
    began = time.perf_counter()
    assert go(Ordinary(page), click("#line", "x"))["reason"] == "needs_permission"
    assert (
        time.perf_counter() - began < 2.0
    )  # It took 3 seconds, the most that is waited for a server.


@needs_browser
def test_a_press_where_the_frame_was_a_moment_ago_reaches_the_button(page, web):  # noqa: F811
    for _ in range(10):
        page.goto(f"{web[0]}?says=Đã lưu xong.")
        result = go(Ordinary(page), {"click": {"css": "#open"}}, click("#ok", "ok"))
        assert result["ok"] and log(page) == ["ok"], result


@pytest.mark.parametrize(
    "address", ["https://[::1]:4" + "@43/a", "https://a[b]@c.com/", "https://[::1]x/"]
)
def test_brackets_that_are_not_around_the_host_are_refused(address):
    with pytest.raises(ActionError):
        web_address(address)


def test_an_address_in_brackets_is_still_taken():
    assert web_address("http://[::1]:8080/a") == "http://[::1]:8080/a"
