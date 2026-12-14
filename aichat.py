import argparse,json,os,re,time,sys,traceback
import re
from pathlib import Path
import store as db

def brief_message(m):
    # Keep identifiers usable for replies. Never truncate message bodies.
    result={k:m[k] for k in ('id','who','kind','reply','urgent','supersedes','mode') if m.get(k)}
    for k in ('role','roundId','independent','view','instruction','visibility'):
        if k in m and (k!='visibility' or m[k]!='public'):result[k]=m[k]
    if m.get('to')!='all':result['to']=m['to']
    if 'body' in m:result['body']=m['body']
    else:result['summary']=m['summary']
    return result

def compact(value):
    if isinstance(value,list):return [brief_message(m) for m in value]
    if 'message_data' in value:return {'message_data':brief_message(value['message_data'])}
    return value

def show(value):
    print(json.dumps(value,ensure_ascii=False,separators=(',',':')),flush=True)
def protocol(t,d):
    m=db.meeting(d)
    return dict(meetingId=m['id'],meeting=m['status'],awaitingHost=m['awaitingHost'],
                waitMode=m['waitMode'],rounds=d['rounds'],completedRounds=db.completed_rounds(db.history(t,d),d,db.state(t)),exit_allowed=not db.live(d),
                next='stop' if not db.live(d) else 'wait' if m['awaitingHost'] or m['status']=='paused' else 'reply_or_wait')

def incoming(t,actor):
    seen=db.reads(t,actor)
    d=db.discussion(t)
    m=db.meeting(d)
    if m['status'] in ('paused','ended'):return []
    def available(row):
        if not db.live(d):return True
        if row['id']<m['id']:return False
        if row['who']=='user':return True
        return not m['awaitingHost'] and row['id']>m['peerAfter']
    rows=[r for r in db.agent_rows(t,actor) if available(r)
          and not (r.get('role') in ('question','redo') and not r.get('independent'))
          and r['who']!=actor and r['to'] in ('all',actor)
          and not r['replaced'] and seen.get(r['id'],[0])[0]<2]
    if db.live(d):
        return sorted(rows,key=lambda r:(r['who']!='user',r['id']!=m['peerAfter']))
    return sorted(rows,key=lambda r:(r['who']!='user',not r['urgent'],r['id']))

def batch_packet(t,actor,d,brief,rows):
    # Control messages and independent answers must keep their own instructions.
    def separate(r):
        return r['kind'] in db.FORMAL or r.get('role') or r.get('system') or r.get('urgent') or r['kind']=='待拍板'
    messages=[]
    size=0
    for row in rows[:3]:
        if messages and (row['who']!=rows[0]['who'] or separate(row)):break
        msg=db.agent_read(t,actor,row['id'])
        size+=len(msg['body'])
        if messages and size>4000:break
        messages.append(brief_message(msg) if brief else msg)
        if separate(row):break
    rest=rows[len(messages):]
    users=sum(r['who']=='user' for r in rest)
    result=dict(status='RECEIVED',protocol=protocol(t,d),remaining=dict(user=users,peer=len(rest)-users))
    if users:result['protocol']['next']='read_more'
    if len(messages)==1:result['message_data']=messages[0]
    else:result['messages']=messages
    for msg in messages:db.mark(t,actor,msg['id'],2)
    return result

