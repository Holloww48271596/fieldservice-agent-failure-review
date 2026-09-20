"""Typed service boundary for field-service agent runs."""

from __future__ import annotations

from typing import Literal, Protocol

from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, model_validator

from .infrai import InfraiClient, InfraiError


class WorkOrderRunRequest(BaseModel):
    work_order_id: str = Field(min_length=1)
    run_id: str = Field(min_length=1)
    technician_id: str = Field(min_length=1)
    photo_refs: list[str] = Field(min_length=1)
    dispatch_status: Literal["assigned", "en_route", "on_site"]
    agent_step: Literal["photo_assessment", "parts_check", "completion_review"]
    agent_outcome: Literal["succeeded", "failed"]
    failure_kind: str | None = None

    @model_validator(mode="after")
    def require_failure_kind(self) -> "WorkOrderRunRequest":
        if self.agent_outcome == "failed" and not self.failure_kind:
            raise ValueError("failure_kind is required for a failed agent run")
        return self


class WorkOrderRunResult(BaseModel):
    work_order_id: str
    dispatch_status: Literal["completed", "human_review"]
    technician_follow_up: Literal["none", "contact_technician"]
    failure_recorded: bool


class ErrorReporter(Protocol):
    def capture(self, *, idempotency_key: str, exception: str, **payload: object) -> dict:
        """Capture one sanitized agent failure."""


def decide_agent_run(request: WorkOrderRunRequest, reporter: ErrorReporter) -> WorkOrderRunResult:
    if request.agent_outcome == "succeeded":
        return WorkOrderRunResult(
            work_order_id=request.work_order_id,
            dispatch_status="completed",
            technician_follow_up="none",
            failure_recorded=False,
        )

    # Keep photos and field notes outside telemetry; identifiers are enough to triage.
    reporter.capture(
        idempotency_key=f"fieldservice-agent:{request.run_id}",
        title=f"Field-service {request.agent_step} failed",
        message=f"Agent step ended with {request.failure_kind}",
        level="error",
        fingerprint=["fieldservice-agent", request.agent_step, request.failure_kind],
        exception=f"AgentStepFailure: {request.failure_kind}",
        context={
            "work_order_id": request.work_order_id,
            "run_id": request.run_id,
            "technician_id": request.technician_id,
            "dispatch_status": request.dispatch_status,
            "agent_step": request.agent_step,
            "photo_count": len(request.photo_refs),
        },
    )
    return WorkOrderRunResult(
        work_order_id=request.work_order_id,
        dispatch_status="human_review",
        technician_follow_up="contact_technician",
        failure_recorded=True,
    )


def get_reporter() -> ErrorReporter:
    # The injected reporter is the service's infrai.errors.capture boundary.
    return InfraiClient().errors


app = FastAPI(title="Field-service agent failure boundary")


@app.exception_handler(InfraiError)
async def map_infrai_rejection(_request: Request, exc: InfraiError) -> JSONResponse:
    status = exc.status_code if 400 <= exc.status_code < 500 else 502
    return JSONResponse(
        status_code=status,
        content={"ok": False, "error": {"code": exc.code, "detail": exc.detail}},
    )


@app.post("/work-orders/agent-runs", response_model=WorkOrderRunResult)
def record_agent_run(
    request: WorkOrderRunRequest,
    reporter: ErrorReporter = Depends(get_reporter),
) -> WorkOrderRunResult:
    return decide_agent_run(request, reporter)
