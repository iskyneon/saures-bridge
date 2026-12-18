"""Generate an offline browser fixture. Contains only synthetic sample data."""
from pathlib import Path
import json
import sys
import re
from datetime import datetime, timedelta, timezone

root=Path(__file__).resolve().parents[1]
folder=Path(sys.argv[1])
folder.mkdir(exist_ok=True)
objects=[]
targets=[]
routes=[]
stamp="2026-03-19T14:35:00+03:00"
for idx,(name,address) in enumerate([("Квартира","Москва, ул. Садовая, 12"),("Дача","Московская область"),("Гараж","Москва"),("Мастерская","Москва")],1):
    o=dict(id=idx,label=name,address=address,meters=[],controllers=[])
    objects.append(o)
    for j in range(3 if idx==1 else 1):
        o["controllers"].append(dict(name=["Водоснабжение","Энергия","Отопление"][j],sn="DEMO-0"+str(j+1),
                rssi=-54-j*7,bat=98-j,check_period_display="1 сутки",last_connection=stamp))
    for k,vals,old,unit,kind in [(1,[125.61],[123.84],"м³","ХВС"),(2,[84.932],[83.501],"м³","ГВС"),
                            (8,[1274.42,1139.01,2141.25] if idx==1 else [79.12,49.16],[1270,1130,2117] if idx==1 else [70,50],"кВт·ч","Электричество"),
                            (13,[15.479],[15.271],"Гкал","Отопление")]:
        if idx!=1 and k!=8:
            continue
        sn=f"MB-{idx}04{k}"
        m=dict(id=k,sn=sn,type=k,vals=vals,unit=unit,state=0,dt=stamp)
        o["meters"].append(m)
        if idx>2:continue
        r=dict(object=idx,meter=k,portal="mes" if k==8 else "mos",sn=sn,account="DEMO-"+str(idx) if k==8 else "FLAT",
               type=k,kind=kind,indices=list(range(len(vals))))
        if k!=8:r["counter"]=sn
        t=dict(r,key=sn,vals=old,address=address,date="2026-03-15")
        if k==8:t["zones"]=["пик","ночь","полупик"][:len(vals)]
        targets.append(t)
        routes.append(r)
state=dict(objects=[1,2],routes=routes,journal=[],enabled=False,timer=True,host="127.0.0.1",port=8787,
           logins=dict(saures="demo@example.org",mes="demo",mos=True),version=(root/"VERSION").read_text().strip(),revision="demo")
snap=dict(objects=objects,targets=targets,stamp=stamp,errors={},revision="test")
page=(root/"dashboard.html").read_text()
page=re.sub('<meta http-equiv=.*?>','',page)
page=page.replace('<link rel="stylesheet" href="/style.css"><script src="/app.js" defer></script>',
                  '<style>'+(root/"style.css").read_text()+'</style>')
script=(root/"app.js").read_text()
script=script[:script.index('init().catch(')]
script+='\nst='+json.dumps(state)+';cat='+json.dumps(snap)+';selected=1;$("#shell").hidden=false;resetDraft();render();\n'
script+="""
const brand="Saures Bridge";
if(!document.title.startsWith(brand)||$("#auth .brand").textContent.trim()!==brand||!$("#footer").textContent.includes(brand))throw Error("branding");
const brandElement=$("header .brand");
if(brandElement.textContent.trim()!==brand||parseFloat(getComputedStyle(brandElement).fontSize)<14||!brandElement.offsetWidth||$("#logout").getBoundingClientRect().right>innerWidth)throw Error("header");
if(document.querySelectorAll(".tile").length!==4)throw Error('cards');
for(const tab of Object.keys(names)){
 navigate(tab);
 if(!$("#page").children.length)throw Error(tab);
}
navigate("map");
if(document.querySelectorAll("[data-object]").length!==4)throw Error("object list");
document.querySelector('[data-object="1"]').click();
if(proposal().objects.join(",")!=="2"||proposal().links.length!==1)throw Error("one object");
document.querySelector('[data-do="all"]').click();
if(proposal().objects.length!==4)throw Error("all objects");
document.querySelector('[data-do="none"]').click();
if(proposal().links.length||proposal().objects.length)throw Error("view only");
resetDraft();render();
if(document.querySelectorAll("select[data-target]").length!==5||proposal().links.length!==5)throw Error('routes');
const tariff=$("select[data-source]");
tariff.value="1";tariff.dispatchEvent(new Event('change',{bubbles:true}));
if(proposal().links.find(x=>x.meter===8).indices[0]!==1)throw Error('tariff');
resetDraft();
const demoTab=location.hash.slice(1);
if(demoTab==="schedule"){
 checks=st.routes.slice(0,3).map((r,i)=>({...r,ok:true,text:"В кабинете уже есть запись за месяц, пропуск · кабинет ["+cat.targets[i].vals.join(", ")+"]"}));
}
if(demoTab==="log"){
 st.journal=cat.targets.map(t=>({...t,period:"2026-03",status:"confirmed"}));
}
navigate(Object.hasOwn(names,demoTab)?demoTab:"overview");
if(document.documentElement.scrollWidth>window.innerWidth+2)throw Error("horizontal overflow");
document.title="BRIDGE_UI_OK";
"""
(folder/"dashboard.html").write_text(page.replace("</body>",'<script>'+script+'</script></body>'))
