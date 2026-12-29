"""Validated JSON and JSONL import/export helpers for evaluation datasets."""

from __future__ import annotations

import json
from typing import Literal

from pydantic import ValidationError

from app.schemas.evaluation import EvaluationCaseCreate

ExportFormat = Literal["json", "jsonl"]
MAX_IMPORT_CASES = 500
MAX_IMPORT_BYTES = 5 * 1024 * 1024  # 5 MB safety bound


def parse_evaluation_cases_payload(
    raw_content: str,
    *,
    fmt: ExportFormat,
    max_cases: int = MAX_IMPORT_CASES,
) -> list[EvaluationCaseCreate]:
    """Parse and strictly validate JSON (array or {cases: [...]}) or JSONL text."""
    encoded_size = len(raw_content.encode("utf-8"))
    if encoded_size > MAX_IMPORT_BYTES:
        raise ValueError(f"Import payload exceeds maximum size of {MAX_IMPORT_BYTES} bytes.")
    if not raw_content.strip():
        raise ValueError("Import payload cannot be empty.")

    records: list[object]
    if fmt == "json":
        try:
            parsed = json.loads(raw_content)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid JSON payload: {exc.msg}.") from exc
        if isinstance(parsed, list):
            records = parsed
        elif isinstance(parsed, dict) and isinstance(parsed.get("cases"), list):
            records = parsed["cases"]
        else:
            raise ValueError("JSON import must be an array of cases or an object with 'cases'.")
    elif fmt == "jsonl":
        records = []
        for line_no, line in enumerate(raw_content.splitlines(), start=1):
            stripped = line.strip()
            if not stripped:
                continue
            try:
                records.append(json.loads(stripped))
            except json.JSONDecodeError as exc:
                raise ValueError(f"Invalid JSONL on line {line_no}: {exc.msg}.") from exc
    else:
        raise ValueError(f"Unsupported format: '{fmt}'. Expected 'json' or 'jsonl'.")

    if not records:
        raise ValueError("Import payload contains no evaluation test cases.")
    if len(records) > max_cases:
        raise ValueError(f"Import exceeds maximum limit of {max_cases} cases per request.")

    validated: list[EvaluationCaseCreate] = []
    for idx, entry in enumerate(records, start=1):
        if not isinstance(entry, dict):
            raise ValueError(f"Case #{idx} must be a JSON object.")
        try:
            validated.append(EvaluationCaseCreate.model_validate(entry))
        except ValidationError as exc:
            first = exc.errors()[0]
            loc = ".".join(str(p) for p in first.get("loc", ()))
            msg = first.get("msg", "invalid value")
            raise ValueError(f"Case #{idx} failed validation ({loc}: {msg}).") from exc
    return validated


def serialize_evaluation_cases(
    cases: list[dict[str, object]],
    *,
    fmt: ExportFormat,
) -> str:
    """Serialize exported evaluation cases deterministically as JSON or JSONL."""
    if fmt == "json":
        return json.dumps({"cases": cases}, indent=2, sort_keys=False, ensure_ascii=False)
    if fmt == "jsonl":
        return "\n".join(json.dumps(item, ensure_ascii=False) for item in cases)
    raise ValueError(f"Unsupported format: '{fmt}'. Expected 'json' or 'jsonl'.")
