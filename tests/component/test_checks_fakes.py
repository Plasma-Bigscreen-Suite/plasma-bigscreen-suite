import pytest

from bigscreen_contract.fakes.ambient import AmbientModel
from bigscreen_contract.fakes.assist import AssistModel
from bigscreen_contract.fakes.glance import GlanceModel
from bigscreen_contract.registry import select

from .kit import make, run

MODELS = {"glance": GlanceModel, "ambient": AmbientModel, "assist": AssistModel}
CASES = [(key, entry.id) for key in MODELS for entry in select(key) if "launch" not in entry.needs]


@pytest.mark.parametrize(("component", "check_id"), CASES, ids=[f"{k}-{c}" for k, c in CASES])
async def test_every_check_passes_against_each_fake(component, check_id):
    result = await run(make(MODELS[component]), check_id)
    assert result.status == "passed", result.detail