def meeting_wait(t,actor,d,brief,sent=None,batch=False):
    m=db.meeting(d)
    epoch=m.get('waitEpoch',0)
    duration=db.WAIT_SECONDS[m['waitMode']]
    deadline=time.monotonic()+duration if duration else None
    path=t/'waiting'/(actor+'.json')
    now=time.time()
    meta={'sent':sent} if sent else {}
    with db.lock():
        record=dict(pid=os.getpid(),since=now,until=now+duration if duration else None,meetingId=m['id'])
        db.save(path,record)
    try:
        previous=None
        rescan=0
        while True:
            current=((t/'messages').stat().st_mtime_ns,(t/'discussion.json').stat().st_mtime_ns,
                     (t/'read_state'/(actor+'.json')).stat().st_mtime_ns if (t/'read_state'/(actor+'.json')).exists() else 0)
            expired=deadline is not None and time.monotonic()>=deadline
            if previous!=current or expired or time.monotonic()>=rescan:
                with db.lock():
                    if db.load(path,{}).get('pid')!=os.getpid():
                        return show(dict(status='LISTENER_REPLACED',**meta))
                    settings=db.discussion(t)
                    session=db.meeting(settings)
                    if session['id']!=m['id'] or not db.live(settings):
                        return show(dict(status='MEETING_ENDED',meetingId=m['id'],exit_allowed=True,**meta))
                    if epoch!=session.get('waitEpoch',0):
                        epoch=session.get('waitEpoch',0)
                        duration=db.WAIT_SECONDS[session['waitMode']]
                        start=max(now,session['waitChangedAt'])
                        until=start+duration if duration else None
                        deadline=time.monotonic()+until-time.time() if until else None
                        record.update(until=until)
                        db.save(path,record)
                    if session['status']=='active':
                        rows=db.meeting_unread(t,actor,settings) if batch else incoming(t,actor)
                        if rows and batch:
                            return show(dict(batch_packet(t,actor,settings,brief,rows),**meta))
                        if rows:
                            key=rows[0]['id']
                            msg=db.agent_read(t,actor,key)
                            db.mark(t,actor,key,2)
                            return show(dict(status='RECEIVED',message_data=brief_message(msg) if brief else msg,
                                             protocol=protocol(t,settings),**meta))
                    # Resolve an expiring timer and any simultaneous switch under one lock.
                    if deadline is not None and time.monotonic()>=deadline:
                        records=db.load(t/'timeouts.json',{})
                        records[actor]=time.time()
                        db.save(t/'timeouts.json',records)
                        return print('STATUS: TIMEOUT_NO_MESSAGE')
                    previous=current
                    rescan=time.monotonic()+15
            time.sleep(.12)
    finally:
        with db.lock():
            if db.load(path,{}).get('pid')==os.getpid():
                try:path.unlink()
                except OSError:pass



def receive(t,actor,timeout,brief=False,*,auto_epoch=None,sent=None):
    def cancelled(d):
        return auto_epoch is not None and (not d['autoWait'] or d.get('waitEpoch',0)!=auto_epoch)
    def stopped():
        return show(dict(status='AUTO_WAIT_OFF',sent=sent))
    now=time.time()
    deadline=time.monotonic()+timeout
    previous=None
    rescan=0
    wpath=t/'waiting'/f'{actor}.json'
    with db.lock():
        db.save(wpath,dict(pid=os.getpid(),since=now,until=now+timeout))
    try:
        while True:
            s=db.state(t)
            if s['paused']:
                packet={'status':'PAUSED','reason':s['reason']}
                if sent:packet['sent']=sent
                return show(packet)
            settings=db.discussion(t)
            if db.live(settings):return meeting_wait(t,actor,settings,brief,sent)
            if cancelled(settings):return stopped()
            version=((t/'messages').stat().st_mtime_ns,s['revision'],settings['revision'])
            if previous!=version or time.monotonic()>=rescan:
                with db.lock():
                    if db.state(t)['paused']:continue
                    if auto_epoch is not None and cancelled(db.discussion(t)):return stopped()
                    rows=incoming(t,actor)
                    if rows:
                        key=rows[0]['id']
                        msg=db.agent_read(t,actor,key)
                        db.mark(t,actor,key,2)
                        packet={'status':'RECEIVED','message_data':msg,'received_ns':str(time.time_ns())}
                        return show(compact(packet) if brief else packet)
                    previous=version
                    rescan=time.monotonic()+3
            left=deadline-time.monotonic()
            if left<=0:
                with db.lock():
                    path=t/'timeouts.json'
                    record=db.load(path,{})
                    record[actor]=time.time()
                    db.save(path,record)
                return print('STATUS: TIMEOUT_NO_MESSAGE')
            time.sleep(min(left,.08))
    finally:
        with db.lock():
            if db.load(wpath,{}).get('pid')==os.getpid():
                try:wpath.unlink()
                except OSError:pass

def with_unread(t,actor,result):
    try:pending=incoming(t,actor)
    except (OSError,ValueError):return dict(result,unread=None)
    if pending:
        users=sum(m['who']=='user' for m in pending)
        result['unread']=dict(user=users,peer=len(pending)-users)
    return result

