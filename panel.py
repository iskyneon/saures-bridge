"""Single administrator HTTPS service. Never runs as root."""
import fcntl, hashlib, json, logging, os, secrets, sqlite3, ssl, subprocess
import threading, time
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
import bridge as b
from bridge import check,Stop,report,save
import catalog
from webconfig import digest,settings

ROOT=Path(__file__).resolve().parent
sessions={}
attempts={}
guard=threading.Lock()
actions=threading.Lock()
snapshot={}
qr={}
TTL=3600

def revision():
    return hashlib.sha256(Path("config.json").read_bytes()).hexdigest()

def config():
    return json.loads(Path("config.json").read_text())

def timer():
    try:
        return subprocess.run(["systemctl","is-active","--quiet","saures-bridge.timer"],timeout=3).returncode==0
    except (OSError,subprocess.TimeoutExpired):
        return False

def history():
    if not Path("journal.db").exists():
        return []
    with sqlite3.connect("file:journal.db?mode=ro",uri=True) as db:
        if not db.execute("select 1 from sqlite_master where name='journal'").fetchone():
            return []
        rows=db.execute("select k,state,vals from journal order by rowid desc limit 200")
        return [dict(period=m,portal=p,account=a,counter=c,status=status,vals=json.loads(vals))
                for k,status,vals in rows for m,p,a,c in [json.loads(k)]]

def state(cfg):
    return dict(routes=catalog.public_routes(cfg),objects=cfg["objects"],enabled=cfg["enabled"],
                revision=revision(),timer=timer(),journal=history(),host=settings()["ip"],port=settings()["port"],
                email=Path("notify.txt").read_text().strip() if Path("notify.txt").exists() else "",
                version=(ROOT/"VERSION").read_text().strip(),
                logins=dict(saures=cfg["saures"]["email"],mes=cfg.get("mes",{}).get("login",""),mos=Path("cookies.json").exists()))

def qr_action(token,cmd,body):
    global qr
    if cmd=="qr":
        import qrcode
        client=b.MosRuClient()
        code=qrcode.QRCode(border=4)
        code.add_data(client.start_qr_session()["link"])
        qr=dict(owner=token,client=client,expires=time.monotonic()+180,step="wait")
        return dict(step="wait",matrix=code.get_matrix())
    check(qr.get("owner")==token and qr["expires"]>time.monotonic(),"Время входа истекло. Получите новый QR.")
    c=qr["client"]
    if qr["step"]=="wait":
        step=c.poll_qr()
        check(step!="needRefresh","Запросите новый QR")
        if step!="needComplete":
            return dict(step="wait")
        qr["step"]=c.complete_qr_auth()
        if qr["step"]=="sms_required":
            c.request_sms_code()
    elif qr["step"] in ("sms_required","totp_required"):
        code=body.get("code","")
        check(code.isdigit() and 4<=len(code)<=10,"Введите код")
        if qr["step"]=="sms_required":
            c.submit_sms_and_trust(code)
        else:
            c.submit_totp(code)
        qr["step"]="done"
    if qr["step"]=="done":
        c.warm_session()
        c.authorize_ed()
        c.list_places()
        save("cookies.json",c.get_session_cookies())
        qr={}
        snapshot.clear()
        return dict(step="done")
    check(qr["step"] in ("totp_required","sms_required"),"Неизвестный шаг входа")
    return dict(step=qr["step"])

def dispatch(cmd,body,token):
    cfg=config()
    if cmd=="state":
        return state(cfg)
    if cmd=="refresh":
        snapshot.clear()
        snapshot.update(catalog.load(cfg))
        snapshot["config"]=revision()
        return dict(state=state(cfg),catalog=catalog.public_snapshot(snapshot))
    if cmd in ("qr","poll"):
        check(not cfg["enabled"],"Сначала приостановите передачу")
        return qr_action(token,cmd,body)
    if cmd=="pause":
        prior=revision()
        cfg["enabled"]=False
        save("config.json",cfg)
        if snapshot.get("config")==prior:
            snapshot["config"]=revision()
        return state(cfg)
    check(body.get("config")==revision(),"Настройки изменились, обновите страницу")
    if cmd=="credentials":
        check(not cfg["enabled"],"Сначала приостановите передачу")
        p=body["provider"]
        check(p in ("mes","saures"),"Неизвестный сервис")
        login=body["login"].strip()
        check(login and body["password"],"Введите логин и пароль")
        if p=="mes":
            cfg[p]=dict(login=login,password=body["password"])
            b.Mes(cfg)
        else:
            cfg[p]=dict(email=login,password=body["password"])
            b.Saures.session_file.unlink(missing_ok=True)
            b.Saures(cfg).call("user/objects")
        save("config.json",cfg)
        snapshot.clear()
        return state(cfg)
    if cmd in ("report","heat"):
        import io, contextlib, report as diagnostics
        out=io.StringIO()
        with contextlib.redirect_stdout(out):
            (diagnostics.inspect if cmd=="report" else diagnostics.heat)(cfg)
        return dict(text=out.getvalue())
    if cmd=="notify":
        from notifications import configure
        check(body.get("confirmed") is True,"Подтвердите настройку")
        configure(body["email"].strip())
        return state(cfg)
    if cmd=="send":
        check(body.get("confirmed") is True,"Подтвердите отправку")
        results=b.evaluate(cfg,"send")
        from notifications import notify
        try:
            notify([str(x["object"])+" · "+x["kind"]+" · "+x["text"] for x in results])
        except Exception:
            results.append(dict(kind="Уведомления",ok=False,text="Не удалось отправить письмо"))
        return dict(state=state(cfg),results=results)
    if cmd in ("preview","save","recover"):
        check(snapshot.get("config")==revision(),"Обновите данные перед сопоставлением")
        check((b.now()-b.datetime.fromisoformat(snapshot["stamp"])).total_seconds()<1800,"Обновите данные, прошло 30 минут")
        if cmd=="recover":
            check(not catalog.public_routes(cfg) and body["revision"]==snapshot["revision"],"Проверьте сохранённые привязки")
            body=catalog.suggest(snapshot,body["objects"])
            catalog.propose(cfg,snapshot,body)
            return dict(links=body["links"])
        proposed=catalog.propose(cfg,snapshot,body)
        if cmd=="preview":
            return dict(routes=catalog.public_routes(proposed))
        check(body.get("confirmed") is True,"Подтвердите изменения")
        save("config.previous.json",cfg)
        save("config.json",proposed)
        snapshot["config"]=revision()
        return state(proposed)
    if cmd in ("check","enable"):
        results=b.evaluate(cfg,cmd)
        if cmd=="enable":
            check(body.get("confirmed") is True,"Подтвердите включение")
            check(all(r.get("heat_verified") is True for r in cfg["routes"] if r["type"]==13),"Не подтверждено тепло")
            if all(x["ok"] for x in results):
                prior=revision()
                cfg["enabled"]=True
                save("config.json",cfg)
                if snapshot.get("config")==prior:
                    snapshot["config"]=revision()
        return dict(state=state(cfg),results=results)
    raise Stop("Неизвестное действие")

