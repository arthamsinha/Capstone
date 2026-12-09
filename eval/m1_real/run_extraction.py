"""M1 real extraction run (see PROTOCOL.md). Drives the app's own services on the COPY database.

Modes:
  --dry-run   Uses a throw-away copy (work/dry.db) and the service's built-in mock_handler on 6 chunks.
              No HTTP request is made. Checks that extraction -> guard -> resolution -> validation and the
              exports all work.
  (default)   Live run: gemini-2.5-flash, paced, capped, logged. Resumable via the app's llm_cache.

Usage (repo root):
  .venv/Scripts/python.exe eval/m1_real/run_extraction.py --dry-run
  .venv/Scripts/python.exe eval/m1_real/run_extraction.py
"""
import asyncio
import contextvars
import json
import os
import re
import shutil
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = ROOT / "eval" / "m1_real"
WORK = HERE / "work"
DRY = "--dry-run" in sys.argv
OUT = HERE / ("out_dry" if DRY else "out")
OUT.mkdir(exist_ok=True)

db_file = WORK / ("dry.db" if DRY else "eval.db")
if DRY:
    shutil.copyfile(WORK / "eval.db", db_file)
db_path = str(db_file).replace("\\", "/")
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{db_path}"
os.environ["DATABASE_SYNC_URL"] = f"sqlite:///{db_path}"
os.environ["GROQ_API_KEY"] = ""  # only Gemini is used by the extractor
sys.path.insert(0, str(ROOT / "backend"))

import httpx  # noqa: E402
from sqlalchemy import select  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.models.extraction import CandidateFact, ExtractionRun, LLMCache  # noqa: E402
from app.models.filings import Document, DocumentVersion  # noqa: E402
from app.models.indexing import Chunk  # noqa: E402
from app.repositories.entity_repository import EntityRepository  # noqa: E402
from app.repositories.validation_repository import ValidationRepository  # noqa: E402
from app.schemas.extraction import ExtractRequest  # noqa: E402
from app.services.m1_extraction.chunk_selector import (  # noqa: E402
    DEFAULT_PRIORITY_SECTION_PATTERNS,
    ChunkPrioritizer,
)
from app.services.m1_extraction.entity_resolver import EntityResolutionService  # noqa: E402
from app.services.m1_extraction.extraction_service import ExtractionService  # noqa: E402
from app.services.m1_extraction.gemini_service import (  # noqa: E402
    GeminiExtractionService,
    compute_cache_key,
    compute_chunk_hash,
)
from app.services.m1_validation.validation_service import ValidationService  # noqa: E402

MODEL = "gemini-2.5-flash"
PATTERNS = list(DEFAULT_PRIORITY_SECTION_PATTERNS) + [
    r"summary\s+(?:of\s+)?financial", r"restated", r"financial\s+information",
    r"key\s+performance\s+indicators", r"management'?s\s+discussion",
]
MIN_GAP_S = 6.5
MAX_REQUESTS = 900
MAX_COST_USD = 3.0
PRICE_IN, PRICE_OUT = 0.30 / 1e6, 2.50 / 1e6

current_chunk = contextvars.ContextVar("chunk", default=None)
state = dict(requests=0, in_tok=0, out_tok=0, last_ts=0.0, early_fail=0, ok=0)
http_log = open(OUT / "http.jsonl", "a", encoding="utf-8")


class Stop(Exception):
    """Raised to halt the run cleanly (quota, cap or systematic failure)."""


def cost() -> float:
    return state["in_tok"] * PRICE_IN + state["out_tok"] * PRICE_OUT


async def on_request(req: httpx.Request) -> None:
    state["requests"] += 1
    req.extensions["t0"] = time.time()


async def on_response(resp: httpx.Response) -> None:
    await resp.aread()
    body = resp.text
    usage = {}
    try:
        usage = resp.json().get("usageMetadata", {}) or {}
    except Exception:
        pass
    state["in_tok"] += int(usage.get("promptTokenCount", 0) or 0)
    state["out_tok"] += int(usage.get("candidatesTokenCount", 0) or 0) + int(usage.get("thoughtsTokenCount", 0) or 0)
    url = re.sub(r"key=[^&]+", "key=REDACTED", str(resp.request.url))
    rec = dict(ts=datetime.now(timezone.utc).isoformat(), chunk_id=current_chunk.get(), url=url,
               status=resp.status_code, latency_s=round(time.time() - resp.request.extensions.get("t0", time.time()), 3),
               usage=usage, body=body if resp.status_code == 200 else body[:4000])
    http_log.write(json.dumps(rec, ensure_ascii=False) + "\n")
    http_log.flush()
    current_status[current_chunk.get()] = resp.status_code


current_status: dict = {}


