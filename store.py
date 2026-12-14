"""Local topic store. All cooperating writers use the same short lock."""
from pathlib import Path
import hashlib, os, time, json, secrets, re, msvcrt
from contextlib import contextmanager
from datetime import datetime

BASE = Path(__file__).resolve().parent
ROOT = BASE / '.aichat'
WORKSPACE_ROOT = Path(os.environ.get("AI_MEETING_WORKSPACE") or BASE).expanduser().resolve()
ROLES = ('codex','agy','user')
KINDS = ('讨论','建议','指令','提问','待拍板','决定','纠正')
def check(ok, msg):
    if not ok: raise ValueError(msg)

@contextmanager
def lock():
    ROOT.mkdir(exist_ok=True)
    with (ROOT/'write.lock').open('a+b') as f:
        f.seek(0)
        # LK_LOCK retries at one-second intervals, noticeable for concurrent readers.
        until=time.monotonic()+10
        while True:
            try:
                msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
                break
            except OSError:
                if time.monotonic()>=until:raise
                time.sleep(.008)
        try: yield
        finally:
            f.seek(0)
            msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)

def save(path, data):
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix('.'+secrets.token_hex(8)+'.tmp')
    if isinstance(data,bytes):tmp.write_bytes(data)
    else:tmp.write_text(data if isinstance(data,str) else json.dumps(data,ensure_ascii=False),encoding='utf8')
    for i in range(5):
        try: os.replace(tmp,path);return
        except PermissionError:
            if i==4: raise
            time.sleep(.03)

def load(path,default=None):
    return json.loads(path.read_text(encoding='utf8')) if path.exists() else default

def catalog(): return load(ROOT/'config.json',[])
def create(project,title):
    project,title=project.strip(),title.strip()
    check(project and title and len(project)<=80 and len(title)<=100,'请填写项目和议题名称，名称过长也会影响阅读')
    with lock():
        items=catalog()
        check(not any(i['project']==project and i['title']==title for i in items),'此项目下已有同名议题')
        key='t'+secrets.token_hex(6)
        topic=ROOT/'topics'/key
        (topic/'messages').mkdir(parents=True)
        save(topic/'state.json',dict(paused=False,reason='',revision=0))
        save(ROOT/'config.json',[dict(id=key,project=project,title=title)]+items)
        return key

def find(key):
    check(re.fullmatch('t[a-f0-9]{12}',key) and any(i['id']==key for i in catalog()),'找不到这个议题，请重新选择')
    return ROOT/'topics'/key

def state(t):
    s=load(t/'state.json')
    s.setdefault('archived',False)
    return s

def ensure_open(t):
    check(not state(t)['archived'],'议题已归档，请先恢复议题')

def archive_topic(t,archived,revision):
    check(type(archived) is bool and type(revision) is int,'请核对归档操作')
    with lock():
        s=state(t)
        check(s['revision']==revision and s['archived']!=archived,'议题状态已变化，请刷新')
        if archived:
            check(not live(discussion(t)),'请先结束会议再归档')
            check(not collecting(discussion(t)),'请先公开或取消独立研判')
            rows=history(t)
            active=[m for m in rows if m['kind'] in FORMAL and not m['replaced']]
            snapshot=load(t/'usage_latest.json')
            info=dict(at=time.time(),activeCount=len(active),
                      decisionCount=sum(m['kind'] in ('决定','纠正') for m in active),
                      usage=snapshot)
            cfg=load(t/'monitor.json',{})
            if cfg.get('enabled'):
                cfg['enabled']=False
                save(t/'monitor.json',cfg)
            s['archiveInfo']=info
            save(t/'archives'/(next_key()+'.json'),info)
        s.update(archived=archived,paused=archived or meeting(discussion(t))['status']!='ended',revision=revision+1,
                 reason='议题已归档' if archived else '已恢复议题，等待主持人恢复讨论')
        save(t/'state.json',s)
        return s

def reads(t,who):return load(t/'read_state'/f'{who}.json',{})
def mark(t,who,key,status):
    check(who in ROLES and status in range(1,6),'状态无效')
    path=t/'read_state'/f'{who}.json'
    data=reads(t,who)
    old=data.get(key,[0])[0]
    if old==4 or (status<4 and status<=old):return
    check(status not in (4,5) or old>=2,'先获取全文')
    if status==2 and who in MEMBERS:
        first=load(t/'first_read'/f'{who}.json',{})
        first.setdefault(key,time.time())
        save(t/'first_read'/f'{who}.json',first)
    data[key]=[status,time.time()]
    save(path,data)

MEMBERS=('codex','agy')
TIMEOUTS=(60,120,180,600)
WAIT_SECONDS={'short':180,'long':600,'continuous':None}
def discussion(t):
    d=load(t/'discussion.json',dict(mode='free',rounds=3,timeout=120,autoWait=False,
                views=dict(codex='',agy=''),revision=0,round=None,entries={}))
    d.setdefault('autoWait',False)
    d.setdefault('stopAtLimit',False)
    return d

def public_settings(d):
    return {k:v for k,v in d.items() if k!='entries'}

