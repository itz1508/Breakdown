"""Demo application adapter: the MLflow Tracing Demo app.

Separates retrieval from generation so the middleware retrieves EXACTLY
once:
  * retriever - app.retrieve_docs, chunks converted to RetrievedDocument
  * executor  - mirrors app.answer's model call (same system prompt, same
    "[i] doc" context format) over the PRE-RETRIEVED documents. It never
    calls app.answer (which performs its own retrieval and would duplicate
    the retrieval the middleware already did).

Demo-specific settings (project location) live HERE, not in the core API.
The demo app module is imported lazily via load_demo_app(); nothing here is
imported by system.guardrails.chat or any core/middleware/policies module.

Paths: set CHAT_AI_GUARD_DEMO_PROJECT_DIR to the demo project folder
(containing app.py); load_demo_app(project_dir=...) overrides it. No
absolute workspace paths are hardcoded.

Multi-directory loading: app.py is loaded with importlib under a module
name UNIQUE to its directory (a digest of the realpath), and cached per
realpath - so multiple demo projects load independently in one
interpreter. sys.path is NEVER mutated (and the old ``import app`` pattern
is gone: it silently returned the first directory's module for any second
directory).
"""

import hashlib
import importlib.util
import os

from ..core.contracts import RetrievedDocument

DEMO_PROJECT_DIR_ENV = "CHAT_AI_GUARD_DEMO_PROJECT_DIR"

_CACHE = {}  # os.path.realpath(app.py) -> loaded demo app module


def load_demo_app(project_dir=None):
    """Load a demo project's app.py as a directory-unique module (cached).

    Raises ValueError when the directory is unset or contains no app.py.
    """
    project_dir = project_dir or os.environ.get(DEMO_PROJECT_DIR_ENV)
    if not project_dir:
        raise ValueError(
            "demo project directory not set: pass project_dir=... or set "
            f"{DEMO_PROJECT_DIR_ENV} to the folder containing app.py")
    app_path = os.path.join(str(project_dir), "app.py")
    if not os.path.isfile(app_path):
        raise ValueError(
            f"no app.py in {project_dir!r} - pass the project directory "
            f"(the folder that directly contains app.py)")
    key = os.path.realpath(app_path)
    cached = _CACHE.get(key)
    if cached is not None:
        return cached  # idempotent per directory
    name = f"chat_ai_guard_demo_app_{hashlib.sha256(key.encode('utf-8')).hexdigest()[:8]}"
    spec = importlib.util.spec_from_file_location(name, app_path)
    module = importlib.util.module_from_spec(spec)
    # module-level failures (e.g. missing deps) surface unchanged
    spec.loader.exec_module(module)
    _CACHE[key] = module
    return module


def make_demo_retriever(app_module):
    """Retriever over the demo app's in-memory knowledge base."""

    def retrieve(question):
        return [
            RetrievedDocument(
                content=chunk["page_content"],
                doc_id=chunk.get("metadata", {}).get("doc_uri"))
            for chunk in app_module.retrieve_docs(question)
        ]

    return retrieve


def make_demo_executor(app_module):
    """Executor mirroring app.answer's model call over pre-retrieved documents.

    Same client, same system prompt, same "[i] <doc>" context format as the
    demo app's answer(); the only difference is that the documents come
    from the middleware's single retrieval instead of a second
    retrieve_docs call.
    """

    def execute(question, documents):
        if not documents:
            raise RuntimeError(
                "demo executor called with empty documents; the pre-model "
                "guard should have blocked this request")
        context = "\n".join(
            f"[{i}] {d.content}" for i, d in enumerate(documents))
        response = app_module._client.chat.completions.create(
            model=app_module.MODEL_ENDPOINT,
            messages=[
                {"role": "system",
                 "content": "Answer the question using only the provided "
                            "context. Cite sources as [0], [1], ..."},
                {"role": "user",
                 "content": f"Context:\n{context}\n\nQuestion: {question}"},
            ],
            max_tokens=200,
        )
        return response.choices[0].message.content

    return execute
