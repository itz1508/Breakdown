"""Observer composition helpers for guarded execution."""

from __future__ import annotations

from .observer import GuardObserver


class FanoutObserver(GuardObserver):
    """Deliver each observer hook to multiple observers."""

    def __init__(self, *observers: GuardObserver) -> None:
        self._observers = tuple(observers)

    def on_request(self, question_ref, doc_count):
        for observer in self._observers:
            observer.on_request(question_ref, doc_count)

    def on_block(self, question_ref):
        for observer in self._observers:
            observer.on_block(question_ref)

    def on_attempt(self, question_ref, attempt_number, doc_count):
        for observer in self._observers:
            observer.on_attempt(question_ref, attempt_number, doc_count)

    def on_checks(self, question_ref, attempt_number, checks):
        for observer in self._observers:
            observer.on_checks(question_ref, attempt_number, checks)

    def on_error(self, question_ref, error_code):
        for observer in self._observers:
            observer.on_error(question_ref, error_code)

    def on_action(self, question_ref, action, attempts_total):
        for observer in self._observers:
            observer.on_action(question_ref, action, attempts_total)


def compose_observers(*observers: GuardObserver | None) -> GuardObserver | None:
    """Return the minimal composition for the provided non-None observers."""
    live = tuple(observer for observer in observers if observer is not None)
    if not live:
        return None
    if len(live) == 1:
        return live[0]
    return FanoutObserver(*live)