def collecting(d):
    return d['round'] and d['round']['status']=='collecting'

def commit_round(t,d):
    d['revision']+=1
    save(t/'discussion.json',d)
    return public_settings(d)

def next_key():
    return str(time.time_ns())+'-'+secrets.token_hex(6)

def next_message_key(t,d):
    # All message writers hold the store lock. Windows wall-clock ticks can repeat.
    last=max(ids(t,d),default='0')
    stamp=max(time.time_ns(),int(last.split('-',1)[0])+1)
    return str(stamp)+'-'+secrets.token_hex(6)

def write_msg(path,m,body):
    save(path,'<!--aichat-meta\n'+json.dumps(m,ensure_ascii=False).replace('-->',r'--\u003e')+'\n-->\n'+body)

def stage(t,d,m,body,role,visibility='public'):
    # Uncommitted drafts are not indexed. A single atomic manifest publishes all changes.
    m.update(roundId=d['round']['id'],role=role)
    d['entries'][m['id']]=visibility
    write_msg(t/'rounds'/(m['id']+'.md'),m,body)

def control_message(t,d,text,actor='all',role='control'):
    r=d['round']
    m=dict(id=next_message_key(t,d),who='user',kind='研判通知',to=actor,reply=r['id'],
           summary=text,at=time.time(),urgent=True,system=True)
    stage(t,d,m,text,role)
    return m['id']

def release(t,d,status):
    r=d['round']
    r['status']=status
    for key in r['answers'].values():
        d['entries'][key]='archived' if status=='cancelled' else 'public'
    if status=='early':
        control_message(t,d,'主持人已提前公开现有回答。请停止首轮提交，查收已公开的答案。')
    if status=='cancelled':
        d['mode']='free'
        control_message(t,d,'主持人已取消本轮，未公开的稿件仅供主持人回看。已切回自由讨论。')

def meeting(d):
    return d.get('meeting') or dict(id='',status='idle',awaitingHost=False,waitMode='continuous',revision=0)

def live(d):
    return meeting(d)['status'] in ('active','paused')

def meeting_control(t,request):
    with lock():
        ensure_open(t)
        d=discussion(t)
        m=meeting(d)
        action=request.get('action')
        check(live(d) and request.get('meetingId')==m['id'] and request.get('revision')==m['revision'],
              '会议已变化，请刷新后重试')
        if action=='setWaitMode':
            mode=request.get('waitMode')
            check(isinstance(mode,str) and mode in WAIT_SECONDS,'未知等待档位')
            if mode==m['waitMode']:return m
            # Separate from ordinary control revisions: pause/resume must not reset time.
            m.update(waitMode=mode,waitChangedAt=time.time(),waitEpoch=m.get('waitEpoch',0)+1)
            d['timeout']=WAIT_SECONDS[mode] or 180
        elif action=='end':
            if collecting(d):release(t,d,'cancelled')
            m.update(status='ended',awaitingHost=False,endedAt=time.time())
            d['autoWait']=False
            d['stopAtLimit']=False
            cfg=load(t/'monitor.json',{})
            m['finalSample']=bool(cfg.get('enabled'))
            if m['finalSample']:
                cfg['enabled']=False
                save(t/'monitor.json',cfg)
        elif action=='pause' and m['status']=='active':
            m['status']='paused'
        elif action=='resume' and m['status']=='paused':
            m['status']='active'
        elif action=='continue' and m['status']=='active' and m['awaitingHost']:
            key=next_message_key(t,d)
            d['limitAfter']=key
            m.update(awaitingHost=False,peerAfter=key)
            previous=[r['id'] for r in history(t,d) if r['who'] in MEMBERS and r['visibility']=='public' and r['id']>=m['id'] and r['to']=='all']
            note='主持人已批准继续一组讨论。请先用 read 核对上轮公开意见，再继续。消息编号 '+'、'.join(previous[-2:])
            msg=dict(id=key,who='user',kind='会议通知',summary=note,at=time.time(),
                     to='all',reply='',urgent=True,system=True)
            write_msg(t/'rounds'/(key+'.md'),msg,note)
            d['entries'][key]='public'
        else:raise ValueError('此操作不适用于当前状态')
        m['revision']+=1
        commit_round(t,d)
        if action=='end':
            save(t/'meetings'/(m['id']+'.json'),dict(meeting=m,monitor=cfg))
            if m['finalSample']:save(t/'pending_samples'/(m['id']+'.json'),m)
        return m

def meeting_info(d,rows):
    m=meeting(d)
    current=[r for r in rows if m['id'] and r['id']>=m['id'] and r['at']<=m.get('endedAt',float('inf')) and r['visibility']=='public' and not r.get('system')]
    return dict(m,messages=len(current),pending=sum(r['kind']=='待拍板' and not r['replaced'] for r in current),
                decisions=sum(r['kind'] in FORMAL and not r['replaced'] for r in current))

def request_detail(t,actor,key):
    return load(t/'requests'/actor/(key+'.json'),{})

