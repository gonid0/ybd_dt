"""Поведение: концентрация прослушиваний на артистах и её устойчивость."""
import json
import numpy as np
import pandas as pd
import duckdb
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
c=duckdb.connect();c.execute("SET threads=4");c.execute("SET memory_limit='3GB'");c.execute("SET preserve_insertion_order=false")
print('Агрегация событий пользователь–трек',flush=True)
c.execute('''CREATE TEMP TABLE plays AS SELECT uid,item_id,CASE WHEN timestamp<13000000 THEN 'before' ELSE 'after' END period,
count(*) n,count(*) FILTER(WHERE played_ratio_pct>50) good FROM 'yambda_50m_flat.parquet' WHERE event_type='listen' GROUP BY 1,2,3''')
assert c.execute('SELECT sum(n) FROM plays').fetchone()[0]==46467212
print('Подготовка связей с исполнителями',flush=True)
c.execute('''CREATE TEMP TABLE map AS WITH d AS (SELECT DISTINCT item_id,artist_id FROM 'artist_item_mapping.parquet' WHERE item_id IN (SELECT DISTINCT item_id FROM plays)) SELECT *,count(*) OVER(PARTITION BY item_id) artists_per_track FROM d''')
c.execute('''CREATE TEMP TABLE user_totals AS SELECT p.uid,p.period,sum(p.n) all_events,sum(p.good) all_good,sum(p.n) FILTER(WHERE m.item_id IS NOT NULL) mapped_events FROM plays p LEFT JOIN (SELECT DISTINCT item_id FROM map) m USING(item_id) GROUP BY 1,2''')
print('Подсчёт концентрации',flush=True)
c.execute('''CREATE TEMP TABLE artist_totals AS SELECT p.uid,p.period,m.artist_id,sum(p.n*1.0/m.artists_per_track) w FROM plays p JOIN map m USING(item_id) GROUP BY 1,2,3''')
c.execute('''CREATE TEMP TABLE u AS WITH ranked AS (SELECT *,row_number() OVER(PARTITION BY uid,period ORDER BY w DESC,artist_id) rk FROM artist_totals), a AS (SELECT uid,period,count(*) artists,sum(w) mapped_weight,sum(w) FILTER(WHERE rk<=5) top5 FROM ranked GROUP BY 1,2) SELECT a.*,t.all_events,t.all_good,t.mapped_events FROM a JOIN user_totals t USING(uid,period)''')
print('Проверка весов и групп',flush=True)
maxerr=c.execute('SELECT max(abs(mapped_weight-mapped_events)) FROM u').fetchone()[0];assert maxerr<1e-6,maxerr
coverage=c.execute('SELECT period,sum(mapped_events) mapped,sum(all_events) total FROM user_totals GROUP BY 1 ORDER BY 1').df().to_dict('records')
user=c.execute('''SELECT b.uid,b.all_events n_before,a.all_events n_after,b.mapped_events mb,a.mapped_events ma,
b.top5/b.mapped_weight before_share,a.top5/a.mapped_weight after_share,
b.artists artists_before,a.artists artists_after,a.all_good*1.0/a.all_events good_after
FROM u b JOIN u a USING(uid) WHERE b.period='before' AND a.period='after' AND b.mapped_events>=100 AND a.mapped_events>=100''').df()
assert user.uid.is_unique and user[['before_share','after_share']].ge(0).all().all() and user[['before_share','after_share']].le(1.0000001).all().all()
user=user.sort_values(['before_share','uid']).reset_index(drop=True);user['group']=(np.floor(np.arange(len(user))*4/len(user))+1).astype(int)
groups=[]
for group,g in user.groupby('group'):
 groups.append({'group':int(group),'users':len(g),'before_mean_pct':round(g.before_share.mean()*100,2),'after_mean_pct':round(g.after_share.mean()*100,2),'before_median_pct':round(g.before_share.median()*100,2),'after_median_pct':round(g.after_share.median()*100,2),'artists_before_median':round(g.artists_before.median(),1),'artists_after_median':round(g.artists_after.median(),1),'events_before_median':round(g.n_before.median(),1),'events_after_median':round(g.n_after.median(),1),'after_listen_gt50_user_mean_pct':round(g.good_after.mean()*100,2)})
print('Проверка чувствительности к уровню активности',flush=True)
sens=user[(user.mb>=300)&(user.ma>=300)]
result={'coverage':coverage,'users':len(user),'correlation':round(user.before_share.corr(user.after_share),4),'groups':groups,'higher_activity_users':len(sens),'higher_activity_correlation':round(sens.before_share.corr(sens.after_share),4),'max_mass_error':maxerr}
with open('iteration_04_metrics.json','w') as f:json.dump(result,f,ensure_ascii=False,indent=2,default=lambda v:v.item() if isinstance(v,np.generic) else str(v))
user.to_csv('iteration_04_users.csv',index=False)
x=np.arange(4);width=.35;fig,ax=plt.subplots(figsize=(9,5.5),layout='constrained')
ax.bar(x-width/2,[g['before_mean_pct'] for g in groups],width,label='Ранний период',color='#a1bade');ax.bar(x+width/2,[g['after_mean_pct'] for g in groups],width,label='Поздний период',color='#3b69aa');ax.set(xticks=x,xticklabels=['Q1','Q2','Q3','Q4'],xlabel='Группы по ранней концентрации',ylabel='Доля топ-5 артистов, %',ylim=(0,100),title='Концентрация на исполнителях по пользователям');ax.legend();fig.savefig('iteration_04.png',dpi=160)
print(json.dumps(result,ensure_ascii=False,indent=2,default=lambda v:v.item() if isinstance(v,np.generic) else str(v)))
