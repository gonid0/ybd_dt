"""Возврат к одному треку после первого рекомендательного прослушивания в окне."""
import json
import numpy as np
import duckdb
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
c=duckdb.connect()
c.execute("SET threads=4")
c.execute("SET memory_limit='3GB'")
c.execute("SET preserve_insertion_order=false")
c.execute("CREATE VIEW listens AS SELECT uid,item_id,timestamp,is_organic,played_ratio_pct FROM 'yambda_50m_flat.parquet' WHERE event_type='listen'")
# Для ограниченного окна достаточно событий до конца окна + 7 суток.
print('Группировка прослушиваний по отметке времени',flush=True)
c.execute('''CREATE TEMP TABLE buckets AS SELECT uid,item_id,timestamp,
count(*) n, count(*) FILTER(WHERE is_organic=0) rec_n,
min(played_ratio_pct) FILTER(WHERE is_organic=0) rec_pct,
bool_or(is_organic=1 AND played_ratio_pct>50) org_positive
FROM listens WHERE timestamp>=5184000 AND timestamp<=25920000
GROUP BY uid,item_id,timestamp''')
print('Подсчёт следующих событий',flush=True)
c.execute('''CREATE TEMP TABLE candidates AS
WITH tagged AS (
 SELECT *, min(timestamp) FILTER(WHERE rec_n>0 AND timestamp<=23328000) OVER (PARTITION BY uid,item_id) first_rec_t,
 lead(timestamp) OVER w next_t,
 min(timestamp) FILTER(WHERE org_positive) OVER (PARTITION BY uid,item_id ORDER BY timestamp ROWS BETWEEN 1 FOLLOWING AND UNBOUNDED FOLLOWING) next_org_t
 FROM buckets WINDOW w AS (PARTITION BY uid,item_id ORDER BY timestamp)
)
SELECT uid,item_id,timestamp,rec_pct,n,rec_n,
(next_t<=timestamp+604800) AS any_return,
(next_org_t<=timestamp+604800) AS organic_return,
coalesce(next_t<=timestamp+86400,false) AS any_1,
coalesce(next_t<=timestamp+2592000,false) AS any_30,
coalesce(next_org_t<=timestamp+86400,false) AS org_1,
coalesce(next_org_t<=timestamp+2592000,false) AS org_30
FROM tagged WHERE timestamp=first_rec_t''')
print('Выгрузка агрегатов',flush=True)
# Неоднозначный исходный интервал: любое второе прослушивание того же трека в те же 5 секунд.
raw=c.execute('''SELECT count(*) pairs,count(*) FILTER(WHERE n>1) ambiguous_starts,count(DISTINCT uid) users FROM candidates''').fetchone()
assert raw[0]>=raw[1]
c.execute('''CREATE TEMP TABLE outcome AS SELECT *, CASE WHEN rec_pct<=10 THEN '0–10%' WHEN rec_pct<=50 THEN '11–50%' ELSE '>50%' END category,
coalesce(any_return,false) returned,coalesce(organic_return,false) organic_returned FROM candidates WHERE n=1''')
print('Учитываем историю пользователя до начала события',flush=True)
c.execute("CREATE TEMP TABLE first_seen AS SELECT uid,item_id,min(timestamp) AS first_t FROM listens WHERE timestamp<=23328000 GROUP BY 1,2")
history_rows=c.execute("""SELECT o.category,CASE WHEN f.first_t<o.timestamp THEN 'seen_before' ELSE 'first_observed' END history, count(*) pairs, count(*) FILTER(WHERE organic_returned) organic_returns FROM outcome o JOIN first_seen f USING(uid,item_id) GROUP BY 1,2 ORDER BY 1,2""").df()
windows=c.execute("""SELECT category,count(*) pairs,count(*) FILTER(WHERE any_1) any1,count(*) FILTER(WHERE returned) any7,count(*) FILTER(WHERE any_30) any30,count(*) FILTER(WHERE org_1) org1,count(*) FILTER(WHERE organic_returned) org7,count(*) FILTER(WHERE org_30) org30 FROM outcome GROUP BY 1 ORDER BY 1""").df()
assert all(r.any1<=r.any7<=r.any30 and r.org1<=r.org7<=r.org30<=r.any30 for _,r in windows.iterrows())
all_rows=c.execute('''SELECT category,count(*) pairs,count(DISTINCT uid) users,count(*) FILTER(WHERE returned) any_returns,count(*) FILTER(WHERE organic_returned) organic_returns FROM outcome GROUP BY 1 ORDER BY 1''').df()
user=c.execute('''SELECT uid,category,count(*) n,count(*) FILTER(WHERE returned) any_n,count(*) FILTER(WHERE organic_returned) org_n FROM outcome GROUP BY 1,2''').df()
assert int(all_rows.pairs.sum())==raw[0]-raw[1]
for _,r in all_rows.iterrows(): assert r.organic_returns<=r.any_returns<=r.pairs
p=user.pivot(index='uid',columns='category',values=['n','any_n','org_n'])
p=p[(p[('n','0–10%')]>=5)&(p[('n','>50%')]>=5)].copy()
for cat in ['0–10%','>50%']:
 p[('organic_rate',cat)]=p[('org_n',cat)]/p[('n',cat)]*100
 p[('any_rate',cat)]=p[('any_n',cat)]/p[('n',cat)]*100