def clarify(t,actor,key,need,why):
    check(not why or need,'请说明需要补充什么')
    check(reads(t,actor).get(key,[0])[0] in (2,3,5),'请先读全文，已处理事项无法重新标记')
    check(not collecting(discussion(t)),'独立作答期间请在答案中列明材料缺口，公开后再请求补充')
    check(visibility(discussion(t),key)=='public','不能针对未公开的内容请求补充')
    detail=dict(need=need,why=why,status='pending',requestId=next_key(),at=time.time())
    save(t/'requests'/actor/(key+'.json'),detail)
    mark(t,actor,key,5)
    return detail

def clarification_list(t,rows,seen):
    result=[]
    for actor in MEMBERS:
        for row in rows:
            key=row['id']
            if row['replaced'] or row['visibility']!='public':continue
            status,at=seen[actor].get(key,(0,0))
            if status!=5:continue
            detail=request_detail(t,actor,key)
            result.append(dict(actor=actor,id=key,summary=row['summary'],at=at,
                               need=detail.get('need',''),why=detail.get('why',''),
                               requestId=detail.get('requestId',''),status=detail.get('status','pending')))
    return result

def respond_request(t,request):
    with lock():
        ensure_open(t)
        actor,key=request.get('actor'),request.get('id')
        check(actor in MEMBERS and key in ids(t),'补充请求无效')
        detail=request_detail(t,actor,key)
        check(reads(t,actor).get(key,[0])[0]==5 and detail.get('requestId','')==request.get('requestId','')
              and detail.get('status','pending')==request.get('expected','pending'),'请求已变化，请刷新')
        action=request.get('action')
        text=request.get('body','').strip()
        labels={'answer':'补充说明','path':'提供路径','lookup':'请自行查找','skip':'跳过此项','resolve':'标记已解决'}
        check(action in labels and (action not in ('answer','path') or text),'请填写补充内容')
        d=discussion(t)
        check(not collecting(d) or action in ('skip','resolve'),'请先完成当前独立研判')
        check(visibility(d,key)=='public','原消息不可见')
        body=labels[action]+' · '+(detail.get('need') or read(t,key,False)['summary'])
        if text:body+='\n'+text
        mid=next_message_key(t,d)
        msg=dict(id=mid,who='user',kind='补充',to=actor,reply=key,at=time.time(),
                 urgent=True,summary=' '.join(body.split())[:150],requestAction=action)
        write_msg(t/'messages'/(mid+'.md'),msg,body)
        if live(d) and action not in ('skip','resolve'):host_turn(t,d,mid,actor)
        closed=action in ('skip','resolve')
        detail.update(status='resolved' if closed else 'answered',responseId=mid,action=action)
        save(t/'requests'/actor/(key+'.json'),detail)
        if closed:mark(t,actor,key,4)
        return detail

def host_turn(t,d,key,to):
    m=meeting(d)
    m.update(awaitingHost=False,peerAfter=key,revision=m['revision']+1)
    d['limitAfter']=key
    commit_round(t,d)


