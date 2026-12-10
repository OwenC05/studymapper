"""Start the bundled server with the student's study record outside the extension."""

import os
from pathlib import Path

from studymapper.cli import main


if __name__ == "__main__":
    chosen = os.environ.get("STUDYMAPPER_ANSWERS_DIR")
    # Some hosts pass the manifest default through with the HOME placeholder still in it.
    if not chosen or Path(chosen) == Path("${HOME}/StudyMapper"):
        directory = Path.home() / "StudyMapper"
    else:
        directory = Path(chosen)
    raise SystemExit(main(["mcp", "--store", str(directory / "my-store")]))
