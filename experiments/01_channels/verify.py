import duckdb,json,pathlib,math
p=pathlib.Path(__file__).resolve().parent
c=duckdb.connect();c.execute("SET threads=2; SET memory_limit='1GB'; SET preserve_insertion_order=false")
src=p.parent.parent/'yambda_50m_flat.parquet'
c.execute(f"CREATE TEMP VIEW e AS SELECT uid,is_organic,played_ratio_pct FROM '{src}' WHERE event_type='listen' AND hash(uid)%20=0 AND hash(uid)%200=0")
raw=c.execute('SELECT uid,is_organic,played_ratio_pct FROM e').fetchall()
groups={}
for uid,ch,ratio in raw:
 if ch in (0,1) and ratio is not None:
  x=groups.setdefault(uid,[[0,0],[0,0]])[ch];x[0]+=1;x[1]+=ratio>50
v=[(x[0][1]/x[0][0]-x[1][1]/x[1][0])*100 for x in groups.values() if x[0][0]>=20 and x[1][0]>=20]
py=sum(v)/len(v)
sql=c.execute('''WITH u AS (SELECT uid,count(*) FILTER (WHERE is_organic=0) n0,count(*) FILTER (WHERE is_organic=1) n1,avg((played_ratio_pct>50)::int) FILTER (WHERE is_organic=0) a,avg((played_ratio_pct>50)::int) FILTER (WHERE is_organic=1) b FROM e WHERE is_organic IN (0,1) AND played_ratio_pct IS NOT NULL GROUP BY uid) SELECT count(*),avg(a-b)*100 FROM u WHERE n0>=20 AND n1>=20''').fetchone()
assert len(v)==sql[0] and math.isclose(py,sql[1],abs_tol=1e-10)
out={'selection':'hash(uid)%200=0 AND hash(uid)%20=0','events':len(raw),'users_with_events':len(groups),'eligible_users':len(v),'python_diff_pp':py,'sql_diff_pp':sql[1]}
(p/'verification.json').write_text(json.dumps(out,indent=2));print(out)
