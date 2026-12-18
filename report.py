from bridge import check, Saures, mos, Mes, report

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
    """Read selected apartment only. Never print raw profile/serial or readings."""
    accounts={r["account"] for r in cfg["routes"] if r["portal"]=="mos"}
    check(len(accounts)==1,"Сначала привяжите квартиру через setup-mos")
    source=Saures(cfg)
    meters=[m for _,m in source.meters(cfg["objects"][0]) if m["type"]["number"] in (11,13)]
    for i,m in enumerate(meters,1):
        print(f"SAURES · тепло {i} · тип {m['type']['number']} · {m['unit']} · параметров {len(m['vals'])}")
    check(meters,"Нет тепловых приборов SAURES типа 11 или 13")
    places=mos()._counters_payload(next(iter(accounts)))
    heat_summary(places,meters)

def heat_summary(places,meters):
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
                            print(f"Тепло {i} · {path}.{k} ·", "точный номер" if str(sn)==str(v) else "совпало без разделителей")
    print("mos.ru · квартир в ответе",len(places))
    for p in places:
        print("Поля квартиры:",", ".join(sorted(k for k in p if re.fullmatch("[A-Za-z_]{1,48}",k))))
        visit(p,"place",0)
