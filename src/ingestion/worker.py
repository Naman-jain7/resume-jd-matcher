"""Run parsing in a disposable process so a timeout stops CPU work too."""
import io
import json
import subprocess
import sys
from pathlib import Path

from schemas.evidence import ExtractionQuality
from src.pipeline.state import ASSESSMENT_LIMIT
from src.ingestion.loader import MAX_FILE_BYTES, PARSE_SECONDS, ResumeInputError, load_resume


def extract(stream, content_type):
    data = stream.read(MAX_FILE_BYTES + 1)
    if len(data) > MAX_FILE_BYTES:
        raise ResumeInputError(f"Resume exceeds {MAX_FILE_BYTES} bytes.")
    try:
        result = subprocess.run(
            [sys.executable, "-m", "src.ingestion.worker", content_type],
            cwd=Path(__file__).resolve().parents[2], input=data, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, timeout=PARSE_SECONDS, check=True,
        )
    except subprocess.TimeoutExpired as exc:
        raise ResumeInputError("Document parsing timed out.") from exc
    payload = json.loads(result.stdout)
    if "error" in payload:
        raise ResumeInputError(payload["error"])
    return payload["text"], ExtractionQuality.model_validate(payload["quality"])


def parse(data, content_type):
    quality = ExtractionQuality()
    try:
        text = load_resume(io.BytesIO(data), content_type, quality)
        if len(text) > ASSESSMENT_LIMIT:
            raise ResumeInputError(f"Resume exceeds {ASSESSMENT_LIMIT} extracted characters. Shorten it and retry.")
        return {"text": text, "quality": quality.model_dump()}
    except ResumeInputError as exc:
        return {"error": str(exc)}


if __name__ == "__main__":
    print(json.dumps(parse(sys.stdin.buffer.read(), sys.argv[1])))
