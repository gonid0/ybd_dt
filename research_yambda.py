import json, os, time
from pathlib import Path
import duckdb
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

c=duckdb.connect()
c.execute("SET threads=4")
c.execute("SET memory_limit='3GB'")
c.execute("SET preserve_insertion_order=false")
c.execute("CREATE VIEW e AS SELECT * FROM 'yambda_50m_flat.parquet'")
def frame(query): return c.execute(query).df()
def rows(query): return frame(query).to_dict('records')
def step(s): print(s, flush=True)

step('Checking data and mappings')
info=rows('''SELECT count(*) n, count(DISTINCT uid) users, count(DISTINCT item_id) items, min(timestamp) tmin, max(timestamp) tmax, count(*) FILTER (WHERE timestamp%5<>0) bad_tick FROM e''')[0]
assert info['n']==47790449 and info['bad_tick']==0
mapping={}
for name,col in [('artist','artist_id'),('album','album_id')]:
 f=f'{name}_item_mapping.parquet'
 mapping[name]=rows(f'''WITH items AS (SELECT DISTINCT item_id FROM e), m AS (SELECT DISTINCT item_id,{col} FROM '{f}'), matched AS (SELECT items.item_id,m.{col} FROM items LEFT JOIN m USING(item_id)) SELECT count(DISTINCT matched.item_id) items, count(DISTINCT matched.item_id) FILTER(WHERE {col} IS NOT NULL) matched_items, count(DISTINCT {col}) distinct_entities, count({col}) links FROM matched''')[0]
