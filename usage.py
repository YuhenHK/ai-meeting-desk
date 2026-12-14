"""Standalone & workbench-compatible AI quota/token monitor (Python 3.12 stdlib only).

Standalone usage:
  py -3.12 usage.py --json
  py -3.12 usage.py --ui
"""
import argparse,json,os,re,shutil,subprocess,time,threading,traceback,webbrowser
from contextlib import nullcontext
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

try:
    import store as db
except ImportError:
    db=None

UUID=re.compile(r'[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}',re.I)
MEMBERS=('codex','agy')
MONITOR_INTERVAL=300
gate=threading.Lock()

def _lock():
    return db.lock() if db else nullcontext()

def _load(path,default=None):
    if db:return db.load(path,default)
    return json.loads(path.read_text(encoding='utf-8')) if path.exists() else default

def _save(path,data):
    if db:return db.save(path,data)
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(data if isinstance(data,str) else json.dumps(data,ensure_ascii=False),encoding='utf-8')

def _check(ok,msg):
    if not ok:raise ValueError(msg)

def bind(t):
    # Bind only via a local Codex invocation, never accept a web-supplied log path.
    thread=os.environ.get('CODEX_THREAD_ID','')
    if not UUID.fullmatch(thread):return
    path=t/'codex-session.json'
    if _load(path,{}).get('thread')!=thread:
        with _lock():_save(path,dict(thread=thread))

def find_agy_brain_root():
    return Path(os.environ.get('ANTIGRAVITY_BRAIN_ROOT',Path.home()/'.gemini'/'antigravity'/'brain'))

def find_latest_agy_conv(max_age=None):
    root=find_agy_brain_root()
    if not root.is_dir():return ''
    best=(0.0,'')
    cutoff=(time.time()-max_age) if max_age is not None else 0.0
    try:
        for p in root.glob('*/.system_generated/logs/transcript.jsonl'):
            cid=p.parents[2].name
            if not UUID.fullmatch(cid):continue
            mt=p.stat().st_mtime
            if mt>=cutoff and mt>best[0]:best=(mt,cid)
    except OSError:return ''
    return best[1]

def bind_agy(t):
    conv=os.environ.get('ANTIGRAVITY_CONVERSATION_ID','')
    if not UUID.fullmatch(conv):
        # Background activity in another window must not replace a known binding.
        if UUID.fullmatch(_load(t/'agy-session.json',{}).get('conv','')):return
        conv=find_latest_agy_conv(max_age=600)
    if not UUID.fullmatch(conv):return
    path=t/'agy-session.json'
    if _load(path,{}).get('conv')!=conv:
        with _lock():_save(path,dict(conv=conv))

def reverse_lines(path):
    with path.open('rb') as f:
        end=f.seek(0,2)
        tail=b''
        while end:
            size=min(end,65536)
            end-=size
            f.seek(end)
            chunks=(f.read(size)+tail).split(b'\n')
            tail=chunks[0]
            yield from reversed(chunks[1:])
        yield tail

def blank(note):
    return dict(windows=[],tokens=None,delta=None,note=note)

def _find_codex_log(t=None,thread=None):
    root=Path(os.environ.get('CODEX_HOME',Path.home()/'.codex'))/'sessions'
    if not root.is_dir():return None,'未找到本机 Codex 会话目录。'
    if t is not None:
        if thread is None:thread=_load(t/'codex-session.json',{}).get('thread','')
        if not UUID.fullmatch(thread):return None,'请先从当前 Codex 原对话在本议题收信以关联会话。'
        paths=list(root.glob('*/*/*/rollout-*-'+thread+'.jsonl'))
        if len(paths)!=1:return None,'未找到唯一匹配的 Codex 会话日志。'
        return paths[0],''
    # Standalone mode: pick latest rollout jsonl
    best=(0.0,None)
    for p in root.glob('*/*/*/rollout-*.jsonl'):
        try:mt=p.stat().st_mtime
        except OSError:continue
        if mt>best[0]:best=(mt,p)
    if not best[1]:return None,'未找到 Codex 会话日志。'
    return best[1],''

