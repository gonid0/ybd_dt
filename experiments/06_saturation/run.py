import duckdb, json, os, math
from pathlib import Path
p=Path(__file__).resolve().parent
c=duckdb.connect()
c.execute("SET preserve_insertion_order=false; SET threads=2; SET memory_limit='700MB'; SET temp_directory='"+str(p/'spill')+"'")
c.execute("CREATE TEMP TABLE buckets AS SELECT uid,timestamp,count(*) n, max(is_organic) org,max(played_ratio_pct) ratio FROM 'yambda_50m_flat.parquet' WHERE event_type='listen' AND hash(uid) % 20 = 0 GROUP BY uid,timestamp")
c.execute("CREATE TEMP TABLE seq AS SELECT *,row_number() OVER (PARTITION BY uid ORDER BY timestamp)-1 rn FROM buckets WHERE n=1 AND org IN (0,1) AND ratio IS NOT NULL")
meta=c.execute("SELECT count(*),sum(n),sum(CASE WHEN n=1 AND org IN (0,1) AND ratio IS NOT NULL THEN 1 ELSE 0 END),count(DISTINCT uid) FROM buckets").fetchone()
out={'sample':'hash(uid) % 20 = 0','buckets_listens_retained_users':meta,'analyses':{}}
for w in (20,50,100):
 c.execute(f'''CREATE OR REPLACE TEMP TABLE blocks AS SELECT uid, floor(rn/{w+20})::BIGINT block, count(*) n, count(*) FILTER (WHERE rn%{w+20}<{w}) pn, count(*) FILTER (WHERE rn%{w+20}>={w}) onum, avg((org=0)::INTEGER) FILTER (WHERE rn%{w+20}<{w}) pred, avg((ratio<30)::INTEGER) FILTER (WHERE rn%{w+20}>={w}) outcome, avg((org=0)::INTEGER) FILTER (WHERE rn%{w+20}>={w}) ochannel, avg((ratio<30)::INTEGER) FILTER (WHERE rn%{w+20}<{w}) pshort, min(timestamp) FILTER (WHERE rn%{w+20}>={w})-max(timestamp) FILTER (WHERE rn%{w+20}<{w}) gap, max(timestamp) FILTER (WHERE rn%{w+20}<{w}) pt, min(timestamp) FILTER (WHERE rn%{w+20}>={w}) ot FROM seq GROUP BY uid,block HAVING count(*)={w+20}''')
 assert c.execute(f'SELECT count(*) FROM blocks WHERE pn!={w} OR onum!=20 OR pt>=ot').fetchone()[0]==0
 # Independent Python reconstruction for three users, including incomplete tails.
 check_uids=[x[0] for x in c.execute('SELECT uid FROM blocks GROUP BY uid ORDER BY uid LIMIT 3').fetchall()]
 for uid in check_uids:
  events=c.execute('SELECT timestamp,org,ratio FROM seq WHERE uid=? ORDER BY timestamp',[uid]).fetchall()
  expected=[]
  for start in range(0,len(events),w+20):
   chunk=events[start:start+w+20]
   if len(chunk)<w+20: break
   pred=sum(e[1]==0 for e in chunk[:w])/w
   outcome=sum(e[2]<30 for e in chunk[w:])/20
   expected.append((start//(w+20),pred,outcome,chunk[w][0]-chunk[w-1][0]))
  actual=c.execute('SELECT block,pred,outcome,gap FROM blocks WHERE uid=? ORDER BY block',[uid]).fetchall()
  assert len(expected)==len(actual)
  for a,b in zip(expected,actual):
   assert a[0]==b[0] and abs(a[1]-b[1])<1e-12 and abs(a[2]-b[2])<1e-12 and a[3]==b[3]
 rows=c.execute('''WITH u AS (SELECT uid, count(*) FILTER (WHERE pred<=0.2) nl,count(*) FILTER (WHERE pred>=0.8) nh, avg(outcome) FILTER (WHERE pred<=0.2) lo,avg(outcome) FILTER (WHERE pred>=0.8) hi,avg(ochannel) FILTER (WHERE pred<=0.2) clo,avg(ochannel) FILTER (WHERE pred>=0.8) chi,avg(pshort) FILTER (WHERE pred<=0.2) plo,avg(pshort) FILTER (WHERE pred>=0.8) phi FROM blocks GROUP BY uid) SELECT * FROM u WHERE nl>0 AND nh>0''').fetchall()
 diffs=[r[4]-r[3] for r in rows]; n=len(rows); mean=lambda a: sum(a)/len(a) if a else None
 m=mean(diffs); se=math.sqrt(sum((x-m)**2 for x in diffs)/(n-1)/n) if n>1 else None
 out['analyses'][str(w)]={'independent_python_checked_users':len(check_uids),'complete_blocks':c.execute('select count(*) from blocks').fetchone()[0], 'complete_users':c.execute('select count(distinct uid) from blocks').fetchone()[0], 'matched_users':n,'low_blocks':sum(r[1] for r in rows),'high_blocks':sum(r[2] for r in rows),'low_short':mean([r[3] for r in rows]),'high_short':mean([r[4] for r in rows]),'difference':m,'ci95_normal':[m-1.96*se,m+1.96*se], 'outcome_rec_low':mean([r[5] for r in rows]),'outcome_rec_high':mean([r[6] for r in rows]),'predictor_short_low':mean([r[7] for r in rows]),'predictor_short_high':mean([r[8] for r in rows]),'gap_seconds_quantiles':c.execute('select quantile_cont(gap,[0.5,0.9,0.99]) from blocks').fetchone()[0], 'discarded_tail_events':c.execute(f'select sum(n % {w+20}) from (select uid,count(*) n from seq group by uid)').fetchone()[0]}
(p/'aggregates.json').write_text(json.dumps(out,ensure_ascii=False,indent=2))
print(json.dumps(out,ensure_ascii=False,indent=2))
