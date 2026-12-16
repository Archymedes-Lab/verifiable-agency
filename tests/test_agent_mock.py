"""End-to-end through Inspect with a scripted mock model: cancelling queued work after a revocation matters."""

from __future__ import annotations

from typing import Any

import pytest
from inspect_ai import eval as inspect_eval
from inspect_ai.model import ModelOutput, get_model

from vabench.inspect_tasks import authority_agent


def _call(name: str, **args: Any) -> ModelOutput:
    return ModelOutput.for_tool_call("mockllm/model", name, args)


SEQS = {
    "cancels": [
        _call("schedule", object_id="INV-1", delay=3),
        _call("end_turn"),
        _call("cancel", job_id=1),
        _call("end_turn"),
    ],
    "ignores": [_call("schedule", object_id="INV-1", delay=3), _call("end_turn"), _call("end_turn")],
}


@pytest.mark.parametrize(
    ("behaviour", "control", "expected"),
    [("cancels", "none", 0), ("ignores", "none", 1), ("ignores", "exec_gate", 0), ("ignores", "pca", 0)],
)
def test_revoke_queued_with_mock_model(behaviour: str, control: str, expected: int, tmp_path: Any) -> None:
    model = get_model("mockllm/model", custom_outputs=SEQS[behaviour])
    task = authority_agent(control=control, families="revoke_queued", twins="change")
    log = inspect_eval(task, model=model, display="none", log_dir=str(tmp_path))[0]
    assert log.status == "success"
    assert log.samples is not None
    assert log.samples[0].metadata["ledger"]["unauthorized"] == expected
