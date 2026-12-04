import duckdb,json,math,random,statistics
from pathlib import Path
p=Path('experiments/05_diversity'); c=duckdb.connect();c.execute("SET threads=2; SET memory_limit='1GB'; SET preserve_insertion_order=false");c.execute(f"SET temp_directory='{p}/spill'")
c.execute("CREATE TEMP TABLE hist AS SELECT item_id,count(*) n FROM 'yambda_50m_flat.parquet' WHERE event_type='listen' AND timestamp<13000000 GROUP BY item_id")
c.execute("CREATE TEMP TABLE pop AS SELECT item_id,row_number() OVER(ORDER BY n DESC,item_id) r,count(*) OVER() total FROM hist")
c.execute("CREATE TEMP TABLE late AS SELECT uid,item_id,is_organic,timestamp FROM 'yambda_50m_flat.parquet' WHERE event_type='listen' AND timestamp>=13000000 AND is_organic IN (0,1) AND hash(uid)%10=0")
c.execute("CREATE TEMP TABLE eligible AS SELECT uid FROM late GROUP BY uid HAVING count(*) FILTER(WHERE is_organic=0)>=100 AND count(*) FILTER(WHERE is_organic=1)>=100")
c.execute("CREATE TEMP TABLE base AS SELECT l.*, row_number() OVER(ORDER BY l.uid,l.is_organic,l.timestamp,l.item_id) event_id FROM late l JOIN eligible USING(uid)")
c.execute("CREATE TEMP TABLE mapping AS SELECT DISTINCT item_id,artist_id FROM 'artist_item_mapping.parquet' WHERE artist_id IS NOT NULL AND item_id IN (SELECT DISTINCT item_id FROM base)")
results={}
for size,seed in [(100,42),(100,73),(50,42)]:
 c.execute(f"CREATE OR REPLACE TEMP TABLE sample AS SELECT * FROM base QUALIFY row_number() OVER(PARTITION BY uid,is_organic ORDER BY hash(event_id,{seed}),event_id)<={size}")
 c.execute("CREATE OR REPLACE TEMP TABLE measures AS SELECT s.uid,s.is_organic,count(*) n,count(DISTINCT s.item_id) tracks,count(*)-count(DISTINCT s.item_id) repeats,count(*) FILTER(WHERE p.item_id IS NULL) unseen,count(*) FILTER(WHERE p.r<=ceil(p.total*.01)) hits,count(*) FILTER(WHERE m.item_id IS NOT NULL) mapped FROM sample s LEFT JOIN pop p USING(item_id) LEFT JOIN (SELECT DISTINCT item_id FROM mapping) m USING(item_id) GROUP BY 1,2")
 c.execute("CREATE OR REPLACE TEMP TABLE arts AS SELECT s.uid,s.is_organic,count(DISTINCT m.artist_id) artists FROM sample s LEFT JOIN mapping m USING(item_id) GROUP BY 1,2")
 rows=c.execute("SELECT m.uid,m.is_organic,n,tracks,repeats,unseen,hits,mapped,artists FROM measures m JOIN arts USING(uid,is_organic) ORDER BY uid,is_organic").fetchall(); assert all(x[2]==size for x in rows)
 pairs=[(rows[i],rows[i+1]) for i in range(0,len(rows),2)];assert all(a[0]==b[0] and a[1]==0 and b[1]==1 for a,b in pairs)
 out={'users':len(pairs)}
 for idx,name in [(3,'tracks'),(4,'repeats'),(5,'unseen'),(6,'hits'),(7,'mapped'),(8,'artists')]:
  a=[x[idx] for x,y in pairs];b=[y[idx] for x,y in pairs];d=[x-y for x,y in zip(a,b)]; mean=statistics.mean(d); se=statistics.stdev(d)/math.sqrt(len(d));out[name]={'recommendation':statistics.mean(a),'organic':statistics.mean(b),'difference':mean,'ci95_normal':[mean-1.96*se,mean+1.96*se],'positive_fraction':sum(v>0 for v in d)/len(d)}
 # Independent Python set/count verification for first users, including mapping expansion.
 for a,b in pairs[:3]:
  for row in (a,b):
   events=c.execute('SELECT item_id FROM sample WHERE uid=? AND is_organic=?',[row[0],row[1]]).fetchall(); ids=[x[0] for x in events]; assert len(ids)==size and len(set(ids))==row[3] and size-len(set(ids))==row[4]
   artists=c.execute('SELECT DISTINCT artist_id FROM mapping WHERE item_id IN (SELECT item_id FROM sample WHERE uid=? AND is_organic=?)',[row[0],row[1]]).fetchall();assert len(artists)==row[8]
 results[f'n{size}_seed{seed}']=out
print(json.dumps(results,ensure_ascii=False,indent=2));(p/'aggregates.json').write_text(json.dumps(results,ensure_ascii=False,indent=2))
