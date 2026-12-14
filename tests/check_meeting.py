"""Use disposable topics and simulated answers. No real model calls."""
from pathlib import Path
import json,sys,tempfile,threading
from concurrent.futures import ThreadPoolExecutor
from playwright.sync_api import sync_playwright
sys.path.insert(0,str(Path(sys.argv[1]).resolve()))
import server,store as db,usage

def reject(fn):
    try:fn()
    except ValueError:return
    raise AssertionError('operation should have been blocked')

with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
    db.ROOT=Path(tmp)/'.aichat'
    key=db.create('项目','首轮问题')
    t=db.find(key)
    def api(op,**kw):return server.api(op,dict(topic=key,**kw))
    srv=server.make()
    threading.Thread(target=srv.serve_forever,daemon=True).start()
    browser=pw.chromium.launch(channel='msedge',headless=True)
    page=browser.new_page(viewport={'width':1390,'height':860})
    page.set_default_timeout(5000)
    errors=[]
    page.on('pageerror',lambda e:errors.append(str(e)))
    page.goto('http://'+srv.host)
    page.wait_for_selector('.meetGuide')
    page.evaluate('() => {window.cmds=[];copy=s=>{cmds.push(s);return true}}')
    page.click('#openMeeting')
    assert page.input_value('#meetingQuestion')=='首轮问题'
    page.select_option('#meetingMode','blind')
    page.select_option('#meetingPreset','1')
    page.click('#meetingSwap')
    page.select_option('#meetingRounds','1')
    assert page.input_value('#meetingWaitMode')=='continuous'
    page.select_option('#meetingWaitMode','long')
    page.check('#meetingStop')

    page.check('#meetingMonitor')
    for w in (390,1390):
        page.set_viewport_size({'width':w,'height':844})
        assert page.evaluate('() => {const m=document.querySelector("#meeting");return m.scrollWidth<=m.clientWidth+1}')
    page.click('#meetingSubmit')
    page.wait_for_selector('#invite[open]')
    page.click('#inviteCodex')
    page.click('#inviteAgy')
    cmds=page.evaluate('cmds')
    assert all(key+' '+a in c and 'join ' in c and '--reply' in c for a,c in zip(db.MEMBERS,cmds))
    page.click('#invite [data-close]')
    d=db.discussion(t)
    assert d['autoWait'] and d['timeout']==600 and d['stopAtLimit'] and usage.monitor_state(t)['enabled']
    assert '故障' in d['views']['codex']
    assert page.input_value('#liveWaitMode')=='long'
    page.select_option('#liveWaitMode','continuous')
    page.wait_for_function("()=>data.meeting.waitMode==='continuous'&&document.querySelector('#settingsWaitMode').value==='continuous'")
    page.click('#sideTabs button[data-side="monitor"]')
    page.select_option('#settingsWaitMode','short')
    page.wait_for_function("()=>data.meeting.waitMode==='short'&&document.querySelector('#liveWaitMode').value==='short'")
    page.click('#sideTabs button[data-side="collab"]')
    assert db.discussion(t)['timeout']==180 and len(db.ids(t))==1
    d=db.discussion(t)
    q=d['round']['id']
    assert db.read(t,q)['body']=='首轮问题' and len(db.ids(t))==1
    reject(lambda:api('discussion',action='meeting',revision=d['revision'],stateRevision=0,monitor=False,body='重复'))
    for a in db.MEMBERS:db.mark(t,a,q,2)
    old=db.send(t,'codex','重答前','建议',reply=q)
    assert not db.state(t)['paused'] and api('poll')['completedRounds']==0
    api('discussion',action='redo',actor='codex',roundId=q,revision=db.discussion(t)['revision'])
    with ThreadPoolExecutor(2) as pool:
        list(pool.map(lambda a:db.send(t,a,'正式答案','建议',reply=q),db.MEMBERS))
    assert api('poll')['meeting']['awaitingHost'] and api('poll')['completedRounds']==1
    assert db.discussion(t)['round']['status']=='revealed'
    reject(lambda:db.send(t,'agy','超出轮数'))
    page.wait_for_selector('#notice button:has-text("继续讨论")')
    page.click('#notice button:has-text("继续讨论")')
    page.wait_for_function("()=>!data.state.paused&&data.completedRounds===0")
    db.send(t,'codex','一')
    db.send(t,'codex','补充')
    uid=db.send(t,'user','插话')
    assert not db.state(t)['paused'] and not api('poll')['meeting']['awaitingHost']
    reject(lambda:db.send(t,'agy','未读插话'))
    for actor in db.MEMBERS:db.mark(t,actor,uid,2)
    db.send(t,'agy','二')
    assert not api('poll')['meeting']['awaitingHost']
    db.send(t,'codex','收到')
    assert api('poll')['meeting']['awaitingHost']
    page.wait_for_function("()=>data.meeting.awaitingHost")
    page.click('#notice button:has-text("继续讨论")')
    page.wait_for_function("()=>!data.meeting.awaitingHost")
    page.click('#sideTabs button[data-side="monitor"]')
    page.click('#modeSeg button[data-mode="free"]')
    page.wait_for_function("()=>data.discussion.mode==='free'")
    page.select_option('#target','agy')
    page.click('#modeSeg button[data-mode="blind"]')
    page.wait_for_function("()=>document.getElementById('send').textContent.includes('发起独立研判')")
    assert page.input_value('#kind')=='提问' and page.input_value('#target')=='all'
    page.click('#endMeeting')
    page.wait_for_function("()=>data.meeting.status==='ended'")
    assert page.locator('#liveWaitMode').is_hidden() and page.locator('#settingsWaitMode').is_hidden()
    page.click('#sideTabs button[data-side="collab"]')
    page.click('#meetingSummary button:has-text("会议复盘")')
    page.wait_for_selector('#recap .recapCols')
    assert '散会补采中' in page.inner_text('#recapBody')
    page.set_viewport_size({'width':390,'height':844})
    assert page.evaluate('()=>{const el=document.querySelector("#recap");return el.scrollWidth<=el.clientWidth+1}')
    page.click('#recap [data-close]')
    page.set_viewport_size({'width':390,'height':844})
    assert page.evaluate("()=>document.documentElement.scrollWidth<=390 && document.querySelector('#composer').scrollWidth<=document.querySelector('#composer').clientWidth+1")
    page.click('#openMeeting')
    page.select_option('#meetingMode','free')
    page.fill('#meetingQuestion','新一场')
    page.uncheck('#meetingMonitor')
    page.uncheck('#meetingStop')
    page.click('#meetingSubmit')
    page.wait_for_selector('#invite[open]')
    assert not usage.monitor_state(t)['enabled']
    for actor in db.MEMBERS:db.mark(t,actor,api('poll')['meeting']['id'],2)
    db.send(t,'codex','a')
    db.send(t,'agy','b')
    assert not db.state(t)['paused'] and api('poll')['reminder']
    assert not errors,errors
    browser.close()
    srv.shutdown()
    srv.server_close()
    print('meeting UI, prompts, mobile, redo, parallel reveal, round limit, resume, reminder OK')

