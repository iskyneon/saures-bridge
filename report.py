from bridge import save, check, Saures, mos, Mes, report

def inspect(cfg):
    objects=cfg["objects"]
    check(len(set(objects))==len(objects)==2,"Укажите два объекта в config.json")
    numbers=[]
    def alias(sn):
        if not sn:
            return "нет номера"
        if str(sn) not in numbers:
            numbers.append(str(sn))
        return "M"+str(numbers.index(str(sn))+1)
    try:
        s=Saures(cfg)
        for i,obj in enumerate(objects,1):
            for dt,m in s.meters(obj):
                print("SAURES",i,alias(m.get("sn")),m["type"]["number"],m["unit"],"vals",len(m["vals"]),"state",m["state"]["number"])
    except Exception as e:
        print("SAURES",report(e))
    try:
        c=mos()
        for i,p in enumerate(c.list_places(),1):
            devices=c.get_device_info(p["user_place_id"])
            print("mos.ru",i,len(devices))
            for d in devices.values():
                print(alias(d["number"]),d["type"],"readonly",d["readonly"])
    except Exception as e:
        print("mos.ru",report(e))
    try:
        c=Mes(cfg)
        for i,a in enumerate(c.accounts,1):
            try:
                d=c.history(a)
                print("МЭС",i,[k for k in ("vl_t1","vl_t2","vl_t3") if d.get(k)!=None],
                      [d.get("pr_zone_t"+str(j)) for j in (1,2,3)])
            except Exception as e:
                print("МЭС",i,report(e))
    except Exception as e:
        print("МЭС",report(e))

def heat(cfg):
    """Diagnose both portal views. No reading is ever submitted."""
    accounts={r["account"] for r in cfg["routes"] if r["portal"]=="mos"}
    check(len(accounts)==1,"Сначала привяжите квартиру через setup-mos")
    account=next(iter(accounts))
    meters=[]
    failed=False
    try:
        meters=Saures(cfg).heat_meters(cfg["objects"][0])
        for i,m in enumerate(meters,1):
            print(f"SAURES · тепло {i} · тип {m['type']} · {m['unit']} · параметров {m['count']}")
        check(meters,"Нет тепловых приборов SAURES типа 11 или 13")
    except Exception as e:
        print("Источник ·",report(e))
        failed=True
    try:
        client=mos()
    except Exception as e:
        print("Вход mos.ru ·",report(e))
        return 1
    try:
        heat_summary(client._counters_payload(account),meters)
    except Exception as e:
        print("Электронный дом ·",report(e))
        failed=True
    try:
        places=[p for p in client.list_places() if p["user_place_id"]==account]
        check(len(places)==1,"Нет однозначной квартиры в профиле")
        data=client.read_service_counters(places[0])
        save("cookies.json",client.get_session_cookies())
        print("Услуга mos.ru · GET device · HTTP 200 · JSON")
        device_summary(data,meters)
    except Exception as e:
        print("Услуга mos.ru ·",report(e))
        failed=True
    return int(failed)

def heat_summary(places,meters):
    matches=set()
    import re
    def norm(s):
        return re.sub(r"[\s.№‐‑–—-]","",str(s or "")).upper()
    def classify(c):
        kind=str(c.get("typeName") or c.get("resourceName") or c.get("type") or "").lower()
        if any(x in kind for x in ("тепл","отоп","гкал","heat")):
            return "тепло"
        if kind in ("хвс","гвс"):
            return kind.upper()
        return "прочее"
    def visit(data,path,depth):
        if depth>7:
            return
        if isinstance(data,list):
            print(path,"· записей",len(data))
            for item in data:
                visit(item,path+"[]",depth+1)
        elif isinstance(data,dict):
            keys=[k for k in data if re.fullmatch("[a-zA-Z_]{1,48}",k)]
            if any(k in data for k in ("num","counterId","serialNumber","counterNumber","meterNumber","meterId","factoryNumber")):
                print(path,classify(data),"· ID",bool(data.get("counterId")),"· ввод",str(data.get("enableTransfer")) if isinstance(data.get("enableTransfer"),bool) else "?")
            for k in keys:
                v=data[k]
                if isinstance(v,(list,dict)):
                    visit(v,path+"."+k,depth+1)
                elif isinstance(v,(int,str)):
                    for i,m in enumerate(meters,1):
                        sn=m.get("sn")
                        if norm(sn) and norm(sn)==norm(v):
                            matches.add(i)
                            print(f"Тепло {i} · {path}.{k} ·", "точный номер" if str(sn)==str(v) else "совпало без разделителей")
    print("Электронный дом · квартир в ответе",len(places))
    for p in places:
        print("Поля квартиры:",", ".join(sorted(k for k in p if re.fullmatch("[A-Za-z_]{1,48}",k))))
        visit(p,"place",0)
    if meters and not matches:
        print("Совпадений номера теплосчётчика нет")

def device_summary(data,meters):
    """Report only technical keys and types, never raw IDs, serials or session data."""
    import re
    def fields(obj):
        return [k for k in obj if re.fullmatch(r"[a-zA-Z_][a-zA-Z_0-9]{0,40}",k)
                and not re.search(r"cookie|token|password|session|secret|auth|\d{4}",k,re.I)]
    def walk(v,path="$",depth=0):
        if depth>10:
            return
        if isinstance(v,dict):
            if "number" in v and isinstance(v["number"],(str,int)):
                yield path,v
            for key in fields(v):
                yield from walk(v[key],path+"."+key,depth+1)
        elif isinstance(v,list):
            for item in v:
                yield from walk(item,path+"[]",depth+1)
    def kind(v):
        if v is None:
            return "null"
        if isinstance(v,str):
            if re.fullmatch(r"\d{4}-\d{2}(-\d{2})?(T.*)?",v):
                return "date"
            return "string"
        if isinstance(v,bool):
            return "bool"
        if isinstance(v,(int,float)):
            return "numeric"
        return "list" if isinstance(v,list) else "object"
    def schema(v,path,depth=0):
        if depth>4:
            return
        if isinstance(v,list):
            print(path,"· записей",len(v))
            sample=next((x for x in v if isinstance(x,dict)),None)
            if sample:
                schema(sample,path+"[]",depth+1)
        elif isinstance(v,dict):
            keys=fields(v)
            print(path,"·",", ".join(k+":"+kind(v[k]) for k in keys))
            for k in keys:
                if isinstance(v[k],(list,dict)):
                    schema(v[k],path+"."+k,depth+1)
    devices=list(walk(data))
    print("Объектов с полем number:",len(devices))
    if not devices:
        schema(data,"$")
    for i,m in enumerate(meters,1):
        sn=str(m.get("sn") or "").strip()
        hits=[(path,d) for path,d in devices if sn and str(d["number"]).strip()==sn]
        print(f"Тепло {i} · точных совпадений по number: {len(hits)}")
        for path,d in hits[:2]:
            print("ID прибора присутствует:",d.get("id") not in (None,""))
            schema(d,path)
