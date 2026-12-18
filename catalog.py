"""Restrict UI choices to the latest data from the three providers."""
import copy
from pathlib import Path
import secrets
from bridge import Saures, Mes, mos, now, report, save, validate, check, only
from report import utility_history

def source_data(cfg,errors):
    src=Saures(cfg)
    objects=[]
    for o in src.call("user/objects")["objects"]:
        obj=dict(id=o["id"],label=o.get("label") or f"Объект {o['id']}",
            address=" ".join(str(o.get(k) or "") for k in ("house","number")).strip(),meters=[],controllers=[])
        objects.append(obj)
        try:
            rows=src.meters(o["id"])
            for sensor in src.sensors[o["id"]]:
                obj["controllers"].append({k:sensor.get(k) for k in
                    ("name","sn","rssi","bat","last_connection","readout_dt","check_period_display","firmware")})
            for ts,m in rows:
                t=m.get("type") or {}
                obj["meters"].append(dict(id=m["meter_id"],type=t.get("number"),kind=t.get("name"),
                    name=m.get("meter_name"),sn=str(m.get("sn") or ""),unit=m.get("unit"),
                    vals=m.get("vals") or [],dt=ts,state=(m.get("state") or {}).get("number")))
        except Exception as exc:
            errors.append(obj["label"]+" · "+report(exc))
    return objects

def mes_data(cfg,errors):
    c=Mes(cfg)
    targets=[]
    for a in c.accounts:
        try:
            d=c.history(a)
            zones=[i for i in "123" if d.get("vl_t"+i) not in (None,"") and
                   (i=="1" or d.get("nm_t"+i) or d.get("pr_zone_t"+i) or d["vl_t"+i] not in (0,"0"))]
            check(zones and zones==list("123"[:len(zones)]),"Проверьте тарифы МЭС")
            targets.append(dict(portal="mes",account=str(a["nn_ls"]),provider=a["nm_provider"],type=8,
                address=a.get("nm_ls_group_full") or "",date=d["dt_indication"],vals=[d["vl_t"+i] for i in zones],
                zones=[d.get("nm_t"+i) or "T"+i for i in zones]))
        except Exception as e:
            errors.append("МЭС · "+report(e))
    return targets

def mos_data(cfg,errors):
    c=mos()
    targets=[]
    for p in c.list_places():
        base=dict(account=p["user_place_id"],portal="mos",address=p["address"]+" · кв. "+p["flat"])
        try:
            for k,d in c.get_device_info(base["account"]).items():
                label=str(d["type"]).upper()
                typ=1 if "ХВС" in label or "ХОЛОД" in label else 2 if "ГВС" in label or "ГОРЯЧ" in label else None
                if typ:
                    targets.append(dict(**base,counter=k,kind=d["type"],type=typ,sn=str(d["number"]),
                        date=d["reading_period"],vals=[d["current_reading"]],readonly=d["readonly"]))
        except Exception as exc:
            errors.append("Вода · "+report(exc))
        try:
            raw=c.read_service_counters(p)
            check(raw.get("code")=="SUCCESS","Ошибка чтения приборов")
            for item in raw["data"]["active"]:
                if (item.get("model") or {}).get("class")!="heat":
                    continue
                sn=str(item.get("number") or "").strip()
                dev,h=utility_history(raw,p,sn)
                month=now().strftime("%Y-%m")
                last=max((key for key in h if key<=month),default=None)
                targets.append(dict(**base,kind="Отопление",type=13,sn=sn,counter=str(dev["id"]),
                    backend="utility",flat=p["flat"],payer_code=p["paycode"],date=last,
                    inspection=dev.get("inspection_status"),vals=[str(h[last]) if last else None]))
        except Exception as exc:
            errors.append("Отопление · "+report(exc))
    save("cookies.json",c.get_session_cookies())
    return targets

def load(cfg, providers=None):
    errors={}
    items={}
    for name,loader in (("saures",source_data),("mes",mes_data),("mos",mos_data)):
        errors[name]=[]
        if providers is not None and name not in providers:
            continue
        required=any(r["portal"]==name for r in public_routes(cfg))
        if not required and ((name=="mes" and not cfg.get("mes",{}).get("password")) or
                             (name=="mos" and not Path("cookies.json").exists())):
            continue
        try:
            if name!="mos":
                check(cfg[name].get("password"),"Укажите логин и пароль")
            items[name]=loader(cfg,errors[name])
        except FileNotFoundError:
            errors[name].append("Требуется вход по QR")
        except Exception as e:
            errors[name].append(report(e))
    targets=items.get("mos",[])+items.get("mes",[])
    for t in targets:
        t["key"]=secrets.token_hex(8)
    return dict(objects=items.get("saures",[]),targets=targets,errors=errors,
                stamp=now().isoformat(),revision=secrets.token_hex(12))

