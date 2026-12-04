"""Measure similarity among reactions and the association with later feedback."""
import importlib.util
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb
import numpy as np

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[1]
spec = importlib.util.spec_from_file_location("skip_similarity", HERE.parent / "07_skip_similarity/run.py")
embeddings = importlib.util.module_from_spec(spec)
spec.loader.exec_module(embeddings)
DAY = 86400
BINS = [(0, 1), (1, 7), (7, 28), (28, 56)]
RNG = np.random.default_rng(42)


def cohorts(db):
    db.execute("""
        CREATE TEMP TABLE events AS SELECT * FROM read_parquet(?)
        WHERE hash(uid)%10=0
    """, [str(PROJECT / "yambda_50m_flat.parquet")])
    db.execute("""
        CREATE TEMP TABLE listens AS
        SELECT uid,item_id,timestamp,count(*) AS n,min(is_organic) AS channel,
               min(played_ratio_pct) AS pct
        FROM events WHERE event_type='listen' GROUP BY uid,item_id,timestamp
    """)
    db.execute("""
        CREATE TEMP TABLE reactions AS
        SELECT uid,item_id,timestamp,
               CASE WHEN bool_or(event_type='like') THEN 1 ELSE 0 END AS liked
        FROM events WHERE event_type IN ('like','dislike')
        GROUP BY uid,item_id,timestamp HAVING count(DISTINCT event_type)=1
    """)
    # Inclusive ASOF lets us detect and exclude reactions tied with the latest listen.
    db.execute("""
        CREATE TEMP TABLE matched AS
        SELECT r.*, l.timestamp AS listen_time,l.pct,l.channel
        FROM reactions r ASOF JOIN listens l
          ON r.uid=l.uid AND r.item_id=l.item_id AND r.timestamp>=l.timestamp
        WHERE l.n=1 AND r.timestamp>l.timestamp AND r.timestamp<=l.timestamp+600
    """)
    db.execute("""
        CREATE TEMP TABLE first_reactions AS
        SELECT r.*, coalesce(m.channel=0 AND m.pct BETWEEN 0 AND 10 AND r.liked=0,false) AS fast_skip
        FROM reactions r LEFT JOIN matched m USING(uid,item_id,timestamp)
        QUALIFY row_number() OVER (PARTITION BY r.uid,r.item_id ORDER BY r.timestamp)=1
    """)
    db.execute(f"""
        CREATE TEMP TABLE targets AS
        WITH first_listens AS (
            SELECT * FROM listens
            QUALIFY row_number() OVER (PARTITION BY uid,item_id ORDER BY timestamp)=1
        ), flags AS (
            SELECT uid,item_id,listen_time,bool_or(liked=1) AS liked,bool_or(liked=0) AS disliked
            FROM matched GROUP BY uid,item_id,listen_time
        )
        SELECT l.uid,l.item_id,l.timestamp,coalesce(f.liked,false) AS liked,
               coalesce(f.disliked,false) AS disliked
        FROM first_listens l LEFT JOIN flags f
          ON l.uid=f.uid AND l.item_id=f.item_id AND l.timestamp=f.listen_time
        WHERE l.n=1 AND l.channel=0 AND l.timestamp BETWEEN {56 * DAY}
              AND (SELECT max(timestamp)-600 FROM events)
          AND NOT (coalesce(f.liked,false) AND coalesce(f.disliked,false))
    """)
    reactions = db.execute("""
        SELECT *, count(*) OVER (PARTITION BY uid,liked,timestamp)=1 AS unique_time
        FROM first_reactions ORDER BY uid,timestamp,item_id
    """).fetchnumpy()
    targets = db.execute("SELECT * FROM targets ORDER BY uid,timestamp,item_id").fetchnumpy()
    counts = dict(sample=db.execute("SELECT count(*),count(DISTINCT uid) FROM events").fetchone(),
                  raw=db.execute("SELECT event_type,count(*) FROM events WHERE event_type IN ('like','dislike') "
                                 "GROUP BY 1 ORDER BY 1").fetchall(),
                  matched=db.execute("SELECT liked,count(*) FROM matched GROUP BY 1 ORDER BY 1").fetchall(),
                  first=db.execute("SELECT liked,count(*),sum(fast_skip::INT) FROM first_reactions "
                                   "GROUP BY 1 ORDER BY 1").fetchall(),
                  targets=len(targets["uid"]), target_likes=int(targets["liked"].sum()),
                  target_dislikes=int(targets["disliked"].sum()))
    assert not db.execute("""
        SELECT count(*) FROM matched m JOIN listens l USING(uid,item_id)
        WHERE l.timestamp>m.listen_time AND l.timestamp<=m.timestamp
    """).fetchone()[0]
    assert not np.any(targets["liked"] & targets["disliked"])
    print(json.dumps(counts), flush=True)
    return reactions, targets, counts


