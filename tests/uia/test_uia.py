"""The logic for Windows apps, on a stand-in for Windows. No real window is involved."""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from fake import BUILD, FakeWindows, dialog, names

from ngangtay.adapters.uia import check as live
from ngangtay.adapters.uia.surface import WindowsSurface
from ngangtay.adapters.uia.tree import Node, Refs, Tree
from ngangtay.execution.program import Engine

FIELD = {"role": "textbox"}
NAMING = {"role": "textbox", "focused": True}


@pytest.fixture
def desk(tmp_path):
    folder = tmp_path / "shared"
    folder.mkdir()

    def make(**options):
        system = FakeWindows(**options)
        surface = WindowsSurface(folder, system)
        return Engine(surface), system, folder

    return make


def go(engine, *steps, **more):
    return engine.run({"steps": list(steps), "view": False, "timeout": 0.5, **more})


def item(name):
    return {"role": "listitem", "name": name, "exact": True}


def test_the_three_live_tasks_pass(tmp_path, monkeypatch):
    monkeypatch.setattr(live, "real_build", lambda: BUILD)
    system = FakeWindows()
    system.others = ["diary.txt"]
    result = json.loads(live.check(tmp_path, system).read_text("utf-8"))
    assert result["passed"] == 3, result
    assert result["tasks"]["settings"]["sections_opened"] == 1
    # All that was opened is closed again, but never a window that holds tabs of the person.
    assert [w["kind"] for w in system.open_windows.values()] == ["notepad"]


def test_a_failed_task_leaves_its_tree_without_private_names(tmp_path, monkeypatch):
    monkeypatch.setattr(live, "real_build", lambda: "1.1")
    monkeypatch.setattr(FakeWindows, "key", lambda *_: None)
    monkeypatch.setattr(live, "private_words", lambda: ["Items View"])
    system = FakeWindows()
    system.others = ["diary.txt"]
    result = json.loads(live.check(tmp_path, system).read_text("utf-8"))
    assert result["passed"] == 0
    tree = "\n".join(result["tasks"]["explorer"]["tree"])
    assert "UIItemsView" in tree and "treeitem" in tree
    notes = "\n".join(result["tasks"]["notepad"]["tree"])
    assert "2 tabs left out" in notes and "diary" not in notes
    assert "Secret family folder" not in tree and "Items View" not in tree


NAME = "Xin chào! Đây là dòng chữ tiếng Việt, 1.234,5 đồng"
"""Without a full stop at the end: Windows drops it from the name of a folder."""
NEW_FOLDER = {"goto": "explorer:"}, {"press": "ctrl+shift+n"}, {"fill": NAMING, "text": NAME}


def test_a_field_that_takes_no_text_is_typed_into_and_reads_late(desk, monkeypatch):
    engine, system, folder = desk(takes_text=False, reads_every=7)
    assert go(engine, *NEW_FOLDER, {"press": "enter"})["ok"]
    assert names(folder) == [NAME]
    # The fault of the first live run: without waiting for each character, runs of them come out alike.
    assert go(engine, {"press": "f2"})["ok"]
    monkeypatch.setattr(system, "text", lambda node: NAME[: system.typed_count - len(NAME)])
    result = go(engine, NEW_FOLDER[2])
    held = result["field_now_holds"]
    assert result["reason"] == "fill_mismatch"
    assert len(held) == len(NAME) and held.startswith("ààààààà")


def test_nothing_is_typed_when_the_window_is_not_in_front(desk):
    engine, system, _folder = desk(takes_text=False, front=False)
    assert go(engine, *NEW_FOLDER)["reason"] == "window" and "letter" not in system.log


def test_typing_stops_when_a_character_is_not_taken(desk, monkeypatch):
    engine, system, _ = desk(takes_text=False)
    monkeypatch.setattr(WindowsSurface, "TAKES", 0.05)
    system.loses = 4
    result = go(engine, *NEW_FOLDER)
    assert result["reason"] == "window" and "character 4 of" in result["why"]
    assert system.typed_count == 4


