"""The ``dashboard.bubble_translation`` section: English under each of your own messages.

An owner of the :mod:`kiro_crew.config.sections` facade; it never imports the facade.

The feature this configures is a SIDE LINE: a person's own message is translated
into English on a background task, and the result is patched onto that row's
``meta`` for the bubble to draw under the text. Nothing waits on it -- the send,
the turn and the reply all run exactly as they do with the feature off -- so every
value here is hot-applied and nothing is marked ``restart=True``.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from kiro_crew.config.fields import _meta

#: Where a translation call goes when the operator does not override it.
#:
#: This is a plain OpenAI-compatible ``/v1/chat/completions`` endpoint, not the
#: ACP provider the chat turns use: a translation must never take the chat's
#: runtime, its model slot or its turn admission, or the side line would become
#: the side line's bottleneck and a translation failure could delay a reply.
TRANSLATION_ENDPOINT_DEFAULT = "https://litellm.jereh.cn/v1/chat/completions"

#: The model a translation call asks for.
TRANSLATION_MODEL_DEFAULT = "jereh-out-deepseek-flash"

#: The target language. English is what the feature was asked for; the field is
#: spelled out rather than hardcoded so the seam is not "an English blurb" but
#: "a second-line rendering in this language".
TRANSLATION_TARGET_LANGUAGE_DEFAULT = "English"

#: The vault entry this ONE feature may read, and only by that name.
#:
#: ``config.json`` is agent-writable, so a free-form secret reference there would
#: let a prompt-injected shell name any of the operator's other secrets and have
#: this seam post it as a bearer token to an endpoint the same file chose. The
#: reference is therefore pinned to this single entry, exactly as the decision
#: provider pins ``secret://TYPESAFE_API_KEY``.
TRANSLATION_VAULT_SECRET_NAME = "BUBBLE_TRANSLATION_API_KEY"

#: The prefix a vault reference must carry. Anything else in ``api_key`` is a
#: literal, which is refused rather than used, for the reason above.
_SECRET_PREFIX = "secret://"

#: Longest message this seam will translate, in characters.
#:
#: A pasted log, a whole file, a stack trace: those are not a sentence to mirror,
#: and forwarding megabytes to a second model would cost real money on every send
#: for a line nobody reads. Over the cap the translation is skipped silently --
#: the cap is a cost ceiling, not an error the sender has to handle.
TRANSLATION_MAX_CHARS_MAX = 8000
TRANSLATION_MAX_CHARS_DEFAULT = 4000

#: Seconds one translation call may take before it is abandoned. The row keeps
#: its text and simply has no second line; a late result is dropped.
TRANSLATION_TIMEOUT_SECS_MIN = 1
TRANSLATION_TIMEOUT_SECS_MAX = 120
TRANSLATION_TIMEOUT_SECS_DEFAULT = 30

#: Most translations this process keeps in flight at once. A person typing and
#: sending several messages in a row queues them; past this many the OLDEST
#: waiting message is dropped, so the line under the newest send is the one that
#: appears first. Bounded so a burst never turns into an unbounded fan-out of
#: HTTP calls.
TRANSLATION_MAX_IN_FLIGHT_MAX = 8
TRANSLATION_MAX_IN_FLIGHT_DEFAULT = 3


@dataclass
class BubbleTranslationConfig:
    """English under your own message, on a background call that nothing waits on."""

    enabled: bool = field(
        default=False,
        metadata=_meta(
            "Translate my messages",
            "Show an English rendering under each message you type, drawn below "
            "the bubble. Off by default. It runs on a background call that the "
            "send, the turn and the reply never wait on: a slow or failed call "
            "leaves the message exactly as before, with no second line. One call "
            "per message you send; messages the agent, a cron job or an app "
            "writes are never translated.",
        ),
    )
    endpoint: str = field(
        default=TRANSLATION_ENDPOINT_DEFAULT,
        metadata=_meta(
            "Endpoint",
            "Full URL of an OpenAI-compatible chat-completions endpoint "
            "(/v1/chat/completions). Unset means the built-in one. This call is "
            "separate from your chat model on purpose, so a translation can "
            "never take the chat's runtime or delay a reply.",
        ),
    )
    model: str = field(
        default=TRANSLATION_MODEL_DEFAULT,
        metadata=_meta(
            "Model",
            "Model id the endpoint is asked for. Letters, digits, dots, dashes, "
            "underscores and slashes; anything else is refused before a request "
            "is sent, because this field travels in the request body and "
            "config.json is agent-writable.",
        ),
    )
    target_language: str = field(
        default=TRANSLATION_TARGET_LANGUAGE_DEFAULT,
        metadata=_meta(
            "Target language",
            "The language the second line is written in. 'English' by default. "
            "The name goes into the prompt as written, so spell it the way a "
            "reader would understand it.",
        ),
    )
    api_key: str = field(
        default=f"{_SECRET_PREFIX}{TRANSLATION_VAULT_SECRET_NAME}",
        metadata=_meta(
            "API key",
            "The credential reference. Only "
            "'secret://BUBBLE_TRANSLATION_API_KEY' is honoured: it reads that "
            "one entry from the dashboard secrets vault (Settings - Secrets), so "
            "no key is ever stored in config.json. A literal key here is NOT "
            "used, and no other vault entry is readable through this field, "
            "because config.json is agent-writable. With no usable key the "
            "feature turns itself off and logs one line saying so.",
            sensitive=True,
        ),
    )
    max_chars: int = field(
        default=TRANSLATION_MAX_CHARS_DEFAULT,
        metadata=_meta(
            "Maximum length",
            "Messages longer than this many characters are not translated. A "
            "pasted file or a stack trace has no useful one-line rendering, and "
            "forwarding it would cost a second model call on every send.",
        ),
    )
    timeout_secs: int = field(
        default=TRANSLATION_TIMEOUT_SECS_DEFAULT,
        metadata=_meta(
            "Timeout (seconds)",
            "How long one translation call may take before it is abandoned. The "
            "message keeps its text and simply has no second line. Nothing else "
            "waits on this call either way.",
        ),
    )
    max_in_flight: int = field(
        default=TRANSLATION_MAX_IN_FLIGHT_DEFAULT,
        metadata=_meta(
            "Calls at once",
            "How many translations may run at the same time. Sending several "
            "messages quickly queues them; past this many, the oldest waiting "
            "message is dropped so the line under the newest message is the one "
            "that appears first.",
        ),
    )

    @classmethod
    def from_raw(cls, section: object) -> "BubbleTranslationConfig":
        """Build from a raw ``dashboard.bubble_translation`` dict -- the ONE parse site.

        Every value is NORMALIZED rather than rejected: this section gates a side
        line, so the fail-closed reading of anything unreadable is "off"/default,
        and a hand-edited ``config.json`` must not stop the gateway booting.
        """
        if not isinstance(section, dict):
            return cls()

        def _str(key: str, default: str) -> str:
            raw = section.get(key)
            return raw.strip() if isinstance(raw, str) else default

        def _int(key: str, default: int, low: int, high: int) -> int:
            raw = section.get(key)
            if isinstance(raw, bool) or not isinstance(raw, int):
                return default
            return max(low, min(high, raw))

        enabled = section.get("enabled")
        return cls(
            enabled=enabled if isinstance(enabled, bool) else False,
            endpoint=_str("endpoint", TRANSLATION_ENDPOINT_DEFAULT) or TRANSLATION_ENDPOINT_DEFAULT,
            model=_str("model", TRANSLATION_MODEL_DEFAULT) or TRANSLATION_MODEL_DEFAULT,
            target_language=_str("target_language", TRANSLATION_TARGET_LANGUAGE_DEFAULT)
            or TRANSLATION_TARGET_LANGUAGE_DEFAULT,
            api_key=_str("api_key", f"{_SECRET_PREFIX}{TRANSLATION_VAULT_SECRET_NAME}")
            or f"{_SECRET_PREFIX}{TRANSLATION_VAULT_SECRET_NAME}",
            max_chars=_int(
                "max_chars",
                TRANSLATION_MAX_CHARS_DEFAULT,
                1,
                TRANSLATION_MAX_CHARS_MAX,
            ),
            timeout_secs=_int(
                "timeout_secs",
                TRANSLATION_TIMEOUT_SECS_DEFAULT,
                TRANSLATION_TIMEOUT_SECS_MIN,
                TRANSLATION_TIMEOUT_SECS_MAX,
            ),
            max_in_flight=_int(
                "max_in_flight",
                TRANSLATION_MAX_IN_FLIGHT_DEFAULT,
                1,
                TRANSLATION_MAX_IN_FLIGHT_MAX,
            ),
        )
