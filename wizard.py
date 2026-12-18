"""Interactive mapping. No portal writes."""
from getpass import getpass
from pathlib import Path
from bridge import confirm, Saures, Mes, mos, save, validate, check, report

def select(title, items, label):
    print("\n"+title)
    check(items, "Список пуст. Запустите sauresctl report")
    for i,item in enumerate(items,1):
        print(f"  {i}. {label(item)}")
    while True:
        n=input("Номер строки: ").strip()
        if n.isdecimal() and 1<=int(n)<=len(items):
            return items[int(n)-1]

def login(cfg, portal, field):
    auth=cfg[portal]
    if auth.get(field) and auth.get("password") and confirm(f"{portal}: оставить текущий вход?", default=True):
        return
    auth[field]=input(portal+" "+field+": ").strip()
    auth["password"]=getpass("Пароль: ")
    if portal=="saures":
        Path("saures-session.json").unlink(missing_ok=True)
    check(auth[field] and auth["password"],"Пустой логин или пароль")

def route(obj,m,portal,account,**extra):
    typ=m["type"]["number"]
    check(m.get("sn") and m["unit"] and m["vals"],"Нет номера, единицы или показания")
    print("SAURES",m["sn"],m["unit"],list(enumerate(m["vals"])))
    ids=[0]
    if len(m["vals"])>1:
        prompt="Индексы T1,T2,T3 через запятую (без суммы)" if typ==8 else "Индекс накопленного показания"
        ids=[int(x) for x in input(prompt+" с нуля: ").split(",")]
    limit={1:30,2:30,8:800,13:5}[typ]
    return dict(object=obj,meter=m["meter_id"],type=typ,unit=m["unit"],sn=str(m["sn"]),
                indices=ids,count=len(m["vals"]),limit=limit,portal=portal,account=str(account),**extra)

def setup(cfg):
    check(not cfg.get("enabled"),"Сначала отключите отправку командой sauresctl pause")
    existing=bool(cfg.get("objects") and cfg.get("routes"))
    login(cfg,"saures","email")
    s=Saures(cfg)
    objects=s.call("user/objects")["objects"]
    ids=[]
    for title in ("Объект 1 · вода, тепло и свет","Объект 2 · только свет"):
        o=select(title,[x for x in objects if x["id"] not in ids],
                 lambda x:" ".join(str(x.get(k,"")) for k in ("label","house","number","id")))
        ids.append(o["id"])
    cfg.update(objects=ids,enabled=False,routes=[])
    login(cfg,"mes","login")
    if not confirm("Сохранить входы и выбор объектов для диагностики, заменив старые привязки?"):
        return
    if not existing:
        save("config.json",cfg)
    meters={i:[m for _,m in s.meters(i)] for i in ids}
    routes=water_routes(ids,meters)
    mes=Mes(cfg)
    for i,obj in enumerate(ids,1):
        m=select(f"Электросчётчик объекта {i}",[m for m in meters[obj] if m["type"]["number"]==8],
                 lambda x:f'{x["sn"]} · {x["vals"]} {x["unit"]}')
        accounts=[a for a in mes.accounts if not any(r["portal"]=="mes" and r["account"]==str(a["nn_ls"]) for r in routes)]
        a=select(f"Лицевой счёт объекта {i}",accounts,lambda x:f'{x["nn_ls"]} · {x["nm_provider"]} · {x.get("nm_ls_group_full","")}')
        d=mes.history(a)
        print("Последняя запись",d["dt_indication"],[(d.get("nm_t"+k),d.get("vl_t"+k)) for k in "123"])
        routes.append(route(obj,m,"mes",a["nn_ls"],provider=a["nm_provider"]))
    finish(cfg,routes)

def finish(cfg,routes):
    ids=cfg["objects"]
    cfg["routes"]=routes
    validate(cfg)
    for r in routes:
        print("Объект",ids.index(r["object"])+1,r["sn"],r["indices"],"→",r["portal"],r["account"],r.get("kind",""))
    if confirm("Сохранить эти привязки без включения отправки?"):
        save("config.json",cfg)
        print("Сохранено. Выполните sauresctl check")

def water_routes(ids,meters):
    routes=[]
    try:
        try:
            c=mos() if Path("cookies.json").exists() else mos(True)
        except Exception as exc:
            print("mos.ru:",report(exc))
            if not confirm("Повторить вход по QR?"):
                raise
            c=mos(True)
        place=select("Квартира первого объекта на mos.ru",c.list_places(),lambda p:str(p))
        acc=place["user_place_id"]
        devices=c.get_device_info(acc)
        for m in meters[ids[0]]:
            typ=m["type"]["number"]
            if typ not in (1,2,13):
                if typ==11:
                    print("Тепло в кВт⋅ч требует отдельной сверки. Пропущено.")
                continue
            hits=[(k,d) for k,d in devices.items() if m.get("sn") and str(d["number"])==str(m["sn"])]
            if len(hits)!=1:
                print("Нет однозначной пары на mos.ru:",m.get("sn"),m["type"]["name"])
                continue
            k,d=hits[0]
            print(m["type"]["name"],m["sn"],m["vals"],m["unit"],"→ mos.ru",d["type"],d["current_reading"])
            if confirm("Тип, номер и единицы совпадают?"):
                r=route(ids[0],m,"mos",acc,counter=k,kind=d["type"])
                if typ==13:
                    if not confirm("Экспериментальная передача тепла. Оба кабинета используют Гкал?"):
                        continue
                    r["heat_verified"]=True
                routes.append(r)
    except Exception as e:
        print("mos.ru:",report(e))
        return []
    return routes

