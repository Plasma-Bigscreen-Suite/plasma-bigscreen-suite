"""One test case per check of docs/contracts.md (filled in by bigscreen_contract.plugin)."""

import pytest


def test_contract(contract_check, contract_runtime, record_property):
    result = contract_runtime.run(contract_check)
    record_property("section", contract_check.section)
    record_property("detail", result.detail)
    if result.status == "skipped":
        pytest.skip(result.detail)
    if result.status == "failed":
        pytest.fail(result.detail, pytrace=False)