def user_slices(uids):
    unique, starts = np.unique(uids, return_index=True)
    stops = np.r_[starts[1:], len(uids)]
    return {uid: slice(start, stop) for uid, start, stop in zip(unique, starts, stops)}


def interval(values, weights):
    if not len(values):
        return None
    samples = RNG.integers(len(values), size=(5000, len(values)))
    averages = np.average(values[samples], weights=weights[samples], axis=1)
    return np.quantile(averages, [.025, .975]).tolist()


def geometry(reactions, found, vectors):
    rows = []
    fast_rows = []
    for user in user_slices(reactions["uid"]).values():
        ix = np.arange(user.start, user.stop)
        ix = ix[found[reactions["vector"][ix]]]
        t = reactions["timestamp"][ix].astype(np.int64)
        i, j = np.triu_indices(len(ix), 1)
        keep = (t[j] > t[i]) & (t[j] - t[i] <= 28 * DAY)
        i, j = i[keep], j[keep]
        if not len(i):
            continue
        vector = vectors[reactions["vector"][ix]]
        cosine = (vector @ vector.T)[i, j]
        liked = reactions["liked"][ix]
        # The number of likes in a pair distinguishes DD, LD and LL.
        kind = liked[i] + liked[j]
        sizes = np.bincount(kind, minlength=3)
        if np.all(sizes):
            rows.append((sizes, np.bincount(kind, weights=cosine, minlength=3) / sizes))
        skip = reactions["fast_skip"][ix]
        fast_pair = skip[i] | skip[j]
        sizes = np.bincount(kind[fast_pair], minlength=3)[:2]
        if np.all(sizes):
            fast_rows.append((sizes, np.bincount(kind[fast_pair], weights=cosine[fast_pair], minlength=3)[:2] / sizes))

    def summary(data):
        counts, means = map(np.array, zip(*data))
        delta = means - means[:, [1]]
        return dict(users=len(data), pairs=counts.sum(axis=0).tolist(), cosine=means.mean(axis=0).tolist(),
                    delta=delta.mean(axis=0).tolist(), ci=[interval(col, np.ones(len(data))) for col in delta.T])

    return dict(all=summary(rows), fast_dislikes=summary(fast_rows))


def anchor_indices(t, history, low, high):
    positions = np.searchsorted(history, t - low * DAY, side="left") - 1
    has_anchor = positions >= 0
    positions = np.maximum(positions, 0)
    has_anchor &= t - history[positions] <= high * DAY
    return positions, has_anchor


def similarity_to_prior(reactions, targets, found, vectors):
    history_users = user_slices(reactions["uid"])
    target_users = user_slices(targets["uid"])
    scores = np.full((2, len(BINS), len(targets["uid"])), np.nan, dtype=np.float64)
    for uid in history_users.keys() & target_users.keys():
        r, t = history_users[uid], target_users[uid]
        current = np.arange(t.start, t.stop)
        current = current[found[targets["vector"][current]]]
        times = targets["timestamp"][current].astype(np.int64)
        previous = np.arange(r.start, r.stop)
        for label in (0, 1):
            same_kind = previous[reactions["liked"][previous] == label]
            if not len(same_kind):
                continue
            history = reactions["timestamp"][same_kind].astype(np.int64)
            for k, (low, high) in enumerate(BINS):
                position, valid = anchor_indices(times, history, low, high)
                anchor = same_kind[position]
                valid &= reactions["unique_time"][anchor] & found[reactions["vector"][anchor]]
                valid &= reactions["item_id"][anchor] != targets["item_id"][current]
                left, right = current[valid], anchor[valid]
                lag = times[valid] - reactions["timestamp"][right]
                assert np.all((lag > low * DAY) & (lag <= high * DAY))
                for start in range(0, len(left), 4096):
                    a, b = left[start:start + 4096], right[start:start + 4096]
                    scores[label, k, a] = np.einsum("ij,ij->i", vectors[targets["vector"][a]],
                                                   vectors[reactions["vector"][b]])
    return scores