def codex(t=None,until=None,thread=None):
    log_path,err=_find_codex_log(t,thread)
    if not log_path:return blank(err)
    result=blank('当前会话尚未记录用量。')
    last_token=last_limit=''
    for raw in reverse_lines(log_path):
        if b'"token_count"' not in raw:continue
        try:event=json.loads(raw)
        except ValueError:continue
        p=event.get('payload') or {}
        if event.get('type')!='event_msg' or p.get('type')!='token_count':continue
        ts=event.get('timestamp')
        if until is not None:
            try:
                if datetime.fromisoformat(ts).timestamp()>until:continue
            except (TypeError,ValueError):continue
        try:stamp=datetime.fromisoformat(ts).astimezone().strftime('%m-%d %H:%M:%S')
        except (ValueError,TypeError):stamp='未知时间'
        usage=(p.get('info') or {}).get('total_token_usage')
        if usage and not last_token:
            fields=('input_tokens','cached_input_tokens','output_tokens','reasoning_output_tokens','total_tokens')
            if all(isinstance(usage.get(k),int) for k in fields):
                result['tokens']=dict(zip(('input','cached','output','reasoning','total'),(usage[k] for k in fields)))
                last_token=stamp
        limits=p.get('rate_limits') or {}
        if not last_limit and limits.get('limit_id') in (None,'codex'):
            for k in ('primary','secondary'):
                w=limits.get(k) or {}
                if not isinstance(w.get('used_percent'),(int,float)):continue
                minutes=w.get('window_minutes')
                name={300:'5 小时',10080:'每周'}.get(minutes,str(minutes)+' 分钟' if minutes else k)
                result['windows'].append(dict(name=name,stamp=stamp,remaining=round(max(0,min(100,100-w['used_percent'])),2),reset=w.get('resets_at')))
            if result['windows']:last_limit=stamp
        if last_limit and last_token:break
    if until is not None and not last_token:
        with log_path.open('rb') as f:
            try:
                head=json.loads(f.readline())
                if head.get('type')=='session_meta' and datetime.fromisoformat(head['timestamp']).timestamp()>=until:
                    result['tokens']=zero_tokens()
            except (KeyError,TypeError,ValueError):pass
    if last_token or last_limit:
        result['note']=('关联会话累计，含其他议题。缓存已含在输入中，推理已含在输出中。Token 记录 '+(last_token or '暂无')+'，账户额度记录 '+(last_limit or '暂无')+'。')
    return result

def agy_tokens(t=None,until=None,conv=None):
    # Same accounting as local token-monitor plugin: sum PLANNER_RESPONSE input + cache_read + output.
    if conv is None:conv=_load(t/'agy-session.json',{}).get('conv','') if t is not None else find_latest_agy_conv()
    if not UUID.fullmatch(conv):return None,''
    p=find_agy_brain_root()/conv/'.system_generated'/'logs'/'transcript.jsonl'
    if not p.is_file():return None,''
    inp=cache=out=steps=0
    last_ts=''
    try:
        with p.open(encoding='utf-8') as f:
            for line in f:
                if '"PLANNER_RESPONSE"' not in line:continue
                try:row=json.loads(line)
                except ValueError:continue
                if row.get('type')!='PLANNER_RESPONSE':continue
                if until is not None:
                    try:at=datetime.fromisoformat(row.get('created_at')).timestamp()
                    except (TypeError,ValueError):return None,''
                    if at>until:
                        if not steps:return zero_tokens(),''
                        continue
                inp+=int(row.get('input_tokens') or 0)
                cache+=int(row.get('cache_read_tokens') or 0)
                out+=int(row.get('output_tokens') or 0)
                steps+=1
                if row.get('created_at'):last_ts=row['created_at']
    except OSError:
        return None,''
    if not steps:return None,''
    try:stamp=datetime.fromisoformat(last_ts.replace('Z','+00:00')).astimezone().strftime('%m-%d %H:%M:%S')
    except (ValueError,TypeError):stamp='已关联'
    return dict(input=inp,cached=cache,output=out,reasoning=0,total=inp+cache+out),stamp