step('Analyzing reversals')
c.execute('''CREATE TEMP TABLE feedback AS SELECT uid,item_id,timestamp,event_type, count(*) OVER (PARTITION BY uid,item_id,timestamp) AS time_ties FROM e WHERE event_type IN ('like','unlike','dislike','undislike')''')
c.execute('''CREATE TEMP TABLE transitions AS SELECT *, lead(event_type) OVER w next_type, lead(timestamp) OVER w next_time, lead(time_ties) OVER w next_ties FROM feedback WINDOW w AS (PARTITION BY uid,item_id ORDER BY timestamp, event_type)''')
reversals=rows('''SELECT event_type, count(*) total, count(DISTINCT uid) users, count(*) FILTER (WHERE time_ties>1) tied_starts,
count(*) FILTER (WHERE timestamp <= 25999700 AND time_ties=1) eligible,
count(*) FILTER (WHERE timestamp <= 25999700 AND time_ties=1 AND next_ties=1 AND ((event_type='dislike' AND next_type='undislike') OR (event_type='unlike' AND next_type='like') OR (event_type='like' AND next_type='unlike') OR (event_type='undislike' AND next_type='dislike')) AND next_time>timestamp AND next_time-timestamp <= 5) n5,
count(*) FILTER (WHERE timestamp <= 25999700 AND time_ties=1 AND next_ties=1 AND ((event_type='dislike' AND next_type='undislike') OR (event_type='unlike' AND next_type='like') OR (event_type='like' AND next_type='unlike') OR (event_type='undislike' AND next_type='dislike')) AND next_time>timestamp AND next_time-timestamp <= 30) n30,
count(*) FILTER (WHERE timestamp <= 25999700 AND time_ties=1 AND next_ties=1 AND ((event_type='dislike' AND next_type='undislike') OR (event_type='unlike' AND next_type='like') OR (event_type='like' AND next_type='unlike') OR (event_type='undislike' AND next_type='dislike')) AND next_time>timestamp AND next_time-timestamp <= 60) n60,
count(*) FILTER (WHERE timestamp <= 25999700 AND time_ties=1 AND next_ties=1 AND ((event_type='dislike' AND next_type='undislike') OR (event_type='unlike' AND next_type='like') OR (event_type='like' AND next_type='unlike') OR (event_type='undislike' AND next_type='dislike')) AND next_time>timestamp AND next_time-timestamp <= 300) n300,
count(DISTINCT uid) FILTER (WHERE timestamp <= 25999700 AND time_ties=1 AND next_ties=1 AND ((event_type='dislike' AND next_type='undislike') OR (event_type='unlike' AND next_type='like') OR (event_type='like' AND next_type='unlike') OR (event_type='undislike' AND next_type='dislike')) AND next_time>timestamp AND next_time-timestamp <= 60) users60,
count(*) FILTER (WHERE timestamp <= 25999700 AND time_ties=1 AND next_ties=1 AND ((event_type='dislike' AND next_type='undislike') OR (event_type='unlike' AND next_type='like') OR (event_type='like' AND next_type='unlike') OR (event_type='undislike' AND next_type='dislike')) AND next_time>timestamp AND next_time-timestamp <= 300 AND isfinite(next_time)) n_check
FROM transitions GROUP BY 1 ORDER BY 1''')
assert all(r['n5']<=r['n30']<=r['n60']<=r['n300']<=r['eligible'] for r in reversals)
# Ambiguous same-time opposing feedback is summarized separately; sequence within the 5s bucket is unknown.
tie_pairs=rows('''SELECT count(*) ambiguous_key_times, count(DISTINCT uid) users FROM (SELECT uid,item_id,timestamp FROM feedback GROUP BY ALL HAVING count(*)>1 AND ((count(*) FILTER(WHERE event_type='dislike')>0 AND count(*) FILTER(WHERE event_type='undislike')>0) OR (count(*) FILTER(WHERE event_type='unlike')>0 AND count(*) FILTER(WHERE event_type='like')>0)))''')[0]
step('Popularity and listener segments')
c.execute('''CREATE TEMP TABLE item_pop AS WITH p AS (SELECT item_id, count(*) n FROM e WHERE event_type='listen' AND timestamp < 20800000 GROUP BY item_id) SELECT item_id,n,row_number() OVER (ORDER BY n DESC,item_id) rank, count(*) OVER () item_total FROM p''')
c.execute('''CREATE TEMP TABLE user_exp AS SELECT e.uid, count(*) n, count(*) FILTER(WHERE p.rank<=ceil(p.item_total*.01)) head_n, count(*) FILTER(WHERE p.item_id IS NULL) unseen_n, count(*) FILTER(WHERE e.played_ratio_pct>50) good_n, count(*) FILTER(WHERE p.rank<=ceil(p.item_total*.01) AND e.played_ratio_pct>50) head_good, count(*) FILTER(WHERE p.rank>ceil(p.item_total*.01) AND e.played_ratio_pct>50) tail_good, count(*) FILTER(WHERE p.rank>ceil(p.item_total*.01)) tail_n FROM e LEFT JOIN item_pop p ON e.item_id=p.item_id WHERE e.event_type='listen' AND e.is_organic=0 AND e.timestamp>=20800000 GROUP BY 1''')
c.execute('''CREATE TEMP TABLE eligible_users AS SELECT *, head_n*1.0/n head_share, ntile(4) OVER (ORDER BY head_n*1.0/n,uid) quartile FROM user_exp WHERE n>=20''')
segments=rows('''SELECT quartile, count(*) users, sum(n) listens, round(avg(head_share)*100,2) mean_head_share, round(median(head_share)*100,2) median_head_share, round(sum(good_n)*100.0/sum(n),2) completion_event_weighted, round(avg(good_n*100.0/n),2) completion_user_weighted, round(sum(unseen_n)*100.0/sum(n),2) unseen_event_pct, round(avg(n),1) avg_n FROM eligible_users GROUP BY 1 ORDER BY 1''')
popsummary=rows('''SELECT (SELECT count(*) FROM item_pop) train_tracks, (SELECT sum(n) FROM item_pop) train_listens, count(*) users_any, count(*) FILTER(WHERE n>=20) eligible, sum(n) all_test_rec_listens FROM user_exp''')[0]
condition=rows('''SELECT CASE WHEN p.item_id IS NULL THEN 'unseen' WHEN p.rank<=ceil(p.item_total*.01) THEN 'top1pct' ELSE 'other' END popularity, count(*) listens, count(DISTINCT e.uid) users, round(avg((e.played_ratio_pct>50)::int)*100,2) completion_pct FROM e LEFT JOIN item_pop p ON e.item_id=p.item_id WHERE e.event_type='listen' AND e.is_organic=0 AND e.timestamp>=20800000 GROUP BY 1 ORDER BY 1''')
step('Known versus novel tracks and same-time ambiguity')
c.execute("CREATE TEMP TABLE user_history AS SELECT DISTINCT uid,item_id FROM e WHERE event_type='listen' AND timestamp<20800000")
novelty=rows("""SELECT CASE WHEN h.uid IS NULL THEN 'not_seen_before_split' ELSE 'seen_before_split' END kind, count(*) listens, count(DISTINCT e.uid) users, round(avg((played_ratio_pct>50)::int)*100,2) completion_pct FROM e LEFT JOIN user_history h ON e.uid=h.uid AND e.item_id=h.item_id WHERE e.event_type='listen' AND e.is_organic=0 AND e.timestamp>=20800000 GROUP BY 1 ORDER BY 1""")
assert sum(x['listens'] for x in novelty)==popsummary['all_test_rec_listens']
tie_types=rows("""SELECT count(*) FILTER(WHERE dislikes>0 AND undislikes>0) dislike_undislike_groups, count(DISTINCT uid) FILTER(WHERE dislikes>0 AND undislikes>0) dislike_undislike_users, count(*) FILTER(WHERE likes>0 AND unlikes>0) like_unlike_groups, count(DISTINCT uid) FILTER(WHERE likes>0 AND unlikes>0) like_unlike_users FROM (SELECT uid,item_id,timestamp,count(*) FILTER(WHERE event_type='like') likes,count(*) FILTER(WHERE event_type='unlike') unlikes,count(*) FILTER(WHERE event_type='dislike') dislikes,count(*) FILTER(WHERE event_type='undislike') undislikes FROM feedback GROUP BY ALL)""")[0]
# Numeric timestamps are seconds since origin, aligned to 5 seconds (paper sec 3.3).
daily=frame('''SELECT floor(timestamp/86400)::int AS day_index, event_type, count(*) n FROM e WHERE event_type IN ('listen','like','dislike','unlike','undislike') GROUP BY 1,2 ORDER BY 1,2''')
scatter=frame('SELECT uid,n,head_share,good_n*1.0/n completion,unseen_n*1.0/n unseen FROM eligible_users')
assert sum(x['users'] for x in segments)==popsummary['eligible']
assert sum(x['listens'] for x in condition)==popsummary['all_test_rec_listens']
summary={'info':info,'mapping':mapping,'reversals':reversals,'ties':tie_pairs,'popsummary':popsummary,'segments':segments,'condition':condition,'novelty':novelty,'tie_types':tie_types}
Path('research_yambda_metrics.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2,default=lambda x:x.item() if isinstance(x,np.generic) else str(x)))
scatter.to_csv('research_user_segments.csv',index=False)
plt.rcParams.update({'font.size':10})
fig,axs=plt.subplots(2,2,figsize=(15,10),layout='constrained')
axs[0,0].hexbin(scatter.head_share*100,scatter.completion*100,gridsize=30,mincnt=1,cmap='Blues',bins='log'); axs[0,0].set(xlabel='Доля треков из топ-1% в истории, %',ylabel='Прослушивания >50%, %',title='Каждая точка — область с пользователями')
axs[0,1].bar([f'Q{x["quartile"]}' for x in segments],[x['completion_user_weighted'] for x in segments],color='#5180c6'); axs[0,1].set(ylim=(0,100),ylabel='Средняя доля >50% по пользователям',title='Группы по доле популярных треков')
labels={'dislike':'дизлайк → отмена','unlike':'отмена лайка → лайк','like':'лайк → отмена','undislike':'отмена дизлайка → дизлайк'}
rr=[r for r in reversals if r['event_type'] in labels]
axs[1,0].barh([labels[r['event_type']] for r in rr],[r['n60']*100/r['eligible'] for r in rr],color='#ce8a54'); axs[1,0].set(xlabel='Доля исходных действий, %',title='Следующее действие за 5–60 секунд')
listen=daily[daily.event_type=='listen']; axs[1,1].plot(listen.day_index,listen.n/1000,color='#5180c6'); axs[1,1].axvline(20800000/86400,color='#ce8a54',linestyle='--',label='Граница train/test'); axs[1,1].legend(); axs[1,1].set(xlabel='День от начала общей временной шкалы',ylabel='Прослушиваний, тыс.',title='Динамика прослушиваний')
fig.suptitle('Yambda 50M: пользователи, популярность и отмены',fontsize=16);fig.savefig('research_yambda.png',dpi=150)
print(json.dumps(summary,ensure_ascii=False,indent=2,default=lambda x:x.item() if isinstance(x,np.generic) else str(x)),flush=True)