class PacedGemini(GeminiExtractionService):
    """Adds pacing, logging, caps and quota stop around the app's extract_chunk; the call itself is unchanged."""

    def __init__(self, client: httpx.AsyncClient, **kw) -> None:
        super().__init__(model_id=MODEL, **kw)
        self.client = client

    async def extract_chunk(self, chunk_id, chunk_text, section_path, page_start, page_end, client=None):
        if self.mock_handler is None:
            if state["requests"] + 3 > MAX_REQUESTS or cost() >= MAX_COST_USD:
                raise Stop(f"cap reached: requests={state['requests']} est_cost=${cost():.3f}")
            wait = MIN_GAP_S - (time.time() - state["last_ts"])
            if wait > 0:
                await asyncio.sleep(wait)
            state["last_ts"] = time.time()
        current_chunk.set(chunk_id)
        current_status.pop(chunk_id, None)
        cands, tokens, cached = await super().extract_chunk(
            chunk_id, chunk_text, section_path, page_start, page_end, client=self.client)
        st = current_status.get(chunk_id)
        if st == 429:
            raise Stop(f"HTTP 429 on chunk {chunk_id}: quota or rate limit; resume later")
        if self.mock_handler is None:
            if st == 200:
                state["ok"] += 1
            elif state["ok"] == 0:
                state["early_fail"] += 1
                if state["early_fail"] >= 5:
                    raise Stop(f"first 5 chunks all failed (last HTTP status {st}); see http.jsonl")
        return cands, tokens, cached


def mock(chunk_text, section_path, page_start, chunk_id):
    """Dry-run only: propose one candidate from a sentence that mentions a promoter, if any."""
    m = re.search(r"([A-Z][A-Za-z&.' ]{2,80}? (?:Private )?Limited)", chunk_text)
    if not m:
        return {"candidates": []}
    quote = chunk_text[max(0, m.start() - 40): m.end() + 40]
    return {"candidates": [{"subject": m.group(1).strip(), "relation_type": "SUBSIDIARY_OF",
                            "object": "our Company", "evidence_quote": quote}]}


async def main() -> None:
    settings = get_settings()
    assert db_path.split("/")[-1] in settings.DATABASE_URL, settings.DATABASE_URL
    if not DRY:
        assert settings.GEMINI_API_KEY, "GEMINI_API_KEY is not configured"
    prep = json.loads((WORK / "prepare_result.json").read_text())
    engine = create_async_engine(settings.DATABASE_URL)
    Session = async_sessionmaker(engine, expire_on_commit=False)
    pr = ChunkPrioritizer(custom_patterns=PATTERNS)
    summary = dict(mode="dry-run" if DRY else "live", model=MODEL, started=datetime.now(timezone.utc).isoformat(),
                   versions={})
    async with httpx.AsyncClient(timeout=60.0, event_hooks={"request": [on_request], "response": [on_response]}) as client:
        for key, info in prep.items():
            vid = info["version_id"]
            async with Session() as s:
                chunks = list((await s.execute(select(Chunk).where(Chunk.version_id == vid))).scalars())
                n_prio = sum(1 for c in chunks if pr.matches_priority(c.section_path or "", c.text or ""))
                max_chunks = 6 if DRY else n_prio
                llm = PacedGemini(client, mock_handler=mock if DRY else None)
                svc = ExtractionService(s, llm_service=llm)
                svc.prioritizer = pr
                req = ExtractRequest(model_id=MODEL, prompt_version="v1", max_chunks=max_chunks,
                                     batch_size=1, concurrency_limit=1)
                try:
                    run = await svc.run_extraction(vid, req)
                except Exception as e:  # Stop, or the app's own error path failing after a Stop
                    cause = e if isinstance(e, Stop) else (e.__context__ or e)
                    summary["stopped"] = f"{type(cause).__name__}: {cause}"[:500]
                    print("STOPPED:", summary["stopped"], flush=True)
                    break
                cands = list((await s.execute(select(CandidateFact).where(CandidateFact.run_id == run.run_id))).scalars())
                await EntityResolutionService(EntityRepository(s)).resolve_candidate_facts(cands)
                await s.commit()
                doc = (await s.execute(select(Document).join(DocumentVersion, DocumentVersion.document_id == Document.document_id)
                                       .where(DocumentVersion.version_id == vid))).scalar_one()
                stats = await ValidationService(ValidationRepository(s), EntityRepository(s)).validate_version_candidates(
                    candidates=cands, version_id=vid, filing_date=doc.filing_date)
                await s.commit()
                summary["versions"][key] = dict(version_id=vid, run_id=run.run_id, chunks_selected=max_chunks,
                                                status=str(run.status), candidates=len(cands),
                                                validation={k: v for k, v in stats.items() if k != "top_failing_checks"},
                                                top_failing_checks=stats.get("top_failing_checks"))
                print(key, summary["versions"][key], flush=True)
    summary.update(finished=datetime.now(timezone.utc).isoformat(), http_requests=state["requests"],
                   input_tokens=state["in_tok"], output_tokens=state["out_tok"], est_cost_usd=round(cost(), 4))
    (OUT / "run_summary.json").write_text(json.dumps(summary, indent=1, default=str))
    print(json.dumps({k: v for k, v in summary.items() if k != "versions"}, default=str))
    await engine.dispose()


asyncio.run(main())
