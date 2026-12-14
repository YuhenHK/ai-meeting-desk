"""Regression checks for automatic waits and the standalone monitor."""
from pathlib import Path
import sys, tempfile, time, subprocess, shutil, json, threading, queue
from unittest.mock import patch
from playwright.sync_api import sync_playwright

base=Path(sys.argv[1]).resolve()
sys.path.insert(0,str(base))
import store as db, usage
with tempfile.TemporaryDirectory() as td:
    tmp=Path(td)
    for name in ('aichat.py','store.py'):shutil.copyfile(base/name,tmp/name)
    db.ROOT=tmp/'.aichat'
    k=db.create('临时','开关')
    t=db.find(k)
    def toggle(on):
        db.manage(t,dict(action='settings',revision=db.discussion(t)['revision'],autoWait=on,timeout=180))
    cmd=[sys.executable,'-X','utf8','aichat.py','send',k,'codex','末轮','--brief']
    toggle(True)
    assert json.loads(subprocess.check_output(cmd+['--no-wait'],cwd=tmp,timeout=4))['sent']
    for manual in (False,True):
        toggle(True)
        p=subprocess.Popen(cmd+(['--wait'] if manual else []),cwd=tmp,stdout=subprocess.PIPE)
        try:
            path=t/'waiting/codex.json'
            deadline=time.monotonic()+4
            while not path.exists():
                assert time.monotonic()<deadline
                time.sleep(.02)
            toggle(False)
            if manual:
                time.sleep(.3)
                assert p.poll() is None
                db.send(t,'user','触发手动等待')
                assert json.loads(p.communicate(timeout=2)[0])['message_data']['body']=='触发手动等待'
            else:
                result=json.loads(p.communicate(timeout=2)[0])
                assert result['status']=='AUTO_WAIT_OFF' and db.read(t,result['sent'])['body']=='末轮'
            assert not path.exists() and not (t/'timeouts.json').exists()
        finally:
            if p.poll() is None:p.kill();p.wait()
    print('last turn, cancel automatic wait, preserve manual wait OK')

with sync_playwright() as pw:
    browser=pw.chromium.launch(channel='msedge',headless=True)
    page=browser.new_page()
    urls=queue.Queue()
    def launch(args,**kwargs):urls.put(args[1].split('=',1)[1])
    fake=dict(at=time.time(),codex=usage.blank('测试'),agy=usage.blank('测试'))
    with patch.object(usage,'IDLE_SECONDS',1.5),patch.object(usage,'HEARTBEAT_SECONDS',.1),\
         patch.object(usage,'snapshot_standalone',return_value=fake) as sample,\
         patch.object(usage.subprocess,'Popen',side_effect=launch),\
         patch.object(usage.webbrowser,'open',side_effect=urls.put):
        srv=threading.Thread(target=usage.serve_standalone,daemon=True)
        srv.start()
        page.goto(urls.get(timeout=3))
        page.wait_for_function("() => channel?.readyState===1 && document.querySelector('#at').textContent.includes('更新于')",timeout=5000)
        page.wait_for_timeout(3400)
        assert srv.is_alive() and sample.call_count==1
        page.click('#btn')
        page.wait_for_function("() => !document.querySelector('#btn').disabled",timeout=3000)
        assert sample.call_count==2 and '更新于' in page.inner_text('#at')
        page.close()
        srv.join(timeout=5)
        assert not srv.is_alive()
        print('Edge idle, manual refresh, no extra quota reads, service exit OK')
    browser.close()

