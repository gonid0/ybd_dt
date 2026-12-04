import duckdb, json
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
c=duckdb.connect()
c.execute("SET threads=4")
c.execute("CREATE VIEW events AS SELECT * FROM 'yambda_50m_flat.parquet'")
def query(q):
 return c.execute(q).df()
print('Aggregating events...', flush=True)
events=query('SELECT event_type, is_organic, count(*) n, count(played_ratio_pct) ratio_present, count(track_length_seconds) length_present FROM events GROUP BY 1,2 ORDER BY 1,2')
quality=query('''SELECT count(*) n, count(distinct uid) users, count(distinct item_id) items, count(*)-count(uid) null_uid, count(*)-count(item_id) null_item, count(*)-count(timestamp) null_time, count(*)-count(is_organic) null_organic, count(*)-count(event_type) null_type, min(timestamp) min_ts, max(timestamp) max_ts, count(*) FILTER (WHERE is_organic NOT IN (0,1)) bad_organic FROM events''')
listen=query('''SELECT count(*) n, avg(played_ratio_pct) mean_ratio, median(played_ratio_pct) median_ratio, quantile_cont(played_ratio_pct,[0.1,0.25,0.75,0.9,0.99]) ratio_q, count(*) FILTER (WHERE played_ratio_pct>50) over_50, count(*) FILTER (WHERE played_ratio_pct>100) over_100, count(*) FILTER (WHERE played_ratio_pct=0) zero_ratio, median(track_length_seconds) median_length, count(*) FILTER (WHERE track_length_seconds=0) zero_length FROM events WHERE event_type='listen' ''')
completion=query('''SELECT is_organic, count(*) n, avg(played_ratio_pct) mean_ratio, count(*) FILTER(WHERE played_ratio_pct > 50) over_50 FROM events WHERE event_type='listen' GROUP BY 1 ORDER BY 1''')
print('Aggregating users, tracks and time...', flush=True)
users=query('SELECT uid, count(*) n FROM events GROUP BY uid')
items=query('SELECT item_id, count(*) n FROM events GROUP BY item_id')
days=query('SELECT floor(timestamp/260000)::int AS day_index, count(*) n FROM events GROUP BY 1 ORDER BY 1')
# All calculations cover the complete unified events file.
assert events.n.sum()==quality.n.iloc[0]
assert users.n.sum()==quality.n.iloc[0] and items.n.sum()==quality.n.iloc[0]
total=int(quality.n.iloc[0]); ls=int(listen.n.iloc[0]); top=items.n.sort_values(ascending=False)
summary={'quality':quality.to_dict('records')[0], 'events':events.to_dict('records'), 'listen':{k:(v.tolist() if isinstance(v,np.ndarray) else v) for k,v in listen.to_dict('records')[0].items()}, 'completion':completion.to_dict('records'), 'user_quantiles':users.n.quantile([0,.1,.25,.5,.75,.9,.99,1]).to_dict(), 'item_quantiles':items.n.quantile([0,.5,.9,.99,1]).to_dict(), 'top_1pct_item_share':float(top.head(int(np.ceil(len(top)*.01))).sum()/total), 'one_event_items':int((items.n==1).sum())}
with open('eda_metrics.json','w') as f: json.dump(summary,f,ensure_ascii=False,indent=2,default=lambda x: x.item() if isinstance(x,np.generic) else str(x))
plt.rcParams.update({'font.size':10,'figure.facecolor':'white'})
fig,axs=plt.subplots(2,2,figsize=(14,9),layout='constrained')
e=events.groupby('event_type').n.sum().sort_values(); axs[0,0].barh(e.index,e.values/1e6,color='#4f7cc9'); axs[0,0].set(xlabel='Событий, млн',title='Типы событий (логарифмическая шкала)',xscale='log')
axs[0,1].hist(users.n,bins=np.logspace(0,np.log10(users.n.max()+1),45),color='#4f7cc9'); axs[0,1].set(xscale='log',xlabel='Событий на пользователя',ylabel='Пользователей',title='Активность пользователей')
counts=items.n.value_counts().sort_index(); axs[1,0].scatter(counts.index,counts.values,s=5,alpha=.45,color='#4f7cc9'); axs[1,0].set(xscale='log',yscale='log',xlabel='Событий на трек',ylabel='Число треков',title='Распределение популярности треков')
axs[1,1].plot(days.day_index,days.n/1e3,color='#4f7cc9'); axs[1,1].set(xlabel='Интервал timestamp (шаг 260 000)',ylabel='Событий, тыс.',title='События по исходной шкале timestamp')
fig.suptitle('Yambda 50M · flat · все события',fontsize=16); fig.savefig('eda_yambda_50m.png',dpi=150)
print(json.dumps(summary,ensure_ascii=False,indent=2,default=lambda x:x.item() if isinstance(x,np.generic) else str(x)),flush=True)
