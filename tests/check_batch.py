"""Disposable CLI test. Never touch live meetings or account logs."""
import json,sys,subprocess,tempfile,shutil
from pathlib import Path
with tempfile.TemporaryDirectory() as tmp:
    root=Path(tmp)
    for f in ('aichat.py','store.py'):shutil.copyfile(Path(sys.argv[1])/f,root/f)
    sys.path.insert(0,tmp)
    import store as db
    sys.path.append(str(Path(sys.argv[1]).resolve()))
    def start(mode):
        global key,t,mid
        key=db.create('demo',mode)
        t=db.find(key)
        mid=db.manage(t,dict(action='meeting',revision=0,stateRevision=0,mode=mode,waitMode='short',
                             body='question',monitor=False,previousMonitor=False))['meeting']['id']
    def run(op='join',*args,batch=True):
        cmd=[sys.executable,'-X','utf8','aichat.py',op,key,'codex',*args,'--brief','--meeting-id',mid]
        if batch:cmd.append('--batch')
        return json.loads(subprocess.check_output(cmd,cwd=tmp,timeout=4,encoding='utf8'))
    start('free')
    assert 'remaining' not in run(batch=False)
    db.mark(t,'agy',mid,2)
    db.send(t,'agy','obsolete')
    from unittest.mock import patch
    with patch.object(db.time,'time_ns',return_value=db.time.time_ns()):
        ids=[db.send(t,'user',str(i)) for i in range(4)]
    assert len({k.split('-')[0] for k in ids})==4 and ids==sorted(ids)
    p=run()
    assert [x['id'] for x in p['messages']]==ids[:3]
    assert p['remaining']==dict(user=1,peer=0) and p['protocol']['next']=='read_more'
    assert ids[-1] not in db.reads(t,'codex')
    assert run('send','blocked','--no-wait')['sent'] is False
    assert run('wait')['message_data']['id']==ids[-1]
    db.mark(t,'agy',ids[-1],2)
    for i in range(2):db.send(t,'agy','peer'+str(i))
    p=run('send','ok','--reply',ids[-1])
    assert p['sent'] and [x['body'] for x in p['messages']]==['peer0','peer1']
    db.send(t,'user','x'*4001)
    db.send(t,'user','next')
    old=db.send(t,'user','old','决定')
    db.send(t,'user','new','纠正',reply=old)
    assert len(run()['message_data']['body'])==4001
    assert run()['message_data']['body']=='next'
    assert run()['message_data']['supersedes']==old
    assert run('send','ok','--no-wait')['sent']
    start('blind')
    db.mark(t,'agy',mid,2)
    a=db.send(t,'agy','secret',reply=mid)
    p=run()
    assert p['message_data']['independent'] and p['remaining']['peer']==0
    assert a not in db.reads(t,'codex')
    p=run('send','independent','--reply',mid)
    assert p['message_data']['id']==a and p['message_data']['instruction']
    print('Batch CLI OK')
