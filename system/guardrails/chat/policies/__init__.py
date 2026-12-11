"""Policies: what happens when a post-model guard trips.

Policy name constants live in ``core.contracts`` and are re-exported from the
package root as ``system.guardrails.chat.POLICY_*``.
"""

from .engine import apply_guard_policy

__all__ = ["apply_guard_policy"]