def publish(t,a):
    def send(body):
        body=body.replace('\r\n','\n')
        if a.action=='stage':return db.submit_stage(t,a.actor,body)
        return db.send(t,a.actor,body,a.kind,a.to,a.reply,a.summary,session_id=a.session,batch=a.batch)

    if a.stdin:
        db.check(not sys.stdin.isatty(),'请通过管道传入 UTF-8 正文')
        return send(sys.stdin.buffer.read().decode('utf-8-sig'))
    if not a.file:return send(a.value)
    folder=t/'drafts'/a.actor
    name=a.file
    db.check(re.fullmatch(r'[\w-]+\.md',name) and not Path(name).is_reserved(),
             '请仅指定草稿文件名，例如 draft.md')
    path=folder/name
    archive=folder/'archive'
    db.check(folder.resolve()==folder and archive.resolve()==archive and
             not path.is_symlink() and path.resolve()==path,'草稿路径不能包含链接')
    archive.mkdir(parents=True,exist_ok=True)
    # Claim this exact file once. A concurrent sender cannot consume it twice.
    with db.lock():
        claim=folder/(db.next_key()+'.sending.md')
        db.check(path.is_file() and path.stat().st_nlink==1,'草稿不存在、已发送或为链接')
        body=path.read_text(encoding='utf-8-sig')
        path.rename(claim)
    try:
        key=send(body)
    except Exception:
        if not path.exists():claim.rename(path)
        raise
    try:claim.rename(archive/(key+'-'+name))
    except OSError:print(f'已提交 #{key}，归档失败，勿重发：{claim}',file=sys.stderr)
    return key

