import asyncio
import json


class Asker:
    """Sends one request to a model and returns the result, or the error code."""

    def __init__(self, model):
        self.model = model
        self.n = 0

    async def __call__(self, command, **arguments):
        self.n += 1
        text = json.dumps({"id": f"r{self.n}", "command": command, **arguments})
        reply = json.loads(await self.model.execute(text))
        return reply["result"] if reply["ok"] else reply["error"]["code"]


class QuietPort:
    """What a recording bridge says when nothing is late."""

    output = "free"
    late = ()

    async def released(self):
        pass


class GatedPort(QuietPort):
    """A bridge that answers `take` only once `answer` is set; `gives` is what it answers."""

    def __init__(self, gives="taken"):
        self.calls = []
        self.gives = gives
        self.asked = asyncio.Event()
        self.answer = asyncio.Event()

    async def take(self, owner, reason, wanted, adopt):
        self.calls.append("take")
        self.asked.set()
        await self.answer.wait()
        return self.gives

    async def guard(self, owner, reason):
        self.calls.append("guard")
        return "guarded"

    async def end(self, interruption):
        self.calls.append(f"end {interruption}")

    async def during_take(self, start, interrupt):
        """Run `start`, then `interrupt` while the take is pending; the results of both."""
        started = asyncio.create_task(start)
        await self.asked.wait()
        interrupted = await interrupt
        self.answer.set()
        return await started, interrupted
