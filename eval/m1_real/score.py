"""Score the M1 real run against gold_relations.jsonl, following PROTOCOL.md section 4 exactly.

Usage (repo root):
  .venv/Scripts/python.exe eval/m1_real/score.py            # live run, needs every gold row verified
  .venv/Scripts/python.exe eval/m1_real/score.py --dry-run  # pipeline test on the dry-run database
  .venv/Scripts/python.exe eval/m1_real/score.py --export-only  # write candidate files + adjudication sheet, no scores
"""
import csv
import json
import math
import random
import re
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DRY = "--dry-run" in sys.argv
EXPORT_ONLY = "--export-only" in sys.argv
OUT = HERE / ("out_dry" if DRY else "out")
DB = HERE / "work" / ("dry.db" if DRY else "eval.db")
SCORED = {"PROMOTER_OF", "SUBSIDIARY_OF", "AUDITS"}
DROP = {"private", "pvt", "limited", "ltd", "llp", "inc", "pte", "gmbh", "llc", "fze", "co", "company",
        "corporation", "corp", "the", "and", "m/s", "chartered", "accountants",
        "mr", "mrs", "ms", "dr", "shri", "smt"}
ISSUER_ALIASES = {"ourcompany", "thecompany", "company", "issuer", ""}


def norm(name: str | None) -> str:
    s = (name or "").lower().replace("&", " and ")
    toks = [t for t in re.split(r"\s+", re.sub(r"[,()]", " ", s)) if t and t.strip(".") not in DROP]
    return re.sub(r"[^a-z0-9]", "", "".join(toks))


def wilson(k: int, n: int) -> list[float] | None:
    if n == 0:
        return None
    z, p = 1.96, k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [round(c - h, 3), round(c + h, 3)]


