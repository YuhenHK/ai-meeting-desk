"""Run with project directory and optionally a pre-upgrade source directory."""
import json, shutil, subprocess, sys, tempfile, time
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

root=Path(sys.argv[1]).resolve()
old=Path(sys.argv[2]).resolve() if len(sys.argv)>2 else root
sys.path.insert(0,str(root))
import store as db,server

def reject(fn):
    try:fn()
    except ValueError:return
    raise AssertionError('应拒绝该操作')

with tempfile.TemporaryDirectory() as td:
    base=Path(td)
    db.ROOT=base/'.aichat'
    db.WORKSPACE_ROOT=base
    def install(source):
        for name in ('store.py','aichat.py'):
            shutil.copyfile(source/name,base/name)
    k=db.create('验收','新旧通信')
    t=db.find(k)
    def cmd(op,actor,*args):
        return [sys.executable,'-B','-X','utf8',str(base/'aichat.py'),op,k,actor,*args]
    def run(*args,body=None,fail=False):
        p=subprocess.run(cmd(*args),input=body,encoding='utf8',capture_output=True,timeout=6)
        if fail:
            assert p.returncode!=0
            return
        assert not p.returncode,p.stderr
        return json.loads(p.stdout)
    for i,(reader,writer) in enumerate(((old,root),(root,old))):
        install(reader)
        proc=subprocess.Popen(cmd('wait','agy'),stdout=subprocess.PIPE,encoding='utf8')
        try:
            for _ in range(150):
                if (t/'waiting/agy.json').exists():break
                time.sleep(.02)
            else:raise AssertionError('未进入等待')
            install(writer)
            mid=run('send','codex',f'跨版本{i}')['sent']
            packet=json.loads(proc.communicate(timeout=5)[0])
            assert packet['message_data']['id']==mid
        finally:
            if proc.poll() is None:proc.kill();proc.wait()
    install(root)
    print('bidirectional continuity OK')
    import usage,os
    os.environ.pop('ANTIGRAVITY_CONVERSATION_ID',None)
    original='00000000-0000-0000-0000-000000000001'
    db.save(t/'agy-session.json',dict(conv=original))
    usage.find_latest_agy_conv=lambda max_age:'00000000-0000-0000-0000-000000000002'
    usage.bind_agy(t)
    assert db.load(t/'agy-session.json')['conv']==original
    text='引号 "$" & | 中文\n'*6500
    d=t/'drafts/codex'
    d.mkdir(parents=True)
    f=d/'draft.md'
    f.write_text(text,encoding='utf8')
    db.send(t,'user','请确认')
    db.send(t,'agy','新消息')
    def race(_):
        return subprocess.run(cmd('send','codex','--file'),capture_output=True,encoding='utf8',timeout=6)
    with ThreadPoolExecutor(2) as pool:
        pair=list(pool.map(race,range(2)))
    ok=[json.loads(p.stdout) for p in pair if p.returncode==0]
    if len(ok)!=1:print([(p.stdout,p.stderr) for p in pair])
    assert len(ok)==1 and ok[0]['unread']==dict(user=1,peer=1)
    assert not f.exists() and len(list((d/'archive').glob('*.md')))==1
    assert db.read(t,ok[0]['sent'])['body']==text
    run('send','codex','--file','../agy/draft.md',fail=True)
    f.write_text('  ',encoding='utf8')
    run('send','codex','--file',fail=True)
    assert f.exists()
    mid=run('send','agy','--stdin',body=text)['sent']
    assert db.read(t,mid)['body']==text
    run('read','codex',mid)
    for op in ('clarify','done'):
        assert run(op,'codex',mid)['unread']==dict(user=1,peer=1)
    sid=run('stage','codex','--stdin',body='分歧与证据')['sent']
    reject(lambda:db.submit_stage(t,'agy','抢写'))
    reject(lambda:db.review_stage(t,'stale',True))
    assert db.review_stage(t,sid,True)['confirmed']['id']==sid
    print('large message, race, scope, unread, stage OK')
    target=base/'target'
    target.mkdir()
    db.set_target_dir(t,str(target))
    db.send(t,'user','正式要求','决定')
    req=dict(topic=k,decisionVersion=db.decision_version(db.history(t)))
    def preview():return server.api('syncPreview',req)
    def commit(v,force=False):return server.api('sync',dict(req,token=v['token'],overwrite=force))
    v=preview()
    dest=Path(v['path'])
    assert not dest.exists() and not v['conflict']
    commit(v)
    v=preview()
    assert not v['conflict']
    data=b'\xef\xbb\xbf# custom\r\n'+dest.read_bytes().replace('正式要求'.encode(),b'manual')+b'\n# end\n'
    dest.write_bytes(data)
    reject(lambda:commit(v,True))
    v=preview()
    assert v['conflict']
    reject(lambda:commit(v))
    result=commit(v,True)
    assert Path(result['backup']).read_bytes()==data
    assert dest.read_bytes()==data.replace(v['before'].encode(),v['after'].encode())
    dest.write_bytes(data.replace(b':end -->',b':broken -->'))
    reject(preview)
    print('preview, manual edits, stale token, exact backup and malformed markers OK')



