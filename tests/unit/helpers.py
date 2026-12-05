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
