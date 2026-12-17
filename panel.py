import html, json, secrets, sqlite3, subprocess, sys
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

TOKEN=secrets.token_urlsafe(32)
ORIGIN="http://127.0.0.1:8787"
def masked(value):
    return "••"+(str(value)[-4:] if len(str(value))>4 else "")

def render(result=""):
    cfg=json.loads(Path("config.json").read_text())
    rows=[]
    if Path("journal.db").exists():
        with sqlite3.connect("file:journal.db?mode=ro",uri=True) as db:
            for k,status,vals in db.execute("select k,state,vals from journal order by rowid desc limit 100"):
                month,p,a,c=json.loads(k)
                rows.append([month,p,masked(a),c or "Электричество",vals,
                             "Подтверждено" if status=="confirmed" else "Нужна сверка"])
    def esc(x):
        return html.escape(str(x))
    def table(headers,items):
        return ("<table><tr>"+"".join("<th>"+esc(h)+"</th>" for h in headers)+"</tr>"+
            "".join("<tr>"+"".join("<td>"+esc(v)+"</td>" for v in row)+"</tr>" for row in items)+"</table>")
    links=[[cfg["objects"].index(r["object"])+1,r.get("kind","Электричество"),r["sn"],r["portal"],masked(r["account"]),r["indices"]]
           for r in cfg["routes"] if r["object"] in cfg["objects"]]
    state="Разрешена" if cfg["enabled"] else "Отключена"
    return f"""<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>SAURES Bridge</title><style>
body{{font:15px system-ui;color:#17283f;background:#f4f7fb;max-width:980px;margin:5vh auto;padding:16px}}
section{{background:white;padding:22px;border:1px solid #dfe6ef;border-radius:16px;overflow:auto;margin:20px 0}}
table{{width:100%;border-collapse:collapse;text-align:left}}td,th{{padding:10px;border-bottom:1px solid #edf1f8}}
th,small{{color:#55708e}}button{{background:#1262cf;color:white;padding:10px 16px;border:0;border-radius:8px;cursor:pointer}}
button+button{{color:#a12727;background:#ffeded}}pre{{white-space:pre-wrap}}</style>
<small>SAURES BRIDGE · ЛОКАЛЬНЫЙ ДОСТУП</small><h1>Показания счётчиков</h1>
<section><b>Отправка · {state}</b><p>Окно с 20 по 24 число · 12:00 МСК. Состояние таймера проверяется в systemd.</p>
<form method="post"><input type="hidden" name="token" value="{TOKEN}">
<button name="action" value="check">Проверить без отправки</button>
<button name="action" value="pause">Отключить отправку</button></form><pre>{esc(result)}</pre></section>
<section><h2>Привязки</h2>{table(["Объект","Ресурс","Прибор","Кабинет","Счёт / ID","Индексы"],links)}</section>
<section><h2>Журнал отправок</h2>{table(["Период","Кабинет","Счёт / ID","Прибор","Показания","Статус"],rows) if rows else 'Записей пока нет'}</section></html>"""

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass
    def do_GET(self):
        self.respond(False)
    def do_POST(self):
        self.respond(True)
    def respond(self,post):
        if self.headers.get("Host")!="127.0.0.1:8787" or not secrets.compare_digest(self.path,"/"+TOKEN):
            return self.send_error(404)
        result=""
        if post:
            n=self.headers.get("Content-Length","")
            if self.headers.get("Origin")!=ORIGIN or not n.isdigit() or len(n)>4 or int(n)>1024:
                return self.send_error(403)
            data=parse_qs(self.rfile.read(int(n)).decode())
            action=data.get("action",[""])[0]
            if action not in ("check","pause") or data.get("token")!=[TOKEN]:
                return self.send_error(403)
            result=subprocess.run([sys.executable,"-B",str(Path(__file__).with_name("bridge.py")),action],
                                  capture_output=True,text=True,timeout=300).stdout
        body=render(result).encode()
        self.send_response(200)
        self.send_header("Content-Type","text/html; charset=utf-8")
        self.send_header("Cache-Control","no-store")
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("Content-Security-Policy","default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'; form-action 'self'")
        self.end_headers()
        self.wfile.write(body)

def serve():
    server=ThreadingHTTPServer(("127.0.0.1",8787),Handler)
    print(ORIGIN+"/"+TOKEN,flush=True)
    server.serve_forever()
