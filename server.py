import ctypes, json, os, secrets, shutil, subprocess, time, threading, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import store as db

TOKEN=secrets.token_urlsafe(32)
_monitor_wake=threading.Event()

def open_app_window(url,width=1280,height=820):
    candidates=[
        Path(os.environ.get('PROGRAMFILES(X86)',''))/'Microsoft'/'Edge'/'Application'/'msedge.exe',
        Path(os.environ.get('PROGRAMFILES',''))/'Microsoft'/'Edge'/'Application'/'msedge.exe',
        Path(os.environ.get('PROGRAMFILES',''))/'Google'/'Chrome'/'Application'/'chrome.exe',
        Path(os.environ.get('PROGRAMFILES(X86)',''))/'Google'/'Chrome'/'Application'/'chrome.exe',
    ]
    for name in ('msedge','chrome'):
        found=shutil.which(name)
        if found:candidates.append(Path(found))
    for exe in candidates:
        if exe.is_file():
            try:
                subprocess.Popen([str(exe),f'--app={url}',f'--window-size={width},{height}'],
                                 stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                                 creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
                return True
            except OSError:
                continue
    webbrowser.open(url)
    return False

def pid_alive(pid):
    if not isinstance(pid,int) or pid<=0:return False
    try:
        k32=ctypes.windll.kernel32
        h=k32.OpenProcess(0x1000,False,pid)
        if not h:return False
        try:
            code=ctypes.c_ulong()
            if k32.GetExitCodeProcess(h,ctypes.byref(code)):
                return code.value==259
            return True
        finally:
            k32.CloseHandle(h)
    except (OSError,AttributeError):
        return True

def waiting_state(t):
    out={}
    now=time.time()
    for actor in db.MEMBERS:
        p=t/'waiting'/f'{actor}.json'
        if not p.exists():continue
        try:info=db.load(p,{})
        except (OSError,ValueError):info={}
        pid=info.get('pid')
        until=info.get('until',0)
        if pid_alive(pid):
            # The listener owns cleanup. It may be applying a new deadline.
            if until is None or until>now:
                out[actor]=dict(since=info.get('since',now),until=until,meetingId=info.get('meetingId',''))
        else:
            try:p.unlink()
            except OSError:pass
    return out

def api(op,data):
    if op=='create':return db.create(data['project'],data['title'])
    if op=='list':return db.catalog_summary()
    t=db.find(data['topic'])
    if op=='recap':
        import usage
        return usage.recap(t,data.get('meetingId'))
    if op=='meetingControl':
        m=db.meeting_control(t,data)
        if m.get('finalSample'):_monitor_wake.set()
        return m
    if op=='respondRequest':return db.respond_request(t,data)
    if op=='presets':return db.update_presets(t,data.get('items'),data.get('revision'))
    if op=='archive':return db.archive_topic(t,data.get('archived'),data.get('revision'))
    if op=='usage':
        db.ensure_open(t)
        import usage
        return usage.report(t)
    if op=='monitor':
        import usage
        st=usage.set_monitor(t,bool(data.get('enabled')))
        if st['enabled']:_monitor_wake.set()
        return st
    if op=='target':return db.set_target_dir(t,data.get('targetDir',''))
    if op in ('sync','syncPreview'):
        return db.sync_decisions(t,expected=data.get('decisionVersion'),preview=op=='syncPreview',
                                 token=data.get('token',''),overwrite=data.get('overwrite',False),adr=data.get('adr'))
    if op in ('stageConfirm','stageReject'):
        return db.review_stage(t,data['id'],op=='stageConfirm')
    if op=='discussion':
        result=db.manage(t,data)
        if data.get('action')=='meeting' and data.get('monitor'):_monitor_wake.set()
        return result
    if op=='poll':
        import usage
        with db.lock():
            stamp=[p.stat().st_mtime_ns if p.exists() else 0 for p in
                   [db.ROOT/'views.json',t/'stage.json',t/'messages',t/'discussion.json',t/'state.json',t/'timeouts.json',t/'monitor.json',t/'usage_latest.json',
                    t/'waiting',*[t/'waiting'/(a+'.json') for a in db.MEMBERS],
                    db.ROOT/'config.json',*(db.ROOT/'topics').glob('*/state.json'),*[t/'read_state'/(a+'.json') for a in db.ROLES]]]
            waiting=waiting_state(t)
            version='-'.join(map(str,stamp))+'|'+','.join(waiting)
            if data.get('version')==version:return None
            settings=db.discussion(t)
            rows=db.history(t,settings)
            count=max(50,int(data.get('limit',50)))
            pending=[r for r in rows if r['kind']=='待拍板' and not r['replaced']]
            reads={a:db.reads(t,a) for a in db.ROLES}
            clarifications=db.clarification_list(t,rows,reads)
            unresolved={c['id'] for c in clarifications}
            current=settings['round']
            if current:
                unresolved.update(r['id'] for r in rows if r.get('roundId')==current['id'])
            visible=[m for m in rows[:-count] if m['id'] in unresolved]+rows[-count:]
            current_state=db.state(t)
            progress=db.completed_rounds(rows,settings,current_state)
            return dict(meeting=db.meeting_info(settings,rows),completedRounds=progress,presets=db.presets(),stage=db.stage_state(t),discussion=db.public_settings(settings),requirements=[r for r in rows if r['kind'] in db.FORMAL and not r['replaced']],
                        decisionVersion=db.decision_version(rows),clarifications=clarifications,
                        timeouts=db.load(t/'timeouts.json',{}),waiting=waiting,
                        monitor=usage.monitor_state(t),usage=usage.latest_usage(t),usageHistory=usage.history_records(t,8),
                        folder=str(db.BASE),version=version,catalog=db.catalog_summary(),state=current_state,rows=visible,total=len(rows),
                        reminder=progress>=settings['rounds'] if settings.get('limitAfter') or settings['stopAtLimit'] else db.reminder(rows,settings['rounds']),pending=pending,decisions=[r for r in rows if r['kind'] in ('决定','纠正') and not r['replaced']],
                        reads=reads)
    if op=='send':
        if data['kind'] in db.FORMAL:
            db.check(data.get('decisionVersion'),'请刷新工作台，核对当前决定后提交')
        return db.send(t,'user',data['body'],data['kind'],data['to'],data['reply'],urgent=data['urgent'],
                       version=data.get('decisionVersion'),mode=data.get('mode') or '',target=data.get('targetId') or '',
                       discussion_revision=data.get('discussionRevision'))
    if op=='read':
        with db.lock():
            row=db.read(t,data['key'])
            db.mark(t,'user',row['id'],2)
            return row
    if op=='pause':return db.pause(t,bool(data['paused']),data.get('reason',''))
    if op=='handoff':
        with db.lock():
            return db.handoff(t,preview=data.get('preview',False),expected=data.get('decisionVersion'),adr=data.get('adr'))
    raise ValueError('未知操作')

def monitor_loop(stop_event):
    import usage
    while not stop_event.is_set():
        try:
            for item in db.catalog():
                if stop_event.is_set():break
                try:t=db.find(item['id'])
                except ValueError:continue
                for job in (t/'pending_samples').glob('*.json'):
                    try:usage.finish_sample(t,job)
                    except (OSError,ValueError):pass
                st=usage.monitor_state(t)
                if not st['enabled'] or db.state(t)['archived']:continue
                latest=usage.latest_usage(t)
                cfg=usage.monitor_config(t)
                due=not latest or latest.get('meetingId')!=cfg.get('meetingId') or (time.time()-float(cfg.get('lastSample',latest.get('at',0))))>=st['interval']
                if not due and cfg.get('meetingId'):usage.fill_baseline(t,cfg)
                if due:
                    try:usage.report(t)
                    except (OSError,ValueError):pass
        except (OSError,ValueError):pass
        _monitor_wake.wait(15)
        _monitor_wake.clear()

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def respond(self,content,mime='application/json',status=200):
        raw=content.encode()
        self.send_response(status)
        self.send_header('Content-Type',mime+'; charset=utf-8')
        self.send_header('Content-Length',str(len(raw)))
        self.send_header('Cache-Control','no-store')
        self.send_header('Content-Security-Policy',"default-src 'self'; img-src 'self' data:; frame-ancestors 'none'; object-src 'none'; base-uri 'none'")
        self.send_header('X-Content-Type-Options','nosniff')
        self.end_headers()
        self.wfile.write(raw)
    def valid(self):return self.headers.get('Host')==self.server.host
    def do_GET(self):
        types={'/':'text/html','/app.js':'text/javascript','/app.css':'text/css'}
        if not self.valid() or self.path not in types:return self.send_error(404)
        self.server.active=time.monotonic()
        name='index.html' if self.path=='/' else self.path[1:]
        self.respond((db.BASE/name).read_text(encoding='utf8').replace('SESSION_TOKEN',TOKEN),types[self.path])
    def do_POST(self):
        if not (self.valid() and self.headers.get('X-Session')==TOKEN and
                self.headers.get('Origin')=='http://'+self.server.host and self.path.startswith('/api/')):
            return self.send_error(403)
        self.server.active=time.monotonic()
        try:
            n=int(self.headers['Content-Length'])
            db.check(n>0,'缺少请求内容')
            obj=api(self.path[5:],json.loads(self.rfile.read(n)))
            self.respond(json.dumps(obj,ensure_ascii=False))
        except (OSError,ValueError,TypeError,KeyError,AttributeError) as err:
            self.respond(json.dumps(str(err),ensure_ascii=False),status=400)

def make():
    srv=ThreadingHTTPServer(('127.0.0.1',0),Handler)
    srv.host='127.0.0.1:'+str(srv.server_port)
    srv.active=time.monotonic()
    return srv

def start():
    stop_event=threading.Event()
    threading.Thread(target=monitor_loop,args=(stop_event,),daemon=True).start()
    try:
        with make() as srv:
            url='http://'+srv.host+'/'
            print(url,flush=True)
            open_app_window(url)
            srv.timeout=2
            while time.monotonic()-srv.active<180:srv.handle_request()
    finally:
        stop_event.set()
        _monitor_wake.set()