def manage(t,request):
    with lock():
        ensure_open(t)
        d=discussion(t)
        check(request.get('revision')==d['revision'],'本轮进度已变化，请刷新后重试')
        action=request.get('action')
        if action in ('settings','meeting'):
            meeting=action=='meeting'
            stop=request.get('stopAtLimit',d['stopAtLimit'])
            check(type(stop) is bool,'暂停选项无效')
            if meeting:
                check(not live(d),'已有会议进行中，请先结束')
                s=state(t)
                check(not s['paused'] and not collecting(d),'请先恢复讨论或结束当前独立作答')
                check(request.get('stateRevision')==s['revision'],'议题状态已变化，请重新开始')
                body=request.get('body','')
                check(isinstance(body,str) and body.strip(),'请填写会议问题')
                check(type(request.get('monitor')) is bool,'监控选项无效')
            mode=request.get('mode',d['mode'])
            views=request.get('views',d['views'])
            rounds=request.get('rounds',d['rounds'])
            timeout=request.get('timeout',d['timeout'])
            auto_wait=request.get('autoWait',d.get('autoWait',False))
            if meeting and 'waitMode' in request:
                wait_mode=request['waitMode']
                check(isinstance(wait_mode,str) and wait_mode in WAIT_SECONDS,'未知等待档位')
                timeout=WAIT_SECONDS[wait_mode] or 180
                auto_wait=True
            elif live(d):
                timeout=d['timeout']
                auto_wait=True
            check(type(auto_wait) is bool,'自动等信设置无效')
            check(mode in ('free','blind') and type(rounds) is int and 1<=rounds<=10,'讨论模式或轮数无效')
            check(type(timeout) is int and timeout in TIMEOUTS,'当前仅支持已开放的等待档位')
            check(isinstance(views,dict) and all(isinstance(views.get(a,''),str) and len(views.get(a,''))<=120 for a in MEMBERS),'每个视角限 120 字')
            views={a:views.get(a,'').strip() for a in MEMBERS}
            check(not collecting(d) or (mode==d['mode'] and views==d['views']),'先公开或取消当前研判，再更换模式或视角')
            if d['autoWait'] and not auto_wait:
                d['waitEpoch']=d.get('waitEpoch',0)+1
            if stop and not d['stopAtLimit']:
                d['limitAfter']=max(ids(t,d),default='')
            d.update(mode=mode,views=views,rounds=rounds,timeout=timeout,autoWait=auto_wait,stopAtLimit=stop)
            if meeting:
                import usage
                cfg=usage.monitor_state(t)
                check(request.get('previousMonitor')==cfg['enabled'],'监控设置已变化，请重新打开会议设置')
                key=next_message_key(t,d)
                d['limitAfter']=key
                if 'waitMode' in request:
                    prev=d.get('meeting')
                    if prev and prev.get('status')=='ended':
                        path=t/'meetings'/(prev['id']+'.json')
                        if not path.exists():
                            save(path,dict(meeting=prev,legacy=True,bindings={a:usage.member_id(t,a) for a in MEMBERS}))
                    d['meeting']=dict(id=key,status='active',awaitingHost=False,waitMode=wait_mode,
                                      revision=0,startedAt=time.time(),peerAfter=key)
                m=dict(id=key,who='user',to='all',kind='提问',reply='',at=time.time(),urgent=True,
                       summary=' '.join(body.split())[:150],mode='',supersedes='')
                # Index the question with the settings in the same manifest commit.
                if mode=='blind':
                    stage_question(t,d,m,body)
                else:
                    write_msg(t/'rounds'/(key+'.md'),m,body)
                    d['entries'][key]='public'
                if 'waitMode' in request and request['monitor']:
                    usage.configure_monitor(t,True,d['meeting'])
                elif cfg['enabled']!=request['monitor']:
                    usage.configure_monitor(t,request['monitor'])
        else:
            r=d['round']
            check(collecting(d) and request.get('roundId')==r['id'],'该轮已经结束或已切换')
            if action=='cancel':release(t,d,'cancelled')
            elif action=='reveal':
                check(r['answers'],'还没有可公开的回答')
                release(t,d,'early')
            elif action=='redo':
                actor=request.get('actor')
                check(actor in r['answers'],'只能要求已提交的成员重答')
                d['entries'][r['answers'].pop(actor)]='archived'
                control_message(t,d,'主持人请求重答。请重新阅读问题，按原问题完整编号提交独立答案。',actor,'redo')
            else:raise ValueError('未知研判操作')
        return commit_round(t,d)

def visibility(d,key):
    return d['entries'].get(key,'public')

def view_message(t,m,d,actor):
    # Host reads go through history/read. Only use this projection for CLI roles.
    scope=visibility(d,m['id'])
    if scope=='archived' or (scope=='private' and m['who']!=actor):return None
    if actor not in (m['who'],m['to']) and m['to']!='all':return None
    out=dict(m)
    if m.get('role') in ('question','redo'):
        out['view']=m.get('views',{}).get(actor,'')
        out.pop('views',None)
        out['independent']=bool(collecting(d) and m['roundId']==d['round']['id'])
        if out['independent']:
            out['view']=d['round']['views'][actor]
            out['instruction']='独立回答，区分实测、来源与推断。用 send --reply 原问题完整编号，不查看主持人页面或原文件。'
    if m.get('role')=='answer':
        out['visibility']=scope
        if scope=='public' and actor!=m['who']:
            out['instruction']=('交叉质疑：① 对方最强证据是什么？② 哪个前提最值得核实？'
                                '③ 有什么反例或可复现实验？④ 哪条新证据改变了你的判断，或仍保留什么分歧？无需强求一致。')
    return out

def agent_rows(t,actor):
    d=discussion(t)
    projected=[]
    for m in history(t,d):
        row=view_message(t,m,d,actor)
        if row is not None:projected.append(row)
    return projected

def meeting_unread(t,actor,d):
    """Use the same visible queue for batch delivery and the send guard, under lock."""
    m=meeting(d)
    if m['status']!='active':return []
    seen=reads(t,actor)
    pending=[]
    for row in agent_rows(t,actor):
        if row['id']<m['id'] or row['who']==actor or row['replaced']:continue
        if seen.get(row['id'],[0])[0]>=2:continue
        if row.get('role') in ('question','redo') and not row.get('independent'):continue
        if row['who']!='user' and (m['awaitingHost'] or row['id']<=m['peerAfter']):continue
        pending.append(row)
    return sorted(pending,key=lambda r:(r['who']!='user',r['id']))

class HostUnread(ValueError):
    pass

def agent_read(t,actor,key):
    d=discussion(t)
    check(key in ids(t,d),'找不到可见消息')
    msg=view_message(t,read(t,key),d,actor)
    check(msg is not None,'找不到可见消息')
    return msg

def stage_question(t,d,m,body):
    d['round']=dict(id=m['id'],status='collecting',answers={},views=d['views'].copy())
    m.update(urgent=True,views=d['views'].copy())
    stage(t,d,m,body,'question')