def public_snapshot(snapshot):
    snap=copy.deepcopy(snapshot)
    for t in snap.get("targets",[]):
        t.pop("payer_code",None)
    return snap

def public_routes(cfg):
    if not cfg.get("objects"):
        return []
    return [{k:r[k] for k in ("object","meter","account","portal","counter","sn","kind","type","indices","backend","limit") if k in r}
            for r in cfg["routes"]]

def propose(cfg,snap,body):
    """Rebuild the routes from the server snapshot. Client cannot supply recipient data."""
    check(snap and snap["revision"]==body.get("revision"),"Данные изменились. Обновите список.")
    check(not cfg.get("enabled"),"Сначала приостановите передачу")
    ids=body["objects"]
    check(isinstance(ids,list) and all(type(i)==int for i in ids) and len(ids)==len(set(ids)),"Проверьте список объектов")
    objects={i:only(o for o in snap["objects"] if o["id"]==i) for i in ids}
    for old in (cfg["routes"] if cfg.get("objects") else []):
        if old["object"] not in ids:
            continue
        check(any(m["id"]==old["meter"] and m["sn"]==old["sn"] for m in objects[old["object"]]["meters"]),
              "Исходный прибор не загрузился или был заменён. Существующие связи сохранены.")
        check(any(t["portal"]==old["portal"] and t["account"]==old["account"]
                  and t.get("counter")==old.get("counter") and t["type"]==old["type"]
                  and (t["portal"]=="mes" or t.get("sn")==old["sn"]) for t in snap["targets"]),
              "Получатель не загрузился или был заменён. Проверьте подключения.")
    routes=[]
    for link in body["links"]:
        obj=link["object"]
        check(type(obj)==int and type(link["meter"])==int,"Проверьте идентификаторы")
        check(obj in objects,"Прибор вне выбранных объектов")
        m=only(x for x in objects[obj]["meters"] if x["id"]==link["meter"])
        t=only(x for x in snap["targets"] if x["key"]==link["target"])
        typ=m["type"]
        check(typ in (1,2,8,13) and typ==t["type"] and m["sn"] and m["unit"],"Несовместимый прибор")
        idx=link["indices"]
        check(isinstance(idx,list) and len(idx)==len(t["vals"]),"Число тарифов не совпадает")
        r=dict(object=obj,meter=m["id"],type=typ,sn=m["sn"],unit=m["unit"],count=len(m["vals"]),
               indices=idx,account=t["account"],portal=t["portal"],limit={1:30,2:30,8:800,13:5}[typ])
        old=next((x for x in (cfg["routes"] if cfg.get("objects") else []) if x["object"]==obj and x["meter"]==m["id"]
                  and x["sn"]==m["sn"] and x["account"]==t["account"]),None)
        if old:
            r["limit"]=old["limit"]
        if typ==8:
            check(t["portal"]=="mes","Нужен счёт МЭС")
            r["provider"]=t["provider"]
        else:
            check(t["portal"]=="mos" and t["sn"]==m["sn"],"Квартира или серийный номер не совпадают")
            r.update(kind=t["kind"],counter=t["counter"])
            if typ==13:
                check(body.get("heat") is True and t.get("inspection")=="OK","Подтвердите тепло и проверьте поверку")
                r.update(backend="utility",heat_verified=True,flat=t["flat"],payer_code=t["payer_code"])
        routes.append(r)
    result=dict(cfg,objects=ids,routes=routes,enabled=False)
    validate(result)
    return result

def suggest(snap,ids):
    """Only unambiguous electricity suggestions, for manual review."""
    from decimal import Decimal
    links=[]
    for o in snap["objects"]:
        if o["id"] not in ids:
            continue
        for m in o["meters"]:
            vals=m["vals"]
            if m["type"]!=8 or not 1<=len(vals)<=3:
                continue
            hits=[t for t in snap["targets"] if t["portal"]=="mes" and len(t["vals"])==len(vals)
                  and all(-1<Decimal(str(v))-Decimal(str(p))<=800 for v,p in zip(vals,t["vals"]))]
            if len(hits)==1:
                links.append(dict(object=o["id"],meter=m["id"],target=hits[0]["key"],indices=list(range(len(vals)))))
    check(links,"Нет однозначных совпадений МЭС. Выберите получателей вручную")
    check(len({l["target"] for l in links})==len(links),"Неоднозначный счёт МЭС. Проверьте вручную")
    return dict(objects=ids,links=links,revision=snap["revision"])
