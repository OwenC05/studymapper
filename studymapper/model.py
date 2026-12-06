"""The one module that talks to a language model. Only the live path uses it.

Every answer used to build the example is recorded under data/recordings/<job>/<key>.json, with
a hash of the exact prompt and answer schema. `build-example` replays the recordings, so the
committed store is rebuilt with no key and no network. A recording whose hash does not match the
prompt the code would send today is stale, and replay refuses it rather than use it. Which model
answered, and at what effort, is kept in the recording.

Credentials: the Anthropic SDK finds them itself, from a browser sign-in made with
`ant auth login`, or from ANTHROPIC_API_KEY (which may be set in a git-ignored .env file; see
.env.example).
"""

from __future__ import annotations

import datetime
import hashlib
import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Optional

REPO_DIR = Path(__file__).resolve().parent.parent
RECORDINGS_DIR = REPO_DIR / "data" / "recordings"

DEFAULT_MODEL = "claude-opus-5-5"
EFFORT = "high"
MAX_TOKENS = 32000
# If a safety classifier declines a request, the API runs it again on a fallback model chosen
# for the refusal's category, inside the same call. The model that answered is recorded.
FALLBACK_BETA = "server-side-fallback-2026-07-01"


class ModelError(Exception):
    """The model gave no usable answer, or the live path is not set up."""


class MissingRecording(Exception):
    pass


class StaleRecording(Exception):
    pass


@dataclass(frozen=True)
class Request:
    """One bounded job: a fixed instruction, the material, and the JSON shape the answer must have."""

    job: str
    key: str
    system: str
    user: str
    schema: Dict[str, Any] = field(hash=False)

    def sha256(self) -> str:
        body = {"system": self.system, "user": self.user, "schema": self.schema}
        text = json.dumps(body, sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(text.encode("utf-8")).hexdigest()

    def path(self, root: Path = RECORDINGS_DIR) -> Path:
        return root / self.job / f"{self.key}.json"


def replay(request: Request, root: Path = RECORDINGS_DIR) -> Dict[str, Any]:
    """The recorded answer to exactly this request."""
    path = request.path(root)
    if not path.is_file():
        raise MissingRecording(f"no recording for {request.job} {request.key} ({path})")
    record = json.loads(path.read_text(encoding="utf-8"))
    if record.get("requestSha256") != request.sha256():
        raise StaleRecording(f"the recording for {request.job} {request.key} answers a different prompt; "
                             "run `python -m studymapper extract` again (it needs a sign-in or key)")
    return record["output"]


def is_recorded(request: Request, root: Path = RECORDINGS_DIR) -> bool:
    """Whether a current recording answers this request."""
    try:
        replay(request, root)
    except (MissingRecording, StaleRecording):
        return False
    return True


def load_dotenv(path: Path = REPO_DIR / ".env") -> None:
    """Read KEY=VALUE lines from .env into the environment. Empty values and names already set are skipped."""
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, value = (part.strip() for part in line.split("=", 1))
        value = value.strip("'\"")
        if value and name not in os.environ:
            os.environ[name] = value


def configured_model() -> str:
    return os.environ.get("STUDYMAPPER_MODEL") or DEFAULT_MODEL


def make_client() -> Any:
    """An Anthropic client for the live path, after reading .env."""
    try:
        import anthropic
    except ImportError as error:
        raise ModelError("The live path needs the Anthropic SDK, on Python 3.10 or later. Run it with "
                         "`uv run --locked --group live python -m studymapper ...`.") from error
    load_dotenv()
    # The SDK retries rate limits, overloads and dropped connections with backoff; a long
    # extraction run gets a few more tries than the default two.
    client = anthropic.Anthropic(max_retries=6)
    if all(getattr(client, name, None) is None for name in ("api_key", "auth_token", "credentials")):
        raise ModelError("No Anthropic credentials found. Sign in once with `ant auth login`, "
                         "or put ANTHROPIC_API_KEY in a .env file (see .env.example).")
    return client


def call(request: Request, client: Any, root: Path = RECORDINGS_DIR) -> Dict[str, Any]:
    """Send one request, check how it ended, record the answer, and return it."""
    model = configured_model()
    with client.beta.messages.stream(
        model=model,
        max_tokens=MAX_TOKENS,
        betas=[FALLBACK_BETA],
        fallbacks="default",
        thinking={"type": "adaptive"},
        output_config={"effort": EFFORT,
                       "format": {"type": "json_schema", "schema": request.schema}},
        system=request.system,
        messages=[{"role": "user", "content": request.user}],
    ) as stream:
        message = stream.get_final_message()
        request_id = getattr(stream, "request_id", None)

    where = f"{request.job} {request.key}"
    if message.stop_reason == "refusal":
        details = getattr(message, "stop_details", None)
        raise ModelError(f"{where}: declined (category {getattr(details, 'category', None)})")
    if message.stop_reason == "max_tokens":
        raise ModelError(f"{where}: the answer was cut off at {MAX_TOKENS} tokens")
    text = next((block.text for block in message.content if block.type == "text"), None)
    if text is None:
        raise ModelError(f"{where}: the answer has no text (stop reason {message.stop_reason})")
    output = json.loads(text)

    record = {
        "job": request.job,
        "key": request.key,
        "requestSha256": request.sha256(),
        "model": model,
        "answeredBy": message.model,
        "effort": EFFORT,
        "requestId": request_id,
        "recordedAt": datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat(),
        "usage": message.to_dict().get("usage"),
        "output": output,
    }
    path = request.path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:  # the same bytes on every system
        handle.write(json.dumps(record, indent=2, ensure_ascii=False) + "\n")
    return output


def answer(request: Request, client: Optional[Any], root: Path = RECORDINGS_DIR) -> Dict[str, Any]:
    """The recorded answer if there is a current one; otherwise ask the model, when a client is given."""
    try:
        return replay(request, root)
    except (MissingRecording, StaleRecording):
        if client is None:
            raise
    return call(request, client, root)