def rate_contrast(values, outcomes, users, use):
    values, outcomes, users = values[use], outcomes[use], users[use]
    low, high = np.quantile(values, [.25, .75])
    assert low < high
    bottom, top = values <= low, values >= high
    extreme = bottom | top
    unique, ix = np.unique(users[extreme], return_inverse=True)
    col = top[extreme].astype(int)
    n = np.zeros((len(unique), 2), dtype=np.int64)
    k = np.zeros_like(n)
    np.add.at(n, (ix, col), 1)
    np.add.at(k, (ix, col), outcomes[extreme])
    weights = n.min(axis=1)
    keep = weights > 0
    within = k[keep] / n[keep]
    weights = weights[keep]
    delta = within[:, 1] - within[:, 0]
    pooled = k.sum(axis=0) / n.sum(axis=0)
    assert n.sum() == extreme.sum()
    return dict(eligible=len(values), users=int(keep.sum()), pairs=n.sum(axis=0).tolist(),
                outcomes=k.sum(axis=0).tolist(), pooled_rates=pooled.tolist(),
                within_rates=np.average(within, weights=weights, axis=0).tolist(),
                difference=np.average(delta, weights=weights), ci=interval(delta, weights)), (unique[keep], delta, weights)


def temporal(scores, targets):
    result = {}
    for label, name in [(0, "disliked"), (1, "liked")]:
        values = scores[label]
        outcome = targets[name]
        user = targets["uid"]
        windows = [rate_contrast(row, outcome, user, np.isfinite(row))[0] for row in values]
        common = np.isfinite(values[0]) & np.isfinite(values[-1])
        recent, (u1, d1, w1) = rate_contrast(values[0], outcome, user, common)
        older, (u2, d2, w2) = rate_contrast(values[-1], outcome, user, common)
        _, i, j = np.intersect1d(u1, u2, return_indices=True)
        weights = np.minimum(w1[i], w2[j])
        diff = d1[i] - d2[j]
        result[name] = dict(windows=windows, common_recent=recent, common_older=older,
                            change=dict(users=len(i), difference=np.average(diff, weights=weights),
                                        ci=interval(diff, weights)))
    return result


def main():
    assert duckdb.__version__ == "1.4.5"
    t = np.array([10 * DAY])
    history = np.array([2, 3, 8, 9, 10]) * DAY
    assert anchor_indices(t, history, 0, 1)[0].item() == 3
    assert anchor_indices(t, history, 1, 7)[0].item() == 2
    with TemporaryDirectory(prefix="yambda-feedback-") as spill, duckdb.connect() as db:
        db.execute("SET threads=2; SET memory_limit='1GB'; SET preserve_insertion_order=false")
        db.execute("SET temp_directory = ?", [spill])
        reactions, targets, counts = cohorts(db)
    ids = np.union1d(reactions["item_id"], targets["item_id"])
    path = PROJECT / "embeddings.parquet"
    if not path.is_file():
        path = Path.home() / "Downloads" / "embeddings.parquet"
    vectors, found, info = embeddings.load_vectors(path, ids)
    for name, dataset in [("reactions", reactions), ("targets", targets)]:
        dataset["vector"] = np.searchsorted(ids, dataset["item_id"])
        counts[f"{name}_with_embedding"] = int(found[dataset["vector"]].sum())
    counts["requested_track_ids"] = len(ids)
    result = dict(counts=counts, embeddings=info, windows_days=BINS,
                  geometry=geometry(reactions, found, vectors),
                  temporal=temporal(similarity_to_prior(reactions, targets, found, vectors), targets))
    (HERE / "aggregates.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2), flush=True)


if __name__ == "__main__":
    main()
