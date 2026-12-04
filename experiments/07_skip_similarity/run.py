"""Reproduce the Yambda-50M comparison of recommendation transitions after a skip."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb
import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

HERE = Path(__file__).resolve().parent
EVENTS = HERE.parents[1] / "yambda_50m_flat.parquet"
DAY = 86400
WINDOW = 7 * DAY
BOOTSTRAPS = 10_000


def select_transitions(db):
    db.execute("""
        CREATE TEMP TABLE listens AS
        SELECT uid, item_id, timestamp, is_organic, played_ratio_pct
        FROM read_parquet(?) WHERE event_type = 'listen' AND hash(uid) % 20 = 0
    """, [str(EVENTS)])
    max_time = db.execute("SELECT max(timestamp) FROM read_parquet(?)", [str(EVENTS)]).fetchone()[0]
    end = min(270 * DAY, max_time - 30 * DAY)
    db.execute("""
        CREATE TEMP TABLE first_listens AS
        WITH first_times AS (
            SELECT uid, item_id, min(timestamp) AS timestamp
            FROM listens GROUP BY uid, item_id
        )
        SELECT uid, item_id, timestamp, count(*) AS events,
               min(is_organic) AS channel, min(played_ratio_pct) AS pct
        FROM first_times JOIN listens USING (uid, item_id, timestamp)
        WHERE timestamp BETWEEN ? AND ?
        GROUP BY uid, item_id, timestamp
    """, [60 * DAY, end])
    candidates, first_ties, valid_first = db.execute("""
        SELECT count(*), count(*) FILTER (WHERE events > 1),
               count(*) FILTER (WHERE events = 1 AND channel IN (0, 1))
        FROM first_listens
    """).fetchone()
    assert (candidates, first_ties, valid_first) == (407_348, 1_259, 406_089)
    db.execute("""
        CREATE TEMP TABLE skips AS
        SELECT uid, item_id, timestamp, pct
        FROM first_listens WHERE events = 1 AND channel = 0 AND pct BETWEEN 0 AND 10
    """)
    starts = db.execute("SELECT count(*) FROM skips").fetchone()[0]
    assert starts == 71_533, starts
    print(f"Reproduced skips: {starts:,}", flush=True)

    # Seven-day buckets limit the join to the start bucket and its successor.
    db.execute(f"""
        CREATE TEMP TABLE next_times AS
        SELECT s.uid, s.item_id, min(e.timestamp) AS next_time
        FROM skips s CROSS JOIN range(2) AS b(bucket_offset)
        JOIN listens e
          ON e.uid = s.uid
         AND e.timestamp // {WINDOW} = s.timestamp // {WINDOW} + b.bucket_offset
         AND e.timestamp > s.timestamp AND e.timestamp <= s.timestamp + {WINDOW}
         AND e.is_organic = 0 AND e.item_id <> s.item_id
        GROUP BY s.uid, s.item_id
    """)
    db.execute("""
        CREATE TEMP TABLE transitions AS
        SELECT s.uid, s.item_id, s.timestamp, s.pct, t.next_time,
               count(e.timestamp) AS next_events, min(e.item_id) AS next_item,
               min(e.played_ratio_pct) AS next_pct
        FROM skips s LEFT JOIN next_times t USING (uid, item_id)
        LEFT JOIN listens e ON e.uid = s.uid AND e.timestamp = t.next_time
                            AND e.is_organic = 0 AND e.item_id <> s.item_id
        GROUP BY s.uid, s.item_id, s.timestamp, s.pct, t.next_time
    """)
    absent, tied, selected, known_outcome = db.execute("""
        SELECT count(*) FILTER (WHERE next_events = 0),
               count(*) FILTER (WHERE next_events > 1),
               count(*) FILTER (WHERE next_events = 1),
               count(*) FILTER (WHERE next_events = 1 AND next_pct IS NOT NULL)
        FROM transitions
    """).fetchone()
    assert starts == absent + tied + selected and selected == known_outcome
    db.execute("CREATE TEMP TABLE chosen AS SELECT * FROM transitions WHERE next_events = 1")

    # Check a deterministic sample against all listens, with eligibility applied in Python.
    rows = db.execute(f"""
        SELECT t.uid, t.item_id, t.timestamp, t.next_time, t.next_events,
               t.next_item, t.next_pct,
               list(struct_pack(ts := e.timestamp, id := e.item_id,
                                channel := e.is_organic, pct := e.played_ratio_pct)
                    ORDER BY e.timestamp) AS history
        FROM transitions t LEFT JOIN listens e
          ON t.uid = e.uid AND e.timestamp BETWEEN t.timestamp AND t.timestamp + {WINDOW}
        WHERE hash(t.uid, t.item_id) % 100 = 0
        GROUP BY ALL
    """).fetchall()
    for uid, item, start, next_time, count, next_item, next_pct, history in rows:
        eligible = [e for e in history if e["ts"] > start and e["id"] != item and e["channel"] == 0]
        if not eligible:
            assert count == 0 and next_time is None, (uid, item)
            continue
        first = [e for e in eligible if e["ts"] == eligible[0]["ts"]]
        assert next_time == first[0]["ts"] and count == len(first), (uid, item)
        if count == 1:
            assert (next_item, next_pct) == (first[0]["id"], first[0]["pct"]), (uid, item)

    # Popularity uses all users up to the start of the cohort window.
    db.execute("""
        CREATE TEMP TABLE popularity AS
        SELECT item_id, count(*) AS n
        FROM read_parquet(?) WHERE event_type = 'listen' AND timestamp < ?
        GROUP BY item_id
    """, [str(EVENTS), 60 * DAY])
    history_tracks, top_cutoff = db.execute("""
        SELECT count(*), ceil(count(*) / 100.0)::INTEGER FROM popularity
    """).fetchone()
    db.execute("""
        CREATE TEMP TABLE top_tracks AS
        SELECT item_id FROM popularity ORDER BY n DESC, item_id LIMIT ?
    """, [top_cutoff])
    pairs = db.execute("""
        SELECT c.uid, c.item_id, c.timestamp, c.pct, c.next_time, c.next_item, c.next_pct,
               p.n AS prior_listens, t.item_id IS NOT NULL AS top_1pct
        FROM chosen c LEFT JOIN popularity p ON c.next_item = p.item_id
                      LEFT JOIN top_tracks t ON c.next_item = t.item_id
        ORDER BY c.uid, c.item_id
    """).fetch_arrow_table()
    ids = np.union1d(pairs["item_id"].to_numpy(), pairs["next_item"].to_numpy())
    assert pairs.num_rows == selected
    pq.write_table(pairs, HERE / "pairs.parquet")
    np.savetxt(HERE / "track_ids.txt", ids, fmt="%d")
    counts = dict(candidates=candidates, first_ties=first_ties, valid_first=valid_first,
                  cohort_end=end, skips=starts, no_next=absent, ambiguous_next=tied,
                  chosen=selected, users_with_skips=db.execute(
                      "SELECT count(DISTINCT uid) FROM skips").fetchone()[0],
                  needed_track_ids=len(ids), independently_checked=len(rows),
                  history_tracks=history_tracks, top_cutoff=top_cutoff)
    print(json.dumps(counts), flush=True)
    return pairs, ids, counts


def load_vectors(path, ids):
    source = pq.ParquetFile(path)
    schema = source.schema_arrow
    assert pa.types.is_uint32(schema.field("item_id").type), schema
    vector_type = schema.field("embed").type
    assert pa.types.is_large_list(vector_type) and pa.types.is_float64(vector_type.value_type), schema
    assert schema.field("normalized_embed").type == vector_type, schema
    all_ids = np.empty(source.metadata.num_rows, dtype=np.uint32)
    found = np.zeros(len(ids), dtype=bool)
    vectors = None
    target_ids = pa.array(ids, type=pa.uint32())
    position = 0
    for batch in source.iter_batches(batch_size=16_384, columns=["item_id", "embed"],
                                     use_threads=False):
        batch_ids = batch.column("item_id")
        assert batch_ids.null_count == 0
        all_ids[position:position + len(batch_ids)] = batch_ids.to_numpy()
        position += len(batch_ids)
        selected = batch.filter(pc.is_in(batch_ids, value_set=target_ids))
        if selected.num_rows == 0:
            continue
        indices = np.searchsorted(ids, selected.column("item_id").to_numpy())
        values = selected.column("embed")
        lengths = pc.list_value_length(values).to_numpy()
        if vectors is None:
            dimensions = int(lengths[0])
            assert dimensions > 0
            vectors = np.empty((len(ids), dimensions), dtype=np.float64)
        assert values.null_count == 0 and np.all(lengths == vectors.shape[1])
        values = pc.list_flatten(values)
        assert values.null_count == 0
        matrix = values.to_numpy().reshape(selected.num_rows, vectors.shape[1])
        norms = np.linalg.norm(matrix, axis=1)
        assert np.all(np.isfinite(norms) & (norms > 0))
        vectors[indices] = matrix / norms[:, None]
        found[indices] = True
    assert position == len(all_ids) and len(np.unique(all_ids)) == position, "Duplicate embedding IDs"
    info = dict(rows=position, unique_ids=position, row_groups=source.num_row_groups,
                schema=str(schema), found_track_ids=int(found.sum()),
                dimensions=None if vectors is None else vectors.shape[1])
    print(json.dumps(info), flush=True)
    return vectors, found, info


def group_rates(groups, outcomes):
    rates = []
    for group in range(1, 5):
        use = groups == group
        n, k = int(use.sum()), int(outcomes[use].sum())
        rates.append(dict(quartile=group, pairs=n, over_half=k, rate=k / n if n else None))
    return rates


def compare(users, groups, outcomes, rng):
    extreme = (groups == 1) | (groups == 4)
    unique_users, indices = np.unique(users[extreme], return_inverse=True)
    columns = (groups[extreme] == 4).astype(int)
    totals = np.zeros((len(unique_users), 2), dtype=np.int64)
    successes = np.zeros_like(totals)
    np.add.at(totals, (indices, columns), 1)
    np.add.at(successes, (indices, columns), outcomes[extreme])
    assert np.all(totals.sum(axis=0) > 0)
    draws = rng.integers(len(unique_users), size=(BOOTSTRAPS, len(unique_users)))
    boot_totals = totals[draws].sum(axis=1)
    assert np.all(boot_totals > 0)
    boot_rates = successes[draws].sum(axis=1) / boot_totals
    rates = successes.sum(axis=0) / totals.sum(axis=0)
    both = (totals > 0).all(axis=1)
    paired_rates = successes[both] / totals[both]
    paired_diffs = paired_rates[:, 1] - paired_rates[:, 0]
    assert len(paired_diffs)
    paired_boot = rng.choice(paired_diffs, size=(BOOTSTRAPS, len(paired_diffs))).mean(axis=1)
    return dict(extreme_users=len(unique_users), pooled_difference=rates[1] - rates[0],
                pooled_ci=np.quantile(boot_rates[:, 1] - boot_rates[:, 0], [.025, .975]).tolist(),
                paired_users=int(both.sum()), paired_pairs=totals[both].sum(axis=0).tolist(),
                paired_rates=paired_rates.mean(axis=0).tolist(),
                paired_difference=paired_diffs.mean(),
                paired_ci=np.quantile(paired_boot, [.025, .975]).tolist(),
                paired_positive=int((paired_diffs > 0).sum()),
                paired_equal=int((paired_diffs == 0).sum()))


def analyze(pairs, ids, vectors, found):
    left = np.searchsorted(ids, pairs["item_id"].to_numpy())
    right = np.searchsorted(ids, pairs["next_item"].to_numpy())
    covered = found[left] & found[right]
    all_outcomes = pairs["next_pct"].to_numpy() > 50
    result = dict(both_embeddings=int(covered.sum()), coverage=float(covered.mean()),
                  missing_start=int((~found[left]).sum()), missing_next=int((~found[right]).sum()),
                  missing_both=int((~found[left] & ~found[right]).sum()),
                  covered_over_half=int(all_outcomes[covered].sum()),
                  uncovered_over_half=int(all_outcomes[~covered].sum()))
    if not covered.any():
        return result

    # Gather small slices to keep peak memory independent of the number of pairs.
    cosine = np.empty(covered.sum())
    left, right = left[covered], right[covered]
    for start in range(0, len(cosine), 4096):
        part = slice(start, start + 4096)
        cosine[part] = np.einsum("ij,ij->i", vectors[left[part]], vectors[right[part]])
    assert np.all(np.isfinite(cosine)) and np.all(np.abs(cosine) <= 1 + 1e-12)
    cosine = np.clip(cosine, -1, 1)
    cutoffs = np.quantile(cosine, [.25, .5, .75])
    groups = np.searchsorted(cutoffs, cosine, side="left") + 1
    users = pairs["uid"].to_numpy()[covered]
    outcomes = all_outcomes[covered]
    delays = (pairs["next_time"].to_numpy() - pairs["timestamp"].to_numpy())[covered]
    assert np.all((delays > 0) & (delays <= WINDOW))
    fast = delays <= 1800
    counts = pairs["prior_listens"].to_numpy()[covered]
    top = pairs["top_1pct"].to_numpy()[covered]
    rng = np.random.default_rng(42)
    quartiles = group_rates(groups, outcomes)
    for row in quartiles:
        use = groups == row["quartile"]
        known = use & np.isfinite(counts)
        row.update(cosine_min=float(cosine[use].min()), cosine_max=float(cosine[use].max()),
                   popularity_seen=int(known.sum()), popularity_top=int(top[use].sum()),
                   popularity_median_prior_listens=float(np.median(counts[known])))
    assert sum(row["pairs"] for row in quartiles) == result["both_embeddings"]
    assert sum(row["over_half"] for row in quartiles) == result["covered_over_half"]
    result.update(users=int(len(np.unique(users))), cutoffs=cutoffs.tolist(), quartiles=quartiles,
                  main=compare(users, groups, outcomes, rng),
                  within_30m_pairs=int(fast.sum()), within_30m_quartiles=group_rates(groups[fast], outcomes[fast]),
                  within_30m=compare(users[fast], groups[fast], outcomes[fast], rng))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--embeddings", type=Path, help="Override the source embeddings.parquet path")
    args = parser.parse_args()
    default_paths = [EVENTS.parent / "embeddings.parquet", Path.home() / "Downloads" / "embeddings.parquet"]
    path = args.embeddings or next((p for p in default_paths if p.is_file()), default_paths[-1])
    assert duckdb.__version__ == "1.4.5", "The cohort uses DuckDB 1.4.5's hash(uid)"
    with TemporaryDirectory(prefix="yambda-skip-") as spill, duckdb.connect() as db:
        db.execute("SET threads=2; SET memory_limit='1GB'; SET preserve_insertion_order=false")
        db.execute("SET temp_directory = ?", [spill])
        pairs, ids, counts = select_transitions(db)
    result = dict(counts=counts, embeddings_path=str(path), embeddings_available=path.is_file())
    if path.is_file():
        vectors, found, info = load_vectors(path, ids)
        result.update(embeddings=info, analysis=analyze(pairs, ids, vectors, found))
    else:
        print(f"Missing embeddings.parquet at {path}; need {len(ids):,} track IDs", flush=True)
    (HERE / "aggregates.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2), flush=True)


if __name__ == "__main__":
    main()
