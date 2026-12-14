import json,subprocess,sys,time,tempfile,shutil
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
root=Path(sys.argv[1])
with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as tmp:
    for name in ('store.py','aichat.py'):
        shutil.copy2(root/name,tmp)
    sys.path.insert(0,tmp)
    import store as db
    key=db.create('验收','议题甲')
    t=db.find(key)
    def cli(*args):
        return subprocess.Popen([sys.executable,'-X','utf8',str(Path(tmp)/'aichat.py'),args[0],key,*args[1:]],stdout=subprocess.PIPE,encoding='utf8')
    def result(p):
        try: text=p.communicate(timeout=5)[0]
        except subprocess.TimeoutExpired:
            p.kill();p.wait();raise
        assert p.returncode==0
        return json.loads(text)
    def run(*args):return result(cli(*args))
    for op in ('插话','暂停'):
        pair=[cli('wait',a) for a in ('codex','agy')]
        time.sleep(.6)
        start=time.monotonic()
        if op=='插话':db.send(t,'user','请重读要求','指令')
        else:db.pause(t,True,'暂停测试')
        for p in pair:assert result(p)['status']==('RECEIVED' if op=='插话' else 'PAUSED')
        ms=round((time.monotonic()-start)*1000)
        print(op,ms,'ms')
        assert ms<1000
    db.pause(t,False,'')
    for i in range(10):
        for a,b in [('codex','agy'),('agy','codex')]:
            msg=f'第{i+1}轮 {a}'+('完整信息'*400 if not i else '')
            mid=run('send',a,msg)['sent']
            assert run('wait',b)['message_data']['body']==msg
    assert db.reminder(db.history(t))
    assert run('inbox','agy')==[]
    assert run('inbox','codex')==[]
    with ThreadPoolExecutor(4) as pool:
        sent=list(pool.map(lambda i:run('send','agy',str(i))['sent'],range(12)))
    assert len(set(sent))==len(run('inbox','codex'))==12
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(lambda k:run('read','codex',k),sent))
    assert run('inbox','codex')==[]
    run('done','codex',sent[0])
    run('read','codex',sent[0])
    assert db.reads(t,'codex')[sent[0]][0]==4
    assert not db.history(db.find(db.create('验收','议题乙')))
    print('10 CLI round trips + concurrency + isolation OK')
