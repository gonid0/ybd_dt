import duckdb,json
c=duckdb.connect();c.execute("set threads=2");c.execute("set memory_limit='1GB'")
c.execute("create view e as select * from 'yambda_50m_flat.parquet'")
def q(n,s):
 print(n,c.execute(s).fetchall(),flush=True)
q('temporal_base',"select min(timestamp),max(timestamp), count(*) filter(where timestamp%5<>0),count(*) filter(where timestamp=26000000) from e")
q('sources',"select event_type,is_organic,count(*) from e group by 1,2 order by 1,2")
q('feedback_duplicate',"select event_type,count(*) AS group_count,sum(n-1) excess,sum(n) total_rows from (select *,count(*) n from e where event_type<>'listen' group by all having count(*)>1) group by 1")
q('listen_zero',"select is_organic,count(*) n,count(*) filter(where played_ratio_pct=0) zero, count(*) filter(where played_ratio_pct=50) exactly50,count(*) filter(where played_ratio_pct>100) gt100,min(track_length_seconds),max(track_length_seconds) from e where event_type='listen' group by 1")
q('first_action',"with a as (select *,row_number() over(partition by uid,item_id order by timestamp,event_type) rn,count(*) over(partition by uid,item_id,timestamp) AS tie_count from e where event_type in ('like','unlike','dislike','undislike')) select event_type,count(*) n, count(*) filter(where tie_count=1) unique_t from a where rn=1 group by 1 order by 1")
q('opposed_same_time',"select count(*) AS bucket_count,count(distinct uid) users from (select uid,item_id,timestamp from e where event_type in ('like','unlike','dislike','undislike') group by 1,2,3 having count(*) filter(where event_type='like')>0 and count(*) filter(where event_type='dislike')>0)")
