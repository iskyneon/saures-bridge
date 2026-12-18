import os, sys, json, time, sqlite3, logging, fcntl, getpass
from pathlib import Path
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from decimal import Decimal
import requests
from mos import normalized_reading, MosRuClient, MosRuApiError, MosRuAuthError

TZ = ZoneInfo("Europe/Moscow")
def now():
    return datetime.now(TZ)

class Stop(Exception):
    pass

def check(ok, msg):
    if not ok:
        raise Stop(msg)

def confirm(question, default=False):
    while True:
        reply=input(question+(" [Y/n] " if default else " [y/N] ")).strip().lower()
        if not reply:
            return default
        if reply in ("y","n"):
            return reply=="y"
        print("Введите y или n.")

def only(rows):
    rows = list(rows)
    check(len(rows)==1, "Нет однозначного совпадения")
    return rows[0]

def save(path, data):
    tmp = Path(path + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2))
    tmp.replace(path)

class Saures:
    session_file=Path("saures-session.json")

    def __init__(self,cfg):
        self.auth=cfg["saures"]
        self.cache={}
        self.http=requests.Session()
        self.sid=None
        try:
            d=json.loads(self.session_file.read_text())
            if d["email"]==self.auth["email"] and 0<=time.time()-d["created"]<890:
                self.sid=d["sid"]
        except (FileNotFoundError,ValueError,TypeError,KeyError):
            pass
        if not self.sid:
            self.login()

    def login(self):
        self.sid=self.call("login",**self.auth)["sid"]
        save(str(self.session_file),dict(sid=self.sid,email=self.auth["email"],created=time.time()))

    def call(self, endpoint, **args):
        url="https://api.saures.ru/1.0/"+endpoint
        stage="SAURES · "+endpoint
        renewed=False
        retried=False
        while True:
            try:
                if endpoint=="login":
                    r=self.http.post(url,data=args,timeout=25,allow_redirects=False)
                else:
                    r=self.http.get(url,params=dict(sid=self.sid,**args),timeout=25,allow_redirects=False)
            except requests.RequestException as exc:
                if (endpoint!="login" and not retried and
                    isinstance(exc,(requests.ConnectionError,requests.Timeout)) and
                    not isinstance(exc,requests.exceptions.SSLError)):
                    retried=True
                    time.sleep(10)
                    continue
                raise Stop(stage+" · "+network_error(exc)) from exc
            check(r.status_code==200,stage+" · HTTP "+str(r.status_code))
            try:
                j=r.json()
            except ValueError:
                raise Stop(stage+" · ответ не JSON")
            if j.get("status")=="ok":
                return j["data"]
            errors={e.get("name") for e in j.get("errors",[]) if isinstance(e,dict)}
            if endpoint!="login" and "WrongSIDException" in errors and not renewed:
                renewed=True
                self.session_file.unlink(missing_ok=True)
                self.login()
                continue
            if "DuplicateRequestException" in errors:
                if not retried and endpoint!="login":
                    retried=True
                    time.sleep(10)
                    continue
                raise Stop(stage+" · DuplicateRequestException, слишком частые запросы")
            raise Stop(stage+" · запрос отклонён")

    def heat_meters(self,obj):
        # Only diagnostic metadata, never readings used for transmission.
        path=Path("saures-heat.json")
        try:
            d=json.loads(path.read_text())
            if d["object"]==obj and d["email"]==self.auth["email"] and 0<=time.time()-d["ts"]<120:
                return d["meters"]
        except (FileNotFoundError,ValueError,TypeError,KeyError):
            pass
        self.meters(obj)
        return self.heat_meta(obj)

    def heat_meta(self,obj):
        return [dict(sn=m.get("sn"),unit=m.get("unit"),type=m["type"]["number"],count=len(m.get("vals") or []))
                for _,m in self.cache[obj] if m["type"]["number"] in (11,13)]

    def meters(self, obj):
        if obj not in self.cache:
            sensors=self.call("object/meters",id=obj)["sensors"]
            self.cache[obj]=[(s["readout_dt"],m) for s in sensors for m in s["meters"]]
            meta=self.heat_meta(obj)
            if meta:
                save("saures-heat.json",dict(ts=time.time(),email=self.auth["email"],object=obj,meters=meta))
        return self.cache[obj]