def load_gold():
    gold = [json.loads(l) for l in (HERE / "gold_relations.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    return gold


def collect(con):
    """Return {arm: [prediction dicts]} for L0, L1, L2 from the final completed run per version."""
    summary = json.loads((OUT / "run_summary.json").read_text())
    arms = {"L0": [], "L1": [], "L2": []}
    for key, v in summary["versions"].items():
        run_id, vid = v["run_id"], v["version_id"]
        company = con.execute("""select c.canonical_name from document_version dv join document d on d.document_id=dv.document_id
                                 join company c on c.company_id=d.company_id where dv.version_id=?""", (vid,)).fetchone()[0]
        # L0: raw model output, from the app's cache, for exactly the chunks this run processed
        chunk_ids = {r[0] for r in con.execute(
            "select evidence_chunk_id from candidate_fact where run_id=? union select evidence_chunk_id from rejected_candidate where run_id=?",
            (run_id, run_id))}
        run_cfg = json.loads(con.execute("select config_json from extraction_run where run_id=?", (run_id,)).fetchone()[0] or "{}")
        for cache_key, resp, chash in con.execute(
                "select cache_key, response_json, chunk_hash from llm_cache where model_id=? and prompt_version=?",
                (summary["model"], run_cfg.get("prompt_version", "v1"))):
            pass  # cache rows are keyed by chunk hash; mapped below
        hash_to_chunk = {}
        for cid, text in con.execute("select chunk_id, text from chunk where version_id=?", (vid,)):
            import hashlib
            hash_to_chunk.setdefault(hashlib.sha256(text.encode("utf-8")).hexdigest(), []).append((cid, text))
        selected = json.loads((OUT / "selected_chunks.json").read_text())[key] if (OUT / "selected_chunks.json").exists() else None
        for cache_key, resp, chash in con.execute(
                "select cache_key, response_json, chunk_hash from llm_cache where model_id=?", (summary["model"],)):
            for cid, _ in hash_to_chunk.get(chash, []):
                if selected is not None and cid not in selected:
                    continue
                for c in json.loads(resp).get("candidates", []):
                    arms["L0"].append(dict(company=company, relation=c.get("relation_type"), subject=c.get("subject"),
                                           object=c.get("object"), quote=c.get("evidence_quote"), chunk_id=cid))
                break
        for cid, rel, subj, obj, page, quote, cand_id in con.execute(
                """select evidence_chunk_id, relation_type, subject_mention, object_mention, evidence_page, evidence_quote, candidate_id
                   from candidate_fact where run_id=?""", (run_id,)):
            arms["L1"].append(dict(company=company, relation=rel, subject=subj, object=obj, page=page, quote=quote,
                                   chunk_id=cid, candidate_id=cand_id))
        for cid, rel, subj, obj, page, quote, cand_id in con.execute(
                """select k.evidence_chunk_id, k.relation_type, k.subject_mention, k.object_mention, k.evidence_page, k.evidence_quote,
                          k.candidate_id from fact f join candidate_fact k on k.candidate_id=f.candidate_id
                   where k.run_id=? and f.status='ACCEPTED'""", (run_id,)):
            arms["L2"].append(dict(company=company, relation=rel, subject=subj, object=obj, page=page, quote=quote,
                                   chunk_id=cid, candidate_id=cand_id))
    return arms


def score(arm_preds, gold):
    by_company = {}
    for g in gold:
        by_company.setdefault(g["company"], []).append(g)
    res = {"overall": {"tp": 0, "fp": 0, "dup": 0, "gold": len(gold)}, "per_company": {}, "unmatched": []}
    for company, gl in by_company.items():
        subs = {norm(g["subject"]) for g in gl if g["relation"] == "SUBSIDIARY_OF"}
        issuer = norm(company)
        matched, tp, fp, dup = set(), 0, 0, 0
        for p in [x for x in arm_preds if x["company"] == company and x["relation"] in SCORED]:
            s, o = norm(p["subject"]), norm(p["object"])
            obj_is_issuer = o == issuer or o in ISSUER_ALIASES
            hit = None
            for g in gl:
                if g["relation"] != p["relation"] or norm(g["subject"]) != s:
                    continue
                if p["relation"] == "SUBSIDIARY_OF" and (obj_is_issuer or o in subs):
                    hit = g
                elif p["relation"] != "SUBSIDIARY_OF" and obj_is_issuer:
                    hit = g
                if hit:
                    break
            if hit and hit["gold_id"] in matched:
                dup += 1
            elif hit:
                matched.add(hit["gold_id"])
                tp += 1
            else:
                fp += 1
                res["unmatched"].append(p)
        pc = dict(tp=tp, fp=fp, dup=dup, gold=len(gl))
        res["per_company"][company] = pc
        for k in ("tp", "fp", "dup"):
            res["overall"][k] += pc[k]
    for blk in [res["overall"], *res["per_company"].values()]:
        tp, fp, n = blk["tp"], blk["fp"], blk["gold"]
        P = tp / (tp + fp) if tp + fp else None
        R = tp / n if n else None
        blk.update(precision=P, recall=R, f1=(2 * P * R / (P + R)) if P and R else 0.0 if P is not None else None,
                   false_accept_rate=(fp / (tp + fp)) if tp + fp else None,
                   precision_ci=wilson(tp, tp + fp), recall_ci=wilson(tp, n))
    return res


def main() -> None:
    gold = load_gold()
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    arms = collect(con)
    for arm, preds in arms.items():
        with open(OUT / f"{arm.lower()}_predictions.jsonl", "w", encoding="utf-8") as f:
            for p in preds:
                f.write(json.dumps(p, ensure_ascii=False) + "\n")
    # Adjudication sheet: every distinct prediction not matched to gold (scored types) + other types (all, or 100 sampled)
    rows, seen = [], set()
    for arm in ("L0", "L1", "L2"):
        for p in score(arms[arm], gold)["unmatched"]:
            key = (p["company"], p["relation"], norm(p["subject"]), norm(p["object"]))
            if key not in seen:
                seen.add(key)
                rows.append(dict(kind="scored_type_not_in_gold", **{k: p.get(k) for k in ("company", "relation", "subject", "object", "quote")}))
    others = [p for p in arms["L0"] if p["relation"] not in SCORED]
    uniq = {}
    for p in others:
        uniq.setdefault((p["company"], p["relation"], norm(p["subject"]), norm(p["object"])), p)
    other_list = list(uniq.values())
    if len(other_list) > 100:
        random.Random(20261201).shuffle(other_list)
        other_list = other_list[:100]
    for p in other_list:
        rows.append(dict(kind="other_relation_type", **{k: p.get(k) for k in ("company", "relation", "subject", "object", "quote")}))
    with open(OUT / "adjudication_sheet.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["kind", "company", "relation", "subject", "object", "quote", "label (correct/incorrect)", "adjudicator"])
        w.writeheader()
        for r in rows:
            w.writerow(r)
    counts = {a: len(p) for a, p in arms.items()}
    print("predictions per arm:", counts, "| adjudication rows:", len(rows))
    if EXPORT_ONLY:
        return
    if not DRY and any(not g.get("verified_by") for g in gold):
        print("Gold not fully verified: scores withheld (PROTOCOL section 3).")
        return
    scores = {arm: score(preds, gold) for arm, preds in arms.items()}
    for s in scores.values():
        s.pop("unmatched")
    (OUT / "scores.json").write_text(json.dumps(dict(counts=counts, scores=scores), indent=1))
    for arm, s in scores.items():
        o = s["overall"]
        print(arm, {k: (round(v, 4) if isinstance(v, float) else v) for k, v in o.items()})


main()
