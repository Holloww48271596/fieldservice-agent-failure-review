from src.fieldservice_service import WorkOrderRunRequest, decide_agent_run


class RecordingReporter:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    def capture(self, **payload: object) -> dict:
        self.calls.append(payload)
        return {"event_id": "event-test"}


def test_failed_photo_assessment_routes_to_private_human_review() -> None:
    reporter = RecordingReporter()
    request = WorkOrderRunRequest(
        work_order_id="WO-2048",
        run_id="RUN-9",
        technician_id="TECH-17",
        photo_refs=["private://work-orders/WO-2048/panel.jpg"],
        dispatch_status="on_site",
        agent_step="photo_assessment",
        agent_outcome="failed",
        failure_kind="image_unreadable",
    )

    result = decide_agent_run(request, reporter)

    assert result.dispatch_status == "human_review"
    assert result.technician_follow_up == "contact_technician"
    assert result.failure_recorded is True
    assert len(reporter.calls) == 1
    capture = reporter.calls[0]
    assert capture["idempotency_key"] == "fieldservice-agent:RUN-9"
    assert capture["fingerprint"] == [
        "fieldservice-agent",
        "photo_assessment",
        "image_unreadable",
    ]
    assert capture["context"]["photo_count"] == 1
    assert "photo_refs" not in capture["context"]


def test_success_completes_without_error_capture() -> None:
    reporter = RecordingReporter()
    request = WorkOrderRunRequest(
        work_order_id="WO-2049",
        run_id="RUN-10",
        technician_id="TECH-18",
        photo_refs=["private://work-orders/WO-2049/unit.jpg"],
        dispatch_status="on_site",
        agent_step="completion_review",
        agent_outcome="succeeded",
    )

    result = decide_agent_run(request, reporter)

    assert result.dispatch_status == "completed"
    assert result.technician_follow_up == "none"
    assert reporter.calls == []
