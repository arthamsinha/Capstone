"""Phase 2 prep, step 2: chunk the parsed RHPs on the COPY database.

Why this exists: IngestionPipelineService calls ChunkingService.create_chunks(pages, tables), which does not
match the method's signature, so the API ingest path stops at chunking (an application bug, left unfixed under
the code freeze). This script follows the Celery build_index task instead (backend/app/workers/tasks.py:130-175),
which calls the chunker correctly. Embeddings are skipped: extraction reads chunk text, not vectors.

Usage (from the repo root, after prepare.py):
    .venv/Scripts/python.exe eval/m1_real/chunk.py
"""
import asyncio
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WORK = ROOT / "eval" / "m1_real" / "work"
db_path = str(WORK / "eval.db").replace("\\", "/")
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{db_path}"
os.environ["DATABASE_SYNC_URL"] = f"sqlite:///{db_path}"
os.environ["GEMINI_API_KEY"] = ""
os.environ["GROQ_API_KEY"] = ""
sys.path.insert(0, str(ROOT / "backend"))

from sqlalchemy import delete, select  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402
from sqlalchemy.orm import selectinload  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.models.filings import Document, DocumentVersion  # noqa: E402
from app.models.indexing import Chunk  # noqa: E402
from app.models.parsing import Block, Page, Table  # noqa: E402
from app.services.m1_extraction.chunk_selector import ChunkPrioritizer  # noqa: E402
from app.services.m1_ingestion.chunking_service import ChunkingService  # noqa: E402


async def main() -> None:
    settings = get_settings()
    assert "eval.db" in settings.DATABASE_URL, settings.DATABASE_URL
    prep = json.loads((WORK / "prepare_result.json").read_text())
    engine = create_async_engine(settings.DATABASE_URL)
    Session = async_sessionmaker(engine, expire_on_commit=False)
    pr = ChunkPrioritizer()
    summary = {}
    for key, info in prep.items():
        vid = info["version_id"]
        async with Session() as s:
            company_id = (await s.execute(
                select(Document.company_id).join(DocumentVersion, DocumentVersion.document_id == Document.document_id)
                .where(DocumentVersion.version_id == vid))).scalar_one()
            pages = list((await s.execute(select(Page).where(Page.version_id == vid).order_by(Page.page_number))).scalars())
            blocks = list((await s.execute(select(Block).join(Page).where(Page.version_id == vid)
                                           .order_by(Page.page_number, Block.reading_order))).scalars())
            tables = list((await s.execute(select(Table).options(selectinload(Table.cells))
                                           .where(Table.version_id == vid).order_by(Table.table_id))).scalars())
            chunks = ChunkingService().create_chunks(version_id=vid, company_id=company_id, pages=pages,
                                                     blocks=blocks, tables=tables, index_version="m1-real-eval")
            await s.execute(delete(Chunk).where(Chunk.version_id == vid))
            s.add_all(chunks)
            await s.commit()
            prio = [c for c in chunks if pr.matches_priority(c.section_path or "", c.text or "")]
            summary[key] = dict(version_id=vid, chunks=len(chunks), priority_chunks=len(prio),
                                tokens=sum(c.token_count or 0 for c in chunks),
                                priority_tokens=sum(c.token_count or 0 for c in prio))
            print(key, summary[key], flush=True)
    (WORK / "chunk_result.json").write_text(json.dumps(summary, indent=1))
    await engine.dispose()


asyncio.run(main())
