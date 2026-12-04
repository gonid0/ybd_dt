import duckdb, json, pathlib, tempfile
p=pathlib.Path('experiments/04_switching'); tmp=tempfile.TemporaryDirectory(prefix='yambda_switching_'); c=duckdb.connect(str(pathlib.Path(tmp.name)/'work.duckdb'))
c.execute("SET threads=2; SET memory_limit='1GB'"); c.execute('SET temp_directory=?', [str(pathlib.Path(tmp.name)/'spill')])
c.execute("""create or replace table buckets as select uid,timestamp,count(*) n, case when count(is_organic)=count(*) and min(is_organic)=max(is_organic) and min(is_organic) in (0,1) then min(is_organic) end src from 'yambda_50m_flat.parquet' where event_type='listen' and hash(uid)%10=0 group by uid,timestamp""")
results={}
results['sample']=dict(zip(['users','buckets','events','mixed_or_unknown'],c.execute('select count(distinct uid),count(*),sum(n),count(*) filter(where src is null) from buckets').fetchone()))
for gap in [900,1800,3600]:
 c.execute(f'''create or replace table sess as with a as (select *, lag(timestamp) over(partition by uid order by timestamp) prev from buckets), b as (select *,sum(case when prev is null or timestamp-prev>{gap} then 1 else 0 end) over(partition by uid order by timestamp rows unbounded preceding) sid from a) select * from b''')
 for mode in ['all','single']:
  eligibility='src is not null' if mode=='all' else 'src is not null and n=1'
  c.execute(f'''create or replace table positions as select *,case when {eligibility} then src end s from sess''')
  # Permute eligible labels among eligible positions; fixed positions and edge mask remain unchanged.
  c.execute('''create or replace table stats as select uid,sid,count(s) m,count(*) filter(where s=0) n0,count(*) filter(where s=1) n1 from positions group by uid,sid''')
  q='''with a as (select *,lead(s) over(partition by uid,sid order by timestamp) nxt from positions), e as (select a.*,b.m,b.n0,b.n1 from a join stats b using(uid,sid) where s is not null and nxt is not null), agg as (select s,nxt,count(*) observed from e group by s,nxt), ex as (select sum(n0*(n0-1.0)/(m*(m-1))) e00,sum(n0*n1*1.0/(m*(m-1))) e01,sum(n1*n0*1.0/(m*(m-1))) e10,sum(n1*(n1-1.0)/(m*(m-1))) e11,count(*) edges from e where m>1) select * from agg order by s,nxt'''
  rows=c.execute(q).fetchall()
  ex=c.execute('''with a as (select *,lead(s) over(partition by uid,sid order by timestamp) nxt from positions), e as (select a.*,b.m,b.n0,b.n1 from a join stats b using(uid,sid) where s is not null and nxt is not null) select sum(n0*(n0-1.0)/(m*(m-1))),sum(n0*n1*1.0/(m*(m-1))),sum(n1*n0*1.0/(m*(m-1))),sum(n1*(n1-1.0)/(m*(m-1))),count(*) from e where m>1''').fetchone()
  results[f'{gap}_{mode}']={'observed':rows,'expected_00_01_10_11':ex[:4],'edges':ex[4]}
  assert sum(x[2] for x in rows)==ex[4] and abs(sum(ex[:4])-ex[4])<0.01
# Exhaustive permutation check with filtered, nonadjacent eligible positions.
import itertools
labels=[0,0,1]; perms=set(itertools.permutations(labels)); edges=[(0,1)]
obs=[sum(x[i]==0 and x[j]==0 for i,j in edges) for x in perms]
assert abs(sum(obs)/len(obs)- (2*1/(3*2)))<1e-12
results['self_check']='Exhaustive permutations of [0,0,1], fixed eligible edge: E(0→0)=1/3; edge counts and expectations sum to N.'
(p/'aggregates.json').write_text(json.dumps(results,ensure_ascii=False,indent=2))
c.close()
tmp.cleanup()