def submit_round(t,d,m,body,revision):
    # Called under the same lock as ordinary sends.
    if m['who']=='user' and d['mode']=='blind' and m['kind']=='提问' and m['to']=='all':
        check(not collecting(d),'先完成本轮独立研判')
        check(revision==d['revision'],'研判设置已变化，请核对后提问')
        check(not state(t)['paused'],'请先恢复讨论再开始研判')
        stage_question(t,d,m,body)
    elif m['who'] in MEMBERS and collecting(d):
        r=d['round']
        check(m['reply']==r['id'] and m['to']=='all','请用 --reply 原问题完整编号独立回答，不指定接收人')
        check(m['kind'] in ('讨论','建议'),'独立回答请用讨论或建议')
        check(m['who'] not in r['answers'],'本轮已经交卷，请等待对方')
        check(reads(t,m['who']).get(r['id'],[0])[0]>=2,'请先 read 或 wait 获取问题全文')
        r['answers'][m['who']]=m['id']
        stage(t,d,m,body,'answer','private')
        if len(r['answers'])==2:release(t,d,'revealed')
    else:return False
    commit_round(t,d)
    return True



def ids(t,d=None):
    entries=(discussion(t) if d is None else d)['entries']
    return sorted([p.stem for p in (t/'messages').glob('*.md')]+list(entries))

def read(t,key,full=True):
    check(re.fullmatch(r'[0-9]{19}-[a-f0-9]{12}',key),'消息编号无效')
    path=t/'messages'/(key+'.md')
    if not path.exists():path=t/'rounds'/(key+'.md')
    with path.open(encoding='utf8') as f:
        check(f.readline().strip()=='<!--aichat-meta','消息头损坏')
        m=json.loads(f.readline())
        check(f.readline().strip()=='-->','消息格式错误')
        if full:m['body']=f.read()
        return m

FORMAL=('决定','指令','纠正')

def decision_version(rows):
    keys=[r['id'] for r in rows if r['kind'] in (*FORMAL,'待拍板')]
    return hashlib.sha256('|'.join(keys).encode()).hexdigest()[:24]

def validate_version(rows,expected):
    check(expected==decision_version(rows),'决定或待拍板事项已有变化，请重新核对后提交')

def send(t,who,body,kind='讨论',to='all',reply='',summary='',urgent=False,
         *,version=None,mode='',target='',discussion_revision=None,session_id=None,batch=False):
    check(who in ROLES and to in (*ROLES,'all') and kind in KINDS and body.strip(),'请检查发言内容和接收人')
    check(who=='user' or kind not in ('决定','纠正','指令'),'仅用户可以发布决定、纠正和指令')
    with lock():
        s=state(t)
        check(not s['archived'],'请先恢复已归档议题')
        check(who=='user' or not s['paused'],'讨论已暂停')
        d=discussion(t)
        session=meeting(d)
        if who=='user' and kind=='提问' and to=='all':
            check(session['status'] not in ('ended','paused'),'请先恢复会议或再次开会')
        check(session_id is None or session['id']==session_id,'会议已切换，请重新接入')
        if who in MEMBERS:
            check(session['status']!='ended','会议已结束')
            check(session['status']!='paused' and not session['awaitingHost'],'请等待主持人')
            if live(d):
                check(not reply or reply>=session['id'],'不能跨会议回复')
                if reply and reply<session['peerAfter'] and not collecting(d):
                    check(reply in ids(t,d) and read(t,reply,False)['who']=='user','主持人已插话，请先读最新要求')
                if batch and any(r['who']=='user' for r in meeting_unread(t,who,d)):
                    raise HostUnread('请先读完主持人消息')
                for k in reversed(ids(t,d)) if not batch else ():
                    if k<session['peerAfter']:break
                    if visibility(d,k)!='public':continue
                    last=read(t,k,False)
                    if last['who']=='user' and last['to'] in ('all',who) and not last.get('system'):
                        check(reads(t,who).get(k,[0])[0]>=2,'请先读取主持人最新消息')
                        break
        if reply:
            check(visibility(d,reply)=='public' and reply in ids(t,d),'无法引用未公开或已归档的内容')
            source=read(t,reply,False)
            if who!='user':
                check(view_message(t,source,d,who) is not None,'不可引用此消息')
                check(not (source.get('role')=='question' and not collecting(d)),'独立作答已结束，请回复已公开的答案')
        if who=='user' and kind=='提问' and to=='all' and discussion_revision is not None:
            check(discussion_revision==d['revision'],'请重新确认本轮设置')
        replaces=''
        if kind in FORMAL:
            to='all'
            urgent=True
            rows=history(t)
            if version is not None:validate_version(rows,version)
            parent=next((r for r in rows if r['id']==reply),None)
            active=parent['activeIds'] if parent else []
            check(mode in ('','independent','replace','supplement'),'未知决定类型')
            if kind=='纠正':
                check(parent and parent['kind'] in FORMAL and not parent['replaced'],
                      '纠正只适用于有效正式要求，讨论中的纠偏请发建议')
                check(mode!='supplement','补充请使用决定或指令')
                replaces=reply
            elif active:
                check(mode in ('replace','supplement'),'已有生效要求，请明确选择替换或补充')
                if mode=='replace':
                    check(target in active,'请选择同一事项中仍有效的要求')
                    replaces=target
            else:
                check(mode not in ('replace','supplement'),'原要求已变化，请核对后重试')
                if kind=='决定' and not reply and any(r['kind']=='待拍板' and not r['replaced'] for r in rows):
                    check(mode=='independent','请选择关联的待拍板事项，或明确选独立决定')
        else:
            check(not mode and not target,'仅正式要求支持替换或补充')
        key=next_message_key(t,d)
        m=dict(id=key,who=who,to=to,kind=kind,summary=summary.strip() or ' '.join(body.split())[:150],
               reply=reply,urgent=urgent,at=time.time(),mode=mode,supersedes=replaces)
        if not submit_round(t,d,m,body,discussion_revision):
            write_msg(t/'messages'/(key+'.md'),m,body)
        if who=='user' and live(d):
            host_turn(t,d,key,to)
        if who in MEMBERS and d['stopAtLimit'] and not collecting(d):
            count=completed_rounds(history(t,d),d,s)
            if count>=d['rounds'] and live(d):
                session.update(awaitingHost=True,revision=session['revision']+1)
                commit_round(t,d)
            elif count>=d['rounds']:
                s.update(paused=True,limitReached=True,revision=s['revision']+1,
                         reason=f'已完成 {count} 轮，等待主持人决定。恢复讨论后重新计轮。')
                save(t/'state.json',s)
        return key