def action(cmd,body,token):
    if not actions.acquire(blocking=False):
        raise Stop("Выполняется другой запрос, подождите")
    try:
        with open("bridge.lock","a") as lock:
            try:
                fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError:
                raise Stop("Выполняется проверка или отправка")
            return dispatch(cmd,body,token)
    finally:
        actions.release()

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*a):
        pass
    def reply(self,status,data,mime="application/json",cookie=None):
        raw=data if isinstance(data,bytes) else json.dumps(data,ensure_ascii=False,allow_nan=False).encode()
        self.send_response(status)
        self.send_header("Content-Type",mime+"; charset=utf-8")
        self.send_header("Content-Length",str(len(raw)))
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Content-Security-Policy","default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; form-action 'self'; object-src 'none'; base-uri 'none'")
        self.send_header("Referrer-Policy","no-referrer")
        if cookie is not None:
            self.send_header("Set-Cookie",f"__Host-bridge={cookie}; HttpOnly; Secure; SameSite=Strict; Path=/; Max-Age={TTL if cookie else 0}")
        self.end_headers()
        self.wfile.write(raw)
    def do_GET(self):
        static={"/":("dashboard.html","text/html"),"/app.js":("app.js","text/javascript"),"/style.css":("style.css","text/css")}
        if self.path not in static:
            return self.reply(404,{})
        name,mime=static[self.path]
        self.reply(200,(ROOT/name).read_bytes(),mime)
    def do_POST(self):
        try:
            n=int(self.headers.get("Content-Length",0))
            check(0<n<=65536,"Неверная длина запроса")
            raw=self.rfile.read(n)
            if (self.path!="/api" or self.headers.get("X-Bridge")!="1" or
                self.headers.get("Origin")!="https://"+self.headers.get("Host","") or
                self.headers.get_content_type()!="application/json" or self.headers.get("Transfer-Encoding")):
                return self.reply(403,{})
            body=json.loads(raw)
            cmd=body["cmd"]
            token=SimpleCookie(self.headers.get("Cookie","")).get("__Host-bridge")
            token=token.value if token else ""
            t=time.monotonic()
            with guard:
                for k in list(sessions):
                    if sessions[k]<=t:
                        sessions.pop(k)
                if cmd=="login":
                    peer=self.client_address[0]
                    recent=[stamp for stamp in attempts.get(peer,[]) if t-stamp<120]
                    if len(recent)>=6:
                        return self.reply(429,dict(error="Повторите вход через две минуты"))
                    attempts[peer]=recent+[t]
                    c=settings()
                    if not (body.get("user")=="admin" and secrets.compare_digest(c["hash"],digest(body["password"],c["salt"]))):
                        return self.reply(401,dict(error="Проверьте логин и пароль"))
                    attempts.pop(peer,None)
                    token=secrets.token_urlsafe(32)
                    sessions[token]=t+TTL
                    return self.reply(200,{},cookie=token)
                if token not in sessions:
                    return self.reply(401,dict(error="Войдите в кабинет"))
                if cmd=="logout":
                    sessions.pop(token,None)
                    return self.reply(200,{},cookie="")
            return self.reply(200,action(cmd,body,token))
        except (BrokenPipeError,ConnectionResetError):
            return
        except Exception as exc:
            self.reply(400,dict(error=report(exc)))

class Server(ThreadingHTTPServer):
    def get_request(self):
        sock,peer=super().get_request()
        sock.settimeout(15)
        return sock,peer
    def finish_request(self,sock,peer):
        with self.context.wrap_socket(sock,server_side=True) as tls:
            super().finish_request(tls,peer)

def serve():
    os.umask(0o077)
    logging.disable(logging.CRITICAL)
    c=settings()
    s=Server((c["ip"],c["port"]),Handler)
    s.context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    s.context.minimum_version=ssl.TLSVersion.TLSv1_2
    s.context.load_cert_chain("web.crt","web.key")
    s.serve_forever()

if __name__=="__main__":
    serve()
