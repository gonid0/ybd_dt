"""Проверка дробного подсчёта артистов для одного пользователя без SQL-агрегации исполнителей."""
from collections import Counter, defaultdict
import duckdb,pandas as pd
c=duckdb.connect();user=pd.read_csv('iteration_04_users.csv').iloc[0];uid=int(user.uid)
plays=c.execute("SELECT item_id,count(*) FROM 'yambda_50m_flat.parquet' WHERE event_type='listen' AND timestamp<13000000 AND uid=? GROUP BY item_id",[uid]).fetchall()
artists=c.execute("SELECT DISTINCT item_id,artist_id FROM 'artist_item_mapping.parquet' WHERE item_id IN (SELECT item_id FROM 'yambda_50m_flat.parquet' WHERE event_type='listen' AND timestamp<13000000 AND uid=?)",[uid]).fetchall()
links=defaultdict(set)
for item,artist in artists:links[item].add(artist)
counts=Counter()
for item,n in plays:
 if item in links:
  for artist in links[item]: counts[artist]+=n/len(links[item])
value=sum(sorted(counts.values(),reverse=True)[:5])/sum(counts.values())
assert abs(value-float(user.before_share))<1e-10,(value,user.before_share)
print('Совпадает доля топ-5 для uid',uid,':',value)
