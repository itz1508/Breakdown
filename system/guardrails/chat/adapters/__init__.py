"""Application adapters: glue between the guard core and concrete apps.

The stdlib-only guard core never imports these modules. Import them explicitly
when you want the demo adapter or Breakdown's chat-inference executor helper.
"""

from .chat_inference import DEFAULT_SYSTEM_PROMPT, format_context, make_chat_inference_executor

__all__ = [
    "DEFAULT_SYSTEM_PROMPT",
    "format_context",
    "make_chat_inference_executor",
]
