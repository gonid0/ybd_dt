"""Независимая проверка оконного расчёта через явный JOIN на части пользователей."""
import duckdb
c=duckdb.connect()
c.execute("SET threads=2")
c.execute("CREATE TEMP TABLE l AS SELECT uid,item_id,timestamp,is_organic,played_ratio_pct FROM 'yambda_50m_flat.parquet' WHERE event_type='listen' AND uid%20000=0 AND timestamp BETWEEN 5184000 AND 23932800")
c.execute('''CREATE TEMP TABLE buckets AS SELECT uid,item_id,timestamp,count(*) n,count(*) FILTER(WHERE is_organic=0) rec_n,min(played_ratio_pct) FILTER(WHERE is_organic=0) rec_pct,bool_or(is_organic=1 AND played_ratio_pct>50) org_positive FROM l GROUP BY ALL''')
c.execute('''CREATE TEMP TABLE window_result AS WITH t AS (SELECT *,min(timestamp) FILTER(WHERE rec_n>0 AND timestamp<=23328000) OVER (PARTITION BY uid,item_id) start_t,lead(timestamp) OVER w next_t,min(timestamp) FILTER(WHERE org_positive) OVER (PARTITION BY uid,item_id ORDER BY timestamp ROWS BETWEEN 1 FOLLOWING AND UNBOUNDED FOLLOWING) org_t FROM buckets WINDOW w AS (PARTITION BY uid,item_id ORDER BY timestamp)) SELECT uid,item_id,timestamp,rec_pct,coalesce(next_t<=timestamp+604800,false) returned,coalesce(org_t<=timestamp+604800,false) organic FROM t WHERE timestamp=start_t AND n=1''')
c.execute('''CREATE TEMP TABLE join_result AS WITH s AS (SELECT uid,item_id,min(timestamp) AS timestamp FROM l WHERE is_organic=0 AND timestamp<=23328000 GROUP BY 1,2), starts AS (SELECT s.uid,s.item_id,s.timestamp,min(l.played_ratio_pct) FILTER(WHERE l.is_organic=0) rec_pct,count(*) n FROM s JOIN l USING(uid,item_id,timestamp) GROUP BY 1,2,3 HAVING count(*)=1) SELECT s.uid,s.item_id,s.timestamp,s.rec_pct,count(l.uid)>0 returned,count(*) FILTER(WHERE l.is_organic=1 AND l.played_ratio_pct>50)>0 organic FROM starts s LEFT JOIN l ON s.uid=l.uid AND s.item_id=l.item_id AND l.timestamp>s.timestamp AND l.timestamp<=s.timestamp+604800 GROUP BY 1,2,3,4''')
a=c.execute('(SELECT * FROM window_result EXCEPT ALL SELECT * FROM join_result) UNION ALL (SELECT * FROM join_result EXCEPT ALL SELECT * FROM window_result)').fetchall()
assert not a, a[:5]
print('Проверены пары:',c.execute('select count(*) from window_result').fetchone()[0],'; различий между оконным расчётом и JOIN:',len(a))
