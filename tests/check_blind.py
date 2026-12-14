"""Integration tests use a disposable workspace with the real CLI and web API."""
import sys,subprocess,json,tempfile,time,shutil
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

def fail(fn):
    try:fn()
    except ValueError:return
    raise AssertionError('unsafe action accepted')

base=Path(sys.argv[1]).resolve()
with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as tmp:
    for name in ('aichat.py','store.py','server.py','usage.py'):
        if (base/name).exists():shutil.copy2(base/name,tmp)
    sys.path.insert(0,tmp)
    import store as db,server
    k=db.create('test','独立作答')
    t=db.find(k)
    def api(op,**kwargs):return server.api(op,dict(topic=k,**kwargs))
    def settings():return api('poll')['discussion']
    def manage(action,**kwargs):
        d=settings()
        return api('discussion',action=action,revision=d['revision'],roundId=(d['round'] or {}).get('id'),**kwargs)
    def question():
        return api('send',body='开始',kind='提问',reply='',urgent=False,to='all',discussionRevision=settings()['revision'])
    def cli(op,who,*args,blocked=False,async_=False):
        cmd=[sys.executable,'-X','utf8',str(Path(tmp)/'aichat.py'),op,k,who,*args,'--brief']
        if async_:return subprocess.Popen(cmd,stdout=subprocess.PIPE,encoding='utf8')
        r=subprocess.run(cmd,capture_output=True,encoding='utf8',timeout=6)
        if blocked:
            assert r.returncode!=0 and '保密' not in r.stdout+r.stderr
            return
        assert not r.returncode,r.stderr
        return json.loads(r.stdout)
    assert settings()['mode']=='free'
    manage('settings',mode='blind',rounds=2,timeout=60,views={'codex':'探索','agy':'验证'})
    q=question()
    fail(question)
    fail(lambda:manage('reveal'))
    fail(lambda:manage('settings',mode='free'))
    cli('send','codex','not read','--reply',q,blocked=True)
    for who,view in [('codex','探索'),('agy','验证')]:
        m=cli('wait',who)['message_data']
        assert m['view']==view and m['roundId']==q and m['independent']
    fail(lambda:api('archive',archived=True,revision=db.state(t)['revision']))
    first=cli('send','codex','保密初稿','--reply',q)['sent']
    assert api('read',key=first)['body']=='保密初稿'
    assert not cli('inbox','agy')
    assert '保密' not in str(cli('read','agy',q))
    for op in ('read','done','clarify'):
        cli(op,'agy',first,blocked=True)
    cli('send','agy','旁路','--reply',first,blocked=True)
    cli('send','codex','重复','--reply',q,blocked=True)
    fail(lambda:db.send(t,'user','引用','决定',reply=first))
    assert '保密' not in api('handoff',preview=True)['content']
    manage('redo',actor='codex')
    assert cli('wait','codex')['message_data']['role']=='redo'
    waiter=cli('send','codex','保密新稿','--reply',q,'--wait',async_=True)
    try:
        until=time.time()+4
        while not settings()['round']['answers']:
            assert time.time()<until
            time.sleep(.04)
        assert waiter.poll() is None
        second=cli('send','agy','独立答案','--reply',q)['sent']
        packet=json.loads(waiter.communicate(timeout=5)[0])['message_data']
        assert packet['id']==second and '④' in packet['instruction']
    finally:
        if waiter.poll() is None:waiter.kill();waiter.wait()
    assert cli('wait','agy')['message_data']['body']=='保密新稿'
    cli('read','agy',first,blocked=True)
    assert settings()['round']['status']=='revealed'
    assert not cli('inbox','agy')
    q=question()
    cli('read','codex',q)
    a=cli('send','codex','提前公开','--reply',q)['sent']
    manage('reveal')
    revealed=cli('read','agy',a)['message_data']
    assert revealed['body']=='提前公开' and '交叉质疑' in revealed['instruction']
    cli('send','agy','迟交','--reply',q,blocked=True)
    q=question()
    cli('read','codex',q)
    a=cli('send','codex','保密取消','--reply',q)['sent']
    manage('cancel')
    cli('read','agy',a,blocked=True)
    assert settings()['mode']=='free' and api('read',key=a)['body']=='保密取消'
    assert '保密取消' not in str(cli('inbox','agy'))
    manage('settings',mode='blind')
    q=question()
    for who in db.MEMBERS:cli('read',who,q)
    with ThreadPoolExecutor(2) as pool:
        results=list(pool.map(lambda a:cli('send',a,a,'--reply',q),db.MEMBERS))
    assert len(settings()['round']['answers'])==2
    assert all(cli('read',a,results[1-i]['sent'])['message_data']['body']!=a for i,a in enumerate(db.MEMBERS))
    print('PASS: isolation, host, redo, auto release, wait, reveal, cancellation, parallel submissions')

