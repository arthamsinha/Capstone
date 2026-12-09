"""Phase 2 prep: parse and chunk the three solar RHPs with the app's own pipeline, on a COPY of the database.

No LLM call is made here. Nothing in data/regintel.db is changed: the script copies the database to
eval/m1_real/work/eval.db and points the app at that copy through DATABASE_URL before importing it.

Usage (from the repo root):
    .venv/Scripts/python.exe eval/m1_real/prepare.py
"""
import asyncio
import json
import os
import shutil
import sqlite3
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WORK = ROOT / "eval" / "m1_real" / "work"
WORK.mkdir(parents=True, exist_ok=True)
DB = WORK / "eval.db"

if not DB.exists():
    src = sqlite3.connect(f"file:{ROOT / 'data' / 'regintel.db'}?mode=ro", uri=True)
    dst = sqlite3.connect(DB)
    src.backup(dst)
    dst.close()
    src.close()

db_path = str(DB).replace("\\", "/")
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{db_path}"
os.environ["DATABASE_SYNC_URL"] = f"sqlite:///{db_path}"
os.environ["GEMINI_API_KEY"] = ""  # belt and braces: no LLM in this step
os.environ["GROQ_API_KEY"] = ""
sys.path.insert(0, str(ROOT / "backend"))

from sqlalchemy import select  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.models.indexing import Chunk  # noqa: E402
from app.services.m1_extraction.chunk_selector import ChunkPrioritizer  # noqa: E402
from app.services.m1_ingestion.pipeline_service import IngestionPipelineService  # noqa: E402

FILINGS = [
    ("waaree", "Waaree Energies Limited", "data/storage/raw/U29299MH1990PLC059468.pdf", "RHP-2024-10-14"),
    ("premier", "Premier Energies Limited", "data/storage/raw/U40106TG1995PLC019749.pdf", "RHP-2024-08-20"),
    ("vikram", "Vikram Solar Limited", "data/storage/raw/U18100WB2005PLC106557.pdf", "RHP-2025-08-12"),
]


async def main() -> None:
    settings = get_settings()
    assert "eval.db" in settings.DATABASE_URL, f"refusing to run against {settings.DATABASE_URL}"
    engine = create_async_engine(settings.DATABASE_URL)
    Session = async_sessionmaker(engine, expire_on_commit=False)
    out = {}
    for key, company, pdf, label in FILINGS:
        t0 = time.time()
        async with Session() as s:
            res = await IngestionPipelineService(s).ingest_filing_bytes(
                content=(ROOT / pdf).read_bytes(), company_id=company, filing_type="RHP",
                title=f"{company} RHP (M1 real evaluation)", version_label=label,
            )
            await s.commit()
            vid = str(res.get("version_id") or res.get("data", {}).get("version_id"))
            chunks = (await s.execute(select(Chunk).where(Chunk.version_id == vid))).scalars().all()
            pr = ChunkPrioritizer()
            prio = [c for c in chunks if pr.matches_priority(c.section_path or "", c.text or "")]
            out[key] = dict(version_id=vid, pdf=pdf, seconds=round(time.time() - t0),
                            chunks=len(chunks), priority_chunks=len(prio),
                            chunk_tokens=sum(c.token_count or 0 for c in chunks),
                            priority_tokens=sum(c.token_count or 0 for c in prio),
                            result_keys=sorted(res.keys()))
            print(key, out[key], flush=True)
    (WORK / "prepare_result.json").write_text(json.dumps(out, indent=1))
    await engine.dispose()


asyncio.run(main())
