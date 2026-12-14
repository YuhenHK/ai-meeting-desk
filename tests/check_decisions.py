"""Use a separate store. No real thread is ever modified."""
from pathlib import Path
import tempfile,sys,threading,subprocess,time,json
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0,str(Path(sys.argv[1]).resolve()))
import aichat,store as db,server

def rejected(fn):
    try:fn()
    except ValueError:return True
    raise AssertionError('expected version or validation error')

with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent) as scratch:
    db.ROOT=Path(scratch)/'.aichat'
    key=db.create('测试','决策交接')
    t=db.find(key)
    def call(op,**kw):return server.api(op,dict(topic=key,**kw))
    def poll():return call('poll')
    def submit(body,reply='',kind='决定',**extra):
        extra.setdefault('decisionVersion',poll()['decisionVersion'])
        return call('send',body=body,reply=reply,kind=kind,to='all',urgent=False,**extra)
    def preview():return call('handoff',preview=True)
    assert not preview()['activeCount']
    assert not (db.ROOT/'handoffs'/(key+'.md')).exists()
    plan=db.send(t,'agy','方案全文'*300,'建议',summary='短摘要')
    rejected(lambda:submit('纠偏',plan,'纠正'))
    chosen=submit('按此执行',plan)
    assert '方案全文'*300 in preview()['content']
    assert not (db.ROOT/'handoffs'/(key+'.md')).exists()
    packet=aichat.compact({'message_data':db.read(t,plan)})
    assert packet['message_data']['body']=='方案全文'*300 and 'summary' not in packet['message_data']
    corrected=submit('改为离线运行',chosen,'纠正')
    assert '方案全文' not in preview()['content'] and '按此执行' not in preview()['content']
    question=db.send(t,'codex','选择格式','待拍板')
    rejected(lambda:submit('忘记关联'))
    submit('只读',mode='independent')
    v=poll()['decisionVersion']
    def race(body):
        try:return submit(body,question,decisionVersion=v)
        except ValueError:return None
    with ThreadPoolExecutor(2) as pool:
        winners=list(filter(None,pool.map(race,['甲','乙'])))
    assert len(winners)==1
    assert not poll()['pending']
    rejected(lambda:call('handoff',preview=True,decisionVersion=v))
    rejected(lambda:submit('丙',question))
    rejected(lambda:submit('丙',question,mode='replace',targetId=corrected))
    new=submit('丙',question,mode='replace',targetId=winners[0])
    additional=submit('丁',question,mode='supplement')
    rows=poll()['rows']
    assert set(next(r for r in rows if r['id']==question)['activeIds'])=={new,additional}
    assert '丙' in preview()['content'] and '丁' in preview()['content']
    assert '甲' not in preview()['content'] and '乙' not in preview()['content']
    assert preview()['activeCount']==4
    assert isinstance(call('handoff'),str)
    db.send(t,'agy','求确认','提问',reply=question)
    assert 'agy' in next(r for r in poll()['rows'] if r['id']==question)['repliedBy']
    db.mark(t,'agy',new,2)
    db.mark(t,'agy',new,5)
    assert poll()['clarifications'][0]['id']==new
    for i in range(51):db.send(t,'codex',str(i))
    assert new in {r['id'] for r in poll()['rows']}
    db.mark(t,'agy',new,4)
    assert len(poll()['rows'])==50
    assert not poll()['clarifications']
    empty=db.find(db.create('测试','超时'))
    old=server.api('poll',dict(topic=empty.name))
    aichat.receive(empty,'agy',.05)
    assert server.api('poll',dict(topic=empty.name,version=old['version']))['timeouts']['agy']>0
    print('decision, race, preview, replies, timeout OK')



