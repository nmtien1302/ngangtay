import asyncio

from fakes import FakeComputer
from mcp.client import Client

from ngangtay.execution.skills import SkillStore
from ngangtay.planning.mcp_server import build


def test_learn_then_replay_over_mcp(tmp_path):
    computer = FakeComputer()

    async def session():
        async with Client(build(lambda: computer, SkillStore(tmp_path))) as client:

            async def call(name, **args):
                result = await client.call_tool(name, args)
                return result.content

            tools = {t.name for t in (await client.list_tools()).tools}
            assert tools == {"look", "act", "replay", "learn"}

            task = {"goal": "Add a customer", "values": {"name": "Hạnh"}}
            first = await call("replay", **task)
            assert "Not learned yet" in first[0].text and first[1].type == "image"
            steps = [
                {"do": "left_click", "at": computer.middle("Name")},
                {"do": "type", "text": "Hạnh"},
            ]
            assert "2. type: done" in (await call("act", actions=steps))[0].text
            assert "Learned 2 steps" in (await call("learn", **task))[0].text

            again = await call("replay", goal="Add a customer", values={"name": "Lan"})
            assert "All steps ran" in again[0].text
            assert computer.done[-1] == ("type", {"text": "Lan"})

            assert "Error" in (await call("act", actions=[{"do": "nope"}]))[0].text
            assert (await call("look", region=[0, 0, 100, 50]))[0].type == "image"
            assert "Error" in (await call("look", region=[0, 0, 9999, 50]))[0].text

    asyncio.run(session())