def agy(t=None):
    exe=Path(os.environ.get('LOCALAPPDATA',''))/'agy'/'bin'/'agy.exe'
    if not exe.is_file():
        found=shutil.which('agy')
        exe=Path(found) if found else exe
    result=blank('未找到本机 agy 官方命令。')
    if exe.is_absolute() and exe.is_file():
        try:
            r=subprocess.run([str(exe),'usage','--json'],cwd=exe.parent,capture_output=True,timeout=16,
                             stdin=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW,check=True)
            data=json.loads(r.stdout.decode('utf-8-sig'))
            groups=data.get('command',{}).get('data',{}).get('groups') or data.get('groups',[])
            for group in groups:
                for b in group.get('buckets',[]):
                    val=b.get('remaining_fraction')
                    if not isinstance(val,(float,int)):continue
                    try:reset=int(datetime.fromisoformat(b['reset_time']).timestamp())
                    except (ValueError,KeyError,TypeError):reset=None
                    label={'weekly':'每周','5h':'5 小时'}.get(b.get('window'),b.get('name',''))
                    result['windows'].append(dict(name=group.get('name','')+' '+label,remaining=round(max(0,min(1,val))*100,2),reset=reset))
            result['note']='agy 登录账户额度。' if result['windows'] else '当前登录方式没有返回额度窗口。'
        except (OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError):
            result['note']='暂时无法获取 agy 账户额度。'
    tk,stamp=agy_tokens(t)
    if tk:
        result['tokens']=tk
        result['note']=(result['note']+' 同 Token Monitor 口径累加单会话新增输入/缓存读取/输出（'+stamp+'）。').strip()
    elif t is not None:
        result['note']=(result['note']+' 请先从反重力原对话收信以关联单会话 Token。').strip()
    return result

def calc_delta(cur,base):
    if not cur or not base:return None
    out={}
    for k in ('total','output','input','cached'):
        if isinstance(cur.get(k),int) and isinstance(base.get(k),int):
            out[k]=max(0,cur[k]-base[k])
        else:return None
    return out

def monitor_config(t):
    return _load(t/'monitor.json',dict(enabled=False,interval=MONITOR_INTERVAL,baseline={}))

def monitor_state(t):
    cfg=monitor_config(t)
    return dict(enabled=bool(cfg.get('enabled')),interval=int(cfg.get('interval') or MONITOR_INTERVAL))

def latest_usage(t):
    return _load(t/'usage_latest.json',None)

def history_records(t,limit=8):
    path=t/'usage_history.jsonl'
    if not path.is_file():return []
    out=[]
    for raw in reverse_lines(path):
        if not raw.strip():continue
        try:snap=json.loads(raw)
        except ValueError:continue
        item=dict(at=snap.get('at',0))
        for role in MEMBERS:
            u=snap.get(role) or {}
            wins=u.get('windows') or []
            item[role]=dict(
                minRem=min((w.get('remaining',100) for w in wins),default=None),
                total=(u.get('tokens') or {}).get('total'),
                delta=(u.get('delta') or {}).get('total'),
            )
        out.append(item)
        if len(out)>=limit:break
    return out

def zero_tokens():
    return dict(input=0,cached=0,output=0,reasoning=0,total=0)

def member_id(t,role):
    return _load(t/(role+'-session.json'),{}).get('thread' if role=='codex' else 'conv','')

def register_member(t,role,mid):
    cid=member_id(t,role)
    if not UUID.fullmatch(cid):return
    if role=='codex' and os.environ.get('CODEX_THREAD_ID')!=cid:return
    with _lock():
        cfg=monitor_config(t)
        if cfg.get('meetingId')!=mid:
            if db.meeting(db.discussion(t))['id']!=mid:return
            cfg.update(meetingId=mid,members={},baseline={},changed={})
        ids=cfg.setdefault('members',{})
        if ids.get(role)==cid:return
        if role in ids:cfg.setdefault('changed',{})[role]=True
        ids[role]=cid
        cfg['baseline'].pop(role,None)
        _save(t/'monitor.json',cfg)

