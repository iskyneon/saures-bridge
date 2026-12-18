from bridge import values, now, only, Stop, save, check, Saures, mos, Mes, report

def inspect(cfg):
    objects=cfg["objects"]
    from pathlib import Path
    numbers=[]
    def alias(sn):
        if not sn:
            return "нет номера"
        if str(sn) not in numbers:
            numbers.append(str(sn))
        return "M"+str(numbers.index(str(sn))+1)
    try:
        s=Saures(cfg)
        for i,obj in enumerate(objects or [o["id"] for o in s.call("user/objects")["objects"]],1):
            for dt,m in s.meters(obj):
                print("SAURES",i,alias(m.get("sn")),m["type"]["number"],m["unit"],"vals",len(m["vals"]),"state",m["state"]["number"])
    except Exception as e:
        print("SAURES",report(e))
    if Path("cookies.json").exists():
        try:
            c=mos()
            for i,p in enumerate(c.list_places(),1):
                devices=c.get_device_info(p["user_place_id"])
                print("mos.ru",i,len(devices))
                for d in devices.values():
                    print(alias(d["number"]),d["type"],"readonly",d["readonly"])
        except Exception as e:
            print("mos.ru",report(e))
    if not cfg.get("mes",{}).get("password"):
        return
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
    pairs=dict.fromkeys((r["object"],r["account"]) for r in cfg["routes"] if r["portal"]=="mos" and r["object"] in cfg["objects"])
    check(pairs,"Сначала сопоставьте приборы mos.ru")
    results=[]
    for obj,account in pairs:
        print("Объект",obj)
        results.append(heat_pair(cfg,obj,account))
    return int(any(results))

def heat_pair(cfg,obj,account):
    meters=[]
    failed=False
    try:
        raw=Saures(cfg).meters(obj)
        meters=[dict(sn=m.get("sn"),type=m["type"]["number"],unit=m["unit"],count=len(m["vals"]))
                for _,m in raw if m["type"]["number"] in (11,13)]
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
        if meters:
            try:
                for row in raw:
                    if row[1]["type"]["number"]==13:
                        print(heat_line(data,places[0],[row],now().strftime("%Y-%m")))
            except Stop:
                device_summary(data,meters)
                raise
        else:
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

def utility_history(payload,place,serial):
    """Select exactly one active heat meter for the apartment. Ignore inactive devices."""
    from decimal import Decimal, InvalidOperation
    from datetime import date
    check(isinstance(payload,dict) and payload.get("code")=="SUCCESS" and not payload.get("errors"),
          "Услуга mos.ru не подтвердила успешный ответ device")
    data=payload.get("data")
    check(isinstance(data,dict) and isinstance(data.get("active"),list),"Нет data.active")
    address=data.get("address") or {}
    check(isinstance(address,dict) and str(address.get("flat","")).strip()==str(place["flat"]).strip(),
          "Не удалось подтвердить номер квартиры в ответе device")
    check(bool(serial),"Нет серийного номера SAURES")
    hits=[d for d in data["active"] if isinstance(d,dict)
          and isinstance(d.get("model"),dict) and d["model"].get("class")=="heat"
          and str(d.get("number","")).strip()==serial]
    check(len(hits)==1,"Нет единственного активного прибора heat с номером SAURES")
    device=hits[0]
    check(bool(device.get("id")),"Нет ID активного теплосчётчика")
    readings=device.get("readings") or []
    check(isinstance(readings,list),"Неверный формат истории тепла")
    history={}
    for row in readings+([device["recent_reading"]] if device.get("recent_reading") else []):
        check(isinstance(row,dict),"Неверный формат записи тепла")
        if row.get("indication") in (None,""):
            continue
        try:
            period=date.fromisoformat(str(row["period"])).strftime("%Y-%m")
            value=Decimal(str(row["indication"]))
        except (KeyError,ValueError,InvalidOperation):
            raise Stop("Неверная дата или показание тепла")
        check(value.is_finite() and 0<=value<10**9,"Недопустимое показание тепла")
        check(period not in history or history[period]==value,
              "За один месяц получены разные показания тепла")
        history[period]=value
    return device,history

def heat_line(payload,place,meters,month):
    from datetime import date,timedelta
    thermal=[(dt,m) for dt,m in meters if m["type"]["number"]==13]
    check(len(thermal)==1,"Нужен один прибор SAURES типа 13 в Гкал")
    dt,m=thermal[0]
    serial=str(m.get("sn") or "").strip()
    device,history=utility_history(payload,place,serial)
    check(len(m["vals"])==1,"Нужно сверить параметры SAURES для тепла")
    route=dict(meter=m["meter_id"],type=13,sn=serial,unit=m["unit"],indices=[0],count=1)
    actual=values(route,[(dt,m)])[0]
    previous=(date.fromisoformat(month+"-01")-timedelta(days=1)).strftime("%Y-%m")
    parts=["Отопление · только чтение",f"SAURES {actual} Гкал"]
    if month in history:
        parts.append(f"mos.ru {month} · {history[month]} Гкал · уже внесено")
        if previous in history:
            delta=history[month]-history[previous]
            parts.append(f"по двум записям {delta:f} Гкал" if delta>=0 else "показание уменьшилось")
    else:
        parts.append(f"на mos.ru нет записи за {month}")
        if previous in history:
            parts.append(f"за {previous} · {history[previous]} Гкал")
    if any(p>month for p in history):
        parts.append("есть записи за будущие месяцы")
    if device.get("inspection_status")!="OK":
        parts.append("проверьте статус поверки")
    return " · ".join(parts)

def heat_checks(cfg,source,client):
    mapped={(r["object"],r["meter"]) for r in cfg["routes"] if r["type"]==13}
    pairs=dict.fromkeys((r["object"],r["account"]) for r in cfg["routes"] if r["portal"]=="mos")
    for obj,account in pairs:
        try:
            rows=[row for row in source.meters(obj) if row[1]["type"]["number"]==13
                  and (obj,row[1]["meter_id"]) not in mapped]
            if not rows:
                continue
            place=only(p for p in client.list_places() if p["user_place_id"]==account)
            data=client.read_service_counters(place)
            save("cookies.json",client.get_session_cookies())
            for row in rows:
                sn=str(row[1].get("sn") or "")
                if not any(str(d.get("number"))==sn for d in data["data"]["active"]):
                    continue
                yield obj,sn,heat_line(data,place,[row],now().strftime("%Y-%m")),True
        except Exception as exc:
            yield obj,"",report(exc),False