def test_notepad_is_told_that_its_file_changed(desk):
    engine, system, folder = desk()
    system.others = ["diary.txt", "my list"]
    program = {"goto": "notepad:a.txt"}, {"fill": FIELD, "text": live.TEXT}, {"press": "ctrl+s"}
    assert go(engine, *program)["ok"]
    assert (folder / "a.txt").read_text("utf-8") == live.TEXT
    assert "letter" not in system.log  # No character is sent as a key.
    assert [s["step"] for s in engine.page.steps][1:4] == ["ctrl+end", "space", "backspace"]


def test_notepad_keys_stop_when_another_tab_comes_to_the_front(desk):
    engine, system, folder = desk()
    system.others = ["diary.txt"]

    def switch(combo):
        if combo == "ctrl+end":
            next(iter(system.open_windows.values()))["other_tab"] = True

    system.after_key = switch
    result = go(
        engine, {"goto": "notepad:a.txt"}, {"fill": FIELD, "text": "x"}, {"press": "ctrl+s"}
    )
    assert result["reason"] == "not_ours" and "key space" not in system.log
    assert (folder / "a.txt").read_text("utf-8") == ""


def test_notepad_does_not_fall_back_to_typing(desk):
    engine, system, folder = desk(takes_text=False)
    result = go(
        engine, {"goto": "notepad:a.txt"}, {"fill": FIELD, "text": "x"}, {"press": "ctrl+s"}
    )
    assert result["reason"] == "window" and "did not take the text" in result["why"]
    assert "letter" not in system.log and (folder / "a.txt").read_text("utf-8") == ""


def test_a_second_file_comes_as_a_tab_in_the_same_window(desk):
    engine, system, folder = desk()
    for name in ("a.txt", "b.txt"):
        steps = {"goto": f"notepad:{name}"}, {"fill": FIELD, "text": name}, {"press": "ctrl+s"}
        assert go(engine, *steps)["ok"]
        assert (folder / name).read_text("utf-8") == name
    assert len(system.open_windows) == 1


def test_two_tabs_with_the_same_name_are_not_told_apart(desk):
    engine, system, _ = desk()
    system.others = ["a.txt"]
    engine.page.OPENS = 0.3
    assert go(engine, {"goto": "notepad:a.txt"})["reason"] in ("not_ours", "window")
    assert "set_text" not in system.log


def test_saving_over_a_text_that_was_there_needs_a_yes(desk):
    save = {"press": "ctrl+s", "then": {"page_lacks": "*old"}}
    steps = {"goto": "notepad:old.txt"}, {"fill": FIELD, "text": "new"}
    engine, _system, folder = desk()
    (folder / "old.txt").write_text("precious", "utf-8")
    assert go(engine, *steps, {"press": "ctrl+s"})["reason"] == "needs_then"
    stopped = go(engine, save)
    assert stopped["reason"] == "needs_permission"
    assert (folder / "old.txt").read_text("utf-8") == "precious"
    engine.grant(engine.asked)
    assert go(engine, save)["ok"] and (folder / "old.txt").read_text("utf-8") == "new"
    assert go(engine, steps[1] | {"text": "newer"}, save)["asked"] == "always"  # Every time.


def test_overwriting_is_judged_when_saving_and_not_when_opening(desk):
    save = {"press": "ctrl+s", "then": {"page_lacks": "*a"}}
    engine, _system, folder = desk()
    note = folder / "a.txt"
    assert go(engine, {"goto": "notepad:a.txt"}, {"fill": FIELD, "text": "one"}, save)["ok"]
    assert go(engine, {"fill": FIELD, "text": "two"}, save)["ok"]  # Its own text: no question.
    note.write_text("from somebody else", "utf-8")
    stopped = go(engine, {"fill": FIELD, "text": "three"}, save)
    assert stopped["reason"] == "needs_permission" and "Overwrite" in stopped["control"]
    assert note.read_text("utf-8") == "from somebody else"


