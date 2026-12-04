import duckdb,json,pathlib
p=pathlib.Path(__file__).resolve().parent
c=duckdb.connect(); c.execute("SET threads=2; SET memory_limit='1GB'; SET temp_directory='"+str(p/'spill')+"'")
c.execute("CREATE TEMP TABLE e AS SELECT * FROM 'yambda_50m_flat.parquet' WHERE hash(uid)%10=0")
c.execute("CREATE TEMP TABLE l AS SELECT row_number() over () id, *, lead(timestamp) over(partition by uid,item_id order by timestamp) nxt, count(*) over(partition by uid,item_id,timestamp) tie_count FROM e WHERE event_type='listen'")
c.execute("CREATE TEMP TABLE r AS SELECT row_number() over () rid,* FROM e WHERE event_type in ('like','dislike')")
c.execute("CREATE TEMP TABLE a AS SELECT rid,id,r.event_type, r.timestamp-l.timestamp dt FROM r JOIN l ON r.uid=l.uid AND r.item_id=l.item_id AND r.timestamp>l.timestamp AND r.timestamp<=l.timestamp+1800 AND (l.nxt IS NULL OR r.timestamp<l.nxt) AND l.tie_count=1")
assert c.execute('select count(*)=count(distinct rid) from a').fetchone()[0]
out={};out['sample']=c.execute("select count(*),count(distinct uid),max(timestamp) from e").fetchone();out['reactions']=c.execute("select event_type,count(*) from r group by 1").fetchall();out['matched']=c.execute("select event_type,count(*) from a where dt<=600 group by 1").fetchall()
out['excluded_equal']=c.execute("select r.event_type,count(*) from r where exists(select 1 from l where l.uid=r.uid and l.item_id=r.item_id and l.timestamp=r.timestamp) group by 1").fetchall()
for w in (60,300,600,1800):
 q=f'''select case when played_ratio_pct=0 then '0' when played_ratio_pct<=25 then '1-25' when played_ratio_pct<=50 then '26-50' when played_ratio_pct<=75 then '51-75' else '76+' end depth,is_organic,count(*) n,count(*) filter(where liked) likes,count(*) filter(where disliked) dislikes from (select l.*,coalesce(bool_or(a.event_type='like' and a.dt<={w}),false) liked,coalesce(bool_or(a.event_type='dislike' and a.dt<={w}),false) disliked from l left join a using(id) where l.tie_count=1 and l.timestamp<=(select max(timestamp) from e)-{w} group by all) group by 1,2 order by 1,2'''
 out[str(w)]=c.execute(q).fetchall()
out['length'] = c.execute("""select case when track_length_seconds<180 then '<180' when track_length_seconds<240 then '180-239' else '240+' end length, case when played_ratio_pct between 1 and 25 then '1-25' when played_ratio_pct>75 then '76+' end depth, is_organic,count(*) n,count(*) filter(where liked) likes,count(*) filter(where disliked) dislikes from (select l.*,coalesce(bool_or(a.event_type='like' and a.dt<=600),false) liked,coalesce(bool_or(a.event_type='dislike' and a.dt<=600),false) disliked from l left join a using(id) where l.tie_count=1 and l.timestamp<=(select max(timestamp) from e)-600 group by all) where played_ratio_pct between 1 and 25 or played_ratio_pct>75 group by 1,2,3 order by 1,2,3""").fetchall()
out['losses'] = c.execute("""select event_type,reason,count(*) from (select r.event_type, case when a.rid is not null and a.dt<=600 then 'matched' when x.timestamp=r.timestamp then 'same_timestamp_listen' when x.timestamp is null then 'no_previous_listen' when r.timestamp-x.timestamp>600 then 'previous_over_10min' when x.tie_count>1 then 'ambiguous_previous_listens' else 'other' end reason from r asof left join l x on r.uid=x.uid and r.item_id=x.item_id and r.timestamp>=x.timestamp left join a on r.rid=a.rid) group by 1,2 order by 1,2""").fetchall()
assert sum(x[2] for x in out['losses'])==sum(x[1] for x in out['reactions'])
assert all(x[2]>=x[3] and x[2]>=x[4] for w in (60,300,600,1800) for x in out[str(w)])
(p/'aggregates.json').write_text(json.dumps(out,ensure_ascii=False,indent=2))
print(json.dumps(out,ensure_ascii=False))