def historical(t,role,cid,at):
    try:
        if role=='codex':return codex(t,at,cid)
        return dict(blank(''),tokens=agy_tokens(t,at,cid)[0])
    except (OSError,ValueError,TypeError,KeyError,AttributeError):
        return blank('无法读取历史用量')

def prepare_meeting(t,cfg,snap,until=None):
    snap['meetingId']=cfg['meetingId']
    for role in MEMBERS:
        item=snap[role]
        cid=cfg.get('members',{}).get(role)
        if not cid or cfg.get('changed',{}).get(role):
            item.update(tokens=None,delta=None,note='本场尚未关联会话或会中更换了会话。')
            if role=='codex':item['windows']=[]
            continue
        if until is not None or member_id(t,role)!=cid:
            end=historical(t,role,cid,until or snap['at'])
            item['tokens']=end['tokens']
            if role=='codex':item['windows']=end['windows']
        if role not in cfg['baseline']:
            start=historical(t,role,cid,cfg['started_at'])
            if start['tokens'] is not None:cfg['baseline'][role]=start['tokens']
            if role=='codex':cfg['startWindows']=start['windows']
        base=cfg['baseline'].get(role)
        tk=item.get('tokens')
        item['delta']=calc_delta(tk,base) if tk and base and all(tk[k]>=base[k] for k in ('total','input','cached','output')) else None
        if item['delta'] is None:item['note']='缺少可靠的起止记录，无法计算本场增量。'
        elif until:item['note']='按散会时间截取关联会话日志，含同期其他活动。'

def apply_and_record(t,snap,source=None,final=None):
    if source and source.get('meetingId') and (final or source.get('enabled')):
        prepare_meeting(t,source,snap,final and final['meeting']['endedAt'])
    with _lock():
        cfg=monitor_config(t)
        if final:
            mid=final['meeting']['id']
            snap['meetingId']=mid
            snap['final']=True
            final['snapshot']=snap
            _save(t/'meetings'/(mid+'.json'),final)
            if db.meeting(db.discussion(t))['id']!=mid or cfg.get('enabled'):return snap
        elif source is not None and (source.get('started_at')!=cfg.get('started_at') or source.get('enabled')!=cfg.get('enabled')):
            if source.get('meetingId') and source['meetingId']==db.meeting(db.discussion(t))['id'] and not cfg.get('enabled'):
                snap['at']=source.get('sampleStarted',snap['at'])
                with (t/'usage_history.jsonl').open('a',encoding='utf-8') as f:
                    f.write(json.dumps(snap,ensure_ascii=False)+'\n')
            return snap
        elif source and source.get('enabled') and source.get('meetingId') and source.get('members')!=cfg.get('members'):
            for role in MEMBERS:
                if source['members'].get(role)!=cfg['members'].get(role):
                    snap[role].update(tokens=None,delta=None)
        elif source and source.get('meetingId') and cfg.get('enabled'):
            _save(t/'monitor.json',source)
        elif cfg.get('enabled'):
            base=cfg.setdefault('baseline',{})
            changed=False
            for role in MEMBERS:
                tk=(snap.get(role) or {}).get('tokens')
                if tk and role not in base:
                    base[role]=dict(tk)
                    changed=True
                if role in snap:
                    snap[role]['delta']=calc_delta(tk,base.get(role))
            if changed:_save(t/'monitor.json',cfg)
        else:
            for role in MEMBERS:
                if role in snap:snap[role]['delta']=None
        _save(t/'usage_latest.json',snap)
        try:
            with (t/'usage_history.jsonl').open('a',encoding='utf-8') as f:
                f.write(json.dumps(snap,ensure_ascii=False)+'\n')
        except OSError:pass
    return snap

def set_monitor(t,enabled):
    with _lock():
        if db:db.ensure_open(t)
        m=db.meeting(db.discussion(t)) if db else {}
        configure_monitor(t,enabled,m if m.get('status') in ('active','paused') else None)
    return monitor_state(t)