def main():
    p=argparse.ArgumentParser()
    p.add_argument('action',choices=['ui','topics','status','join','inbox','read','send','stage','wait','done','clarify'])
    p.add_argument('topic',nargs='?',default='')
    p.add_argument('actor',choices=['codex','agy'],nargs='?')
    p.add_argument('value',nargs='?',default='')
    p.add_argument('--timeout',type=int,choices=db.TIMEOUTS,default=None)
    p.add_argument('--kind',choices=['讨论','提问','建议','待拍板'],default='讨论')
    p.add_argument('--to',choices=['all','codex','agy','user'],default='all')
    p.add_argument('--brief',action='store_true',help='减少重复字段，保留正文和引用')
    p.add_argument('--batch',action='store_true',help='会中同一发件人的普通消息按时间顺序合并，最多三条')
    wait_opt=p.add_mutually_exclusive_group()
    wait_opt.add_argument('--wait',action='store_true',help='发送成功后立即等待一条新消息')
    wait_opt.add_argument('--no-wait',action='store_true',help='本次发送后不自动等待')
    p.add_argument('--reply',default='')
    p.add_argument('--summary',default='')
    p.add_argument('--need',default='')
    p.add_argument('--why',default='')
    p.add_argument('--meeting-id',default='')
    source=p.add_mutually_exclusive_group()
    source.add_argument('--file',nargs='?',const='draft.md',help='当前议题 drafts/身份/ 下的 Markdown 文件名')
    source.add_argument('--stdin',action='store_true',help='读取 UTF-8 标准输入')
    a=p.parse_args()
    if (a.need or a.why) and a.action!='clarify':p.error('--need/--why 仅用于 clarify')
    if a.file is not None or a.stdin:
        if a.action not in ('send','stage') or a.value or a.file=='':p.error('send/stage 只能选一种正文来源')
    if (a.wait or a.no_wait) and a.action!='send':p.error('--wait/--no-wait 仅用于 send')
    if a.batch and a.action not in ('join','wait','send'):p.error('--batch 仅用于会中 join/wait/send')
    if a.action=='ui':
        try:
            import server
            return server.start()
        except Exception:
            try:
                log=db.ROOT/'ui-error.log'
                log.parent.mkdir(parents=True,exist_ok=True)
                with log.open('a',encoding='utf-8') as f:
                    f.write(f'\n[{time.strftime("%Y-%m-%d %H:%M:%S")}] aichat ui error\n'+traceback.format_exc())
            except OSError:pass
            raise
    if a.action=='topics':return show(db.catalog())
    t=db.find(a.topic)
    s=db.state(t)
    d=db.discussion(t)
    a.timeout=a.timeout or d['timeout']
    if a.action=='status':
        return show(dict(s,meeting=db.meeting(d),mode=d['mode'],rounds=d['rounds'],timeout=d['timeout'],
                         phase=d['round']['status'] if d['round'] else None))
    if a.actor in ('codex','agy') and (db.BASE/'usage.py').is_file():
        try:
            import usage
            if a.actor=='codex':usage.bind(t)
            else:usage.bind_agy(t)
            if db.live(d) and (not a.meeting_id or a.meeting_id==db.meeting(d)['id']):
                usage.register_member(t,a.actor,db.meeting(d)['id'])
        except (OSError,ValueError,ImportError):
            print('本次用量关联失败，通信继续',file=sys.stderr)
    if not a.actor:p.error('需要身份 codex 或 agy')
    if s['paused']:return show({'status':'PAUSED','reason':s['reason']})
    session=db.meeting(d)
    if a.meeting_id and a.meeting_id!=session['id']:return show(dict(status='MEETING_ENDED',exit_allowed=True))
    if session['status']=='ended' and a.action not in ('read','done'):
        return show(dict(status='MEETING_ENDED',exit_allowed=True))
    if (a.action=='join' or a.batch) and not db.live(d):return show(dict(status='NOT_STARTED'))
    if db.live(d):
        if a.action in ('wait','join'):return meeting_wait(t,a.actor,d,a.brief,batch=a.batch)
        if a.action=='send' and a.no_wait and session['waitMode']=='continuous':
            return show(dict(status='WAIT_REQUIRED',sent=False,protocol=protocol(t,d)))
        if (session['status']=='paused' or session['awaitingHost']) and a.action not in ('done','stage'):
            return show(dict(status='HOST_ONLY',sent=False,protocol=protocol(t,d)))
    if a.action=='wait':return receive(t,a.actor,a.timeout,a.brief)
    if a.action in ('send','stage'):
        a.session=session['id']
        try:sent=publish(t,a)
        except db.HostUnread:
            return show(dict(status='HOST_UNREAD',sent=False,protocol=dict(protocol(t,d),next='read_more')))
        if db.live(d) and a.action=='send' and not a.no_wait:
            return meeting_wait(t,a.actor,d,a.brief,sent,batch=a.batch)
        if db.live(d):return show(dict(sent=sent,protocol=protocol(t,d)))
        if a.action=='send' and (a.wait or (not a.no_wait and d.get('autoWait'))):
            return receive(t,a.actor,a.timeout,a.brief,
                           auto_epoch=None if a.wait else d.get('waitEpoch',0),sent=sent)
        with db.lock():return show(with_unread(t,a.actor,{'sent':sent}))
    with db.lock():
        if a.action=='inbox':
            rows=incoming(t,a.actor)
            for m in rows:db.mark(t,a.actor,m['id'],1)
            output=compact(rows) if a.brief else rows
            if db.live(d):return show(dict(messages=output,protocol=protocol(t,d)))
            return show(output)
        matches=[m['id'] for m in db.agent_rows(t,a.actor) if a.value and m['id'].endswith(a.value)]
        db.check(len(matches)==1,'编号不存在或不唯一，请用完整编号')
        key=matches[0]
        m=db.agent_read(t,a.actor,key)
        if a.action=='clarify':
            info=db.clarify(t,a.actor,key,a.need.strip(),a.why.strip())
            if db.live(d):return show(dict(status='clarify',requestId=info['requestId'],protocol=dict(protocol(t,d),next='wait')))
            return show(with_unread(t,a.actor,{'status':'clarify'}))
        db.mark(t,a.actor,key,{'read':2,'done':4}[a.action])
        if db.live(d):
            packet=dict(status=a.action,protocol=protocol(t,d))
            if a.action=='read':packet['message_data']=brief_message(m) if a.brief else m
            return show(packet)
        show({'message_data':brief_message(m) if a.brief else m} if a.action=='read' else with_unread(t,a.actor,{'status':a.action}))
if __name__=='__main__':
    try:main()
    except (ValueError,OSError) as ex:sys.exit(str(ex))
