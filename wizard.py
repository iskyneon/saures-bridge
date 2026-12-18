"""Interactive mapping. No portal writes."""
from getpass import getpass
from pathlib import Path
from bridge import confirm, mos, save, validate, check

def login(cfg, portal, field):
    auth=cfg[portal]
    if auth.get(field) and auth.get("password") and confirm(f"{portal}: оставить текущий вход?", default=True):
        return
    auth[field]=input(portal+" "+field+": ").strip()
    auth["password"]=getpass("Пароль: ")
    if portal=="saures":
        Path("saures-session.json").unlink(missing_ok=True)
    check(auth[field] and auth["password"],"Пустой логин или пароль")

def setup(cfg, mode="all"):
    """Use the same server-side catalog, matching and validation as the dashboard."""
    import copy, catalog
    check(not cfg.get("enabled"),"Сначала sauresctl pause")
    work=copy.deepcopy(cfg)
    if not work["objects"]:
        work["routes"]=[]
    work.setdefault("mes",{})
    if mode=="all" or not work["saures"].get("password"):
        login(work,"saures","email")
    providers={"saures"}
    if mode!="all" or confirm("Настроить воду или отопление через mos.ru?",Path("cookies.json").exists()):
        if not Path("cookies.json").exists():
            mos(True)
        providers.add("mos")
    if mode=="all" and confirm("Настроить электричество через МЭС?",bool(work["mes"].get("password"))):
        login(work,"mes","login")
        providers.add("mes")
    snap=catalog.load(work,providers)
    for name,errors in snap["errors"].items():
        for error in errors:
            print(name,error)
    if "mes" in providers and not any(t["portal"]=="mes" for t in snap["targets"]) and snap["errors"]["mes"]:
        check(False,"Проверьте вход в МЭС. Конфигурация сохранена без изменений")
    objects=snap["objects"]
    check(objects,"Нет доступных объектов SAURES")
    for i,o in enumerate(objects,1):
        print(i,o["label"],o["address"],"ID",o["id"])
    answer=input("Номера объектов через запятую [Enter — все, 0 — снять все привязки]: ").strip()
    rows=answer.split(",") if answer else range(1,len(objects)+1)
    if answer=="0":
        check(mode=="all","Снятие всех привязок доступно через setup")
        return finish(cfg,dict(work,objects=[],routes=[]))
    check(all(str(x).strip().isdecimal() and 1<=int(x)<=len(objects) for x in rows),"Проверьте номера объектов")
    ids=[objects[int(x)-1]["id"] for x in rows]
    check(len(ids)==len(set(ids)),"Повторный объект")
    # Targeted commands leave unrelated routes intact, including unloaded providers.
    def editing(r):
        if mode=="all":
            return r["portal"] in providers or r["object"] not in ids
        return r["object"] in ids and r["portal"]=="mos" and (mode=="mos" or r["type"]==13)
    keep=[r for r in work["routes"] if not editing(r)]
    old=[r for r in work["routes"] if editing(r)]
    links=[]
    for o in objects:
        if o["id"] not in ids:
            continue
        print(o["label"],o["address"])
        for m in o["meters"]:
            typ=m["type"]
            if typ not in (1,2,8,13) or (mode=="heat" and typ!=13):
                continue
            choices=[t for t in snap["targets"] if t["type"]==typ and (typ==8 or t["sn"]==m["sn"])]
            if not choices:
                print(m["sn"],"· нет подходящего получателя")
                continue
            print(m["kind"],m["sn"],list(enumerate(m["vals"])),m["unit"])
            current=next((r for r in old if r["object"]==o["id"] and r["meter"]==m["id"]),None)
            default=0
            for i,t in enumerate(choices,1):
                print(i,t["portal"],t["account"],t["address"],t.get("zones",t.get("kind")),t["vals"])
                if current and current["account"]==t["account"] and current.get("counter")==t.get("counter"):
                    default=i
            n=input(f"Получатель, 0 — не передавать [{default}]: ").strip() or str(default)
            check(n.isdecimal() and int(n)<=len(choices),"Проверьте номер получателя")
            if not int(n):
                continue
            t=choices[int(n)-1]
            idx=current["indices"] if int(n)==default else list(range(len(t["vals"])))
            if len(m["vals"])>1:
                default_idx=",".join(map(str,idx)) if int(n)==default or len(m["vals"])==len(t["vals"]) else ""
                value=input(f"Индексы с нуля через запятую, без суммы [{default_idx}]: ").strip() or default_idx
                check(value and all(x.strip().isdecimal() for x in value.split(",")),"Проверьте индексы")
                idx=list(map(int,value.split(",")))
            if typ==13 and not confirm("Экспериментальная передача. Номер и единицы Гкал совпадают?"):
                check(not current,"Изменения отменены")
                continue
            links.append(dict(object=o["id"],meter=m["id"],target=t["key"],indices=idx))
    proposed=catalog.propose(dict(work,routes=old),snap,dict(objects=ids,links=links,revision=snap["revision"],heat=True))
    proposed["routes"]=keep+proposed["routes"]
    if mode!="all":
        proposed["objects"]=list(dict.fromkeys(work["objects"]+[l["object"] for l in links]))
    finish(cfg,proposed)

def finish(cfg,proposed):
    validate(proposed)
    for r in proposed["routes"]:
        print("Объект",r["object"],r["sn"],r["indices"],"→",r["portal"],r["account"],r.get("kind",""))
    if cfg["objects"]:
        for r in cfg["routes"]:
            if r not in proposed["routes"]:
                print("Удаление или замена:",r["object"],r["sn"],r["account"])
    if confirm("Сохранить настройки без включения отправки?"):
        if Path("config.json").exists():
            save("config.previous.json",cfg)
        save("config.json",proposed)
        cfg.update(proposed)
        print("Сохранено. Отправка отключена.")

def setup_mos(cfg):
    setup(cfg,"mos")

def setup_heat(cfg):
    setup(cfg,"heat")

def recover(cfg):
    import catalog
    check(not cfg.get("enabled") and cfg["objects"] and not cfg["routes"],
          "Для подбора нужны выбранные объекты без сохранённых привязок")
    snap=catalog.load(cfg,{"saures","mes"})
    body=catalog.suggest(snap,cfg["objects"])
    proposed=catalog.propose(cfg,snap,body)
    for link in body["links"]:
        obj=next(o for o in snap["objects"] if o["id"]==link["object"])
        m=next(m for m in obj["meters"] if m["id"]==link["meter"])
        t=next(t for t in snap["targets"] if t["key"]==link["target"])
        print(obj["label"],m["sn"],m["vals"],"→",t["account"],t["address"],t["vals"])
    finish(cfg,proposed)
