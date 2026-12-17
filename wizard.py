"""Interactive mapping. No portal writes."""
from getpass import getpass
from pathlib import Path
from bridge import Saures, Mes, mos, save, validate, check, report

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
    if auth.get(field) and auth.get("password") and input(f"{portal}: оставить текущий вход? [Д/н] ").lower()!="н":
        return
    auth[field]=input(portal+" "+field+": ").strip()
    auth["password"]=getpass("Пароль: ")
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
    maximum=int(input(f"Допустимый месячный прирост на тариф [{limit}]: ") or limit)
    return dict(object=obj,meter=m["meter_id"],type=typ,unit=m["unit"],sn=str(m["sn"]),
                indices=ids,count=len(m["vals"]),limit=maximum,portal=portal,account=str(account),**extra)

def setup(cfg):
    check(not cfg.get("enabled"),"Сначала отключите отправку командой sauresctl pause")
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
    if input("Сохранить входы и выбор объектов для диагностики, заменив старые привязки? [д/Н] ").lower()!="д":
        return
    save("config.json",cfg)
    meters={i:[m for _,m in s.meters(i)] for i in ids}
    routes=[]
    try:
        try:
            c=mos() if Path("cookies.json").exists() else mos(True)
        except Exception:
            if input("Повторить вход по QR? [д/Н] ").lower()!="д":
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
            if input("Тип, номер и единицы совпадают? [д/Н] ").lower()=="д":
                r=route(ids[0],m,"mos",acc,counter=k,kind=d["type"])
                if typ==13:
                    r["heat_verified"]=input("Экспериментальная передача. Для подтверждения единиц введите Гкал: ")=="Гкал"
                routes.append(r)
    except Exception as e:
        print("mos.ru:",report(e))
    mes=Mes(cfg)
    for i,obj in enumerate(ids,1):
        m=select(f"Электросчётчик объекта {i}",[m for m in meters[obj] if m["type"]["number"]==8],
                 lambda x:f'{x["sn"]} · {x["vals"]} {x["unit"]}')
        accounts=[a for a in mes.accounts if not any(r["portal"]=="mes" and r["account"]==str(a["nn_ls"]) for r in routes)]
        a=select(f"Лицевой счёт объекта {i}",accounts,lambda x:f'{x["nn_ls"]} · {x["nm_provider"]} · {x.get("nm_ls_group_full","")}')
        d=mes.history(a)
        print("Последняя запись",d["dt_indication"],[(d.get("nm_t"+k),d.get("vl_t"+k)) for k in "123"])
        routes.append(route(obj,m,"mes",a["nn_ls"],provider=a["nm_provider"]))
    cfg["routes"]=routes
    validate(cfg)
    for r in routes:
        print("Объект",ids.index(r["object"])+1,r["sn"],r["indices"],"→",r["portal"],r["account"],r.get("kind",""))
    if input("Сохранить эти привязки без включения отправки? [д/Н] ").lower()=="д":
        save("config.json",cfg)
        print("Сохранено. Выполните sauresctl check")
