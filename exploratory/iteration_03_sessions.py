"""Ритм сессий: условные группы прослушиваний с разными порогами паузы."""
import json
import numpy as np
import duckdb
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
c=duckdb.connect();c.execute("SET threads=4");c.execute("SET memory_limit='3GB'");c.execute("SET preserve_insertion_order=false")
print('Группировка одинаковых отметок',flush=True)
c.execute('''CREATE TEMP TABLE ticks AS SELECT uid,timestamp,count(*) n,
count(*) FILTER(WHERE played_ratio_pct>50) good,
count(*) FILTER(WHERE played_ratio_pct<=10) short,
count(*) FILTER(WHERE is_organic=0) rec
FROM 'yambda_50m_flat.parquet' WHERE event_type='listen' GROUP BY 1,2''')
assert c.execute('SELECT sum(n) FROM ticks').fetchone()[0]==46467212
c.execute('''CREATE TEMP TABLE gaps AS WITH lagged AS (SELECT *,lag(timestamp) OVER(PARTITION BY uid ORDER BY timestamp) AS previous_time FROM ticks) SELECT *,timestamp-previous_time AS gap FROM lagged''')
print('Построение сессий',flush=True)
c.execute('''CREATE TEMP TABLE session_keys AS SELECT *,
sum(CASE WHEN gap IS NULL OR gap>1200 THEN 1 ELSE 0 END) OVER w s20,
sum(CASE WHEN gap IS NULL OR gap>1800 THEN 1 ELSE 0 END) OVER w s30,
sum(CASE WHEN gap IS NULL OR gap>3600 THEN 1 ELSE 0 END) OVER w s60
FROM gaps WINDOW w AS (PARTITION BY uid ORDER BY timestamp ROWS UNBOUNDED PRECEDING)''')
for minutes in (20,30,60):
 c.execute(f'''CREATE TEMP TABLE sessions{minutes} AS SELECT uid,s{minutes} sess_id,min(timestamp) start_t,max(timestamp) end_t,sum(n)::BIGINT events,sum(good)::BIGINT good,sum(short)::BIGINT short,sum(rec)::BIGINT rec,sum(CASE WHEN n>1 THEN n ELSE 0 END)::BIGINT tied_events FROM session_keys GROUP BY 1,2''')
 assert c.execute(f'SELECT sum(events) FROM sessions{minutes}').fetchone()[0]==46467212
print('Агрегаты и устойчивость',flush=True)
summary=[]
for m in (20,30,60):
 rec=c.execute(f'''SELECT count(*) sessions,count(DISTINCT uid) users,median(events) median_events,quantile_cont(events,0.9) p90_events,count(*) FILTER(WHERE events=1) single_sessions,median(end_t-start_t) median_span_seconds,avg(events) mean_events FROM sessions{m}''').df().iloc[0].to_dict()
 rec['minutes']=m;summary.append({k:(v.item() if isinstance(v,np.generic) else v) for k,v in rec.items()})
assert summary[0]['sessions']>=summary[1]['sessions']>=summary[2]['sessions']
c.execute('''CREATE TEMP VIEW session_interior AS WITH marked AS (SELECT *,row_number() OVER(PARTITION BY uid ORDER BY sess_id) seq,count(*) OVER(PARTITION BY uid) n_sessions FROM sessions30) SELECT * FROM marked WHERE seq>1 AND seq<n_sessions''')
groups=c.execute('''SELECT CASE WHEN events=1 THEN '1' WHEN events<=5 THEN '2–5' WHEN events<=20 THEN '6–20' ELSE '21+' END category,
count(*) sessions,count(DISTINCT uid) users,sum(events) listens,
avg(good*1.0/events)*100 AS good_session_pct,
sum(good)*100.0/sum(events) AS good_event_pct,
avg(short*1.0/events)*100 AS short_session_pct,
avg((end_t-start_t)/60.0) mean_span_minutes
FROM session_interior GROUP BY 1 ORDER BY CASE category WHEN '1' THEN 1 WHEN '2–5' THEN 2 WHEN '6–20' THEN 3 ELSE 4 END''').df()
paired=c.execute('''WITH per_user AS (SELECT uid,avg(good*1.0/events) FILTER(WHERE events BETWEEN 2 AND 5)*100 short_sessions,avg(good*1.0/events) FILTER(WHERE events>=21)*100 long_sessions,count(*) FILTER(WHERE events BETWEEN 2 AND 5) nshort,count(*) FILTER(WHERE events>=21) nlong FROM session_interior GROUP BY uid) SELECT * FROM per_user WHERE nshort>=5 AND nlong>=5''').df()
assert not paired.uid.duplicated().any()
quality=c.execute("""SELECT CASE WHEN tied_events>0 THEN 'has_same_time' ELSE 'all_unique_times' END category,count(*) sessions,sum(events) listens,avg(good*1.0/events)*100 AS good_session_pct, sum(good)*100.0/sum(events) AS good_event_pct FROM session_interior GROUP BY 1 ORDER BY 1""").df().to_dict('records')
record={'quality':quality,'definitions':summary,'interior_sessions':int(groups.sessions.sum()),'groups':groups.to_dict('records'),'paired':{'users':len(paired),'short_good_mean':float(paired.short_sessions.mean()),'long_good_mean':float(paired.long_sessions.mean()),'difference_pp':float((paired.long_sessions-paired.short_sessions).mean())},'simultaneous_listen_groups':int(c.execute('SELECT count(*) FROM ticks WHERE n>1').fetchone()[0]),'simultaneous_listen_events':int(c.execute('SELECT sum(n) FROM ticks WHERE n>1').fetchone()[0])}
with open('iteration_03_metrics.json','w') as f:json.dump(record,f,ensure_ascii=False,indent=2,default=lambda v:v.item() if isinstance(v,np.generic) else str(v))
fig,ax=plt.subplots(1,2,figsize=(13,5.2),layout='constrained')
ax[0].bar([f'{s["minutes"]} мин' for s in summary],[s['sessions']/1e6 for s in summary],color='#648ac3');ax[0].set(title='Количество условных сессий',ylabel='Млн сессий',xlabel='Разрыв между прослушиваниями')
ax[1].bar(groups.category,groups.good_session_pct,color='#d58b55');ax[1].set(title='Доля >50% в условной сессии',xlabel='Прослушиваний в сессии',ylabel='В среднем на сессию, %',ylim=(0,100))
fig.suptitle('Yambda 50M · сессия по паузе между событиями',fontsize=14);fig.savefig('iteration_03.png',dpi=160)
print(json.dumps(record,ensure_ascii=False,indent=2,default=lambda v:v.item() if isinstance(v,np.generic) else str(v)))