def pause(t,value,reason):
    with lock():
        s=state(t)
        ensure_open(t)
        check(not live(discussion(t)),'请使用会议控制')
        if not value and s.pop('limitReached',False):
            s['resumeAfter']=max(ids(t),default='')
        s.update(paused=value,reason=reason if value else '',revision=s['revision']+1)
        save(t/'state.json',s)

def completed_rounds(rows,d,s):
    boundary=max(d.get('limitAfter',''),s.get('resumeAfter',''))
    speakers=set()
    count=0
    for row in rows:
        if row['id']<=boundary or row['visibility']!='public' or row.get('system'):continue
        if row['who']=='user':
            if row['kind']=='提问' and row['to']=='all':
                speakers.clear()
                count=0
            continue
        if row['to']=='user' or row['to']==row['who']:continue
        speakers.add(row['who'])
        if len(speakers)==2:
            count+=1
            speakers.clear()
    return count

def reminder(rows,rounds=3):
    count,last=0,None
    for row in rows:
        if row['who']=='user' or row['kind']=='待拍板':
            count,last=0,None
        elif last!=row['who']:
            count+=1
            last=row['who']
    return count>=2*rounds

def history(t,d=None):
    if d is None:d=discussion(t)
    rows=[read(t,k,False) for k in ids(t,d)]
    groups={}
    replies={}
    retired=set()
    for row in rows:
        key,parent=row['id'],row['reply']
        row['visibility']=visibility(d,key)
        if parent and row['visibility']=='public' and not row.get('system'):
            by_actor=replies.setdefault(parent,{})
            by_actor[row['who']]=max(row['at'],by_actor.get(row['who'],0))
        groups[key]=key
        if row['kind'] in FORMAL and parent:
            groups[key]=groups.get(parent,parent)
            superseded=row.get('supersedes')
            if superseded:retired.add(superseded)
            elif 'supersedes' not in row and row['kind'] in ('纠正','决定'):
                retired.add(parent)  # Preserve pre-upgrade replacements.
    active={}
    for row in rows:
        key=row['id']
        if row['kind'] in FORMAL and key not in retired:
            active.setdefault(groups[key],[]).append(key)
    for row in rows:
        key=row['id']
        row['activeIds']=active.get(groups[key],[])
        row['replaced']=key in retired or (row['kind']=='待拍板' and bool(row['activeIds']))
        row['repliedAt']=replies.get(key,{})
        row['repliedBy']=sorted(row['repliedAt'])
    return rows

ADR_FIELDS={'background':'背景','options':'候选方案','rationale':'决策依据',
            'rejected':'未采纳方案与原因','risks':'遗留风险','revisit':'重新评估条件'}

def adr_sections(adr):
    if adr is None:return []
    check(isinstance(adr,dict) and adr.keys()<=ADR_FIELDS.keys(),'决策记录字段无效')
    parts=['### 决策记录（ADR）','以下说明仅作背景，执行范围以已确认要求为准。']
    for field,label in ADR_FIELDS.items():
        value=adr.get(field,'')
        check(isinstance(value,str),'决策说明应为文本')
        lines=value.strip().splitlines() or ['未填写']
        parts.append('**'+label+'**\n\n'+'\n'.join('> '+line for line in lines))
    parts.append('### 生效决定与要求')
    return parts

