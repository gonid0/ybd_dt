"""Диагностика событий, совпавших по 5-секундным отметкам."""
import duckdb,json
c=duckdb.connect();c.execute("SET threads=4");c.execute("SET memory_limit='3GB'")
c.execute('''CREATE TEMP TABLE g AS SELECT uid,timestamp,count(*) n,count(DISTINCT item_id) tracks,
count(*) FILTER(WHERE is_organic=0) rec,
count(*) FILTER(WHERE played_ratio_pct>50) good,
count(*) FILTER(WHERE played_ratio_pct>50 AND is_organic=0) good_rec,
count(*) FILTER(WHERE played_ratio_pct>50 AND is_organic=1) good_org,
count(*) FILTER(WHERE played_ratio_pct=0) zero
FROM 'yambda_50m_flat.parquet' WHERE event_type='listen' GROUP BY uid,timestamp''')
r=c.execute('''SELECT count(*) buckets,count(*) FILTER(WHERE n>1) multi_buckets,sum(n) FILTER(WHERE n>1) events_multi, count(*) FILTER(WHERE tracks>1) multi_track_buckets,sum(n) FILTER(WHERE tracks>1) events_multi_track, max(n) max_events_in_bucket,count(*) FILTER(WHERE n>=10) buckets_ge10 FROM g''').df().iloc[0].to_dict()
parts=c.execute('''SELECT CASE WHEN n>1 THEN 'same_time' ELSE 'unique_time' END category,sum(n) events,sum(rec) rec,sum(good) good,sum(zero) zero,round(sum(good)*100.0/sum(n),2) good_pct,round(sum(zero)*100.0/sum(n),2) zero_pct,round(sum(rec)*100.0/sum(n),2) rec_pct FROM g GROUP BY 1 ORDER BY 1''').df().to_dict('records')
source=c.execute("""SELECT CASE WHEN n>1 THEN 'same_time' ELSE 'unique_time' END category,sum(rec) rec_n,sum(good_rec) rec_good,round(sum(good_rec)*100.0/sum(rec),2) rec_good_pct,sum(n-rec) org_n,sum(good_org) org_good,round(sum(good_org)*100.0/sum(n-rec),2) org_good_pct FROM g GROUP BY 1 ORDER BY 1""").df().to_dict('records')
paired=c.execute('''WITH u AS (SELECT uid,sum(n) FILTER(WHERE n=1) single_n,sum(n) FILTER(WHERE n>1) multi_n,sum(good) FILTER(WHERE n=1) single_good,sum(good) FILTER(WHERE n>1) multi_good FROM g GROUP BY uid) SELECT count(*) users,avg(single_good*100.0/single_n) single_pct,avg(multi_good*100.0/multi_n) multi_pct FROM u WHERE single_n>=20 AND multi_n>=20''').df().iloc[0].to_dict()
assert sum(x['events'] for x in parts)==46467212
print(json.dumps({'counts':r,'parts':parts,'source':source,'paired_users':paired},default=float,indent=2))