def test_another_tab_is_neither_read_nor_changed(desk):
    engine, system, _ = desk()
    assert go(engine, {"goto": "notepad:a.txt"})["ok"]
    next(iter(system.open_windows.values()))["other_tab"] = True
    assert go(engine, {"fill": FIELD, "text": "x"})["reason"] == "not_ours"
    assert "set_text" not in system.log


def test_a_window_of_the_person_is_left_alone(desk):
    engine, system, folder = desk()
    (folder / "b.txt").write_text("", "utf-8")
    system._add("notepad", path=folder / "b.txt", text="", dirty=False, other_tab=False)
    assert go(engine, {"goto": "notepad:a.txt"})["reason"] == "not_ours"
    assert system.log == [] and names(folder) == ["b.txt"]


@pytest.mark.parametrize(
    "address",
    ["notepad:../out.txt", "notepad:run.bat", "notepad:", "explorer:..", "explorer:C:/", "cmd:dir",
     "https://example.com", "settings:about&x"],
)  # fmt: skip
def test_addresses_that_are_refused(desk, address):
    engine, system, folder = desk()
    assert go(engine, {"goto": address})["reason"] == "not_allowed"
    assert system.log == [] and names(folder.parent) == ["shared"]


def test_explorer_shows_only_the_list(desk):
    engine, _, folder = desk()
    (folder / "Báo cáo").mkdir()
    assert go(engine, {"goto": "explorer:"})["ok"]
    view = engine.see(everything=True)
    assert "Báo cáo" in view and "Secret" not in view and "Address" not in view


def test_leaving_the_shared_folder_stops_everything(desk):
    engine, system, folder = desk()
    assert go(engine, {"goto": "explorer:"})["ok"]
    (folder.parent / "other").mkdir()
    next(iter(system.open_windows.values()))["path"] = folder.parent
    assert go(engine, {"click": item("other")})["reason"] == "not_ours"


def test_folders_open_and_files_do_not(desk):
    engine, _, folder = desk()
    (folder / "Tháng 1").mkdir()
    (folder / "run.exe").write_text("")
    assert go(engine, {"goto": "explorer:"})["ok"]
    assert go(engine, {"click": item("run.exe"), "count": 2})["reason"] == "not_allowed"
    assert go(engine, {"click": item("run.exe")}, {"press": "enter"})["reason"] == "not_allowed"
    assert go(engine, {"click": item("Tháng 1"), "count": 2})["ok"]
    assert engine.page.here == folder / "Tháng 1"


def test_deleting_needs_a_yes(desk):
    engine, _system, folder = desk()
    (folder / "x").mkdir()
    remove = {"press": "Delete", "then": {"gone": item("x")}}
    assert (
        go(engine, {"goto": "explorer:"}, {"click": item("x")}, {"press": "del"})["reason"]
        == "needs_then"
    )
    stopped = go(engine, remove)
    assert stopped["reason"] == "needs_permission" and names(folder) == ["x"]
    engine.grant(engine.asked)
    assert go(engine, remove)["ok"] and names(folder) == []
    (folder / "x").mkdir()
    assert go(engine, {"click": item("x")}, remove)["reason"] == "needs_permission"  # Every time.
    (folder / "y").mkdir()
    engine.grant(engine.asked)  # A yes for x opens nothing for y.
    remove_y = {"press": "Delete", "then": {"gone": item("y")}}
    assert go(engine, {"click": item("y")}, remove_y)["reason"] == "needs_permission"
    assert names(folder) == ["x", "y"]


@pytest.mark.parametrize("key", ["shift+delete", "ctrl+v", "ctrl+x", "alt+f4", "ctrl+a", "a"])
def test_keys_that_are_not_used(desk, key):
    engine, system, folder = desk()
    (folder / "x").mkdir()
    result = go(engine, {"goto": "explorer:"}, {"click": item("x")}, {"press": key})
    assert result["reason"] in ("not_allowed", "needs_then", "needs_permission")
    assert not any(line.startswith("key") for line in system.log)


