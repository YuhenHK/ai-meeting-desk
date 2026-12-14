"""Synthetic logs only. No client or quota calls."""
import json,os,sys,tempfile,time
from datetime import datetime,timezone
from pathlib import Path
sys.path.insert(0,str(Path(sys.argv[1]).resolve()))
import server,usage,store as db

with tempfile.TemporaryDirectory() as tmp:
    root=Path(tmp)
    db.ROOT=root/'.aichat'
    cid='12345678-1234-1234-1234-123456789abc'
    os.environ.update(CODEX_HOME=tmp,CODEX_THREAD_ID=cid,ANTIGRAVITY_BRAIN_ROOT=tmp,ANTIGRAVITY_CONVERSATION_ID=cid)
    c=root/'sessions/2026/12/14'/('rollout-test-'+cid+'.jsonl')
    a=root/cid/'.system_generated/logs/transcript.jsonl'
    for p in (c,a):p.parent.mkdir(parents=True)
    def log(at,n):
        stamp=datetime.fromtimestamp(at,timezone.utc).isoformat()
        tk=dict(input_tokens=n*10,cached_input_tokens=n*5,output_tokens=n,reasoning_output_tokens=0,total_tokens=n*11)
        with c.open('a') as f:print(json.dumps(dict(timestamp=stamp,type='event_msg',payload=dict(type='token_count',info=dict(total_token_usage=tk)))),file=f)
        with a.open('a') as f:print(json.dumps(dict(created_at=stamp,type='PLANNER_RESPONSE',input_tokens=5,cache_read_tokens=5,output_tokens=1)),file=f)
    usage.agy=lambda t:dict(usage.blank(''),tokens=usage.agy_tokens(t)[0],windows=[dict(name='5h',remaining=90,reset=1)])
    key=db.create('test','recap')
    t=db.find(key)
    def start():
        return server.api('discussion',dict(topic=key,action='meeting',revision=db.discussion(t)['revision'],stateRevision=0,
            waitMode='long',body='test',monitor=True,previousMonitor=False))['meeting']
    log(time.time()-20,1)
    m=start()
    usage.report(t)
    log(time.time(),2)
    usage.bind(t)
    usage.bind_agy(t)
    for role in db.MEMBERS:usage.register_member(t,role,m['id'])
    usage.fill_baseline(t,usage.monitor_config(t))
    assert all(usage.latest_usage(t)[r]['delta']['total']==11 for r in db.MEMBERS)
    log(time.time(),3)
    server.api('meetingControl',dict(topic=key,action='end',meetingId=m['id'],revision=0))
    new=start()
    usage.report(t)
    log(time.time()+1,4)
    usage.finish_sample(t,next((t/'pending_samples').glob('*.json')))
    assert usage.latest_usage(t)['meetingId']==new['id']
    old=server.api('recap',dict(topic=key,meetingId=m['id']))
    assert not old['pending'] and len(old['meetings'])==2
    for r in db.MEMBERS:assert old['people'][r]['delta']['total']==22,old
    print('OK first turn, final cutoff, next meeting isolated')