x=(p[('organic_rate','>50%')]-p[('organic_rate','0–10%')]).to_numpy()
rng=np.random.default_rng(20261130)
b=np.array([rng.choice(x,len(x),replace=True).mean() for _ in range(2000)])
agg=[]
for _,r in all_rows.iterrows(): agg.append({'category':r['category'],'pairs':int(r.pairs),'users':int(r.users),'any_returns':int(r.any_returns),'organic_returns':int(r.organic_returns),'any_pct':round(r.any_returns/r.pairs*100,3),'organic_pct':round(r.organic_returns/r.pairs*100,3)})
history=[{'category':r['category'],'history':r['history'],'pairs':int(r['pairs']),'organic_returns':int(r['organic_returns']),'organic_pct':round(r['organic_returns']/r['pairs']*100,3)} for _,r in history_rows.iterrows()]
assert sum(row['pairs'] for row in history)==int(all_rows.pairs.sum())
window_data=[{'category':r['category'],'pairs':int(r['pairs']),**{k:round(r[k]/r['pairs']*100,3) for k in ['any1','any7','any30','org1','org7','org30']}} for _,r in windows.iterrows()]
result={'windows':window_data,'history':history,'candidates':int(raw[0]),'ambiguous_starts':int(raw[1]),'candidate_users':int(raw[2]),'categories':agg,'paired':{'users':len(p),'organic_low_mean':round(p[('organic_rate','0–10%')].mean(),3),'organic_high_mean':round(p[('organic_rate','>50%')].mean(),3),'any_low_mean':round(p[('any_rate','0–10%')].mean(),3),'any_high_mean':round(p[('any_rate','>50%')].mean(),3),'organic_difference_pp':round(x.mean(),3),'organic_difference_bootstrap_95_ci_pp':[round(float(i),3) for i in np.quantile(b,[.025,.975])]}}
with open('iteration_02_metrics.json','w') as f:json.dump(result,f,ensure_ascii=False,indent=2)
fig,axs=plt.subplots(1,2,figsize=(13,5.2),layout='constrained')
labels=[x['category'] for x in agg]; xidx=np.arange(len(labels));width=.35
axs[0].bar(xidx-width/2,[r['any_pct'] for r in agg],width,label='Любое повторное прослушивание',color='#7094c8')
axs[0].bar(xidx+width/2,[r['organic_pct'] for r in agg],width,label='Органическое >50%',color='#e79b54')
axs[0].set(xticks=xidx,xticklabels=labels,ylabel='Доля пар пользователь–трек, %',xlabel='Прослушано при первом событии в окне',title='Повтор в течение 7 дней');axs[0].legend()
a=result['paired'];axs[1].bar(['0–10%', '>50%'],[a['organic_low_mean'],a['organic_high_mean']],color=['#7094c8','#e79b54'])
axs[1].set(xlabel='Прослушано при первом событии в окне',ylabel='Средняя доля органических повторов, %',title='Сравнение внутри одних пользователей')
fig.suptitle('Yambda 50M · первые рекомендательные прослушивания в окне',fontsize=14);fig.savefig('iteration_02.png',dpi=160)
print(json.dumps(result,ensure_ascii=False,indent=2),flush=True)
