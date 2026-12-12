"""Replay backend for tests: recorded AIResponses from fixtures/ai/<request_id>.json."""

from __future__ import annotations

from pathlib import Path

from ve.ai.protocol import AIRequest, AIResponse


class ReplayBackend:
    name = "replay"

    def __init__(self, root: Path):
        self.root = Path(root)

    def record(self, resp: AIResponse) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        (self.root / f"{resp.request_id}.json").write_text(resp.model_dump_json(indent=2), encoding="utf-8")

    def submit(self, requests: list[AIRequest]) -> list[AIResponse]:
        out = []
        for req in requests:
            path = self.root / f"{req.request_id}.json"
            if not path.exists():
                out.append(AIResponse(request_id=req.request_id, backend="replay", status="error",
                                      error=f"no recording for {req.prompt} ({req.request_id[:12]})"))
                continue
            rec = AIResponse.model_validate_json(path.read_text(encoding="utf-8"))
            out.append(rec.model_copy(update={"backend": "replay", "usd_billed": 0.0}))
        return out
