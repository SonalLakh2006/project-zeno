# Project ZENO — AI Architecture

## 1. Guiding Principles

- **Zero fake AI:** No canned keyword responses, fake streaming, or simulated completions.
- **Provider independence:** All model calls route through an abstract `LLMProvider` gateway with provider-specific adapters.
- **Honest unavailability:** Missing API keys or provider errors raise structured `503` errors surfaced transparently in the UI.
- **Dynamic, minimal context:** Only relevant learner profile fields, active roadmap milestones, pending tasks, weak competencies, and approved memories are injected per prompt — never the whole database.
- **Controlled tool calling:** AI actions execute strictly through authenticated backend service functions; database mutations require explicit user confirmation or validated service calls.
- **Privacy first:** Users can inspect, toggle, edit, and delete every persistent memory.

## 2. Provider Abstraction (`backend/app/services/llm_gateway.py`)

| Provider | Adapter Class | Env Variables | Streaming |
|---|---|---|---|
| OpenAI | `OpenAIProvider` | `OPENAI_API_KEY`, `OPENAI_MODEL` (default `gpt-4o-mini`) | SSE `data:` deltas |
| Google Gemini | `GeminiProvider` | `GEMINI_API_KEY`, `GEMINI_MODEL` (default `gemini-2.5-flash`) | SSE `alt=sse` |
| Anthropic | `AnthropicProvider` | `ANTHROPIC_API_KEY`, `ANTHROPIC_MODEL` (default `claude-3-5-sonnet-latest`) | SSE events |
| Local / OpenAI-Compatible | `LocalOpenAIProvider` | `ZENO_LOCAL_LLM_BASE_URL`, `ZENO_LOCAL_LLM_MODEL` | SSE `data:` deltas |

Configuration:
- `ZENO_LLM_PRIMARY`: `openai` | `gemini` | `anthropic` | `local` | `auto` (picks first configured key)
- `ZENO_LLM_FALLBACK`: optional secondary provider used only if primary fails with network/5xx error (logged transparently in message metadata).

## 3. Dynamic Context Retrieval Pipeline

Before calling the LLM on a mentor message:
1. Verify `ai_personalization` consent for the user.
2. Fetch compact **Learner Snapshot** (name, education level, country, stream, study time/day, active career goal).
3. Fetch **Active Roadmap Summary** (top 5 pending/in-progress milestones).
4. Fetch **Today's Tasks** (status, difficulty, objective).
5. Fetch **Weak Competencies** (proficiency < 60%, repeated mistakes).
6. Retrieve top **Relevant Persistent Memories** (keyword/recency scored against the prompt, filtered to `is_active = True`).
7. Include recent **Conversation History** (sliding window + rolling summary).
8. Include any user-attached **Document Excerpts** (explicitly scoped to the user).

## 4. Persistent Memory Model

Memories are stored in `user_memories` with:
- `category`: `struggle`, `preference`, `goal`, `achievement`, `context`
- `content`: concise factual statement (e.g., *"Struggles with recursion fundamentals"*)
- `source`: `user_explicit` | `mentor_suggested` | `assessment_derived`
- `approved_by_user`: boolean
- `is_active`: boolean

Users can add, approve, edit, pause, or permanently delete any memory from the AI Mentor UI or Privacy Settings.

## 5. Controlled Tool Registry (`backend/app/services/mentor_tools.py`)

Allowed read tools (auto-executable):
- `get_student_profile`
- `get_active_roadmap`
- `get_today_tasks`
- `get_skill_proficiencies`
- `search_opportunities`

Allowed mutating tools (validated via backend services & returning structured action cards):
- `create_learning_task` (added to today's plan with objective & rationale)
- `propose_roadmap_adjustment` (creates a **draft** proposal requiring user review & approval)
- `save_memory_note` (saved as `mentor_suggested` for transparency)

Arbitrary SQL, shell commands, or cross-user reads are impossible by construction.