def configure_monitor(t,enabled,meeting=None):
    """Caller holds the topic store lock."""
    cfg=monitor_config(t)
    enabled=bool(enabled)
    if enabled and meeting:
        cfg=dict(enabled=True,interval=MONITOR_INTERVAL,baseline={},started_at=meeting['startedAt'],
                 meetingId=meeting['id'],members=cfg.get('members',{}) if cfg.get('meetingId')==meeting['id'] else {},
                 changed=cfg.get('changed',{}) if cfg.get('meetingId')==meeting['id'] else {})
    elif enabled:
        prev=latest_usage(t) or {}
        base={}
        for role in MEMBERS:
            tk=(prev.get(role) or {}).get('tokens')
            if tk:base[role]=dict(tk)
        cfg=dict(enabled=True,interval=MONITOR_INTERVAL,baseline=base,started_at=time.time())
    else:
        cfg['enabled']=False
    _save(t/'monitor.json',cfg)

def fill_baseline(t,cfg):
    missing=set(cfg.get('members',{}))-set(cfg['baseline'])-set(cfg.get('attempted',[]))
    if not missing or not gate.acquire(False):return
    try:
        # Read local logs on first binding, without another account query.
        snap=dict(at=time.time(),localOnly=True)
        for role in MEMBERS:
            cid=cfg['members'].get(role)
            snap[role]=historical(t,role,cid,snap['at']) if cid else blank('')
            if snap[role]['tokens']:snap[role]['note']='入会日志已关联。账户额度按五分钟间隔采集。'
        previous=latest_usage(t) or {}
        if previous.get('meetingId')==cfg['meetingId']:
            snap['agy']['windows']=previous['agy'].get('windows',[])
        cfg['attempted']=sorted(set(cfg.get('attempted',[]))|missing)
        apply_and_record(t,snap,cfg)
    finally:gate.release()

def finish_sample(t,job):
    record=_load(t/'meetings'/job.name)
    if not record.get('snapshot'):report(t,record)
    job.unlink(missing_ok=True)