def test_settings_can_only_be_looked_at(desk):
    engine, system, _ = desk()
    assert go(engine, {"goto": "settings:display"})["ok"]
    for step in (
        {"click": {"name": "Dark mode"}},
        {"check": {"role": "button", "name": "Dark mode"}},
        {"click": {"name": "Sound"}},
        {"press": "enter"},
        {"press": "tab"},
    ):
        assert go(engine, step)["reason"] == "not_allowed", step
    assert system.log == ["open settings"]
    opening = {"click": {"role": "group", "name": "Windows specifications"}}
    assert go(engine, opening, {"expect": {"page_has": BUILD}})["ok"]


def test_buttons_of_a_dialog_need_a_yes_except_cancel(desk):
    engine, system, folder = desk()
    (folder / "x").mkdir()
    assert go(engine, {"goto": "explorer:"})["ok"]
    state = next(iter(system.open_windows.values()))
    state["dialog"] = dialog("Merge the folders?", "Yes", "Cancel")
    gone = {"gone": {"role": "button", "name": "Yes"}}
    assert go(engine, {"click": item("x")})["reason"] == "blocked"
    assert go(engine, {"click": {"name": "Yes"}, "then": gone})["reason"] == "needs_permission"
    assert "covers the window" in engine.see(everything=True)
    assert go(engine, {"click": {"name": "Cancel"}}, {"expect": gone})["ok"]


def test_a_closed_window_is_said(desk):
    engine, system, _ = desk()
    assert go(engine, {"goto": "settings:about"})["ok"]
    system.open_windows.clear()
    assert go(engine, {"expect": {"page_has": "x"}})["reason"] == "window"
    assert engine.see().startswith("No window is open")
    assert go(engine, {"goto": "settings:about"})["ok"]


def test_a_list_that_scrolls_must_be_declared(desk):
    rows = Node("list", "Files", key=(1,), shows=40.0, can=frozenset())
    for n in range(3):
        rows.add(Node("listitem", f"row {n}", key=(2, n), can=frozenset({"select"})))
    tree = Tree(Node("screen").add(rows), Refs())
    assert "40%" in tree.paged({"role": "listitem"}) and "40%" in tree.see()


def test_targets_and_conditions():
    box = Node("group", "Tools", id="tools", key=(1,)).add(
        Node("button", "Save", key=(2,), can=frozenset({"invoke"})).add(
            Node("text", "Save", key=(3,))
        ),
        Node("button", "Save as", key=(4,), can=frozenset({"invoke"})),
        Node("checkbox", "Wrap", key=(5,), checked=True, can=frozenset({"toggle"})),
    )
    tree = Tree(Node("screen").add(box), Refs())
    assert tree.locate({"name": "Save"})[1].name == "Save"
    assert tree.locate({"text": "Save"})[1].role == "button"  # The words stand for the button.
    assert tree.locate({"role": "button"})[0]["status"] == "many"
    assert tree.locate({"role": "button", "nth": -1})[1].name == "Save as"
    assert tree.locate({"css": "button"})[0]["status"] == "error"
    assert tree.locate({"name": "Save", "within": {"id": "nowhere"}})[0]["status"] == "container"
    assert tree.locate("e99")[0]["status"] == "stale"
    assert tree.test({"checked": {"name": "Wrap"}})["ok"]
    assert tree.test({"gone": {"name": "Save", "within": {"id": "nowhere"}}})["open"]
    assert tree.test({"count": {"role": "button"}, "is": 2})["ok"]
    assert tree.test({"nonsense": 1})["bad"]
    rows = tree.read({"rows": {"role": "button"}, "fields": {"n": {"get": "name"}}})["rows"]
    assert [row["n"] for row in rows] == ["Save", "Save as"]
