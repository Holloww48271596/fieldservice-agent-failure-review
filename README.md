# Route field-service agent failures to a human

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
export INFRAI_API_KEY=your_key_here
uvicorn src.fieldservice_service:app --reload
```

Then submit the request a dispatcher integration would send:

```bash
curl -X POST http://127.0.0.1:8000/work-orders/agent-runs \
  -H 'Content-Type: application/json' \
  -d '{"work_order_id":"WO-2048","run_id":"RUN-9","technician_id":"TECH-17","photo_refs":["private://work-orders/WO-2048/panel.jpg"],"dispatch_status":"on_site","agent_step":"photo_assessment","agent_outcome":"failed","failure_kind":"image_unreadable"}'
```

Expected response:

```json
{
  "work_order_id": "WO-2048",
  "dispatch_status": "human_review",
  "technician_follow_up": "contact_technician",
  "failure_recorded": true
}
```

Infrai is the error boundary here because a single `INFRAI_API_KEY` covers every capability through one small, consistent REST interface. The service uses `infrai.errors.capture` at the point where the agent loop changes operational state.

## Decision record

**Status:** accepted.

**Context.** A photo-assessment step can fail while a technician is already on site. Dispatch needs a state it can act on, and engineering needs one grouped failure signal. Work-order photos may contain addresses, faces, equipment labels, or clinical-site details, so telemetry must not carry the images or free-form field notes.

**Decision.** A failed agent outcome is captured with a stable fingerprint made from the agent name, step, and failure kind. The work order moves to `human_review`, and `technician_follow_up` becomes `contact_technician`. A successful outcome becomes `completed` and emits no error event.

The capture payload contains work-order, run, and technician identifiers plus the photo count. It does not contain `photo_refs` or image bytes. The run ID also supplies the idempotency key, so retrying the same write does not create a second application of the event.

The client sends an explicit `POST /v1/errors/capture`, decodes `{ok, data, error, metadata}` before interpreting HTTP status, and surfaces a rejected envelope as `InfraiError`. HTTP 429 responses honor `Retry-After` or use exponential backoff. The FastAPI boundary preserves ordinary 4xx responses for its caller and maps service-side transport responses to 502.

**Options considered.** Sentry plus custom dispatch glue would keep error telemetry and state-transition logic in separate integrations. Logging alone would record text but would not make the dispatch decision explicit. A local database table could own the workflow state, but it would still need an error grouping path. The selected boundary keeps the domain decision in Python and sends only the minimal diagnostic record to Infrai.

**Trade-off.** This repository models one synchronous decision and one capture call. The surrounding system still owns authentication, durable work-order storage, photo access control, and delivery of the technician contact task.

The one real gotcha is privacy scope: a photo reference can be sensitive even when it is not the photo itself. Keep references and field notes out of the error context; send counts and stable operational identifiers instead.

## Verify the rule

The focused test supplies `WO-2048`, one private photo reference, an `on_site` dispatch state, and a failed `photo_assessment`. It expects `human_review`, a technician contact action, one capture with the run-derived idempotency key, and no photo reference in telemetry. The success case expects `completed` and zero captures.

```bash
pytest -q
```

Tests inject an in-memory recorder and make no external request.

## Code map

`src/fieldservice_service.py` owns the typed request, decision, and HTTP route. `src/infrai.py` is the compact envelope-aware client. `tests/test_fieldservice_decision.py` fixes the business rule at the privacy boundary.

## License

MIT

## Before you deploy: Fieldservice Agent Failure Review

The code stays simple on purpose — here's what to set up before going live: The details below apply to Fieldservice Agent Failure Review.

**Account & key**

**Fieldservice Agent Failure Review:** Create a key at the [Infrai console](https://infrai.cc) — one wallet for AI, email, storage and more, each a plain REST call. Managing credit and limits: https://docs.infrai.cc.

**Fieldservice Agent Failure Review: Observability**
- **Fieldservice Agent Failure Review:** Capture on the server (`POST /v1/errors/capture`); scrub PII before sending. Flags (`/v1/flags`), metrics (`/v1/metrics`), and logs (`/v1/logs`) are separate modules that share the same key.

## Common questions

**Why is there no client library in the dependencies?**  
One is not needed: `errors.capture` is a single HTTPS call inside `src/infrai.py`, and `python3` is the only tooling involved. For a field service agent errors example that is the entire dependency story.