def recap(t,key=None):
    import statistics
    with _lock():
        d=db.discussion(t)
        current=db.meeting(d)
        files={p.stem:p for p in (t/'meetings').glob('*.json')}
        choices={k:_load(p)['meeting'] for k,p in files.items()}
        if current['id']:choices[current['id']]=current
        key=key or current['id']
        _check(key in choices,'未找到这场会议')
        m=choices[key]
        record=_load(files[key]) if key in files else {}
        cfg=record.get('monitor') or monitor_config(t)
        start=m['startedAt']
        end=m.get('endedAt',time.time())
        rows=[r for r in db.history(t,d) if r['id']>=key and r['at']<=end and r['visibility']=='public' and not r.get('system')]
        reads={a:db.reads(t,a) for a in MEMBERS}
        first={a:_load(t/'first_read'/(a+'.json'),{}) for a in MEMBERS}
    samples=[]
    path=t/'usage_history.jsonl'
    if path.exists():
        for raw in reverse_lines(path):
            try:s=json.loads(raw)
            except ValueError:continue
            if s.get('at',0)<start:break
            if s.get('meetingId',key)==key and s['at']<=end and not s.get('final'):samples.append(s)
    samples.reverse()
    final=record.get('snapshot')
    if final:samples.append(final)
    result=dict(id=key,start=start,end=end,status=m['status'],mode=m['waitMode'],count=len(rows),
                meetings=[dict(id=k,at=v['startedAt']) for k,v in sorted(choices.items(),reverse=True)],
                pending=bool(m.get('finalSample') and not final),samples=len(samples),
                sampleStart=samples[0]['at'] if samples else None,sampleEnd=samples[-1]['at'] if samples else None,
                people={},highlights=[])
    for actor in ('user',*MEMBERS):
        own=[r for r in rows if r['who']==actor]
        info=result['people'][actor]=dict(count=len(own))
        if actor=='user':continue
        latencies=[]
        replies=[]
        for r in rows:
            if r['who']!='user' or r['to'] not in ('all',actor):continue
            status,stamp=reads[actor].get(r['id'],[0,None])
            at=first[actor].get(r['id'],stamp if status==2 else None)
            if r['id']!=key and at and r['at']<=at<=end:latencies.append(at-r['at'])
            response=next((x for x in own if x['reply']==r['id']),None)
            if response:replies.append(response['at']-r['at'])
        info.update(read=statistics.median(latencies) if latencies else None,readN=len(latencies),
                    reply=statistics.median(replies) if replies else None,replyN=len(replies),windows=[])
        available=[s[actor] for s in samples if s.get(actor)]
        if not final and m['status']=='ended' and not record.get('legacy') and record:
            info['coverage']='仅截止最近采样'
        info['delta']=available[-1].get('delta') if available and cfg.get('meetingId')==key else None
        info['source']='散会日志' if final else '最近采样'
        # Legacy topics have no meeting binding. Reconstruct only when the original
        # bound log agrees with a recorded in-meeting cumulative counter.
        if (not record or record.get('legacy')) and m['status']=='ended' and available and not m.get('finalSample'):
            cid=record.get('bindings',{}).get(actor) or member_id(t,actor)
            if cid and any(x.get('tokens') for x in available):
                before=historical(t,actor,cid,start)
                after=historical(t,actor,cid,end)
                matched=any(historical(t,actor,cid,s['at'])['tokens']==s[actor]['tokens']
                            for s in reversed(samples) if s[actor].get('tokens'))
                if matched and before['tokens'] and after['tokens'] and after['tokens']['total']>=before['tokens']['total']:
                    info['delta']=calc_delta(after['tokens'],before['tokens'])
                    info['source']='旧会日志回算'
                    if actor=='codex':available.append(after)
                elif available[-1].get('delta'):
                    info.update(delta=available[-1]['delta'],source='仅旧采样区间')
        if actor=='codex' and cfg.get('meetingId')==key and cfg.get('startWindows'):
            available.insert(0,dict(windows=cfg['startWindows']))
        windows={}
        for item in available:
            if actor=='agy' and any(s.get('localOnly') and s.get(actor) is item for s in samples):continue
            for w in item.get('windows',[]):windows.setdefault(w['name'],[]).append(w)
        for name,points in windows.items():
            a,b=points[0],points[-1]
            info['windows'].append(dict(name=name,first=a['remaining'],last=b['remaining'],single=len(points)<2,
                                        stamp=a.get('stamp'),lastStamp=b.get('stamp'),reset=a.get('reset')!=b.get('reset')))
    for r in rows:
        label=r['kind']
        if label not in ('决定','纠正','指令','待拍板'):
            if not re.search('不同意|不赞同|反对|分歧|异议|纠偏|勘误|质疑|争议|有误|修正|不成立|不支持',r['summary']):continue
            label='可能的分歧'
        result['highlights'].append(dict(who=r['who'],at=r['at'],kind=label,text=r['summary'],replaced=r.get('replaced',False)))
    return result

def snapshot_standalone():
    _check(gate.acquire(False),'正在读取用量，请稍后重试')
    try:
        result={}
        for name,fn in [('codex',lambda:codex(None)),('agy',lambda:agy(None))]:
            try:result[name]=fn()
            except (OSError,ValueError,KeyError,TypeError,AttributeError,subprocess.SubprocessError):
                result[name]=blank('暂时无法获取数据，请核对登录状态和本机数据源后重试。')
        return dict(at=time.time(),**result)
    finally:gate.release()

def report(t,final=None):
    source=final['monitor'] if final else monitor_config(t)
    source['sampleStarted']=time.time()
    _check(gate.acquire(False),'正在读取用量，请稍后重试')
    try:
        result={}
        delayed=final and time.time()-final['meeting']['endedAt']>60
        for name,fn in [('codex',lambda:codex(t)),('agy',lambda:agy(t))]:
            if final and (name=='codex' or delayed):
                result[name]=blank('散会后补读本地日志')
                continue
            try:result[name]=fn()
            except (OSError,ValueError,KeyError,TypeError,AttributeError,subprocess.SubprocessError):
                result[name]=blank('暂时无法获取数据，请核对登录状态和本机数据源后重试。')
        snap=dict(at=time.time(),**result)
        if source.get('enabled'):source['lastSample']=snap['at']
        return apply_and_record(t,snap,source,final)
    finally:gate.release()

