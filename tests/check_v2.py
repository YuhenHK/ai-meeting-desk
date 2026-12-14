from pathlib import Path
import json,sys,time,subprocess,tempfile,shutil,threading
from concurrent.futures import ThreadPoolExecutor
base=Path(sys.argv[1]).resolve()
with tempfile.TemporaryDirectory() as td:
    home=Path(td)
    for f in base.glob('*.py'):shutil.copy2(f,home)
    sys.path.insert(0,td)
    import store as db,server,aichat
    k=db.create('test','V2')
    t=db.find(k)
    def api(op,**kw):return server.api(op,dict(topic=k,**kw))
    def start(mode='free',wait='continuous'):
        d=db.discussion(t)
        return api('discussion',action='meeting',revision=d['revision'],stateRevision=db.state(t)['revision'],
                   waitMode=wait,mode=mode,body='会议问题',rounds=1,stopAtLimit=True,monitor=False,previousMonitor=False)['meeting']
    def control(action):
        m=db.meeting(db.discussion(t))
        return api('meetingControl',action=action,meetingId=m['id'],revision=m['revision'])
    def blocked(f):
        try:f()
        except ValueError:return
        raise AssertionError('expected block')
    procs=[]
    def spawn(op,who,*args):
        p=subprocess.Popen([sys.executable,'-X','utf8',str(home/'aichat.py'),op,k,who,*args,'--brief'],stdout=subprocess.PIPE,encoding='utf8')
        procs.append(p)
        return p
    def output(p):
        s=p.communicate(timeout=4)[0]
        assert p.returncode==0,s
        return json.loads(s)
    def waitfor(f):
        deadline=time.time()+5
        while not f():
            assert time.time()<deadline
            time.sleep(.03)
    try:
        db.send(t,'agy','旧消息')
        assert api('poll')['meeting']['status']=='idle'
        m=start('blind')
        q=m['id']
        for a in db.MEMBERS:
            row=output(spawn('join',a))
            assert row['message_data']['id']==q and row['protocol']['exit_allowed']==False
        assert output(spawn('send','codex','不应提交','--no-wait'))['sent']==False
        p1=spawn('send','codex','甲','--reply',q)
        waitfor(lambda:'codex' in api('poll')['waiting'])
        assert not aichat.incoming(t,'agy')
        p2=spawn('send','agy','乙','--reply',q)
        waitfor(lambda:api('poll')['meeting']['awaitingHost'])
        assert not aichat.incoming(t,'codex') and not aichat.incoming(t,'agy')
        blocked(lambda:db.send(t,'codex','插队'))
        def switch(mode):
            prev=api('poll')['meeting']
            req=dict(action='setWaitMode',meetingId=prev['id'],revision=prev['revision'])
            cur=api('meetingControl',waitMode=mode,**req)
            assert cur['id']==prev['id'] and cur['status']==prev['status']
            assert cur['awaitingHost']==prev['awaitingHost'] and cur['waitMode']==mode
            blocked(lambda:api('meetingControl',waitMode='short',**req))
            until=cur['waitChangedAt']+db.WAIT_SECONDS[mode] if db.WAIT_SECONDS[mode] else None
            def adopted():
                ww=api('poll')['waiting']
                return all(a in ww and ww[a]['until']==until for a in db.MEMBERS)
            waitfor(adopted)
            for a,proc in zip(db.MEMBERS,(p1,p2)):
                info=db.load(t/'waiting'/(a+'.json'))
                assert info['pid']==proc.pid and proc.poll() is None
            assert api('poll')['completedRounds']==1
        waitfor(lambda:len(api('poll')['waiting'])==2)
        switch('long')
        switch('short')
        control('pause')
        switch('continuous')
        switch('short')
        switch('continuous')
        assert not (t/'timeouts.json').exists()
        assert p1.poll() is None and p2.poll() is None
        control('resume')
        control('continue')
        for p in (p1,p2):assert output(p)['message_data']['kind']=='会议通知'
        control('pause')
        listener=spawn('join','codex')
        waitfor(lambda:'codex' in api('poll')['waiting'])
        uid=db.send(t,'user','请转向')
        time.sleep(.3)
        assert listener.poll() is None
        control('resume')
        assert output(listener)['message_data']['id']==uid
        output(spawn('clarify','codex',uid,'--need','缺原文','--why','核对'))
        c=api('poll')['clarifications'][0]
        assert c['need']=='缺原文'
        ans=dict(actor='codex',id=uid,requestId=c['requestId'],action='path',body='docs/a',expected='pending')
        api('respondRequest',**ans)
        blocked(lambda:api('respondRequest',**ans))
        assert api('poll')['clarifications'][0]['status']=='answered'
        assert 'docs/a' in output(spawn('join','codex'))['message_data']['body']
        output(spawn('done','codex',uid))
        assert not api('poll')['clarifications']
        listener=spawn('wait','codex')
        waitfor(lambda:'codex' in api('poll')['waiting'])
        control('end')
        assert output(listener)['status']=='MEETING_ENDED'
        blocked(lambda:db.send(t,'codex','已结束'))
        for mode,seconds in [('short',180),('long',600)]:
            session=start(wait=mode)
            assert session['id']!=q
            assert output(spawn('join','agy'))['message_data']['id']==session['id']
            p=spawn('join','agy')
            waitfor(lambda:'agy' in api('poll')['waiting'])
            w=api('poll')['waiting']['agy']
            assert w['until']-w['since']==seconds
            api('meetingControl',action='setWaitMode',meetingId=session['id'],revision=session['revision'],waitMode='continuous')
            waitfor(lambda:api('poll')['waiting']['agy']['until'] is None)
            assert p.poll() is None
            control('end')
            assert output(p)['status']=='MEETING_ENDED'
        print('V2 real CLI continuity, blind gate, controls, structured requests and three modes OK')
    finally:
        for p in procs:
            if p.poll() is None:p.kill();p.wait()

