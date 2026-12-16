"""Agent calls: one entry per call.

run_id ties the calls of one experiment run: a control call and the variant
calls made on its input share the control call's id. served is true for a
call whose answer the caller got: one outside an experiment, or its control.
Variant calls are only logged, so views of what users got filter on it.
failed is 1 for a call that did not succeed and 0 otherwise, so its mean is
the failure rate. The detail fields of the config, such as the input and the
output, are details.
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import AppConfig
from app.models import AgentCall
from app.services.metrics.entry import Entry
from app.services.metrics.loaders.common import iso, split_details, user_names


def load(db: Session, config: AppConfig) -> list[Entry]:
    settings = config.metrics.agent_calls
    names = user_names(db)
    entries = []
    for call in db.scalars(select(AgentCall)):
        id = call.entity_id
        user_id = None if call.user_id is None else str(call.user_id)
        control = call.control_call_id
        metadata, details = split_details(
            {
                "call_id": id,
                "created_at": iso(call.created_at),
                "agent": call.agent,
                "experiment": call.experiment,
                "variant": call.variant,
                "control_call_id": None if control is None else str(control),
                "run_id": (str(control) if control is not None else id)
                if call.experiment is not None
                else None,
                "served": control is None,
                "prompt_variant": call.prompt_variant,
                "route": call.route,
                "provider": call.provider,
                "model": call.model,
                "status": call.status,
                "source": call.source,
                "user_id": user_id,
                f"{config.metrics.user_prefix}/name": names.get(user_id or ""),
                "error": call.error,
                "input": call.input,
                "model_input": call.model_input,
                "output": call.output,
            }
        )
        succeeded = call.status == settings.succeeded_status
        metrics = {
            "latency_ms": float(call.latency_ms),
            "failed": float(not succeeded),
        }
        if call.tokens_input is not None:
            metrics["tokens_input"] = float(call.tokens_input)
        if call.tokens_output is not None:
            metrics["tokens_output"] = float(call.tokens_output)
        if call.tokens_input is not None and call.tokens_output is not None:
            metrics["tokens_total"] = float(call.tokens_input + call.tokens_output)
        entries.append(
            Entry(name=id, metadata=metadata, metrics=metrics, details=details)
        )
    return entries
