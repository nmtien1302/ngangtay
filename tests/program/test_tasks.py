"""One whole task on two layouts of site/app.html: write a test of 12 questions and publish it.

The page is not a real site and was written together with the engine. No model is involved: the
program is ready-made.
"""

import json
from pathlib import Path

import pytest
from check import grade
from conftest import needs_browser
from person import Agreed
from programs import program_a, program_b, rows_for

HERE = Path(__file__).parent
SITE = "file://" + str(HERE / "site" / "app.html")


@needs_browser
@pytest.mark.parametrize("layout", ["a", "b"])
def test_written_program(browser, layout):
    truth = json.loads((HERE / "tasks" / "t12" / "truth.json").read_text("utf-8"))
    page = browser.page(f"{SITE}?v={layout}")
    engine = Agreed(page)
    make = program_a if layout == "a" else program_b
    program = make(rows_for(truth["questions"]), truth["title"], truth["subject"], truth["minutes"])
    result = engine.run(program)
    score = grade(page.evaluate("window.__dump()"), truth)
    assert result["ok"] and score["all_ok"], (result, score)
    print(layout, len(engine.questions), "questions")
