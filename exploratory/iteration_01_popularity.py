"""Гипотеза: склонность к популярным трекам сохраняется в другом периоде."""
import json
import numpy as np
import pandas as pd
import duckdb
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

c=duckdb.connect()
c.execute("SET threads=4")
c.execute("SET memory_limit='3GB'")
c.execute("SET preserve_insertion_order=false")
c.execute("CREATE VIEW events AS SELECT * FROM 'yambda_50m_flat.parquet'")
# Последовательные периоды: каталог 0–60%, сегментация 60–80%, проверка 80–100%.
c.execute('''CREATE TEMP TABLE popularity AS
WITH counts AS (SELECT item_id,count(*) n FROM events WHERE event_type='listen' AND timestamp<15600000 GROUP BY 1)
SELECT item_id,n,row_number() OVER (ORDER BY n DESC,item_id) rank,count(*) OVER () total FROM counts''')
print('Ранжированы треки:',c.execute('SELECT count(*) FROM popularity').fetchone()[0],flush=True)
c.execute('''CREATE TEMP TABLE user_period AS
SELECT e.uid, CASE WHEN e.timestamp<20800000 THEN 'before' ELSE 'after' END period,
count(*) n, count(*) FILTER (WHERE p.rank<=ceil(p.total*.01)) head1,
count(*) FILTER (WHERE p.rank<=ceil(p.total*.10)) head10,
count(*) FILTER (WHERE p.item_id IS NULL) unseen,
count(*) FILTER (WHERE played_ratio_pct>50) positive,
count(*) FILTER (WHERE played_ratio_pct>=50) positive50
FROM events e LEFT JOIN popularity p USING(item_id)
WHERE event_type='listen' AND is_organic=0 AND timestamp>=15600000
GROUP BY 1,2''')
u=c.execute('''SELECT b.uid,b.n n_before,a.n n_after,
b.head1*1.0/b.n head_before,a.head1*1.0/a.n head_after,
b.head10*1.0/b.n head10_before,a.head10*1.0/a.n head10_after,
a.positive*1.0/a.n good_after,a.positive50*1.0/a.n good50_after,
a.unseen*1.0/a.n unseen_after
FROM user_period b JOIN user_period a ON a.uid=b.uid
WHERE b.period='before' AND a.period='after' ''').df()
print('Пользователи с событиями в обоих периодах:',len(u),flush=True)
assert not u.uid.duplicated().any()
assert u[['head_before','head_after','good_after']].ge(0).all().all() and u[['head_before','head_after','good_after']].le(1).all().all()
rng=np.random.default_rng(20261130)
def summary(minimum,axis):
 d=u[(u.n_before>=minimum)&(u.n_after>=minimum)].copy()
 # Ранговые квартили получаются одинаковыми по числу, одинаковые значения могут разделяться по uid.
 d=d.sort_values([axis+'_before','uid']).reset_index(drop=True)
 d['group']=np.floor(np.arange(len(d))*4/len(d)).astype(int)+1
 d['future_pct']=d[axis+'_after']*100
 out=[]
 for group,g in d.groupby('group'):
  out.append({'group':int(group),'users':len(g),'median_share_before':round(g[axis+'_before'].median()*100,2),
   'mean_share_before':round(g[axis+'_before'].mean()*100,2),'mean_share_after':round(g[axis+'_after'].mean()*100,2),
   'median_share_after':round(g[axis+'_after'].median()*100,2),'mean_good_after':round(g.good_after.mean()*100,2),
   'mean_good50_after':round(g.good50_after.mean()*100,2),'mean_unseen_after':round(g.unseen_after.mean()*100,2),
   'listens_before':int(g.n_before.sum()),'listens_after':int(g.n_after.sum())})
 low=d[d.group==1]['future_pct'].to_numpy();high=d[d.group==4]['future_pct'].to_numpy()
 # Bootstrap resamples users within each historical segment, not individual events.
 diffs=np.array([rng.choice(high,len(high),replace=True).mean()-rng.choice(low,len(low),replace=True).mean() for _ in range(2000)])
 return d, {'minimum_per_period':minimum,'definition':axis,'users':len(d),'correlation':round(float(d[axis+'_before'].corr(d[axis+'_after'])),4),'groups':out,'q4_minus_q1_future_pp':round(float(high.mean()-low.mean()),2),'bootstrap_95_ci_pp':[round(float(x),2) for x in np.quantile(diffs,[.025,.975])]}
base,main=summary(20,'head')
_,strong=summary(100,'head')
_,top10=summary(20,'head10')
assert sum(g['users'] for g in main['groups'])==len(base)
assert all(g['mean_share_before']>=0 and g['mean_share_after']<=100 for g in main['groups'])
# Переходы считаются среди одной и той же когорты; ранги при равенстве разрешаются по uid.
future_rank=base.sort_values(['head_after','uid']).copy()
future_rank['future_group']=(np.floor(np.arange(len(future_rank))*4/len(future_rank)).astype(int)+1)
transitions=pd.crosstab(future_rank.group,future_rank.future_group)
assert int(transitions.to_numpy().sum())==len(base)
transition_data=transitions.to_numpy().tolist()
source=c.execute('''SELECT uid,is_organic,count(*) n, count(*) FILTER (WHERE played_ratio_pct>50) positive FROM events WHERE event_type='listen' AND timestamp>=20800000 GROUP BY 1,2''').df()
src=source.pivot(index='uid',columns='is_organic',values=['n','positive']).dropna()
src=src[(src[('n',0)]>=20)&(src[('n',1)]>=20)].copy()
src['rec_rate']=src[('positive',0)]/src[('n',0)]*100
src['organic_rate']=src[('positive',1)]/src[('n',1)]*100
source_stats={'users':len(src),'rec_mean_user_pct':round(src.rec_rate.mean(),2),'organic_mean_user_pct':round(src.organic_rate.mean(),2),'mean_user_difference_pp':round((src.rec_rate-src.organic_rate).mean(),2),'median_user_difference_pp':round((src.rec_rate-src.organic_rate).median(),2)}
results={'main':main,'sensitivity_100':strong,'sensitivity_top10':top10,'source_within_user':source_stats,'periods_seconds':[0,15600000,20800000,26000000],'users_any_both_periods':len(u),'group_transition_counts':transition_data}
with open('iteration_01_metrics.json','w') as f: json.dump(results,f,ensure_ascii=False,indent=2)
base.to_csv('iteration_01_users.csv',index=False)
fig,axes=plt.subplots(1,2,figsize=(13,5.4),layout='constrained')
plot=pd.DataFrame(main['groups']); x=np.arange(4); width=.35
axes[0].bar(x-width/2,plot.mean_share_before,width,label='Ранний период',color='#8aa8d1')
axes[0].bar(x+width/2,plot.mean_share_after,width,label='Поздний период',color='#305c9e')
axes[0].set(xticks=x,xticklabels=['Q1','Q2','Q3','Q4'],ylabel='Доля топ-1% треков, %',xlabel='Группы по раннему периоду',ylim=(0,100),title='Сохраняется ли доля популярных треков?'); axes[0].legend()
axes[1].bar(x,plot.mean_good_after,color='#4b79bd');axes[1].set(xticks=x,xticklabels=['Q1','Q2','Q3','Q4'],xlabel='Группы по раннему периоду',ylabel='В среднем на пользователя, %',ylim=(0,100),title='Дослушивание в позднем периоде')
fig.suptitle('Yambda 50M · последовательные временные окна',fontsize=15)
fig.savefig('iteration_01.png',dpi=160)
print(json.dumps(results,ensure_ascii=False,indent=2))