def network_error(exc):
    pending=[exc]
    seen=set()
    names=[]
    while pending and len(seen)<20:
        item=pending.pop()
        if not isinstance(item,BaseException) or id(item) in seen:
            continue
        seen.add(id(item))
        name=type(item).__name__
        if name not in names:
            names.append(name)
        pending.extend([item.__cause__,item.__context__,getattr(item,"reason",None),*item.args])
    return " → ".join(names)

def mos(login=False):
    c = MosRuClient()
    if login:
        import qrcode
        qr = qrcode.QRCode(border=3)
        qr.add_data(c.start_qr_session()["link"])
        qr.print_ascii(invert=True)
        for _ in range(90):
            time.sleep(2)
            step = c.poll_qr()
            if step=="needComplete":
                break
            check(step!="needRefresh","QR истёк, повторите вход")
        else:
            raise Stop("Время входа истекло")
        step = c.complete_qr_auth()
        if step=="sms_required":
            c.request_sms_code()
            c.submit_sms_and_trust(getpass.getpass("SMS: "))
        elif step=="totp_required":
            c.submit_totp(getpass.getpass("TOTP: "))
        else:
            check(step=="done","Неизвестный шаг входа")
    else:
        c.restore_session(json.loads(Path("cookies.json").read_text()))
    if login:
        c.warm_session()
    c.authorize_ed()
    save("cookies.json", c.get_session_cookies())
    return c

class Mes:
    def __init__(self, cfg):
        self.http = requests.Session()
        self.token = None
        info = json.dumps(dict(appver="1.15.0",type="browser",userAgent="Mozilla/5.0"))
        auth = only(self.call("login", "auth", login=cfg["mes"]["login"],
                              psw=cfg["mes"]["password"], vl_device_info=info))
        check(not auth["kd_result"],"МЭС не разрешил вход")
        self.token = auth["session"]
        self.call("Init")
        self.accounts = self.call("LSList")

    def call(self, query, action="sql", **fields):
        r = self.http.post("https://my.mosenergosbyt.ru/gate_lkcomu",
              params=dict(action=action,query=query,session=self.token),
              data=fields,timeout=25,allow_redirects=False)
        check(r.status_code==200,"МЭС HTTP "+str(r.status_code))
        j = r.json()
        check(j["success"] is True, "МЭС отклонил "+query)
        return j["data"]

    def history(self, account):
        t = now().replace(microsecond=0)
        data = self.call("bytProxy",plugin="bytProxy",proxyquery="Indications",
            vl_provider=account["vl_provider"],dt_st=(t-timedelta(days=95)).isoformat(),
            dt_en=t.isoformat())
        check(data,"Пустая история МЭС")
        return max(data,key=lambda d:d["dt_indication"])

    def submit(self, account, vals):
        fields = dict(pr_flat_meter="0",proxyquery="CalcCharge",vl_provider=account["vl_provider"])
        fields.update({f"vl_t{i}":v for i,v in enumerate(vals,1)})
        calc = only(self.call("bytProxy",plugin="bytProxy",**fields))
        check(calc["pr_correct"] in (True,1),"МЭС отклонил расчёт")
        self.call("SaveIndications",plugin="propagateMesInd",**fields)

def values(route, meters):
    dt,m = only((dt,m) for dt,m in meters if m["meter_id"]==route["meter"])
    stamp = datetime.fromisoformat(dt.replace("Z","+00:00"))
    if not stamp.tzinfo:
        stamp = stamp.replace(tzinfo=TZ)
    check(timedelta(0)<=now()-stamp<=timedelta(hours=48),"Замер старше 48 ч или из будущего")
    check(m["state"]["number"]==0,"SAURES сообщает о проблеме прибора")
    check(route["sn"] and str(m["sn"])==route["sn"],"Проверьте серийный номер")
    check(m["type"]["number"]==route["type"],"Изменился тип прибора")
    check(m["unit"]==route["unit"] and m["unit"],"Проверьте единицы")
    raw = m["vals"]
    check(len(raw)==route["count"],"Изменилось число параметров")
    vals = [Decimal(str(raw[i])) for i in route["indices"]]
    check(all(0<=v<10**9 for v in vals),"Недопустимое значение")
    if route["type"] in (1,2):
        check(route["unit"].lower() in ("м³","м3","m³","m3"),"Нужны м³")
        return [normalized_reading(v) for v in vals]
    if route["type"]==13:
        check(route["unit"].lower()=="гкал","Нужны Гкал")
        return [format(v,"f") for v in vals]
    return [int(v) for v in vals]

