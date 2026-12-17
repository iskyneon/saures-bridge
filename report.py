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
