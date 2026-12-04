"""Compare the association of the latest like with later likes over the first day."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb
import numpy as np

from run import DAY, HERE, PROJECT, anchor_indices, cohorts, embeddings, user_slices

EDGES = np.array([1800, 7200, 21600, DAY])
BOOTSTRAPS = 10_000


def score_latest_like(reactions, targets, ids, vectors, found):
    reaction_users = user_slices(reactions["uid"])
    target_users = user_slices(targets["uid"])
    reaction_track = np.searchsorted(ids, reactions["item_id"])
    target_track = np.searchsorted(ids, targets["item_id"])
    lag = np.full(len(target_track), -1, dtype=np.int64)
    score = np.full(len(target_track), np.nan)
    for uid in reaction_users.keys() & target_users.keys():
        r, t = reaction_users[uid], target_users[uid]
        current = np.arange(t.start, t.stop)
        current = current[found[target_track[current]]]
        previous = np.arange(r.start, r.stop)
        previous = previous[reactions["liked"][previous] == 1]
        if not len(previous):
            continue
        times = targets["timestamp"][current].astype(np.int64)
        history = reactions["timestamp"][previous].astype(np.int64)
        positions, eligible = anchor_indices(times, history, 0, 1)
        anchor = previous[positions]
        eligible &= reactions["unique_time"][anchor] & found[reaction_track[anchor]]
        eligible &= targets["item_id"][current] != reactions["item_id"][anchor]
        left, right = current[eligible], anchor[eligible]
        lag[left] = times[eligible] - history[positions[eligible]]
        for start in range(0, len(left), 4096):
            a, b = left[start:start + 4096], right[start:start + 4096]
            score[a] = np.einsum("ij,ij->i", vectors[target_track[a]], vectors[reaction_track[b]])
    valid = np.isfinite(score)
    assert np.array_equal(valid, (lag > 0) & (lag <= DAY))
    assert np.all(np.abs(score[valid]) <= 1 + 1e-12)
    return valid, lag, score


def compare(targets, valid, lag, score):
    cutoffs = np.quantile(score[valid], [.25, .75])
    extreme = valid & ((score <= cutoffs[0]) | (score >= cutoffs[1]))
    periods = np.searchsorted(EDGES, lag[extreme], side="left")
    is_high = (score[extreme] >= cutoffs[1]).astype(int)
    users, user_index = np.unique(targets["uid"][extreme], return_inverse=True)
    total = np.zeros((len(users), len(EDGES), 2), dtype=np.int64)
    liked = np.zeros_like(total)
    np.add.at(total, (user_index, periods, is_high), 1)
    np.add.at(liked, (user_index, periods, is_high), targets["liked"][extreme])
    assert total.sum() == extreme.sum() and liked.sum() == targets["liked"][extreme].sum()

    # Each user's weight is fixed across all eight cells of the comparison.
    weights = total.min(axis=(1, 2))
    common = weights > 0
    assert common.any()
    w = weights[common]
    rates = liked[common] / total[common]
    shares = np.average(rates, axis=0, weights=w)
    deltas = rates[:, :, 1] - rates[:, :, 0]
    means = shares[:, 1] - shares[:, 0]
    samples = np.random.default_rng(42).integers(len(w), size=(BOOTSTRAPS, len(w)))
    sample_weights = w[samples]
    bootstrap = (deltas[samples] * sample_weights[:, :, None]).sum(axis=1) / sample_weights.sum(axis=1)[:, None]
    decline = bootstrap - bootstrap[:, [0]]
    cis = np.quantile(bootstrap, [.025, .975], axis=0).T
    decline_cis = np.quantile(decline, [.025, .975], axis=0).T
    results = []
    for i, (low, high) in enumerate(zip([0, *EDGES[:-1]], EDGES)):
        size = total[common, i].sum(axis=0)
        hits = liked[common, i].sum(axis=0)
        results.append(dict(after_seconds=int(low), by_seconds=int(high),
                            pairs=size.tolist(), liked=hits.tolist(), rates=shares[i].tolist(),
                            difference=means[i], ci=cis[i].tolist(),
                            change_from_first=means[i] - means[0], change_ci=decline_cis[i].tolist(),
                            equal_user_difference=deltas[:, i].mean(),
                            all_users_pairs=total[:, i].sum(axis=0).tolist(),
                            all_users_liked=liked[:, i].sum(axis=0).tolist()))
    return dict(cutoffs=cutoffs.tolist(), scored=int(valid.sum()),
                common_users=int(common.sum()), windows=results)


def main():
    assert duckdb.__version__ == "1.4.5"
    assert np.searchsorted(EDGES, [5, 1800, 1805, 7200, 7205, 21600, 21605, 86400],
                           side="left").tolist() == [0, 0, 1, 1, 2, 2, 3, 3]
    with TemporaryDirectory(prefix="yambda-first-day-") as spill, duckdb.connect() as db:
        db.execute("SET threads=2; SET memory_limit='1GB'; SET preserve_insertion_order=false")
        db.execute("SET temp_directory = ?", [spill])
        reactions, targets, _ = cohorts(db)
    ids = np.union1d(reactions["item_id"], targets["item_id"])
    source = PROJECT / "embeddings.parquet"
    if not source.is_file():
        source = Path.home() / "Downloads" / "embeddings.parquet"
    vectors, found, _ = embeddings.load_vectors(source, ids)
    result = compare(targets, *score_latest_like(reactions, targets, ids, vectors, found))
    previous = json.loads((HERE / "aggregates.json").read_text())["temporal"]["liked"]["windows"][0]
    assert result["scored"] == previous["eligible"]
    assert np.array_equal(np.sum([r["all_users_liked"] for r in result["windows"]], axis=0),
                          previous["outcomes"])
    assert np.array_equal(np.sum([r["all_users_pairs"] for r in result["windows"]], axis=0),
                          previous["pairs"])
    output = json.dumps(result, indent=2) + "\n"
    (HERE / "first_day.json").write_text(output)
    print(output, end="", flush=True)


if __name__ == "__main__":
    main()