def validate(cfg):
    objects = cfg["objects"]
    routes = cfg["routes"]
    check(len(set(objects))==len(objects)==2 and all(type(i)==int and i>0 for i in objects),"Укажите два объекта")
    check({r["object"] for r in routes}==set(objects),"Маршруты должны покрывать ровно два объекта")
    check(all(r["portal"]=="mes" or r["object"]==objects[0] for r in routes),"Вода и тепло только для первого объекта")
    electricity=[r["object"] for r in routes if r["portal"]=="mes"]
    check(sorted(electricity)==sorted(objects),"По одному ЛС МЭС для каждого объекта")
    check(len({r["account"] for r in routes if r["portal"]=="mos"})<=1,"Допускается только одна квартира mos.ru")
    seen=set()
    for r in routes:
        if "backend" in r:
            check(r["backend"]=="utility" and r["type"]==13 and r["portal"]=="mos"
                  and r.get("payer_code") and r.get("flat") and r["indices"]==[0]
                  and r["count"]==1 and r["unit"].lower()=="гкал" and r.get("heat_verified") is True,
                  "Проверьте привязку отопления")
        idx=r["indices"]
        check(1<=len(idx)<=3 and len(idx)==len(set(idx)) and all(type(i)==int and 0<=i<r["count"] for i in idx),"Индексы")
        if r["portal"]=="mos":
            check(r["type"] in (1,2,13) and len(idx)==1 and r["counter"] and r["kind"],"Настройки воды")
        else:
            check(r["portal"]=="mes" and r["type"]==8 and r["provider"],"Настройки МЭС")
        check(isinstance(r["account"],str) and r["account"] and r["limit"]>0,"Лицевой счёт или лимит")
        for key in [("src",r["object"],r["meter"]),("dst",r["portal"],r["account"],r.get("counter") if r["portal"]=="mos" else "")]:
            check(key not in seen,"Повторная привязка")
            seen.add(key)

def utility_remote(client,r):
    from report import utility_history
    p=only(x for x in client.list_places() if x["user_place_id"]==r["account"])
    check(str(p["flat"])==r["flat"] and str(p["paycode"])==r["payer_code"],"Изменились реквизиты квартиры")
    d,hist=utility_history(client.read_service_counters(p),p,r["sn"])
    check(str(d["id"])==r["counter"],"Изменился ID теплосчётчика")
    current=now().strftime("%Y-%m")
    check(hist,"Нет истории тепла")
    if current in hist:
        return current+"-01",[hist[current]],True,p
    check(max(hist)<current,"Есть будущая запись тепла, нужна сверка")
    check(d.get("inspection_status")=="OK","Проверьте поверку")
    if d.get("inspection_date"):
        check(str(d["inspection_date"])[:10]>=now().date().isoformat(),"Поверка истекла")
    fields=("readonly","read_only","blocked")
    locked=any(d.get(k) is True for k in fields) or d.get("enable_transfer") is False
    return max(hist)+"-01",[hist[max(hist)]],locked,p

def remote(client,r):
    acc=r["account"]
    if r.get("backend")=="utility":
        return utility_remote(client,r)
    if r["portal"]=="mos":
        d=client.get_device_info(acc)[r["counter"]]
        check(str(d["number"])==r["sn"] and d["type"]==r["kind"],"Не совпадает счётчик mos.ru")
        if r["type"]==13:
            check(any(x in d["type"].lower() for x in ("тепл","отоп","гкал")),"Тип прибора не похож на отопление")
        return d["reading_period"],[d["current_reading"]],d["readonly"],None
    a=only(a for a in client.accounts if str(a["nn_ls"])==acc)
    check(a["nm_provider"]==r["provider"],"Поставщик не совпал")
    d=client.history(a)
    check(all(d.get("vl_t"+str(i)) in (None,0,"0","") for i in range(len(r["indices"])+1,4)),"Есть неучтённые тарифы")
    return d["dt_indication"],[d.get("vl_t"+str(i)) for i in range(1,len(r["indices"])+1)],False,a

