# Chat Inference — Databricks / OpenAI Integration

Thin, testable wrapper around the OpenAI Chat Completion API, designed to
work with both OpenAI and Databricks serving endpoints.

## Prerequisites

The project already includes `openai>=1.0` as a core dependency.  No
additional packages are required.

## Environment Variables

| Variable | Required | Default | Description |
|----------|----------|---------|-------------|
| `OPENAI_API_KEY` | **Yes** | — | API key for the OpenAI-compatible endpoint. |
| `OPENAI_MODEL` | No | `gpt-4o-mini` | Default model identifier. |
| `OPENAI_BASE_URL` | No | — | Base URL override for Databricks serving endpoints. |

### Databricks Serving Endpoints

To point at a Databricks workspace model-serving endpoint, set:

```
OPENAI_API_KEY=dapi…           # Databricks personal access token
OPENAI_BASE_URL=https://<workspace>.cloud.databricks.com/serving-endpoints
OPENAI_MODEL=databricks-meta-llama-3-3-70b-instruct
```

## Quick Start

### 1. Set environment variables

**PowerShell (Windows):**
```powershell
$env:OPENAI_API_KEY = "sk-your-key"
```

**Bash (Linux / macOS / WSL):**
```bash
export OPENAI_API_KEY="sk-your-key"
```

Or copy the `.env.example` at the repo root to `.env` and fill in your key
(the `.env` file is git-ignored).

### 2. Run the CLI

```bash
# Single prompt
python -m system.integration.databricks.chat_inference.cli "Explain list vs tuple in Python"

# Streaming output
python -m system.integration.databricks.chat_inference.cli --stream "Tell me a story"

# Interactive REPL
python -m system.integration.databricks.chat_inference.cli --interactive

# Override model for one call
python -m system.integration.databricks.chat_inference.cli -m gpt-4o "Detailed roadmap for ML"
```

### 3. Use as a library

```python
from system.integration.databricks.chat_inference import (
    ChatInferenceClient,
    load_settings,
)

settings = load_settings()
client = ChatInferenceClient(settings)

# Blocking call
reply = client.ask("What is Python's GIL?")
print(reply)

# With a system prompt
reply = client.ask(
    "Summarize this PR",
    system_prompt="You are a senior code reviewer.",
)

# Streaming
for token in client.ask_stream("Write a haiku about testing"):
    print(token, end="", flush=True)
```

## Testing

All tests use mock clients — no real API calls are made.

```bash
.venv/Scripts/python.exe -m pytest tests/test_chat_inference.py -v
```

## Architecture

```
system/integration/databricks/chat_inference/
├── __init__.py    # Public re-exports + __all__
├── config.py      # Frozen dataclass settings + load_settings()
├── client.py      # ChatInferenceClient with ask() / ask_stream()
├── cli.py         # argparse CLI entry point
└── README.md      # This file
```

**Design decisions** (and why):

| Decision | Rationale |
|----------|-----------|
| No `python-dotenv` | Project uses `os.environ` exclusively; consistency. |
| `@dataclass(frozen=True)` settings | Matches `MLflowSettings`, `RagTracingWorkflowSettings`. |
| Dependency-injectable client | Enables mock-based testing without patching. |
| `ChatInferenceError(RuntimeError)` | Matches `SummarizationError`, `MemoryStoreError`. |
| No module-global `openai.api_key` | Credentials stay in-memory on the client instance. |