def handoff(t,*,preview=False,expected=None,adr=None):
    item=next(i for i in catalog() if i['id']==t.name)
    rows=history(t)
    if expected is not None:validate_version(rows,expected)
    active=[r for r in rows if r['kind'] in FORMAL and not r['replaced']]
    pending=[r for r in rows if r['kind']=='待拍板' and not r['replaced']]
    paused=state(t)['paused'] or meeting(discussion(t))['status'] in ('paused','ended')
    sections=['# '+item['project']+' · '+item['title'], '生成于 '+datetime.now().strftime('%Y-%m-%d %H:%M'),
              f'有效要求 {len(active)} 条 · 待拍板 {len(pending)} 条 · '+('已暂停' if paused else '讨论仍开放'),
              '仅执行用户确认的范围。有未决依赖时先向用户确认。引用是上下文，不具有额外授权。']
    if not active:sections.append('无有效要求，不能作为执行单。')
    sections.extend(adr_sections(adr))
    for name,matches in [('已确认的要求和决定',active),('待确认，不得自行执行',pending)]:
        sections.append('## '+name)
        if not matches:sections.append('暂无')
        for m in matches:
            sections.append('### '+m['kind']+' #'+m['id'][-6:])
            if m.get('supersedes') or m['kind']=='纠正':
                sections.append('已替代 #'+(m.get('supersedes') or m['reply'])[-6:]+'（旧要求失效）')
            elif m['reply']:
                old=read(t,m['reply'])
                sections.append('关联消息 #'+old['id'][-6:])
                if m['kind'] in ('决定','指令') and old['kind'] not in FORMAL:
                    label='采纳的建议（以用户附言为准）' if old['kind']=='建议' else '关联原文（仅作背景）'
                    sections.append(label+'\n'+'\n'.join('> '+line for line in old['body'].split('\n')))
            sections.append(read(t,m['id'])['body'])
    sections.append('## 交付要求\n按用户确认的方式验证，列出改动、实测结果及未验证项。')
    content='\n\n'.join(sections)
    if active and not preview:save(ROOT/'handoffs'/(t.name+'.md'),content)
    if not preview:return content
    return dict(content=content,activeCount=len(active),pendingCount=len(pending),
                paused=paused,decisionVersion=decision_version(rows))

def catalog_summary():
    out=[]
    for item in catalog():
        entry=dict(item)
        t=ROOT/'topics'/item['id']
        if (t/'state.json').exists():
            try:
                d=discussion(t)
                rows=history(t,d)
                reads_map={a:reads(t,a) for a in ROLES}
                entry['pending']=sum(1 for r in rows if r['kind']=='待拍板' and not r['replaced'])
                entry['clarify']=sum(1 for actor,seen in reads_map.items() for r in rows
                                     if not r['replaced'] and seen.get(r['id'],[0])[0]==5 and request_detail(t,actor,r['id']).get('status')!='answered')
                entry['collecting']=bool(collecting(d))
                current=state(t)
                entry.update(paused=current['paused'],archived=current['archived'])
            except (OSError,ValueError):
                entry.update(pending=0,clarify=0,collecting=False,paused=False)
        else:
            entry.update(pending=0,clarify=0,collecting=False,paused=False)
        entry.setdefault('archived',False)
        entry.setdefault('targetDir','')
        out.append(entry)
    return out

def _validate_target_dir(raw_path):
    raw=(raw_path or '').strip()
    if not raw:return ''
    p=Path(raw).expanduser().resolve()
    ws=WORKSPACE_ROOT.resolve()
    try:p.relative_to(ws)
    except ValueError:raise ValueError('目标目录必须位于当前工作区内：'+str(ws))
    check(p.is_dir(),'目标目录不存在，请检查路径')
    check('.aichat' not in p.parts,'不能指向 .aichat 内部目录')
    return str(p)

def set_target_dir(t,raw_path):
    resolved=_validate_target_dir(raw_path)
    with lock():
        ensure_open(t)
        items=catalog()
        found=False
        for item in items:
            if item['id']==t.name:
                item['targetDir']=resolved
                found=True
        check(found,'找不到这个议题')
        save(ROOT/'config.json',items)
        return dict(targetDir=resolved)

def stage_state(t):
    state=load(t/'stage.json',{})
    return {key:state.get(key) for key in ('draft','confirmed')}

def submit_stage(t,who,body):
    check(who in MEMBERS and body.strip(),'请填写阶段总结')
    with lock():
        check(not state(t)['paused'] and meeting(discussion(t))['status'] not in ('paused','ended'),'讨论已暂停或结束')
        check(not collecting(discussion(t)),'公开答案后再提交阶段总结')
        cards=stage_state(t)
        check(not cards['draft'],'已有草稿待主持人处理')
        cards['draft']=dict(id=next_key(),who=who,body=body,at=time.time())
        save(t/'stage.json',cards)
        return cards['draft']['id']

def review_stage(t,key,approve):
    with lock():
        ensure_open(t)
        cards=stage_state(t)
        draft=cards['draft']
        check(draft and draft['id']==key,'草稿已有变化，请刷新')
        if approve:
            save(t/'stages'/(draft['id']+'.json'),draft)
            cards['confirmed']=draft
        else:
            save(t/'stages'/(draft['id']+'-returned.json'),draft)
        cards['draft']=None
        save(t/'stage.json',cards)
        return cards

def digest(data):
    return hashlib.sha256(data).hexdigest()

