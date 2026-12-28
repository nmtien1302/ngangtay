import pytest
from fakes import FakeComputer

from ngangtay.bench import report
from ngangtay.bench.tasks import KINDS, make
from ngangtay.core import ActionError
from ngangtay.execution.actions import validate
from ngangtay.execution.executor import Executor
from ngangtay.execution.skills import Skill, SkillStore, replay, split_text
from ngangtay.perception.screen import fit
from ngangtay.safety.rules import risk

GOAL = "Add a customer"


@pytest.mark.parametrize(
    "bad",
    [
        "click",
        {"do": "explode"},
        {"do": "left_click"},
        {"do": "left_click", "at": [900, 10]},
        {"do": "left_click", "at": [True, 10]},
        {"do": "left_click", "at": [1, 1], "hold": "hyper"},
        {"do": "type", "text": ""},
        {"do": "type", "text": "a", "at": [1, 1]},
        {"do": "wait", "seconds": 3600},
        {"do": "scroll", "at": [1, 1], "direction": "sideways"},
    ],
)
def test_bad_actions_are_refused(bad):
    with pytest.raises(ActionError):
        validate(bad, (800, 600))


def test_nothing_runs_when_one_action_is_malformed():
    computer = FakeComputer()
    with pytest.raises(ActionError):
        Executor(computer).run([{"do": "type", "text": "a"}, {"do": "left_click"}])
    assert computer.done == []


@pytest.mark.parametrize("size", [(1366, 768), (1920, 1080), (2560, 1440), (3840, 2160)])
def test_fit_keeps_shape_and_limits(size):
    w, h = fit(*size)
    assert w <= 1456 and -(-w // 28) * -(-h // 28) <= 1568
    assert abs(w / h - size[0] / size[1]) < 0.01


def test_batch_runs_and_returns_the_final_screen():
    computer = FakeComputer()
    executor = Executor(computer)
    executor.look()
    result = executor.run(
        [{"do": "left_click", "at": computer.middle("Name")}, {"do": "type", "text": "Hạnh"}]
    )
    assert result.complete and "nothing visible" in result.lines[0]
    assert "changed" in result.lines[1]


def test_batch_stops_before_a_click_whose_target_moved():
    computer = FakeComputer()
    executor = Executor(computer)
    executor.look()
    save = computer.middle("Save")
    computer.on_perform = lambda name, args: computer.labels.update(Save=(400, 450))
    result = executor.run([{"do": "type", "text": "x"}, {"do": "left_click", "at": save}])
    assert result.done == 1 and [name for name, _ in computer.done] == ["type"]


def test_click_without_a_look_is_refused_unless_unseen():
    computer = FakeComputer()
    click = {"do": "left_click", "at": computer.middle("Save")}
    assert Executor(computer).run([click]).done == 0
    assert Executor(computer).run([{**click, "unseen": True}]).done == 1


def test_risky_actions_are_blocked():
    computer = FakeComputer()
    result = Executor(computer).run([{"do": "type", "text": "rm -rf /"}])
    assert result.done == 0 and computer.done == []
    assert (
        Executor(computer, allow=lambda why: True)
        .run([{"do": "type", "text": "rm -rf /"}])
        .complete
    )
    assert risk("key", {"text": "Alt+F4"}) and not risk("key", {"text": "ctrl+s"})


def test_split_text():
    values = {"name": "An", "email": "an@example.com"}
    assert split_text("An", values) == [{"value": "name"}]
    assert split_text("to: an@example.com;", values) == [
        {"text": "to: "},
        {"value": "email"},
        {"text": ";"},
    ]
    assert split_text("Another", values) == [{"text": "Another"}]


def learned(computer, values):
    executor = Executor(computer)
    executor.look()
    assert executor.run(
        [
            {"do": "left_click", "at": computer.middle("Name")},
            {"do": "type", "text": values["name"]},
            {"do": "left_click", "at": computer.middle("Save")},
        ]
    ).complete
    return Skill.from_history(GOAL, values, executor.history, computer)


def test_skill_survives_saving_and_takes_new_values(tmp_path):
    store = SkillStore(tmp_path)
    store.save(learned(FakeComputer(), {"name": "Hạnh"}))
    computer = FakeComputer()
    skill = store.match("add a  CUSTOMER", {"name": "Quỳnh"}, computer)
    assert replay(Executor(computer), skill, {"name": "Quỳnh"}).complete
    assert [a["text"] for n, a in computer.done if n == "type"] == ["Quỳnh"]


def test_a_value_that_was_never_typed_must_stay_the_same():
    skill = learned(FakeComputer(), {"name": "Hạnh", "city": "Huế"})
    assert skill.fits(GOAL, {"name": "Lan", "city": "Huế"})
    assert not skill.fits(GOAL, {"name": "Lan", "city": "Hà Nội"})
    assert not skill.fits(GOAL, {"name": "Lan"})


def test_replay_follows_a_moved_target():
    skill = learned(FakeComputer(), {"name": "Hạnh"})
    computer = FakeComputer()
    computer.labels["Save"] = (130, 420)
    assert replay(Executor(computer), skill, {"name": "Lan"}).complete
    assert list(computer.done[-1][1]["at"]) == computer.middle("Save")


def test_replay_hands_back_and_goes_on_from_the_same_step():
    skill = learned(FakeComputer(), {"name": "Hạnh"})
    computer = FakeComputer()
    save = computer.labels.pop("Save")
    executor = Executor(computer)
    result = replay(executor, skill, {"name": "Lan"}, patience=0.1)
    assert (result.done, result.total) == (2, 3)
    computer.labels["Save"] = save
    assert replay(executor, skill, {"name": "Lan"}, first=result.done, patience=0.1).complete


def test_replay_never_guesses_between_two_equal_targets():
    skill = learned(FakeComputer(), {"name": "Hạnh"})
    computer = FakeComputer()
    computer.labels = {"Name": (100, 100)}
    original = computer.screenshot

    def two_saves():
        image = original()
        source = FakeComputer().screenshot().crop((0, 280, 330, 350))
        image.paste(source, (0, 380))
        image.paste(source, (0, 480))
        return image

    computer.screenshot = two_saves
    assert replay(Executor(computer), skill, {"name": "Lan"}, patience=0.1).done == 2


def test_tasks_are_repeatable():
    for kind in KINDS:
        assert make(kind, 3) == make(kind, 3) != make(kind, 4)


def test_table_ignores_the_speed_of_failures():
    row = {"task": "form", "actions": 7}
    text = report.table(
        [
            {**row, "who": "human", "passed": True, "seconds": 20},
            {**row, "who": "bot", "passed": True, "seconds": 30},
            {**row, "who": "bot", "passed": False, "seconds": 1},
        ]
    )
    assert "| form | bot | 1/2 | 30.0 s | 7 | 1.50x |" in text


def test_scrolling_needs_no_check():
    computer = FakeComputer()
    executor = Executor(computer)
    executor.look()
    computer.labels = {}
    at = [160, 115]
    assert executor.run([{"do": "scroll", "at": at, "direction": "down"}]).complete
    computer.labels = {"Name": (100, 100)}
    assert not executor.run([{"do": "left_click", "at": at}]).complete
