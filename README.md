# Naija Gym Buddy Backend

Backend/API-only MVP for a Nigerian-aware AI fitness assistant.

## Setup

1. Create `.env` from `.env.example`.
2. Fill in Supabase and LLM provider values.
3. Install dependencies.

```bash
poetry install --with dev
```

4. Run the Supabase schema in `src/db/schemas.sql` from the Supabase SQL Editor.
5. Start the API.

```bash
poetry run uvicorn src.main:app --reload
```

Swagger docs will be available at:

```text
http://127.0.0.1:8000/docs
```

6. Start the Streamlit chat UI in a second terminal.

```bash
poetry run streamlit run streamlit_app.py
```

The chat UI will be available at:

```text
http://localhost:8501
```

## Environment

```env
APP_ENV=development

SUPABASE_URL=
SUPABASE_SERVICE_ROLE_KEY=
SUPABASE_ANON_KEY=

LLM_PROVIDER=auto
HF_API_TOKEN=
HF_MODEL_ID=Qwen/Qwen2.5-7B-Instruct
GOOGLE_AI_STUDIO_API_KEY=
GOOGLE_AI_STUDIO_MODEL_ID=gemini-3.5-flash

MEMORY_WINDOW_DAYS=7
```

`LLM_PROVIDER=auto` keeps Hugging Face when `HF_API_TOKEN` is present, otherwise it uses Google AI
Studio when `GOOGLE_AI_STUDIO_API_KEY` is present. To force Google AI Studio while both keys exist,
set `LLM_PROVIDER=google_ai_studio`. `GEMINI_API_KEY` and `GEMINI_MODEL_ID` are also accepted as
aliases.

Do not commit `.env`.

## Public Endpoints

### `GET /health`

Technical health check.

### `POST /agent/chat`

Main product endpoint.

```json
{
  "customer_id": null,
  "message": "I ate 2 wraps of eba, 1 medium bowl of egusi, and 2 pieces of beef."
}
```

Incomplete portions are blocked before calorie estimation:

```json
{
  "customer_id": null,
  "message": "I ate eba and egusi."
}
```

The assistant should ask for portions and protein details, and `tool_used` should be `null`.