def sync_decisions(t,expected=None,*,preview=False,token='',overwrite=False,adr=None):
    with lock():
        items=catalog()
        item=next((i for i in items if i['id']==t.name),None)
        check(item,'找不到这个议题')
        target=item.get('targetDir','')
        check(target,'请先绑定目标项目目录')
        target_dir=Path(_validate_target_dir(target))
        rows=history(t)
        validate_version(rows,expected)
        active=[r for r in rows if r['kind'] in FORMAL and not r['replaced']]
        check(active,'当前没有已确认的要求或决定，无需同步')
        now_str=datetime.now().strftime('%Y-%m-%d %H:%M') if preview else token[:16]
        check(re.fullmatch(r'\d{4}-\d\d-\d\d \d\d:\d\d',now_str),'请先预览同步内容')
        start_tag=f'<!-- aichat-topic:{t.name}:start -->'
        end_tag=f'<!-- aichat-topic:{t.name}:end -->'
        lines=[start_tag,f'## {item["title"]}（更新于 {now_str}）','']
        if adr is not None:
            lines.extend(['\n\n'.join(adr_sections(adr)),''])
        for m in active:
            lines.append(f'### {m["kind"]} #{m["id"][-6:]}')
            if m.get('supersedes') or m['kind']=='纠正':
                lines.append('已替代 #'+(m.get('supersedes') or m['reply'])[-6:]+'（旧要求失效）')
            elif m['reply']:
                old=read(t,m['reply'])
                if m['kind'] in ('决定','指令') and old['kind'] not in FORMAL:
                    label='采纳的建议' if old['kind']=='建议' else '关联背景'
                    lines.append(label+'（#'+old['id'][-6:]+'）：')
                    lines.extend('> '+ln for ln in old['body'].split('\n'))
            lines.append(read(t,m['id'])['body'])
            lines.append('')
        lines.append(end_tag)
        block='\n'.join(lines)
        dest=target_dir/'docs'/'DECISIONS.md'
        check(dest.resolve()==dest and not dest.is_symlink() and not dest.parent.is_junction(),
              '目标文档或 docs 目录不能是链接')
        exists=dest.exists()
        raw=dest.read_bytes() if exists else b''
        orig=raw.decode('utf8')
        check('<!-- aichat-topic:' not in block[len(start_tag):-len(end_tag)],'正文不能包含同步锚点')
        before=''
        if start_tag in orig or end_tag in orig:
            check(orig.count(start_tag)==orig.count(end_tag)==1 and orig.index(start_tag)<orig.index(end_tag),
                  '决策区块锚点不完整或重复，请先修复文档')
            a=orig.index(start_tag)
            b=orig.index(end_tag,a)+len(end_tag)
            before=orig[a:b]
            check('<!-- aichat-topic:' not in before[len(start_tag):-len(end_tag)],'决策区块有嵌套锚点，请先修复')
        else:
            a=b=len(orig)
        newline='\r\n' if '\r\n' in orig else '\n'
        block=block.replace('\r\n','\n').replace('\n',newline)
        baseline=t/'sync.json'
        records=load(baseline,{})
        previous=records.get(str(dest))
        conflict=(previous!=digest(before.encode())) if before else previous is not None
        prefix=orig[:a] if exists else '# 项目决策记录\n\n'
        if not before and prefix.strip():
            trailing=prefix[len(prefix.rstrip('\r\n')):].count('\n')
            prefix+=newline*max(0,2-trailing)
        updated=(prefix+block+(orig[b:] if before else newline)).encode()
        signature=now_str+digest(json.dumps([str(dest),exists,digest(raw),digest(updated),previous,expected]).encode())
        result=dict(path=str(dest),activeCount=len(active))
        if preview:
            return dict(result,before=before,after=block,conflict=conflict,token=signature)
        check(signature==token,'文件或目标已变化，请重新预览')
        check(not conflict or overwrite is True,'区块可能已被手动修改，请确认覆盖')
        backup=''
        if exists:
            path=t/'backups'/(next_key()+'-DECISIONS.md')
            save(path,raw)
            backup=str(path)
        check(dest.resolve()==dest and exists==dest.exists() and (not exists or dest.read_bytes()==raw),
              '文件已变化，请重新预览')
        save(dest,updated)
        records[str(dest)]=digest(block.encode())
        save(baseline,records)
        return dict(result,updatedAt=now_str,backup=backup)


def presets():
    return load(ROOT/'views.json',dict(revision=0,items=[]))

def update_presets(t,items,revision):
    with lock():
        ensure_open(t)
        check(not collecting(discussion(t)),'请先完成独立研判')
        check(revision==presets()['revision'],'预设已在其他窗口变动，请刷新')
        check(isinstance(items,list),'视角预设列表无效')
        names=set()
        for p in items:
            check(isinstance(p,dict) and set(p)=={'name','codex','agy'} and
                  all(isinstance(v,str) and len(v)<=120 for v in p.values()),'预设格式或视角长度无效')
            name=p['name'].strip()
            check(0<len(name)<=20 and name not in names,'名称为空、重复或超过 20 字')
            names.add(name)
        result=dict(revision=revision+1,items=items)
        save(ROOT/'views.json',result)
        return result
