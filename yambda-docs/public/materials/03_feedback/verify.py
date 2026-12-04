import duckdb
c=duckdb.connect()
c.execute("create table e(uid int,item_id int,timestamp int,event_type varchar)")
c.executemany('insert into e values (?,?,?,?)',[(1,1,100,'listen'),(1,1,200,'listen'),(1,1,150,'like'),(1,1,200,'like'),(1,1,800,'like'),(1,1,800,'like'),(1,2,100,'listen'),(1,2,100,'listen'),(1,2,101,'dislike'),(1,3,1500,'listen'),(1,4,2100,'other')])
c.execute("create table l as select row_number() over () id,*,lead(timestamp) over(partition by uid,item_id order by timestamp) nxt,count(*) over(partition by uid,item_id,timestamp) tie_count from e where event_type='listen'")
c.execute("create table r as select row_number() over () rid,* from e where event_type in ('like','dislike')")
c.execute("create table a as select rid,id,r.event_type,r.timestamp-l.timestamp dt from r join l on r.uid=l.uid and r.item_id=l.item_id and r.timestamp>l.timestamp and r.timestamp<=l.timestamp+1800 and (l.nxt is null or r.timestamp<l.nxt) and l.tie_count=1")
actual=c.execute("select l.item_id,l.timestamp,a.event_type,a.dt,count(*) from a join l using(id) where dt<=600 group by all order by 1,2,3,4").fetchall()
expected=[(1,100,'like',50,1),(1,200,'like',600,2)]
assert actual==expected,(actual,expected)
eligible=c.execute("select item_id,timestamp from l where tie_count=1 and timestamp<=(select max(timestamp) from e)-600 order by 1,2").fetchall()
assert eligible==[(1,100),(1,200),(3,1500)],eligible
assert c.execute('select count(*)=count(distinct rid) from a').fetchone()[0]
print('PASS: two listens, same timestamp, exact 600s, repeated reactions, tied listens, last-window boundary')
