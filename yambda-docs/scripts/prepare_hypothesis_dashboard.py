"""Generate aggregate-only dashboard inputs from Yambda and the experiment outputs."""
import importlib.util
import json
from pathlib import Path

import duckdb
import numpy as np
import pyarrow.parquet as pq

SITE = Path(__file__).resolve().parents[1]
PROJECT = SITE.parent
EXPERIMENTS = PROJECT / "experiments"
SKIP = EXPERIMENTS / "07_skip_similarity"
FEEDBACK = EXPERIMENTS / "08_feedback_similarity"


def read(path):
    return json.loads(path.read_text())


def similarity_histogram(skip):
    spec = importlib.util.spec_from_file_location("skip_similarity", SKIP / "run.py")
    experiment = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(experiment)
    pairs = pq.read_table(SKIP / "pairs.parquet", columns=["item_id", "next_item"])
    start = pairs["item_id"].to_numpy()
    end = pairs["next_item"].to_numpy()
    ids = np.union1d(start, end)
    path = PROJECT / "embeddings.parquet"
    if not path.is_file():
        path = Path.home() / "Downloads" / "embeddings.parquet"
    vectors, found, _ = experiment.load_vectors(path, ids)
    left, right = np.searchsorted(ids, start), np.searchsorted(ids, end)
    covered = found[left] & found[right]
    left, right = left[covered], right[covered]
    cosine = np.empty(len(left))
    for offset in range(0, len(cosine), 4096):
        part = slice(offset, offset + 4096)
        cosine[part] = np.einsum("ij,ij->i", vectors[left[part]], vectors[right[part]])
    assert len(cosine) == skip["analysis"]["both_embeddings"]
    assert np.allclose(np.quantile(cosine, [.25, .5, .75]), skip["analysis"]["cutoffs"])
    limits = [-1, 0, .2, .4, .6, .8, 1]
    counts, _ = np.histogram(np.clip(cosine, -1, 1), limits)
    assert counts.sum() == len(cosine)
    return [{"low": low, "high": high, "count": int(count)}
            for low, high, count in zip(limits, limits[1:], counts)]


def main():
    source = PROJECT / "yambda_50m_flat.parquet"
    with duckdb.connect() as db:
        db.execute("SET threads=2; SET memory_limit='1GB'")
        assert duckdb.__version__ == "1.4.5"
        raw = db.execute("""
            SELECT event_type::VARCHAR, count(*), count(*) FILTER (WHERE hash(uid)%10=0)
            FROM read_parquet(?) GROUP BY 1 ORDER BY 1
        """, [str(source)]).fetchall()
        users = db.execute("SELECT count(DISTINCT uid) FROM read_parquet(?)", [str(source)]).fetchone()[0]
    baseline = read(EXPERIMENTS / "02_returns" / "aggregates.json")
    skip = read(SKIP / "aggregates.json")
    feedback = read(FEEDBACK / "aggregates.json")
    day = read(FEEDBACK / "first_day.json")
    assert sum(row[2] for row in raw) == feedback["counts"]["sample"][0]
    assert sum(row["n"] for row in baseline["rows"]) == skip["counts"]["valid_first"]
    assert sum(sum(row["pairs"]) for row in day["windows"]) == 66_209
    result = {
        "raw": {"users": users, "events": raw},
        "baseline": [{key: row[key] for key in ["channel", "depth", "n"]} for row in baseline["rows"]],
        "similarityHistogram": similarity_histogram(skip),
        "skip": {key: skip[key] for key in ["counts", "analysis"]},
        "feedback": {key: feedback[key] for key in ["counts", "geometry", "temporal"]},
        "firstDay": day,
    }
    output = SITE / "src" / "content" / "hypothesis-dashboard.json"
    output.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    print(f"Wrote {output.name}: {output.stat().st_size:,} bytes")


if __name__ == "__main__":
    main()
