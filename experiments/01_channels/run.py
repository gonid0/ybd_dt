import duckdb,json,pathlib,math,shutil
p=pathlib.Path(__file__).resolve().parent
spill=p/'spill'; spill.mkdir(exist_ok=True)
c=duckdb.connect(); c.execute("SET threads=2; SET memory_limit='1GB'; SET preserve_insertion_order=false")
c.execute(f"SET temp_directory='{spill}'")
src=str(p.parent.parent/'yambda_50m_flat.parquet')
c.execute(f"CREATE TEMP TABLE e AS SELECT * FROM '{src}' WHERE event_type='listen' AND hash(uid)%20=0")
c.execute('CREATE TEMP TABLE t AS SELECT *,count(*) OVER(PARTITION BY uid,timestamp) AS tick_n,min(timestamp) OVER(PARTITION BY uid,item_id) AS first_t FROM e')
c.execute('CREATE TEMP TABLE pop AS SELECT item_id,count(*) n FROM e WHERE timestamp<7776000 AND item_id IS NOT NULL GROUP BY 1')
c.execute('CREATE TEMP TABLE ranked AS SELECT item_id,ntile(100) OVER(ORDER BY n DESC,item_id) pct FROM pop')
c.execute('CREATE TEMP TABLE d AS SELECT t.*,coalesce(p.pct<=1,false) popular FROM t LEFT JOIN ranked p USING(item_id)')
def rows(q):
 cur=c.execute(q); names=[x[0] for x in cur.description];return [dict(zip(names,x)) for x in cur.fetchall()]
out={'sampling':'hash(uid)%20=0; целые пользователи','counts':rows('SELECT count(*) n,count(distinct uid) users,count(*) FILTER(WHERE played_ratio_pct IS NULL) ratio_null,count(*) FILTER(WHERE is_organic IS NULL) channel_null FROM d')}
for threshold in (20,50,80):
 for scope,cond in [('all','true'),('unique','tick_n=1'),('same','tick_n>1'),('later','timestamp>=7776000 AND timestamp<15552000'),('later_known','timestamp>=7776000 AND timestamp<15552000 AND first_t<timestamp'),('later_new','timestamp>=7776000 AND timestamp<15552000 AND first_t=timestamp'),('later_pop','timestamp>=7776000 AND timestamp<15552000 AND popular'),('later_other','timestamp>=7776000 AND timestamp<15552000 AND NOT popular')]:
  base=f'({cond}) AND is_organic IN (0,1) AND played_ratio_pct IS NOT NULL'
  out[f'{threshold}_{scope}_pooled']=rows(f'SELECT is_organic,count(*) n,avg((played_ratio_pct>{threshold})::int)*100 pct FROM d WHERE {base} GROUP BY 1 ORDER BY 1')
  for minimum in (20,50):
   out[f'{threshold}_{scope}_{minimum}']=rows(f'''WITH u AS (SELECT uid, count(*) FILTER(WHERE is_organic=0) n0,count(*) FILTER(WHERE is_organic=1) n1,avg((played_ratio_pct>{threshold})::int) FILTER(WHERE is_organic=0) a,avg((played_ratio_pct>{threshold})::int) FILTER(WHERE is_organic=1) b FROM d WHERE {base} GROUP BY uid), v AS (SELECT * FROM u WHERE n0>={minimum} AND n1>={minimum}) SELECT count(*) users,sum(n0) rec_n,sum(n1) org_n,avg(a)*100 rec_pct,avg(b)*100 org_pct,avg(a-b)*100 diff_pp,stddev_samp(a-b)*100/sqrt(count(*)) se_pp FROM v''')
# independent check for a small user: bucket counts by Python dictionary versus SQL
uid=c.execute('SELECT min(uid) FROM e').fetchone()[0]
raw=c.execute('SELECT timestamp,is_organic,played_ratio_pct FROM e WHERE uid=?',[uid]).fetchall(); buckets={}
for ts,_,_ in raw:buckets[ts]=buckets.get(ts,0)+1
py=sum(buckets[ts]>1 for ts,_,_ in raw); sql=c.execute('SELECT count(*) FROM t WHERE uid=? AND tick_n>1',[uid]).fetchone()[0]
assert py==sql
assert sum(x['n'] for x in out['50_all_pooled'])<=len(raw)+c.execute('SELECT count(*) FROM e WHERE uid!=?',[uid]).fetchone()[0]
out['verification']={'uid':uid,'events':len(raw),'tied_python':py,'tied_sql':sql}
(p/'aggregates.json').write_text(json.dumps(out,ensure_ascii=False,indent=2))
c.close();shutil.rmtree(spill,ignore_errors=True)
