"""Archive, ADR and saved preset checks. Use synthetic topics only."""
from pathlib import Path
import sys,tempfile
sys.path.insert(0,str(Path(sys.argv[1]).resolve()))
import store as db,server,usage

def blocked(fn):
    try:fn()
    except ValueError:return
    raise AssertionError('expected rejection')

with tempfile.TemporaryDirectory() as root:
    db.WORKSPACE_ROOT=Path(root)
    db.ROOT=Path(root)/'.aichat'
    key=db.create('测试','旧数据')
    t=db.find(key)
    def api(op,**args):return server.api(op,dict(topic=key,**args))
    assert not api('poll')['state']['archived']
    m=db.send(t,'user','旧方案','决定')
    db.send(t,'user','新方案','纠正',reply=m)
    db.send(t,'user','指令一','指令')
    adr=dict(background='背景段',options='路径甲',rationale='测试证据',rejected='成本',risks='风险段',revisit='复核节点')
    v=api('poll')['decisionVersion']
    assert 'ADR' not in api('handoff',preview=True)['content']
    args=dict(adr=adr,decisionVersion=v)
    res=api('handoff',preview=True,**args)
    assert all(x in res['content'] for x in adr.values()) and '旧方案' not in res['content']
    assert '新方案' in api('handoff',**args)
    blocked(lambda:api('handoff',preview=True,adr={'fake':True}))
    api('target',targetDir=root)
    prev=api('syncPreview',**args)
    blocked(lambda:api('sync',token=prev['token'],decisionVersion=v,adr={}))
    api('sync',token=prev['token'],**args)
    assert prev['after'] in Path(prev['path']).read_text(encoding='utf8')
    usage.set_monitor(t,True)
    db.save(t/'usage_latest.json',dict(at=123,codex=dict(delta=dict(total=99))))
    state=api('archive',archived=True,revision=0)
    assert not usage.monitor_state(t)['enabled']
    info=state['archiveInfo']
    assert info['activeCount']==2 and info['decisionCount']==1
    assert info['usage']['codex']['delta']['total']==99
    assert api('list')[0]['archived'] and state['paused']
    for f in [lambda:db.send(t,'user','x'),lambda:db.send(t,'agy','x'),lambda:db.pause(t,False,''),
              lambda:usage.set_monitor(t,True),lambda:api('archive',archived=False,revision=0),
              lambda:api('discussion',action='settings',revision=0)]:
        blocked(f)
    assert api('handoff',preview=True)['paused']
    restored=api('archive',archived=False,revision=1)
    assert restored['paused'] and not restored['archived']
    db.pause(t,False,'')
    db.send(t,'codex','恢复')
    print('ADR, archive, monitor, restore, stale revisions OK')

