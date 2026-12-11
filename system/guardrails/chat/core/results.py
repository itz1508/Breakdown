"""Result object for the guarded pipeline (stdlib-only)."""


class GuardedAnswer:
    """Final middleware response object.

    Attributes:
        question          - the original question (kept on the object; NOT
                            recorded by the default observability)
        text              - the text to deliver to the user (possibly substituted)
        passed            - True only if the delivered text passed every guard
                            and was not substituted (a correct pre-model
                            abstention counts as passed)
        blocked_pre_model - True when the request was blocked before any
                            model call (empty retrieval)
        attempts          - tuple[AttemptRecord, ...]: EVERY attempt, in
                            order, as an IMMUTABLE audit record (callers
                            can read, never mutate); a successful retry
                            never erases the first attempt's failed checks
        action_taken      - pass_through | blocked_pre_model | fail_safe_substitution
                            | retry_once_recovered | retry_once_failed_safe
                            | pass_through_flagged

    """

    def __init__(self, question, text, passed, blocked_pre_model, attempts, action_taken):
        self.question = question
        self.text = text
        self.passed = bool(passed)
        self.blocked_pre_model = bool(blocked_pre_model)
        self.attempts = tuple(attempts)
        self.action_taken = action_taken

    @property
    def tripped_guards(self):
        """Ordered unique names of every guard that tripped on any attempt."""
        seen = []
        for attempt in self.attempts:
            for check in attempt.checks:
                if not check.passed and check.guard not in seen:
                    seen.append(check.guard)
        return seen

    def summary(self):
        status = "BLOCKED" if self.blocked_pre_model else ("PASS" if self.passed else "GUARD TRIP")
        attempts_desc = "; ".join(
            f"#{a.number}:{a.outcome}"
            + (
                f"[{','.join(c.guard for c in a.checks if not c.passed)}]"
                if a.outcome != "pass"
                else ""
            )
            for a in self.attempts)
        return (f"[{status}] {self.question!r} -> {self.text!r} "
                f"(action={self.action_taken}, attempts=[{attempts_desc}])")
