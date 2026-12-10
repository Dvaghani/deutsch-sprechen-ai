"""Incremental extractor for one top-level string field in a streaming JSON object.

Used by streaming structured-output adapters so spoken text (e.g. the ``"say"`` field of a tutor
turn) can be yielded token by token as soon as the model generates it, without waiting for the
rest of the JSON object (such as ``"actions"``) to complete.
"""

import contextlib
from enum import Enum, auto

_SIMPLE_ESCAPES: dict[str, str] = {
    '"': '"',
    "\\": "\\",
    "/": "/",
    "b": "\b",
    "f": "\f",
    "n": "\n",
    "r": "\r",
    "t": "\t",
}


class _State(Enum):
    SEEK_OBJECT = auto()
    EXPECT_KEY = auto()
    IN_KEY = auto()
    IN_KEY_ESCAPE = auto()
    IN_KEY_UNICODE = auto()
    EXPECT_COLON = auto()
    EXPECT_VALUE = auto()
    IN_TARGET_STRING = auto()
    IN_TARGET_ESCAPE = auto()
    IN_TARGET_UNICODE = auto()
    SKIP_STRING = auto()
    SKIP_STRING_ESCAPE = auto()
    SKIP_VALUE = auto()
    DONE = auto()


class JsonStringFieldExtractor:
    """Pulls decoded text chunks for top-level string field ``field_name`` from JSON chunks."""

    def __init__(self, field_name: str) -> None:
        self._target_field = field_name
        self._state = _State.SEEK_OBJECT
        self._key_chars: list[str] = []
        self._unicode_buf: list[str] = []
        self._skip_depth = 0
        self._in_skip_string = False
        self._in_skip_escape = False
        self._high_surrogate: int | None = None

    @property
    def done(self) -> bool:
        return self._state is _State.DONE

    def feed(self, chunk: str) -> str:
        """Consume ``chunk`` of raw JSON text and return newly decoded characters of the field."""
        if self._state is _State.DONE or not chunk:
            return ""
        out: list[str] = []
        for ch in chunk:
            self._step(ch, out)
            if self.done:
                break
        return "".join(out)

    def _step(self, ch: str, out: list[str]) -> None:
        state = self._state

        if state is _State.SEEK_OBJECT:
            if ch == "{":
                self._state = _State.EXPECT_KEY
            return

        if state is _State.EXPECT_KEY:
            if ch == '"':
                self._key_chars.clear()
                self._state = _State.IN_KEY
            elif ch == "}":
                self._state = _State.DONE
            return

        if state is _State.IN_KEY:
            if ch == "\\":
                self._state = _State.IN_KEY_ESCAPE
            elif ch == '"':
                self._state = _State.EXPECT_COLON
            else:
                self._key_chars.append(ch)
            return

        if state is _State.IN_KEY_ESCAPE:
            if ch == "u":
                self._unicode_buf.clear()
                self._state = _State.IN_KEY_UNICODE
            else:
                self._key_chars.append(_SIMPLE_ESCAPES.get(ch, ch))
                self._state = _State.IN_KEY
            return

        if state is _State.IN_KEY_UNICODE:
            self._unicode_buf.append(ch)
            if len(self._unicode_buf) == 4:
                with contextlib.suppress(ValueError):
                    self._key_chars.append(chr(int("".join(self._unicode_buf), 16)))
                self._state = _State.IN_KEY
            return

        if state is _State.EXPECT_COLON:
            if ch == ":":
                self._state = _State.EXPECT_VALUE
            return

        if state is _State.EXPECT_VALUE:
            if ch.isspace():
                return
            is_target = "".join(self._key_chars) == self._target_field
            if is_target and ch == '"':
                self._state = _State.IN_TARGET_STRING
            elif ch == '"':
                self._state = _State.SKIP_STRING
            elif ch in "{[":
                self._skip_depth = 1
                self._in_skip_string = False
                self._in_skip_escape = False
                self._state = _State.SKIP_VALUE
            else:
                self._skip_depth = 0
                self._in_skip_string = False
                self._in_skip_escape = False
                self._state = _State.SKIP_VALUE
            return

        if state is _State.IN_TARGET_STRING:
            if ch == "\\":
                self._state = _State.IN_TARGET_ESCAPE
            elif ch == '"':
                self._flush_dangling_surrogate(out)
                self._state = _State.DONE
            else:
                self._flush_dangling_surrogate(out)
                out.append(ch)
            return

        if state is _State.IN_TARGET_ESCAPE:
            if ch == "u":
                self._unicode_buf.clear()
                self._state = _State.IN_TARGET_UNICODE
            else:
                self._flush_dangling_surrogate(out)
                out.append(_SIMPLE_ESCAPES.get(ch, ch))
                self._state = _State.IN_TARGET_STRING
            return

        if state is _State.IN_TARGET_UNICODE:
            self._unicode_buf.append(ch)
            if len(self._unicode_buf) == 4:
                self._emit_unicode_escape("".join(self._unicode_buf), out)
                self._state = _State.IN_TARGET_STRING
            return

        if state is _State.SKIP_STRING:
            if ch == "\\":
                self._state = _State.SKIP_STRING_ESCAPE
            elif ch == '"':
                self._state = _State.EXPECT_KEY
            return

        if state is _State.SKIP_STRING_ESCAPE:
            self._state = _State.SKIP_STRING
            return

        if state is _State.SKIP_VALUE:
            self._step_skip_value(ch)

    def _step_skip_value(self, ch: str) -> None:
        if self._skip_depth == 0:
            if ch == ",":
                self._state = _State.EXPECT_KEY
            elif ch == "}":
                self._state = _State.DONE
            return
        if self._in_skip_string:
            if self._in_skip_escape:
                self._in_skip_escape = False
            elif ch == "\\":
                self._in_skip_escape = True
            elif ch == '"':
                self._in_skip_string = False
            return
        if ch == '"':
            self._in_skip_string = True
        elif ch in "{[":
            self._skip_depth += 1
        elif ch in "}]":
            self._skip_depth -= 1
            if self._skip_depth == 0:
                self._state = _State.EXPECT_KEY

    def _emit_unicode_escape(self, hex_digits: str, out: list[str]) -> None:
        try:
            code = int(hex_digits, 16)
        except ValueError:
            self._flush_dangling_surrogate(out)
            return
        if 0xD800 <= code <= 0xDBFF:
            self._flush_dangling_surrogate(out)
            self._high_surrogate = code
        elif 0xDC00 <= code <= 0xDFFF and self._high_surrogate is not None:
            combined = 0x10000 + ((self._high_surrogate - 0xD800) << 10) + (code - 0xDC00)
            self._high_surrogate = None
            out.append(chr(combined))
        else:
            self._flush_dangling_surrogate(out)
            out.append(chr(code))

    def _flush_dangling_surrogate(self, out: list[str]) -> None:
        if self._high_surrogate is not None:
            out.append("\ufffd")
            self._high_surrogate = None
