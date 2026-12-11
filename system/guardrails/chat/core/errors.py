"""Error types for the guard middleware (stdlib-only)."""


class RetrievalContractError(ValueError):
    """The retriever violated the retrieval contract.

    Raised when a retriever returns data that is not a sequence of
    RetrievedDocument-like objects (e.g. None, a bare string, or chunks
    without a string ``content``). Never silently coerced: a malformed
    retrieval context must not flow into the model or the guards.
    """


class GuardExecutionError(RuntimeError):
    """The executor failed after retrieval; carries the attempt history.

    Raised (with the original exception chained as ``__cause__``) when the
    model executor raises on the initial attempt or on the retry_once
    re-execution. The completed history is attached as ``.attempts`` as an
    IMMUTABLE tuple (audit snapshot; callers can read, never mutate) so
    callers can inspect the full history (an error attempt is recorded as
    AttemptRecord(number, None, (), "error") before re-raising).
    ``retry_once`` never retries executor errors.

    Privacy: the error message carries the attempt number and the
    exception CLASS name only; the original exception message is
    preserved solely on the Python exception chain (__cause__), never
    in guard reasons or observer payloads.
    """

    def __init__(self, message, attempts):
        super().__init__(message)
        self.attempts = tuple(attempts)