STANDALONE_HTML='''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>AI 额度与 Token 监控</title><style>
:root{color-scheme:light dark;--bg:#f5f7f8;--card:#fff;--side:#eef2f4;--ink:#1c2b35;--sub:#566976;--line:#dce3e7;--brand:#11695f;--warn:#98510b}
@media(prefers-color-scheme:dark){:root{--bg:#181d22;--card:#222a32;--side:#1c232a;--ink:#e6ecf0;--sub:#a2b2be;--line:#35424e;--brand:#80d9c6;--warn:#fac789}}
body{margin:0;padding:24px;background:var(--bg);color:var(--ink);font:14px/1.6 "Segoe UI","Microsoft YaHei",sans-serif;font-variant-numeric:tabular-nums}
.wrap{max-width:760px;margin:auto}.top{display:flex;align-items:center;gap:12px;margin-bottom:16px}h1{font-size:18px;margin:0}button{padding:6px 14px;border-radius:8px;border:1px solid var(--line);background:var(--card);color:var(--brand);cursor:pointer;font:inherit}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:16px}.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:16px}
.row{display:flex;align-items:center;gap:8px}.sp{flex:1}progress{width:100%;height:6px;accent-color:var(--brand)}progress.low{accent-color:var(--warn)}
.cells{display:grid;grid-template-columns:repeat(3,1fr);gap:8px;margin-top:10px}.cell{background:var(--side);border-radius:6px;padding:6px 8px}.cell small{display:block;color:var(--sub);font-size:11px}
.note{color:var(--sub);font-size:12px;margin-top:8px}
</style></head><body><div class="wrap"><div class="top"><h1>AI 额度与 Token 监控（独立版）</h1><div class="sp"></div><span id="at" class="note"></span><button id="btn">刷新</button></div><div id="out" class="grid"></div></div><script>
const fmt=n=>typeof n!=='number'?'—':Math.abs(n)>=1e6?(n/1e6).toFixed(2)+'M':Math.abs(n)>=1e3?(n/1e3).toFixed(1)+'K':String(Math.round(n));
const dt=t=>new Date(t*1000).toLocaleString('zh-CN',{month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit',hour12:false});
async function load(){
 const b=document.getElementById('btn');b.disabled=true;b.textContent='刷新中…';
 try{
  const r=await fetch('/api/usage',{method:'POST'});const d=await r.json();
  document.getElementById('at').textContent='更新于 '+dt(d.at);
  const out=document.getElementById('out');out.replaceChildren();
  for(const [k,name] of [['codex','Codex'],['agy','反重力']]){
   const u=d[k],c=document.createElement('div');c.className='card';
   let html='<div class="row"><strong>'+name+'</strong><div class="sp"></div>';
   if(u.tokens){
    const ca=u.tokens.cached||0,fr=k==='codex'?Math.max(0,(u.tokens.input||0)-ca):(u.tokens.input||0);
    const hit=(fr+ca)>0?Math.round(ca/(fr+ca)*100):0;
    html+='<span>本会话 <b>'+fmt(u.tokens.total)+'</b> · 缓存 '+hit+'%</span></div>';
   }else html+='</div>';
   for(const w of u.windows||[]){
    const p=Math.max(0,Math.min(100,w.remaining||0));
    html+='<div style="margin-top:8px"><div class="row"><span>'+w.name+'</span><div class="sp"></div><strong>'+p.toFixed(1)+'%</strong>'+(w.reset?'<small class="note">重置 '+dt(w.reset)+'</small>':'')+'</div><progress max="100" value="'+p+'" class="'+(p<=20?'low':'')+'"></progress></div>';
   }
   if(u.tokens){
    const ca=u.tokens.cached||0,fr=k==='codex'?Math.max(0,(u.tokens.input||0)-ca):(u.tokens.input||0);
    html+='<div class="cells"><div class="cell"><small>新增输入</small><strong>'+fmt(fr)+'</strong></div><div class="cell"><small>缓存读取</small><strong>'+fmt(ca)+'</strong></div><div class="cell"><small>输出</small><strong>'+fmt(u.tokens.output||0)+'</strong></div></div>';
   }
   html+='<div class="note">'+(u.note||'')+'</div>';
   c.innerHTML=html;out.append(c);
  }
 }catch{
  document.getElementById('at').textContent='刷新失败，请重试或重新打开额度监控';
 }finally{b.disabled=false;b.textContent='刷新'}
}
// Keep the local service alive without sampling quota or calling a model.
let channel;
function connect(){channel?.close();channel=new EventSource('/events')}
window.addEventListener('pagehide',()=>channel?.close());
window.addEventListener('pageshow',connect);
document.getElementById('btn').onclick=load;load();
</script></body></html>'''