def run_route(db, source, client, r, send):
    t=now()
    month=t.strftime("%Y-%m")
    key=json.dumps([month,r["portal"],r["account"],r.get("counter") if r["portal"]=="mos" else ""])
    utility=r.get("backend")=="utility"
    if utility and t.month in (6,7,8):
        return "Летний период, передача тепла пропущена"
    row=db.execute("select state,vals from journal where k=?",(key,)).fetchone()
    if row and row[0]=="confirmed":
        return "Уже подтверждено"
    vals=values(r,source.meters(r["object"]))
    period,old,locked,a=remote(client,r)
    prev=datetime.fromisoformat(str(period).replace("Z","+00:00")).strftime("%Y-%m")
    prior=[Decimal(str(v)) for v in old]
    if row and utility and prev==month and prior==[Decimal(str(v)) for v in json.loads(row[1])]:
        if send:
            with db:
                db.execute("update journal set state='confirmed' where k=?",(key,))
        return "Ранее отправленное показание найдено в истории, повтор не нужен"
    if row:
        raise Stop("Неясный результат прошлой попытки. Сверьте журнал и кабинет")
    display="["+", ".join(map(str,vals))+"]"
    if prev==month:
        note="В кабинете уже есть запись за месяц, пропуск"
        if not send:
            note+=f" · кабинет [{', '.join(map(str,old))}] · расчёт {display}"
            if any(Decimal(v)<p for v,p in zip(vals,prior)):
                note+=" · показание ниже принятого, проверьте перед следующим периодом"
        return note
    check(prev==(t.replace(day=1)-timedelta(days=1)).strftime("%Y-%m"),"Нет записи за прошлый месяц")
    check(not locked,"Приём закрыт")
    check(all(0<=Decimal(v)-p<=r["limit"] for v,p in zip(vals,prior)),"Расход отрицательный или выше лимита")
    if utility:
        v=Decimal(vals[0])
        check(v==v.quantize(Decimal("0.001")),"Показание тепла точнее 0,001 Гкал")
    if not send:
        return f"Проверка [{', '.join(map(str,old))}] → {display}"
    if r["type"]==13:
        check(r.get("heat_verified") is True,"Тепло выключено до сверки прибора и единиц")
    with db:
        db.execute("insert into journal values(?,?,?)",(key,"pending",json.dumps(vals)))
    if utility:
        import calendar
        period=t.date().replace(day=calendar.monthrange(t.year,t.month)[1]).isoformat()
        client.submit_utility_heat(a,r["counter"],vals[0],period)
    elif r["portal"]=="mos":
        submit=client.send_heat if r["type"]==13 else client.send_reading
        submit(r["account"],r["counter"],vals[0])
    else:
        client.submit(a,vals)
    period,actual,_,_=remote(client,r)
    check(str(period)[:7]==month and [Decimal(str(v)) for v in actual]==[Decimal(v) for v in vals],"Нет подтверждения при чтении")
    with db:
        db.execute("update journal set state='confirmed' where k=?",(key,))
    return "Подтверждено в кабинете"

def report(e):
    if isinstance(e,requests.RequestException):
        return network_error(e)
    if isinstance(e,(MosRuApiError,MosRuAuthError)):
        cause=type(e.__cause__).__name__ if e.__cause__ else ""
        return f"{type(e).__name__} · {e} {cause}".strip()
    return str(e) if isinstance(e,Stop) else type(e).__name__+" — проверьте вход и формат ответа"

