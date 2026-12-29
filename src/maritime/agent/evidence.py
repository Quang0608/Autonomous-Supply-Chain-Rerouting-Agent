"""Run-scoped, content-addressed JSON evidence."""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import UUID

from .models import DatasetIdentity, EvidenceRef


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


class Artifact(Enum):
    REQUEST = ("request", "request.json")
    INTERPRETER_INPUT = ("interpreter", "interpretation_input.json")
    INTERPRETATION = ("interpreter", "interpretation.json")
    FOLLOWUP_INPUT = ("interpreter", "followup_input.json")
    FOLLOWUP_OUTPUT = ("interpreter", "followup_interpretation.json")
    NORMALIZED_INTERPRETATION = ("validation", "normalized_interpretation.json")
    SEMANTIC_VALIDATION = ("validation", "semantic_validation.json")
    SCENARIO = ("validation", "validated_scenario.json")
    PHASE3_INPUT = ("phase3", "phase3/input.json")
    PHASE3_OUTPUT = ("phase3", "phase3/output.json")
    PHASE4_INPUT = ("phase4", "phase4/input.json")
    PHASE4_OUTPUT = ("phase4", "phase4/output.json")
    INVESTIGATION = ("agent", "investigation/observation.json")
    TRACE = ("agent", "trace.json")
    RESPONSE = ("agent", "response.json")


_SECRET_KEY = re.compile(r"(?:password|passwd|api[_-]?key|access[_-]?token|secret|authorization)", re.I)
_INLINE_SECRET = re.compile(
    r"(\b(?:password|passwd|api[_-]?key|access[_-]?token|secret|authorization)\s*[:=]\s*)"
    r"(?:Bearer\s+[^\s,;]+|\"[^\"]*\"|'[^']*'|[^\s,;]+)",
    re.I,
)
_URI_AUTH = re.compile(r"(\b[a-z][a-z0-9+.-]*://)[^/\s@]+@")
_API_TOKEN = re.compile(r"\b(?:Bearer\s+[A-Za-z0-9._~+/=-]+|sk-[A-Za-z0-9_-]{12,})", re.I)


class RunEvidence:
    def __init__(self, root: Path, run_id: str):
        if str(UUID(run_id)) != run_id:
            raise ValueError("Invalid run identity.")
        root = root.resolve()
        root.mkdir(parents=True, exist_ok=True)
        self.directory = root / run_id
        self.directory.mkdir(exist_ok=False)
        self.run_id = run_id
        self.dataset_identity: DatasetIdentity | None = None
        self.policy_sha256: str | None = None
        self.refs: list[EvidenceRef] = []
        self._known_secrets = sorted({
            value for key, value in os.environ.items() if _SECRET_KEY.search(key) and len(value) >= 4
        }, key=len, reverse=True)

    def redact_text(self, value: str) -> str:
        for secret in self._known_secrets:
            value = value.replace(secret, "[REDACTED]")
        value = _URI_AUTH.sub(r"\1[REDACTED]@", value)
        value = _INLINE_SECRET.sub(r"\1[REDACTED]", value)
        return _API_TOKEN.sub("[REDACTED]", value)

    def _redact(self, value):
        if isinstance(value, dict):
            return {
                self.redact_text(key): "[REDACTED]" if _SECRET_KEY.fullmatch(key) else self._redact(item)
                for key, item in value.items()
            }
        if isinstance(value, (list, tuple)):
            return [self._redact(item) for item in value]
        if isinstance(value, float) and not math.isfinite(value):
            return str(value)
        return self.redact_text(value) if isinstance(value, str) else value

    def _write(self, relative: str, payload) -> str:
        path = self.directory / relative
        if not path.resolve().is_relative_to(self.directory) or path.exists():
            raise ValueError("Evidence path escapes the run or already exists.")
        path.parent.mkdir(exist_ok=True)
        data = json.dumps(self._redact(payload), ensure_ascii=False, indent=2,
                          sort_keys=True, allow_nan=False).encode("utf-8") + b"\n"
        with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            temp = Path(stream.name)
            try:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            except BaseException:
                stream.close()
                temp.unlink(missing_ok=True)
                raise
        try:
            # A hard link publishes complete bytes atomically and refuses overwrite.
            os.link(temp, path)
        finally:
            temp.unlink(missing_ok=True)
        return sha256(data)

    def write(self, artifact: Artifact, payload) -> EvidenceRef:
        tool, path = artifact.value
        digest = self._write(path, payload)
        ref = EvidenceRef(
            evidence_id=f"{self.run_id}:{path}:{digest}", run_id=self.run_id,
            tool=tool, relative_path=path, sha256=digest, created_at=utc_now(),
            dataset_identity=self.dataset_identity,
            policy_sha256=self.policy_sha256 if tool in {"phase4", "agent"} else None,
        )
        self.refs.append(ref)
        return ref

    def write_dynamic(self, tool: str, relative_path: str, payload) -> EvidenceRef:
        """Write one bounded runtime artifact beneath this run's evidence directory."""
        if not re.fullmatch(r"[a-z0-9_-]+(?:/[a-z0-9_-]+)*\.json", relative_path):
            raise ValueError("Invalid dynamic evidence path")
        digest = self._write(relative_path, payload)
        ref = EvidenceRef(evidence_id=f"{self.run_id}:{relative_path}:{digest}", run_id=self.run_id,
                          tool=tool, relative_path=relative_path, sha256=digest, created_at=utc_now(),
                          dataset_identity=self.dataset_identity,
                          policy_sha256=self.policy_sha256 if tool in {"phase4", "agent"} else None)
        self.refs.append(ref)
        return ref

    def read(self, ref: EvidenceRef) -> dict:
        if ref not in self.refs:
            raise ValueError("Evidence belongs outside this run.")
        path = (self.directory / ref.relative_path).resolve()
        if not path.is_relative_to(self.directory):
            raise ValueError("Evidence path escapes the run.")
        data = path.read_bytes()
        if sha256(data) != ref.sha256:
            raise ValueError("Evidence artifact hash mismatch.")
        return json.loads(data)

    def finish(self) -> None:
        self._write("manifest.json", {
            "schema_version": "1.0", "run_id": self.run_id,
            "created_at": utc_now(), "tool": "agent",
            "dataset_identity": self.dataset_identity.model_dump() if self.dataset_identity else None,
            "policy_sha256": self.policy_sha256,
            "artifacts": [ref.model_dump(mode="json") for ref in self.refs],
        })
