"""Связаны ли популярность треков и концентрация на своих исполнителях?"""
import json
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
p=pd.read_csv('iteration_01_users.csv')
a=pd.read_csv('iteration_04_users.csv')
d=p.merge(a,on='uid',validate='one_to_one',suffixes=('_popular','_artist'))
x=d['head_before'].to_numpy();y=d['before_share'].to_numpy()
assert len(d)==4822 and np.isfinite(x).all() and np.isfinite(y).all()
rng=np.random.default_rng(20261130)
boot=[]
for i in range(2000):
 idx=rng.integers(0,len(d),len(d));boot.append(np.corrcoef(x[idx],y[idx])[0,1])
result={'users':len(d),'pearson':float(np.corrcoef(x,y)[0,1]),'later_windows_pearson':float(d['head_after'].corr(d['after_share'])),'top10_before_pearson':float(d['head10_before'].corr(d['before_share'])),'spearman':float(d['head_before'].rank().corr(d['before_share'].rank())),'bootstrap_95':[float(z) for z in np.quantile(boot,[.025,.975])], 'mean_artist_share_by_pop_group':(d.groupby('group_popular')['before_share'].agg(['count','mean']).reset_index().to_dict('records'))}
with open('iteration_05_metrics.json','w') as f: json.dump(result,f,indent=2,ensure_ascii=False)
fig,ax=plt.subplots(figsize=(8,6),layout='constrained');h=ax.hexbin(x*100,y*100,gridsize=32,mincnt=1,bins='log',cmap='Blues');fig.colorbar(h,ax=ax,label='Пользователей в области (логарифмическая шкала)');ax.set(xlabel='Доля глобального топ-1% треков, %',ylabel='Доля персонального топ-5 исполнителей, %',title='Популярность треков и концентрация на артистах');fig.savefig('iteration_05.png',dpi=150)
print(json.dumps(result,ensure_ascii=False,indent=2))