def main(cmd):
    os.environ["TZ"]="Europe/Moscow"
    time.tzset()
    if cmd=="web":
        from panel import serve
        return serve()
    if cmd=="version":
        print(Path(__file__).with_name("VERSION").read_text().strip())
        return
    lock=open("bridge.lock","a")
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    cfg=json.loads(Path("config.json").read_text())
    if cmd in ("recover","setup-mos"):
        from wizard import recover,setup_mos
        return (recover if cmd=="recover" else setup_mos)(cfg)
    if cmd=="setup-heat":
        from wizard import setup_heat
        return setup_heat(cfg)
    if cmd=="setup":
        from wizard import setup
        return setup(cfg)
    if cmd=="pause":
        cfg["enabled"]=False
        save("config.json",cfg)
        print("Отправка отключена")
        return
    if cmd=="notify":
        import re
        address=input("Email для локального sendmail (пусто — выключить): ").strip()
        check(not address or re.fullmatch(r"[a-zA-Z0-9._+%-]+@[a-zA-Z0-9.-]+",address),"Проверьте адрес")
        if address:
            check(Path("/usr/sbin/sendmail").exists(),"На сервере нет sendmail")
        Path("notify.txt").write_text(address)
        if address:
            from notifications import notify
            notify(["Проверка уведомлений SAURES Bridge"])
        return
    if cmd=="heat":
        from report import heat
        return heat(cfg)
    if cmd=="report":
        from report import inspect
        return inspect(cfg)
    if cmd=="source":
        check(len(cfg["objects"]) in (0,2),"Сначала укажите ровно два ID либо []")
        s=Saures(cfg)
        for o in s.call("user/objects")["objects"]:
            print(o["id"],o.get("label"),o.get("house"),o.get("number"))
            if o["id"] in cfg["objects"]:
                for dt,m in s.meters(o["id"]):
                    print(dt, {k:m.get(k) for k in ("meter_id","type","sn","unit","vals","state")})
        return
    if cmd in ("login","mos"):
        c=mos(cmd=="login")
        for p in c.list_places():
            print(p,c.get_device_info(p["user_place_id"]))
        return
    if cmd=="mes":
        c=Mes(cfg)
        for a in c.accounts:
            print(a["nn_ls"],a.get("nm_provider"))
            try:
                d=c.history(a)
                print({k:d[k] for k in d if k.startswith(("vl_t","nm_t","dt_indication","pr_zone"))})
            except Exception as e:
                print(report(e))
        return
    check(cmd in ("check","send","enable"),"setup | recover | setup-mos | setup-heat | heat | source | login | mos | mes | check | report | enable | pause | send | notify | web | version")
    validate(cfg)
    if cmd=="send":
        check(cfg["enabled"] is True,"Отправка выключена")
        if not 20<=now().day<=24:
            return
    db=sqlite3.connect("journal.db")
    db.execute("create table if not exists journal(k text primary key,state text,vals text)")
    src=Saures(cfg)
    clients={}
    failed=False
    for i,r in enumerate(cfg["routes"],1):
        p=r["portal"]
        try:
            if p not in clients:
                clients[p]=mos() if p=="mos" else Mes(cfg)
            info=run_route(db,src,clients[p],r,cmd=="send")
            emit(f"{i} · объект {cfg['objects'].index(r['object'])+1} · {p} · {r.get('kind','электричество')} · {info}")
        except Exception as e:
            failed=True
            emit(f"{i} {p} · {report(e)}")
    if cmd=="check" and "mos" in clients and not any(r["type"]==13 for r in cfg["routes"]):
        from report import check_heat
        try:
            line=check_heat(cfg,src,clients["mos"])
            if line:
                emit(f"{len(cfg['routes'])+1} · объект 1 · mos · {line}")
        except Exception as e:
            failed=True
            emit("Отопление · только чтение · "+report(e))
    if cmd=="enable" and not failed:
        check(all(r.get("heat_verified") is True for r in cfg["routes"] if r["type"]==13),"Не подтверждены единицы тепла")
        if confirm("Разрешить реальную передачу перечисленных приборов?"):
            cfg["enabled"]=True
            save("config.json",cfg)
            print("Разрешено. Для расписания: systemctl enable --now saures-bridge.timer")
    return int(failed)

messages=[]
def emit(line):
    print(line)
    messages.append(line)

if __name__=="__main__":
    os.umask(0o077)
    logging.disable(logging.CRITICAL)
    sys.modules["bridge"]=sys.modules[__name__]
    cmd=sys.argv[1] if len(sys.argv)==2 else ""
    try:
        rc=main(cmd)
    except Exception as e:
        emit(report(e))
        rc=1
    if cmd=="send" and messages:
        try:
            from notifications import notify
            notify(messages)
        except Exception as e:
            print("Ошибка уведомления",type(e).__name__)
            rc=1
    sys.exit(rc)
