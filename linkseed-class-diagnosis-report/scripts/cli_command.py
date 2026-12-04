"""Accept a direct executable path or a quoted command prefix without a shell."""

from pathlib import Path
import shlex


def parse_cli_command(command: str) -> list[str]:
    # shlex uses POSIX escapes: an existing Windows path must stay one literal argument.
    if Path(command).is_file():
        return [command]
    parts = shlex.split(command)
    if not parts:
        raise ValueError("--cli-cmd must name an executable or command prefix")
    return parts
