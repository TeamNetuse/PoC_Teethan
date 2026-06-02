# Teethan

FastAPI backend that turns Teethan bite-exam indexes into pattern-based,
non-diagnostic clinical text, guarded by an MDR-safe guardrails layer. A small
static web page (served by the same server) is the demo frontend.

## Use cases

| UC  | Name                     | Endpoint           | What it does |
|-----|--------------------------|--------------------|--------------|
| **UC1** | Clinical Reasoning       | `POST /interpret`        | LLM reads the exam indexes and writes a 2 to 4 sentence **clinical** interpretation for the clinician (pattern-based, non-diagnostic), plus suggested follow-up checks and data-quality feedback. |
| **UC2** | Pattern Intelligence     | `POST /detect_patterns`  | A **deterministic Python detector** flags Annex A patterns (lateral and antero-posterior asymmetry, overload, inhibition, torsional behavior) against confirmed normal ranges; the LLM only phrases a non-prescriptive note plus attention points per detected pattern. Returns empty if signal quality is poor. |
| **UC3** | Patient-Friendly Summary | `POST /interpret`        | Plain-language, reassuring summary **for the patient**, same `/interpret` call as UC1, returned in the `patient_explanation` field. |

All LLM output passes a guardrails pipeline (regex rules, optional LLM judge,
regenerate-then-fallback) so it stays non-diagnostic and MDR-aligned.

## Requirements

- Python 3.11 or newer
- An OpenAI API key (default provider) or an Anthropic API key

## Setup

```bash
# from the repo root
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -e ".[dev]"            # installs runtime + test deps

cp .env.example .env               # then fill in your API key
```

Edit `.env`:

```env
LLM_PROVIDER=openai                # or "anthropic"
OPENAI_API_KEY=sk-...              # required when provider=openai
LLM_MODEL_OPENAI=gpt-5-mini
# ANTHROPIC_API_KEY=sk-ant-...     # required when provider=anthropic
```

## Run (backend + frontend)

The frontend is static and served by the backend, so one process runs both.

```bash
source .venv/bin/activate
uvicorn src.api:app --reload --port 8000
```

Then open:

- **Frontend / demo UI**: http://localhost:8000/
- **API docs (Swagger)**: http://localhost:8000/docs
- **OpenAPI schema**: http://localhost:8000/openapi.json

There is no separate frontend server: `web/index.html` is mounted at `/` and the
page calls `/interpret` and `/detect_patterns` on the same origin.

## Quick API check

```bash
curl -s http://localhost:8000/interpret \
  -H 'content-type: application/json' \
  -d '{
    "patient_id": "p1",
    "exam_id": "e1",
    "indexes": {
      "masseter_activity": 85, "temporal_activity": 80, "muscle_ratio": 1.1,
      "torsion_index": 5, "symmetry_index": 92, "barycenter_shift": 3
    },
    "quality": { "noise_level": "low", "signal_drop": false },
    "metadata": { "exam_date": "2026-01-01T10:00:00", "device": "TEETHAN_XT" }
  }' | python -m json.tool
```

## Tests

```bash
pytest
```
