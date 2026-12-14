import os,sys,tempfile,threading,time
from pathlib import Path
from playwright.sync_api import sync_playwright

p=Path(sys.argv[1])
sys.path.insert(0,str(p))
import store as db,server

with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as tmp, sync_playwright() as pw:
    db.ROOT=Path(tmp)/'.aichat'
    srv=server.make()
    threading.Thread(target=srv.serve_forever,daemon=True).start()
    b=pw.chromium.launch(channel='msedge',headless=True)
    page=b.new_page(viewport={'width':1390,'height':860})
    errors=[]
    page.on('pageerror',lambda e:errors.append(str(e)))
    page.set_default_timeout(5000)
    page.goto('http://'+srv.host)
    click=lambda sel:page.locator(sel).first.click()
    fill=lambda sel,v:page.locator(sel).fill(v)

    # 1. 创建议题并发送首条消息
    click('#start')
    fill('#projectName','示例项目')
    fill('#topicName','离线录入遇到同步冲突怎么办？')
    click('#newForm .primary')
    page.wait_for_selector('#pause:enabled')
    key=db.catalog()[0]['id']
    t=db.find(key)
    fill('#body','断网时两台设备都改了同一条记录，请分别提出解决方案。')
    click('#send')
    page.wait_for_selector('article')

    # 2. 0 条有效要求时，导出弹窗禁止复制
    click('#export')
    page.wait_for_selector('#handoff[open]')
    assert '有效要求 0 条' in page.inner_text('#handoffMeta')
    assert page.locator('#copy').is_disabled()
    click('#handoff [data-close]')

    # 3. 保留草稿 + 代码块展开 + 普通建议无“纠正”按钮仅“纠偏建议” + 已回复/已处理/待补充/超时状态
    fill('#body','保留我的草稿')
    first_id=db.ids(t)[0]
    sug_id=db.send(t,'codex','建议保留两个版本，让用户在同步时选择。\n```json\n{"offline":true}\n```','建议',reply=first_id)
    pend_id=db.send(t,'agy','冲突时自动合并，还是保留副本？','待拍板')
    page.wait_for_selector('article.pending')
    assert page.input_value('#body')=='保留我的草稿'
    assert 'Codex · 已回复' in page.locator('article').first.inner_text()
    badge=page.locator('article').first.locator('.rcpt',has_text='Codex')
    assert '最近回复' in badge.get_attribute('title')
    assert db.history(t)[0]['repliedAt']['codex']==db.read(t,sug_id)['at']
    assert page.locator(f'article[data-id="{sug_id}"] button:has-text("纠正")').count()==0
    assert page.locator(f'article[data-id="{sug_id}"] button:has-text("纠偏建议")').count()==1
    click('article:nth-child(2) .toggle')
    page.wait_for_selector('pre')
    page.screenshot(path=str(Path(tmp)/'wide.png'))

    # 模拟 agy 对 sug_id 发起 clarify（待补充），检查顶部与右侧提醒
    db.mark(t,'agy',sug_id,2)
    db.mark(t,'agy',sug_id,5)
    page.wait_for_function("() => document.getElementById('signal').textContent.includes('待补充 1')")
    assert page.locator('#clarifyBox').is_visible()
    assert '反重力 · 待补充' in page.locator(f'article[data-id="{sug_id}"]').inner_text()
    # agy 处理完后不再提醒，且记录 codex 超时
    db.mark(t,'agy',sug_id,4)
    db.save(t/'timeouts.json',{'codex':int(time.time())+60})
    page.wait_for_function("() => document.getElementById('people').textContent.includes('等待已超时')")
    assert '反重力 · 已处理' in page.locator(f'article[data-id="{sug_id}"]').inner_text()

    # 4. 点击普通建议卡片上的“采纳并附言”直达决定，交接单带入采纳建议原文
    assert '决1' in page.inner_text('#topics')
    assert page.inner_text('#notifyBtn')=='通知关'
    click(f'article[data-id="{sug_id}"] button:has-text("采纳并附言")')
    assert page.input_value('#kind')=='决定'
    fill('#body','按此执行')
    click('#send')
    page.wait_for_selector('article:nth-child(4)')

    # 5. 有未决待拍板时在底栏选决定 → 显示独立决定/关联选择 → 拍板并附言 → 二次拍板显式替换 → 纠正
    page.select_option('#kind','决定')
    page.wait_for_selector('#decisionBar:visible select')
    page.select_option('#decisionBar select','__independent__')
    fill('#body','先补充日志埋点')
    click('#send')
    page.wait_for_selector('article:nth-child(5)')

    click('article.pending button:has-text("拍板")')
    fill('#body','保留副本')
    click('#send')
    page.wait_for_selector('article:nth-child(6)')

    # 二次拍板：显式选择替换已有决定
    click(f'article[data-id="{pend_id}"] button:has-text("再次拍板")')
    page.wait_for_selector('#decisionBar input[value="replace"]')
    assert not page.locator('#decisionBar input[value="replace"]').is_checked()
    assert not page.locator('#decisionBar input[value="supplement"]').is_checked()
    page.locator('#decisionBar input[value="replace"]').check()
    fill('#body','改为双版本并标记冲突')
    click('#send')
    page.wait_for_selector('article:nth-child(7)')

    # 对有效决定发起正式纠正
    click('article:last-child button:has-text("纠正")')
    fill('#body','分别保留两个版本，并标记冲突。')
    click('#send')
    page.wait_for_selector('article:nth-child(8)')

    # 6. 预览交接单：含采纳建议原文、最新修正，不含被替代的旧决定正文；未暂停时有警示但允许复制
    click('#export')
    page.wait_for_selector('#handoff[open]')
    assert '讨论未暂停' in page.inner_text('#handoffMeta')
    assert not page.locator('#copy').is_disabled()
    content=page.input_value('#preview')
    assert '分别保留两个版本' in content
    assert '建议保留两个版本' in content
    assert '保留副本' not in content
    assert '改为双版本并标记冲突' not in content
    click('#handoff [data-close]')

    # 7. 并发版本冲突校验：打开纠正草稿后后台新增待拍板，验证提示同步且不丢草稿
    click('article:last-child button:has-text("纠正")')
    fill('#body','并发草稿不丢失')
    db.send(t,'codex','新增待拍板触发版本变化','待拍板')
    page.wait_for_function("() => document.getElementById('decisionBar').textContent.includes('另一窗口更新了有效要求')")
    click('#send')
    page.wait_for_selector('#toast:visible')
    assert page.input_value('#body')=='并发草稿不丢失'

    # 8. 独立研判与额度监控（后端支持 discussion/usage 时执行全量端到端验证）
    has_disc=page.evaluate("() => !document.getElementById('discBox').hidden")
    assert has_disc
    if has_disc:
        # 切换右侧栏到“设置与监控”并开启独立研判、测试双视角预设/交换/自定义
        click('#sideTabs button[data-side="monitor"]')
        click('#modeSeg button[data-mode="blind"]')
        page.wait_for_selector('#viewsBox:visible')
        click('#presetRow button:has-text("工程与风险")')
        assert '实现路径' in page.input_value('#viewCodex') and '潜在故障' in page.input_value('#viewAgy')
        click('#swapViews')
        assert '潜在故障' in page.input_value('#viewCodex') and '实现路径' in page.input_value('#viewAgy')
        page.once('dialog',lambda d:d.accept('自定义视角A'))
        click('#addPreset')
        page.wait_for_selector('#presetRow button:has-text("自定义视角A")')
        assert db.presets()['items'][0]['name']=='自定义视角A'
        fill('#viewCodex','可行性与实现路径')
        fill('#viewAgy','风险与体验挑刺')
        page.evaluate('() => refresh(true)')
        assert page.input_value('#viewCodex')=='可行性与实现路径'
        click('#saveViews')
        page.wait_for_function("() => document.getElementById('viewCodex').value === '可行性与实现路径'")
        page.wait_for_timeout(150)
        page.select_option('#discRounds','5')
        page.wait_for_timeout(150)
        page.select_option('#discTimeout','180')
        page.wait_for_timeout(150)
        # 发给全部的提问自动开轮
        page.select_option('#kind','提问')
        page.select_option('#target','all')
        fill('#body','如何实现长时间等待？')
        click('#send')
        click('#sideTabs button[data-side="collab"]')
        page.wait_for_selector('#roundBox.collecting')
        assert '研判' in page.inner_text('#topics')
        assert page.locator('#archiveBtn').is_disabled()
        assert page.locator('#modeSeg button[data-mode="free"]').is_disabled()
        assert page.locator('#viewCodex').is_disabled()
        assert page.locator('#roundBox button:has-text("提前公开")').is_disabled()
        q_id=db.ids(t)[-1]
        db.mark(t,'codex',q_id,2)
        db.mark(t,'agy',q_id,2)
        # 模拟 Codex 提交独立答案：仅主持人可见，卡片禁引用且支持重答，提前公开变为可用
        a1_id=db.send(t,'codex','Codex 初始独立答案','讨论',reply=q_id)
        page.wait_for_selector(f'article[data-id="{a1_id}"].blind-private')
        assert page.locator(f'article[data-id="{a1_id}"] button:has-text("引用追问")').count()==0
        assert page.locator(f'article[data-id="{a1_id}"] button:has-text("要求重答")').count()==1
        assert not page.locator('#roundBox button:has-text("提前公开")').is_disabled()
        # 要求 Codex 重答，再提交新答案，再由 agy 提交自动揭牌
        click(f'article[data-id="{a1_id}"] button:has-text("要求重答")')
        page.wait_for_function("() => document.getElementById('signal').textContent.includes('独立作答 0/2')")
        a1b_id=db.send(t,'codex','Codex 重答后的独立答案','讨论',reply=q_id)
        a2_id=db.send(t,'agy','反重力独立答案','讨论',reply=q_id)
        page.wait_for_selector(f'article[data-id="{a1b_id}"].blind-public')
        page.wait_for_selector(f'article[data-id="{a2_id}"].blind-public')
        assert '初始独立立场' in page.locator(f'article[data-id="{a2_id}"]').inner_text()
        assert not page.locator('#modeSeg button[data-mode="free"]').is_disabled()
        # 测试提前公开（仅 1 方交卷时主持人提前公开）
        page.select_option('#kind','提问')
        page.select_option('#target','all')
        fill('#body','提前公开测试问题？')
        click('#send')
        page.wait_for_selector('#roundBox.collecting')
        q2_id=db.ids(t)[-1]
        db.mark(t,'codex',q2_id,2)
        e1_id=db.send(t,'codex','提前公开测试答案','讨论',reply=q2_id)
        page.wait_for_selector(f'article[data-id="{e1_id}"].blind-private')
        click('#roundBox button:has-text("提前公开")')
        page.wait_for_selector(f'article[data-id="{e1_id}"].blind-public')
        # 测试取消研判（保留主持人记录不公开）
        page.select_option('#kind','提问')
        page.select_option('#target','all')
        fill('#body','取消研判测试问题？')
        click('#send')
        page.wait_for_selector('#roundBox.collecting')
        q3_id=db.ids(t)[-1]
        db.mark(t,'codex',q3_id,2)
        c1_id=db.send(t,'codex','将被归档不公开的答案','讨论',reply=q3_id)
        page.wait_for_selector(f'article[data-id="{c1_id}"].blind-private')
        click('#roundBox button:has-text("取消研判")')
        page.wait_for_function("() => document.getElementById('roundBox').textContent.includes('已取消')")
        # 选择 600 秒持续会议档位，再测试开启“回复后自动等信”自动切到 180 秒
        click('#sideTabs button[data-side="monitor"]')
        page.select_option('#discTimeout','600')
        deadline=time.time()+3
        while db.discussion(t)['timeout']!=600 and time.time()<deadline:
            time.sleep(0.05)
        assert db.discussion(t)['timeout']==600
        page.wait_for_timeout(150)
        page.locator('#autoWaitToggle').check()
        deadline=time.time()+3
        while (not db.discussion(t).get('autoWait') or db.discussion(t)['timeout']!=180) and time.time()<deadline:
            time.sleep(0.05)
        assert db.discussion(t)['autoWait'] is True and db.discussion(t)['timeout']==180
        page.wait_for_function("() => data.discussion.autoWait")
        page.evaluate("() => { window.originalCopy=copy; window.copied=[]; copy=s=>window.copied.push(s) }")
        click('#sideTabs button[data-side="collab"]')
        assert page.locator('#people button').count()==0
        page.evaluate("() => {const c=memberCommands('codex',data.discussion,null);copy(c.fullCmd);copy(c.shortCmd)}")
        messages=page.evaluate("() => {copy=window.originalCopy;return window.copied}")
        assert len(messages)==2 and all('--no-wait' in msg and '自动等信' in msg for msg in messages)
        click('#sideTabs button[data-side="monitor"]')
        page.wait_for_timeout(150)
        page.locator('#autoWaitToggle').uncheck()
        deadline=time.time()+3
        while db.discussion(t).get('autoWait') and time.time()<deadline:
            time.sleep(0.05)
        assert db.discussion(t)['autoWait'] is False
        # 切回自由讨论
        click('#modeSeg button[data-mode="free"]')
        page.wait_for_selector('#viewsBox',state='hidden')
        # 正在等信状态（poll.waiting + pid 存活校验）
        click('#sideTabs button[data-side="collab"]')
        db.save(t/'waiting'/'agy.json',{'pid':os.getpid(),'since':time.time(),'until':time.time()+600})
        page.wait_for_function("() => document.getElementById('people').textContent.includes('正在等信')")
        (t/'waiting'/'agy.json').unlink()
        page.wait_for_function("() => !document.getElementById('people').textContent.includes('正在等信')")
        # 验证 Enter 发送与 Shift+Enter 换行
        before_cnt=page.locator('article').count()
        page.locator('#body').click()
        page.keyboard.type('第一行')
        page.keyboard.press('Shift+Enter')
        page.keyboard.type('第二行')
        assert page.locator('article').count()==before_cnt
        assert '\n' in page.input_value('#body')
        page.keyboard.press('Enter')
        page.wait_for_function(f"() => document.querySelectorAll('article').length === {before_cnt + 1}")
        # 手动刷新额度监控 + 自动记录开关 + 累计增量 delta（测试替身避免网络耗时）
        click('#sideTabs button[data-side="monitor"]')
        import usage
        orig_report=usage.report
        step={'n':0}
        def fake_report(topic_dir):
            step['n']+=1
            extra=500 if step['n']>1 else 0
            snap={'at':time.time(),
                  'codex':{'windows':[{'name':'5 小时','remaining':92.5,'reset':int(time.time())+3600}],'tokens':{'input':1200+extra,'cached':800,'output':300,'reasoning':100,'total':1600+extra},'note':'测试替身'},
                  'agy':{'windows':[{'name':'Gemini Models 每周','remaining':18.0,'reset':int(time.time())+3600}],'tokens':{'input':2000+extra,'cached':1000,'output':400,'reasoning':0,'total':3400+extra},'note':'测试替身'}}
            return usage.apply_and_record(topic_dir,snap)
        usage.report=fake_report
        try:
            click('#refreshUsage')
            page.wait_for_function("() => !document.getElementById('refreshUsage').disabled && document.getElementById('usageBody').textContent.includes('Codex')")
            assert page.locator('#usageBody progress.usage-bar').count()>=2
            assert page.locator('#usageBody progress.usage-bar.low').count()>=1
            assert page.locator('#usageBody .usage-grid').count()==2
            assert '缓存 67%' in page.inner_text('#usageBody')
            assert '1.6K' in page.inner_text('#usageBody')
            # 开启自动记录并再刷新一次验证累计增量 delta
            page.locator('#monitorToggle').check()
            page.wait_for_function("() => document.getElementById('monitorToggle').checked")
            click('#refreshUsage')
            page.wait_for_function("() => document.getElementById('usageBody').textContent.includes('监控增量：总 +500')")
            assert (t/'usage_history.jsonl').is_file()
            page.wait_for_function("() => !document.getElementById('usageHistBox').hidden")
            page.locator('#monitorToggle').uncheck()
            page.wait_for_function("() => !document.getElementById('monitorToggle').checked")
        finally:
            usage.report=orig_report
        # 测试目标项目 docs/DECISIONS.md 安全同步与越界路径拦截
        orig_ws=db.WORKSPACE_ROOT
        proj_dir=Path(tmp)/'target_proj'
        proj_dir.mkdir()
        db.WORKSPACE_ROOT=Path(tmp)
        try:
            blocked=False
            try:db.set_target_dir(t,str(Path(tmp).parent))
            except ValueError:blocked=True
            assert blocked
            click('#sideTabs button[data-side="collab"]')
            click('#syncBox summary')
            fill('#targetDir',str(proj_dir))
            click('#saveTarget')
            page.wait_for_selector('#toast:visible')
            click('#syncBtn')
            dec_file=proj_dir/'docs'/'DECISIONS.md'
            page.wait_for_selector('#syncDialog[open]')
            assert not page.locator('#syncConflict').is_visible()
            assert not page.locator('#confirmSync').is_disabled()
            assert '分别保留两个版本' in page.inner_text('#syncAfter')
            click('#confirmSync')
            page.wait_for_selector('#syncDialog',state='hidden')
            dl=time.time()+3
            while not dec_file.exists() and time.time()<dl:time.sleep(0.05)
            assert dec_file.exists()
            dec_text=dec_file.read_text(encoding='utf-8')
            assert '分别保留两个版本' in dec_text and f'aichat-topic:{key}:start' in dec_text
            # 写入人工内容（修改锚点区块内部以触发外部修改冲突）后再次同步
            dec_file.write_text('# 手工保留段\n\n'+dec_text.replace('分别保留两个版本','人工手改版本'),encoding='utf-8')
            click('#syncBtn')
            page.wait_for_selector('#syncDialog[open]')
            assert page.locator('#syncConflict').is_visible()
            assert page.locator('#confirmSync').is_disabled()
            assert '人工手改版本' in page.inner_text('#syncBefore')
            page.locator('#syncOverwrite').check()
            assert not page.locator('#confirmSync').is_disabled()
            click('#confirmSync')
            page.wait_for_selector('#syncDialog',state='hidden')
            dec_text2=dec_file.read_text(encoding='utf-8')
            assert '# 手工保留段' in dec_text2 and dec_text2.count(f'aichat-topic:{key}:start')==1
            assert '分别保留两个版本' in dec_text2
            db.submit_stage(t,'codex','当前目标：完成第一批验收\n已确认事实：同步预览与防覆盖生效')
            page.wait_for_selector('#stageBox:visible')
            click('#stageBody button:has-text("查看并确认")')
            page.wait_for_selector('#stageDialog[open]')
            assert '当前目标：完成第一批验收' in page.inner_text('#stageDialogBody')
            click('#stageDialogConfirm')
            page.wait_for_selector('#stageDialog',state='hidden')
            page.wait_for_selector('#stageBody button:has-text("复制共识")')
            db.submit_stage(t,'agy','第二版待修改')
            click('#stageBody button:has-text("查看并确认")')
            click('#stageReject')
            page.wait_for_selector('#stageDialog',state='hidden')
            assert not db.stage_state(t)['draft']
            assert '当前目标' in db.stage_state(t)['confirmed']['body']
            assert any((t/'backups').glob('*-DECISIONS.md'))
            # 可选轻量 ADR 交互（交接单与同步弹窗共享草稿）
            click('#export')
            page.wait_for_selector('#handoff[open]')
            page.locator('#handoffAdrToggle').check()
            page.wait_for_selector('#handoffAdrBox:visible')
            page.locator('#handoffAdrBox [data-adr="background"]').fill('需要离线同步一致性')
            page.locator('#handoffAdrBox [data-adr="revisit"]').fill('引入服务端实时协同后重评')
            click('#handoffAdrApply')
            page.wait_for_function("() => document.getElementById('preview').value.includes('需要离线同步一致性')")
            click('#handoff [data-close]')
            assert page.locator('#syncAdrBox [data-adr="background"]').input_value()=='需要离线同步一致性'
            # 议题归档与恢复测试（后端支持 archive 时执行）
            click('#archiveBtn')
            page.wait_for_function("() => document.getElementById('signal').textContent === '已归档'")
            assert page.locator('#archiveCard').is_visible()
            assert page.locator('#body').is_disabled()
            assert page.locator('#pause').is_disabled()
            assert not page.locator('#export').is_disabled()
            assert page.locator('#archToggleBox').is_visible()
            click('#archiveBtn')
            page.wait_for_function("() => document.getElementById('signal').textContent === '已暂停'")
            assert not page.locator('#pause').is_disabled()
            assert not page.locator('#body').is_disabled()
            click('#pause')
            page.wait_for_function("() => document.getElementById('signal').textContent !== '已暂停'")
        finally:
            db.WORKSPACE_ROOT=orig_ws
        # 单测 agy_tokens 按 Token Monitor 口径累加 PLANNER_RESPONSE
        fake_brain=Path(tmp)/'brain'
        cid='00000000-0000-4000-8000-000000000003'
        logp=fake_brain/cid/'.system_generated'/'logs'/'transcript.jsonl'
        logp.parent.mkdir(parents=True)
        logp.write_text('{"type":"USER_INPUT","content":"hi"}\n{"type":"PLANNER_RESPONSE","input_tokens":100,"cache_read_tokens":200,"output_tokens":50,"created_at":"2026-12-13T07:00:00Z"}\n{"type":"PLANNER_RESPONSE","input_tokens":40,"cache_read_tokens":300,"output_tokens":10,"created_at":"2026-12-13T07:01:00Z"}\n',encoding='utf-8')
        old_env=os.environ.get('ANTIGRAVITY_BRAIN_ROOT')
        os.environ['ANTIGRAVITY_BRAIN_ROOT']=str(fake_brain)
        try:
            db.save(t/'agy-session.json',{'conv':cid})
            tk,_=usage.agy_tokens(t)
            assert tk=={'input':140,'cached':500,'output':60,'reasoning':0,'total':700}
        finally:
            if old_env is None:os.environ.pop('ANTIGRAVITY_BRAIN_ROOT',None)
            else:os.environ['ANTIGRAVITY_BRAIN_ROOT']=old_env

    # 9. 暂停、恢复、窄视口与浅暗主题
    page.on('dialog',lambda d:d.accept('暂停验证'))
    click('#pause')
    page.wait_for_selector('#notice:visible')
    assert db.state(t)['paused']
    click('#pause')
    page.wait_for_selector('#notice',state='hidden')
    # 8b. V2 主持人会议生命周期与统一口令入口（后端支持 meetingControl 时执行全流程）
    if 'meetingControl' in (p/'server.py').read_text(encoding='utf-8'):
        click('#sideTabs button[data-side="collab"]')
        assert page.locator('#people button:has-text("复制口令")').count()==0
        click('#openMeeting')
        page.wait_for_selector('#meeting[open]')
        fill('#meetingQuestion','V2 持续参会测试议题')
        page.select_option('#meetingWaitMode','continuous')
        click('#meetingSubmit')
        page.wait_for_selector('#invite[open]')
        click('#invite [data-close]')
        page.wait_for_selector('#meetingSummary:visible')
        assert page.locator('#people button:has-text("复制口令")').count()==2
        assert page.locator('#endMeeting').is_visible()
        cmds=page.evaluate("() => memberCommands('agy',data.discussion,data.meeting)")
        assert cmds['fullCmd'].count(' aichat.py join ')==1 and cmds['shortCmd'].count(' aichat.py join ')==1
        assert '--meeting-id '+db.discussion(t)['meeting']['id'] in cmds['fullCmd']
        assert '--brief --batch' in cmds['fullCmd'] and '--brief --batch' in cmds['shortCmd']
        assert cmds['fullCmd'].count('--brief --batch')==2
        assert '--stdin' in cmds['fullCmd'] and '--file' in cmds['fullCmd']
        assert 'read_more' in cmds['fullCmd'] and 'HOST_UNREAD' in cmds['fullCmd'] and 'sent' in cmds['fullCmd']
        assert 'HOST_ONLY' in cmds['fullCmd'] and 'WAIT_REQUIRED' in cmds['fullCmd'] and 'MEETING_ENDED' in cmds['fullCmd']
        assert '默认只讨论' in cmds['fullCmd'] and '同伴转述' in cmds['fullCmd'] and '沿用本场授权边界' in cmds['shortCmd']
        assert 'MEETING_ENDED' in cmds['shortCmd'] and len(cmds['shortCmd'])+200<len(cmds['fullCmd'])
        legacy=page.evaluate("() => memberCommands('agy',data.discussion,null)")
        assert '--batch' not in legacy['fullCmd'] and '--batch' not in legacy['shortCmd']
        assert '继续 join' not in legacy['fullCmd']
        blind_cmd=page.evaluate("() => memberCommands('agy',{...data.discussion,mode:'blind',views:{codex:'',agy:'找反例'}},data.meeting).fullCmd")
        assert '视角：找反例' in blind_cmd and '.aichat' in blind_cmd
        db.save(t/'waiting'/'agy.json',{'pid':os.getpid(),'since':time.time(),'until':None})
        page.wait_for_function("() => document.getElementById('people').textContent.includes('正在持续等信')")
        (t/'waiting'/'agy.json').unlink()
        click('#pause')
        page.wait_for_function("() => document.getElementById('signal').textContent.includes('会议已暂停')")
        click('#pause')
        page.wait_for_function("() => document.getElementById('signal').textContent.includes('会议进行中')")

        # 结构化补充请求卡片与 respondRequest 交互（后端支持 respondRequest 时执行）
        if 'respondRequest' in (p/'server.py').read_text(encoding='utf-8'):
            mid=db.discussion(t)['meeting']['id']
            db.mark(t,'codex',mid,2)
            db.clarify(t,'codex',mid,'请提供任务书','核对要求')
            page.wait_for_selector('.clarify-card')
            click('.clarify-card button:has-text("补充说明")')
            page.wait_for_selector('#clarifyDialog[open]')
            fill('#clarifyInput','这是补充的实验要求说明')
            click('#clarifySubmit')
            page.wait_for_selector('#clarifyDialog',state='hidden')
            page.wait_for_selector('.clarify-card.answered')
            click('.clarify-card.answered button:has-text("标记已解决")')
            page.wait_for_selector('#clarifyBox',state='hidden')
        click('#endMeeting')
        page.wait_for_function("() => document.getElementById('signal').textContent.includes('会议已结束')")
        assert page.inner_text('#openMeeting')=='再次开会'
        assert page.locator('#people button:has-text("复制口令")').count()==0

    page.set_viewport_size({'width':390,'height':844})
    click('#theme');click('#theme')
    page.wait_for_timeout(400)
    page.screenshot(path=str(Path(tmp)/'narrow.png'))
    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')

    print('errors',errors,'handoff',len(content))
    assert not errors
    b.close()
    srv.shutdown();srv.server_close()