IDLE_SECONDS=180
HEARTBEAT_SECONDS=15

def serve_standalone():
    class H(BaseHTTPRequestHandler):
        def log_message(self,*a):pass
        def _send(self,text,mime='text/html',status=200):
            raw=text.encode('utf-8')
            self.send_response(status)
            self.send_header('Content-Type',mime+'; charset=utf-8')
            self.send_header('Content-Length',str(len(raw)))
            self.send_header('Cache-Control','no-store')
            self.end_headers()
            self.wfile.write(raw)
        def do_GET(self):
            self.server.active=time.monotonic()
            if self.path=='/':return self._send(STANDALONE_HTML)
            if self.path=='/events':
                self.send_response(200)
                self.send_header('Content-Type','text/event-stream')
                self.send_header('Cache-Control','no-store')
                self.end_headers()
                try:
                    while True:
                        self.wfile.write(b': alive\n\n')
                        self.wfile.flush()
                        self.server.active=time.monotonic()
                        time.sleep(HEARTBEAT_SECONDS)
                except OSError:
                    return
            self.send_error(404)
        def do_POST(self):
            self.server.active=time.monotonic()
            if self.path=='/api/usage':
                return self._send(json.dumps(snapshot_standalone(),ensure_ascii=False),'application/json')
            self.send_error(404)
    with ThreadingHTTPServer(('127.0.0.1',0),H) as srv:
        url=f'http://127.0.0.1:{srv.server_port}/'
        srv.active=time.monotonic()
        srv.timeout=min(2,HEARTBEAT_SECONDS)
        print(url,flush=True)
        opened=False
        for exe in (
            Path(os.environ.get('PROGRAMFILES(X86)',''))/'Microsoft'/'Edge'/'Application'/'msedge.exe',
            Path(os.environ.get('PROGRAMFILES',''))/'Microsoft'/'Edge'/'Application'/'msedge.exe',
            Path(shutil.which('msedge') or '') if shutil.which('msedge') else Path(''),
        ):
            if exe.is_file():
                try:
                    subprocess.Popen([str(exe),f'--app={url}','--window-size=780,560'],
                                     stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                                     creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
                    opened=True
                    break
                except OSError:pass
        if not opened:webbrowser.open(url)
        while time.monotonic()-srv.active<IDLE_SECONDS:srv.handle_request()

if __name__=='__main__':
    ap=argparse.ArgumentParser(description='独立 AI 额度与 Token 监控')
    ap.add_argument('--json',action='store_true',help='输出一次本机 Codex 与反重力用量 JSON')
    ap.add_argument('--ui',action='store_true',help='启动独立本机 Web 监控页')
    args=ap.parse_args()
    if args.ui:
        try:serve_standalone()
        except Exception:
            try:
                log=Path(__file__).resolve().parent/'.aichat'/'ui-error.log'
                log.parent.mkdir(parents=True,exist_ok=True)
                with log.open('a',encoding='utf-8') as f:
                    f.write(f'\n[{time.strftime("%Y-%m-%d %H:%M:%S")}] usage ui error\n'+traceback.format_exc())
            except OSError:pass
            raise
    else:print(json.dumps(snapshot_standalone(),ensure_ascii=False,indent=2),flush=True)
