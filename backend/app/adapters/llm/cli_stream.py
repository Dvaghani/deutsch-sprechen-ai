"""Run a CLI as a subprocess and yield its stdout line by line as it is written.

Used by the streaming CLI backends (``claude -p --output-format stream-json``), whose stdout is one
JSON event per line. The process is always killed when the consumer stops early or is cancelled.
"""

import asyncio
import contextlib
from collections.abc import AsyncGenerator, Mapping, Sequence
from pathlib import Path
from typing import Protocol

# One stream-json event can hold the whole answer; the asyncio default of 64 KiB is too tight.
MAX_LINE_BYTES = 4 * 1024 * 1024
MAX_STDERR_CHARS = 300


class ProcessExitError(Exception):
    """The process ended with a non-zero exit code after its last stdout line."""

    def __init__(self, returncode: int, stderr: str) -> None:
        super().__init__(f"exit code {returncode}")
        self.returncode = returncode
        self.stderr = stderr[:MAX_STDERR_CHARS]


class LineStreamRunner(Protocol):
    def __call__(
        self, argv: Sequence[str], stdin: str, cwd: Path, env: Mapping[str, str]
    ) -> AsyncGenerator[str]:
        """Yield stdout lines (without the newline); raise ``ProcessExitError`` on failure."""
        ...


async def stream_subprocess_lines(
    argv: Sequence[str], stdin: str, cwd: Path, env: Mapping[str, str]
) -> AsyncGenerator[str]:
    """Default runner: asyncio subprocess, no shell. The caller enforces timeouts."""
    process = await asyncio.create_subprocess_exec(
        *argv,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        cwd=cwd,
        env=dict(env),
        limit=MAX_LINE_BYTES,
    )
    if process.stdin is None or process.stdout is None or process.stderr is None:
        process.kill()
        await process.wait()
        raise RuntimeError("subprocess pipes were not created")
    stderr_task = asyncio.create_task(process.stderr.read())
    try:
        process.stdin.write(stdin.encode("utf-8"))
        await process.stdin.drain()
        process.stdin.close()
        while raw := await process.stdout.readline():
            line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
            if line:
                yield line
        returncode = await process.wait()
        stderr = (await stderr_task).decode("utf-8", errors="replace")
        if returncode != 0:
            raise ProcessExitError(returncode, stderr.strip())
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()
        if not stderr_task.done():
            stderr_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await stderr_task