def setup_mos(cfg):
    check(not cfg.get("enabled"),"Сначала sauresctl pause")
    validate(cfg)
    ids=cfg["objects"]
    s=Saures(cfg)
    water=water_routes(ids,{ids[0]:[m for _,m in s.meters(ids[0])]})
    check(water,"Нет подтверждённых пар mos.ru. Настройки не изменены")
    keys={(r["object"],r["meter"]) for r in water}
    keep=[r for r in cfg["routes"] if (r["object"],r["meter"]) not in keys]
    finish(cfg,keep+water)

def recover(cfg):
    """Propose unique tariff matches from live readings. Never submit."""
    from decimal import Decimal
    ids=cfg["objects"]
    check(not cfg.get("enabled") and not cfg["routes"] and len(set(ids))==len(ids)==2,
          "Восстановление только для двух выбранных объектов без сохранённых привязок")
    src=Saures(cfg)
    mes=Mes(cfg)
    history=[(a,mes.history(a)) for a in mes.accounts]
    proposals=[]
    for i,obj in enumerate(ids,1):
        meters=[m for _,m in src.meters(obj) if m["type"]["number"]==8]
        check(len(meters)==1,"Нет единственного электросчётчика. Используйте setup")
        m=meters[0]
        vals=m["vals"]
        check(1<=len(vals)<=3,"Нужна ручная сверка тарифов через setup")
        matches=[]
        for a,d in history:
            zones=[j for j in range(1,4) if d.get(f"vl_t{j}") not in (None,"")]
            if zones!=list(range(1,len(vals)+1)):
                continue
            old=[d[f"vl_t{j}"] for j in zones]
            diffs=[Decimal(str(v))-Decimal(str(p)) for v,p in zip(vals,old)]
            if all(-1<x<=800 for x in diffs):
                matches.append((a,old,diffs))
        check(len(matches)==1,"Неоднозначное совпадение. Используйте sauresctl setup")
        a,old,diffs=matches[0]
        print(f"Объект {i} · прибор {m['sn']} → ЛС {a['nn_ls']}")
        for j,(v,p,delta) in enumerate(zip(vals,old,diffs),1):
            print(f"T{j} · SAURES {v} · кабинет {p}", "· ниже принятого" if delta<0 else "")
        check(m["sn"] and m["unit"],"Нет номера или единиц")
        proposals.append(dict(portal="mes",account=str(a["nn_ls"]),provider=a["nm_provider"],
            object=obj,meter=m["meter_id"],sn=str(m["sn"]),type=8,unit=m["unit"],
            count=len(vals),indices=list(range(len(vals))),limit=800))
    finish(cfg,proposals)

def setup_heat(cfg):
    """Bind the primary utility service without changing existing meters."""
    from report import heat_line,utility_history
    from bridge import now,only
    check(not cfg.get("enabled"),"Сначала sauresctl pause")
    validate(cfg)
    check(not any(r["type"]==13 for r in cfg["routes"]),"Тепло уже привязано. Выполните sauresctl check")
    account=only(set(r["account"] for r in cfg["routes"] if r["portal"]=="mos"))
    obj=cfg["objects"][0]
    meters=Saures(cfg).meters(obj)
    m=only(m for _,m in meters if m["type"]["number"]==13)
    c=mos()
    p=only(x for x in c.list_places() if x["user_place_id"]==account)
    data=c.read_service_counters(p)
    save("cookies.json",c.get_session_cookies())
    print(heat_line(data,p,meters,now().strftime("%Y-%m")))
    d,_=utility_history(data,p,str(m["sn"]))
    check(d.get("inspection_status")=="OK","Проверьте поверку прибора")
    print("Квартира",p["flat"],"· прибор",m["sn"],"· Гкал · поверка",d.get("inspection_date"))
    print("Формат отправки основан на клиенте для воды. Приём тепла пока не проверен.")
    if not confirm("Добавить отопление к будущим отправкам после общего включения?"):
        print("Без изменений")
        return
    r=route(obj,m,"mos",account,kind="Отопление",counter=str(d["id"]),
            backend="utility",flat=str(p["flat"]),payer_code=str(p["paycode"]),heat_verified=True)
    cfg["routes"].append(r)
    validate(cfg)
    save("config.json",cfg)
    print("Тепло добавлено. Отправка отключена. Выполните sauresctl check")
