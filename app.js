"use strict";
const $=s=>document.querySelector(s), E=v=>String(v??"").replace(/[&<>"']/g,c=>"&#"+c.charCodeAt(0)+";");
const paths={
 overview:"M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z",
 map:"M4 7h15m-4-4 4 4-4 4M20 17H5m4-4-4 4 4 4",
 plugs:"M7 3v5m10-5v5M5 8h14v3a7 7 0 0 1-14 0zM12 18v4",
 log:"M3 11a9 9 0 1 1 2 7M3 4v7h7M12 7v6l4 2",
 object:"M2 11 12 3l10 8M5 9v12h14V9M10 21v-7h4v7",
 schedule:"M4 5h16v16H4z M8 3v4M16 3v4M4 10h16M8 15l3 3 5-5",
 refresh:"M20 4v6h-6M4 20v-6h6M20 10A8.3 8.3 0 0 0 5 7m-1 7a8.3 8.3 0 0 0 15 3",
 exit:"M9 4H4v16h5m5-13 5 5-5 5M8 12h11",
 check:"M4 12l5 5L20 6",arrow:"M3 12h18m-6-6 6 6-6 6",close:"M6 6l12 12M6 18 18 6",
 1:"M12 2C10 6 5 10 5 15a7 7 0 0 0 14 0c0-5-5-9-7-13zM9 15q0 2 2 3",
 2:"M12 2C10 6 5 10 5 15a7 7 0 0 0 14 0c0-5-5-9-7-13zM8 15q2-3 4 0t4 0",
 8:"M14 2 4 14h7l-1 8 10-13h-7z",
 13:"M4 6h16v13H4zM8 6v13m4-13v13m4-13v13M2 9h2m16 7h2M6 19v2m12-2v2",
 ctrl:"M4 5h16v14H4z M8 10h8m-8 4h3m4 0h1"
};
const icon=k=>'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="'+(paths[k]||paths.ctrl)+'"/></svg>';
const types={1:["Холодная вода","#117bdc","#e5f3ff"],2:["Горячая вода","#df4d55","#ffebed"],8:["Электричество","#b67900","#fff2cd"],13:["Отопление","#aa4db0","#f8e9fa"]};
function sym(k){let t=types[k]||["","#3576ac","#e7f2fe"];return '<span class="icon" style="--tone:'+t[1]+';--tint:'+t[2]+'">'+icon(k)+'</span>'}
const names={overview:"Обзор",object:"Объекты",map:"Сопоставление",plugs:"Подключения",schedule:"Автопередача",log:"Журнал"};
const btn=(a,t,cl="",i="")=>'<button type="button" class="'+cl+'" data-do="'+E(a)+'">'+(i?icon(i):"")+E(t)+'</button>';
const option=(v,t,sel)=>'<option value="'+E(v)+'" '+(sel?"selected":"")+'>'+E(t)+'</option>';
const pill=(v,cl="")=>'<span class="pill '+cl+'">'+E(v)+'</span>';
const key=(a,b)=>'<div class="key"><span>'+E(a)+'</span><strong>'+E(b)+'</strong></div>';
const heading=(t,sub="")=>'<div class="section"><h2>'+E(t)+'</h2>'+sub+'</div>';
const table=(heads,rows)=>'<div class="box table"><table><thead><tr>'+heads.map(h=>'<th>'+E(h)+'</th>').join("")+'</tr></thead><tbody>'+rows.map(r=>'<tr>'+r.map(v=>'<td>'+v+'</td>').join("")+'</tr>').join("")+'</tbody></table></div>';
const empty=(title,text,action="")=>'<div class="box empty"><h2>'+E(title)+'</h2>'+E(text)+'<div>'+action+'</div></div>';
const date=s=>s?E(String(s).replace("T"," ").slice(0,16).replace(/^(\d{4})-(\d{2})-(\d{2})/,"$3.$2.$1")):"—";
const fmt=v=>v==null?"—":Number.isFinite(+v)?new Intl.NumberFormat("ru-RU",{maximumFractionDigits:6}).format(+v):String(v);
const nums=v=>E((v||[]).map(fmt).join(" / ")||"—");
const label=m=>types[m.type]?.[0]||m.kind||"Датчик";
const identity=m=>'<div class="identity">'+sym(m.type)+'<div><strong>'+E(label(m))+'</strong><small>'+E(m.sn||m.name||"Без номера")+'</small></div></div>';
const portal=t=>t.portal==="mes"?"Мосэнергосбыт":"mos.ru";
const dest=t=>portal(t)+" · "+(t.portal==="mes"?t.account:t.kind+" № "+t.sn);
const oid=(o,m)=>o.id+"-"+m.id;
let st,cat={objects:[],targets:[],errors:{}},page="overview",selected,ids=[],draft={},dirty=false,checks=[],loading=false,toastTimer,qrTimer,preview;
const dialog=$("#modal");
function notice(text){let n=$("#toast");n.textContent=text;n.hidden=false;clearTimeout(toastTimer);toastTimer=setTimeout(()=>n.hidden=true,5500)}
async function api(cmd,data={}){
 const r=await fetch("/api",{method:"POST",headers:{"X-Bridge":"1","Content-Type":"application/json"},body:JSON.stringify({...data,cmd})});
 const ret=await r.json();
 if(r.status===401){$("#login").hidden=false;$("#shell").hidden=true;dialog.close();clearTimeout(qrTimer)}
 if(!r.ok)throw Error(ret.error||"Ошибка запроса");
 return ret;
}
async function run(title,fn){
 if(loading)return;
 loading=true;$("#busy b").textContent=title;$("#busy").hidden=false;
 try{await fn()}catch(err){if(dialog.open)$("#dialogError").textContent=err.message;else notice(err.message)}
 finally{$("#busy").hidden=true;loading=false}
}
function modal(title,content,actions=""){
 dialog.innerHTML='<div class="between"><h2>'+E(title)+'</h2><button data-do="close" class="link" aria-label="Закрыть">'+icon("close")+'</button></div>'+content+'<p class="bad" id="dialogError"></p><div class="row">'+actions+'</div>';
 if(!dialog.open)dialog.showModal();
}
dialog.onclose=()=>{clearTimeout(qrTimer);if(!dialog.open)dialog.replaceChildren()};
function allowDiscard(){return !dirty||confirm("Отменить несохранённые изменения сопоставления?")}
function targetOf(r){return cat.targets.find(t=>t.account===r.account&&t.portal===r.portal&&t.counter===r.counter&&t.type===r.type&&(t.portal==="mes"||t.sn===r.sn))}
function saved(o,m){return st.routes.find(r=>r.object===o.id&&r.meter===m.id&&r.sn===m.sn&&r.type===m.type)}
function resetDraft(){
 draft={};ids=[...st.objects];dirty=false;
 for(let o of cat.objects)for(let m of o.meters){
  const r=saved(o,m);if(!r)continue;
  const t=targetOf(r);draft[oid(o,m)]={target:t?.key||"missing",indices:[...r.indices]}
 }
}
async function refresh(){
 const res=await api("refresh");st=res.state;cat=res.catalog;checks=[];
 if(!cat.objects.some(o=>o.id===selected))selected=st.objects[0]||cat.objects[0]?.id;
 if(!cat.objects.some(o=>o.id===selected))selected=cat.objects[0]?.id;
 resetDraft();render()
}
function render(){
 $("#nav").innerHTML=Object.entries(names).map(([k,t])=>(k==="overview"?"<small>Мониторинг</small>":k==="map"?"<small>Управление</small>":"")+btn("nav:"+k,t,page===k?"active":"",k)).join("");
 $("#logout").innerHTML=icon("exit");
 $("#object").innerHTML=cat.objects.map(o=>option(o.id,o.label+" · "+o.address,selected===o.id)).join("")||option(0,"Нет объектов",true);
 $("#footer").innerHTML=pill(st.enabled&&st.timer?"Передача включена":st.enabled?"Таймер выключен":"Передача на паузе",st.enabled&&st.timer?"ok":"")+'<p style="margin-top:12px">Saures Bridge · '+E(st.version)+'</p>';
 $("#title").textContent=names[page];
 $("#subtitle").innerHTML=({overview:"Последнее обновление · "+date(cat.stamp),object:"Все объекты аккаунта SAURES",map:"Выберите объекты и укажите получателя для каждого прибора",plugs:"Доступ к источнику и личным кабинетам",schedule:"Расписание и проверка показаний",log:"История попыток отправки с этого сервера"})[page];
 $("#buttons").innerHTML=btn("refresh","Загрузить данные","","refresh")+(page==="overview"?btn("check","Проверить","primary","check"):"");
 const errors=Object.entries(cat.errors).flatMap(([k,arr])=>arr.map(x=>E(({saures:"SAURES",mes:"МЭС",mos:"mos.ru"})[k]+" · "+x)));
 $("#errors").innerHTML=errors.length?'<div class="notice warn">'+errors.join("<br>")+" "+btn("nav:plugs","Подключения","link")+"</div>":"";
 $("#page").innerHTML=({overview,object:objects,map:mapping,plugs:connections,schedule,log:journal})[page]();
}
function controllers(o){
 if(!o.controllers.length)return "";
 return heading("Контроллеры",pill(o.controllers.length))+'<div class="trio">'+o.controllers.map(c=>'<div class="box"><div class="identity">'+sym("ctrl")+'<div><h3>'+E(c.name||"Контроллер")+'</h3><small>'+E(c.sn)+'</small></div></div><div style="margin-top:14px">'+key("Сигнал",c.rssi!=null?c.rssi+" дБм":"—")+key("Батарея",c.bat!=null?c.bat+" %":"—")+key("Последняя связь",date(c.last_connection))+key("Период",c.check_period_display||"—")+'</div></div>').join("")+'</div>';
}
function overview(){
 const o=cat.objects.find(x=>x.id===selected);
 if(!o)return empty("Подключите источник данных","После входа в SAURES здесь появятся приборы.",btn("nav:plugs","К подключениям","primary"));
 const meters=o.meters.filter(m=>types[m.type]).sort((a,b)=>a.type-b.type);
 const active=st.routes.some(r=>r.object===o.id);
 let html='<div class="between"><h2>'+E(o.label)+'</h2>'+pill(active?"Выбран для передачи":"Только просмотр",active?"info":"")+"</div><p style='margin:5px 0 16px'>"+E(o.address)+"</p>";
 if(!meters.length)return html+empty("Нет показаний","Для объекта не загружены поддерживаемые приборы.")+controllers(o);
 html+='<div class="grid">'+meters.map(m=>{
  const r=saved(o,m),vs=r?r.indices.map(i=>m.vals[i]):m.vals;
  const summary=vs.length===1?fmt(vs[0]):r&&m.type===8?fmt(vs.reduce((sum,v)=>sum+Number(v),0)):"";
  return '<article class="tile">'+identity(m)+'<div><div class="reading">'+E(summary||"—")+' <span>'+E(m.unit)+'</span></div>'+(vs.length>1?'<small>'+vs.map((v,i)=>(r?"T"+(i+1):"#"+i)+" "+E(fmt(v))).join(" · ")+'</small>':"")+'</div><div class="bottom">'+(m.state===0?icon("check"):"⚠")+" "+date(m.dt)+(m.state!==0?" · код "+E(m.state):"")+"</div></article>"
 }).join("")+'</div>';
 html+=heading("Сверка с кабинетами",btn("nav:map","Сопоставить","link","map"));
 html+=table(["Прибор","Получатель","SAURES","В кабинете","Период","Состояние"],meters.map(m=>{
  const r=saved(o,m),t=r&&targetOf(r),v=r?r.indices.map(i=>m.vals[i]):m.vals;
  const lower=t&&t.vals.some((x,i)=>x!=null&&Number(v[i])<Number(x));
  const status=!r?pill("Не связан"):!t?pill("Нет данных","warn"):lower?pill("Ниже принятого","warn"):pill("Связан","ok");
  return [identity(m),r?E(portal(r))+(r.portal==="mes"?"<small>"+E(r.account)+"</small>":""):"—",nums(v),nums(t?.vals),date(t?.date),status];
 }));
 return html+controllers(o)
}
function objects(){
 if(!cat.objects.length)return empty("Нет объектов","Проверьте данные для входа в SAURES.");
 return '<div class="cols">'+cat.objects.map(o=>'<section class="box"><div class="between"><div class="identity">'+sym("object")+'<h2>'+E(o.label)+'</h2></div>'+pill(st.routes.some(r=>r.object===o.id)?"Выбран":"Просмотр",st.routes.some(r=>r.object===o.id)?"info":"")+'</div><p>'+E(o.address)+'</p>'+key("Контроллеров",o.controllers.length)+key("Приборов и датчиков",o.meters.length)+key("Привязок",st.routes.filter(r=>r.object===o.id).length)+btn("open:"+o.id,"Открыть","link","arrow")+'</section>').join("")+'</div>'+btn("nav:map","Выбрать для передачи","primary")
}
function mapping(){
 if(!cat.objects.length)return empty("Нет объектов","Подключите SAURES и загрузите данные.",btn("nav:plugs","Подключения","primary"));
 const choices=cat.objects.map(o=>'<label class="choice"><input type="checkbox" data-object="'+E(o.id)+'" '+(ids.includes(o.id)?"checked":"")+'><span><strong>'+E(o.label)+'</strong><small>'+E(o.address||o.id)+'</small></span></label>').join("");
 let html=(st.enabled?'<div class="notice warn">Для изменения привязок приостановите передачу. '+btn("pause","Приостановить","link")+'</div>':"")+
 '<section class="box"><div class="between"><h2>Объекты · '+ids.length+' из '+cat.objects.length+'</h2><div class="row">'+btn("all","Выбрать все","link")+btn("none","Снять выбор","link")+'</div></div><div class="cols">'+choices+'</div>'+
 (!st.routes.length&&ids.length&&cat.targets.some(t=>t.portal==="mes")?btn("recover","Предложить счета МЭС","link"):"")+'</section>';
 if(!ids.length)html+='<p>Выберите объекты для сопоставления. Без привязок доступен только просмотр.</p>';
 let count=0;
 for(const id of ids){
  const o=cat.objects.find(x=>x.id===id);if(!o){html+='<p class="notice warn">Объект '+E(id)+' недоступен. Обновите данные или снимите выбор со всех объектов и выберите нужные.</p>';continue}
  html+=heading(o.label,'<small>'+E(o.address)+'</small>');
  if(!o.meters.some(m=>types[m.type]))html+='<p>Нет поддерживаемых приборов для передачи.</p>';
  for(const m of o.meters.filter(x=>types[x.type])){
   const k=oid(o,m),d=draft[k]||{},valid=cat.targets.filter(t=>m.type===t.type&&(m.type===8||m.sn===t.sn));
   const t=valid.find(x=>x.key===d.target);
   if(t)count++;
   const opts=option("","Не передавать",!d.target)+(d.target&&!t?option("missing","Сохранённая связь недоступна",true):"")+valid.map(x=>option(x.key,dest(x)+" · "+x.address,t===x)).join("");
   html+='<div class="box"><div class="match"><div>'+identity(m)+'<p style="margin-top:9px">'+nums(m.vals)+" "+E(m.unit)+'</p></div><div class="arrow">'+icon("arrow")+'</div><div><select aria-label="Получатель" data-target="'+E(k)+'">'+opts+'</select><div class="dest">'+(t?'В кабинете <b>'+nums(t.vals)+'</b> · '+date(t.date):!valid.length?'<span class="bad">Нет подходящей пары. Проверьте подключения и номер прибора.</span>':"Выберите получателя")+'</div></div></div>';
   if(t&&(m.vals.length>1||m.type===8)){
    html+='<div class="tariffs">'+t.vals.map((v,j)=>'<label>'+E(t.zones?.[j]?"T"+(j+1)+" · "+t.zones[j]:label(m))+' · '+E(fmt(v))+'<select data-source="'+E(k)+'" data-index="'+j+'">'+option("","Выберите значение",d.indices[j]==null)+m.vals.map((x,z)=>option(z,"№ "+z+" · "+fmt(x)+" "+m.unit,d.indices[j]===z)).join("")+'</select></label>').join("")+'</div>'
   }
   if(t&&t.vals.some((v,j)=>v!=null&&Number(m.vals[d.indices[j]])<Number(v)))html+='<p class="bad">Показание ниже принятого. Отправка уменьшенного значения блокируется.</p>';
   if(t&&m.type===13)html+='<p>Экспериментальная отправка Гкал. Убедитесь в совпадении единиц.</p>';
   html+='</div>';
  }
 }
 return html+'<div class="box between sticky"><div><strong>Выбрано приборов · '+count+'</strong><small>Передаются только привязанные приборы</small></div><div class="row">'+btn("reset","Сбросить правки")+btn("preview","Проверить привязки","primary","check")+'</div></div>'
}
function proposal(){
 let links=[];
 for(const id of ids){
  const o=cat.objects.find(o=>o.id===id);
  if(!o)throw Error("Выбранный объект недоступен. Обновите данные");
  for(let m of o.meters){

   const d=draft[oid(o,m)];
   if(d?.target)links.push({...d,object:id,meter:m.id})
  }
 }
 return {objects:ids,links,revision:cat.revision,config:st.revision,heat:true}
}
function connections(){
 return '<div class="trio">'+[["saures","SAURES","Загрузка объектов, показаний и контроллеров"],["mos","mos.ru","Вода и отопление · вход по QR"],["mes","Мосэнергосбыт","Электричество · лицевые счета и тарифы"]].map(([k,title,hint])=>{
  const errors=cat.errors[k]||[];
  return '<section class="box"><div class="between"><h2>'+title+'</h2>'+(errors.length?pill("Проверить","warn"):!st.logins[k]?pill("Не подключён"):cat.stamp?pill("Доступен","ok"):pill("Нет проверки"))+'</div><p>'+hint+'</p><p style="overflow-wrap:anywhere">'+E(k==="mos"?(st.logins.mos?"Сессия сохранена":"Требуется вход"):st.logins[k]||"Не настроено")+'</p>'+btn(k==="mos"?"qr":"credentials:"+k,k==="mos"?"Войти по QR":"Настроить")+'</section>'
 }).join("")+'</div>'+heading("Приборы и лицевые счета")+(cat.targets.length?table(["Кабинет","Получатель","Адрес","Последняя запись","Показания"],cat.targets.map(t=>[E(portal(t)),E(t.portal==="mes"?t.account:t.kind+" · "+t.sn),'<div class="long">'+E(t.address)+'</div>',date(t.date),nums(t.vals)])):empty("Список пуст","Загрузите данные кабинетов."))
}
function schedule(){
 const ready=st.enabled&&st.timer;
 let html='<div class="box"><div class="between"><h2>Ежемесячная отправка</h2>'+pill(ready?"Включена":st.enabled?"Таймер выключен":"На паузе",ready?"ok":"")+'</div><p>С 20 по 24 число в 12:00 по Москве. Уже принятые показания пропускаются.</p>'+key("Таймер systemd",st.timer?"Работает":"Остановлен")+key("Привязанных приборов",st.routes.length)+key("Адрес кабинета",st.host+" · порт "+st.port);
 if(!st.timer)html+='<p class="notice warn">Запустите на сервере <code>systemctl enable --now saures-bridge.timer</code></p>';
 html+='<div class="row" style="margin-top:16px">'+btn("check","Проверить без отправки","primary","check")+(st.enabled?btn("pause","Приостановить","danger")+btn("send","Передать сейчас"):st.routes.length?btn("enable","Разрешить передачу"):"")+'</div></div>';
 html+='<div class="box"><div class="between"><h2>Диагностика и уведомления</h2><div class="row">'+btn("report","Отчёт")+btn("heat","Отопление")+btn("email","Уведомления")+'</div></div>'+key("Email",st.email||"Отключены")+'</div>';
 if(checks.length)html+=heading("Результаты")+checks.map(x=>'<div class="box"><div class="row">'+pill(x.ok?"Проверено":"Ошибка",x.ok?"ok":"bad")+'<strong>'+E(x.kind)+" "+E(x.sn||"")+' · '+E(cat.objects.find(o=>o.id===x.object)?.label||x.object||"")+'</strong></div><p>'+E(x.text)+'</p></div>').join("");
 return html
}
function journal(){
 return st.journal.length?table(["Месяц","Кабинет","Счёт / ID","Прибор","Значение","Статус"],st.journal.map(r=>[E(r.period),E(portal(r)),E(r.account),E(r.counter||"Электричество"),nums(r.vals),r.status==="confirmed"?pill("Подтверждено","ok"):pill("Нужна сверка","warn")])):empty("Пока нет отправок","В журнале появятся только попытки передачи с этого сервера. Проверки сюда не записываются.",btn("nav:schedule","Автопередача","link"))
}
async function qrStart(){
 const q=await api("qr");modal("Вход в mos.ru",'<p>Отсканируйте код в мобильном приложении и подтвердите вход.</p><canvas id="qr"></canvas>',btn("qr","Обновить QR"));
 const size=q.matrix.length,cv=$("#qr");cv.width=cv.height=size*5;
 const ctx=cv.getContext("2d");ctx.fillStyle="white";ctx.fillRect(0,0,cv.width,cv.height);ctx.fillStyle="black";
 q.matrix.forEach((row,i)=>row.forEach((cell,j)=>{if(cell)ctx.fillRect(j*5,i*5,5,5)}));
 clearTimeout(qrTimer);qrTimer=setTimeout(()=>poll(),2300)
}
async function poll(code){
 if(!dialog.open)return;
 try{
  const q=await api("poll",{code});
  if(!dialog.open)return;
  if(q.step==="done"){dialog.close();await run("Загрузка данных",refresh);return}
  if(q.step==="wait"){qrTimer=setTimeout(()=>poll(),2300);return}
  modal("Подтверждение входа",'<label>'+ (q.step==="sms_required"?"Код из SMS":"Код из приложения")+'<input id="code" inputmode="numeric" autocomplete="one-time-code"></label>',btn("code","Подтвердить","primary"))
 }catch(e){if(dialog.open)$("#dialogError").textContent=e.message}
}
function navigate(key){page=key;document.querySelector("aside").classList.remove("open");render();window.scrollTo(0,0)}
document.addEventListener("change",e=>{
 let el=e.target,d=el.dataset;
 if(el.id==="object"){
  if(dirty&&page==="map"){el.value=selected;notice("Сначала сохраните или сбросьте изменения");return}
  selected=+el.value;navigate("overview");return
 }
 if(d.object!=null)ids=el.checked?[...ids,+d.object]:ids.filter(id=>id!==+d.object);
 else if(d.target){
  const t=cat.targets.find(x=>x.key===el.value);
  const m=cat.objects.flatMap(o=>o.meters.map(m=>[oid(o,m),m])).find(x=>x[0]===d.target)?.[1];
  draft[d.target]={target:el.value,indices:t?t.vals.map((v,j)=>t.vals.length===m.vals.length?j:null):[]}
 }else if(d.source)draft[d.source].indices[+d.index]=el.value===""?null:+el.value;
 else return;
 dirty=true;render()
});
document.addEventListener("click",ev=>{
 const el=ev.target.closest("[data-do]");if(!el)return;
 const [cmd,arg]=el.dataset.do.split(":");
 if(cmd==="close"){dialog.close();return}
 if(loading)return;
 if(cmd==="menu"){$("aside").classList.toggle("open");return}
 if(cmd==="nav"||cmd==="open"){
  if(cmd==="open")selected=+arg;
  navigate(cmd==="nav"?arg:"overview");return
 }
 if(cmd==="all"||cmd==="none"){ids=cmd==="all"?cat.objects.map(o=>o.id):[];dirty=true;render();return}
 if(cmd==="recover"){if(dirty&&Object.values(draft).some(x=>x.target)&&!confirm("Заменить ручной выбор совпавших счетов МЭС?"))return;run("Ищем совпадения",async()=>{
  const res=await api("recover",proposal());
  for(const x of res.links)draft[x.object+"-"+x.meter]=x;
  dirty=true;render();notice("Подобрано счетов: "+res.links.length+". Проверьте адреса и тарифы перед сохранением.")
 });return}
 if(cmd==="report"||cmd==="heat"){run("Диагностика",async()=>{
  const res=await api(cmd,{config:st.revision});modal("Диагностика","<pre>"+E(res.text)+"</pre>",btn("close","Закрыть"))
 });return}
 if(cmd==="email"){modal("Уведомления",'<label>Email<input type="email" id="mail" value="'+E(st.email||"")+'"></label><p>Для отключения оставьте поле пустым. При сохранении адреса будет отправлено пробное письмо через sendmail.</p>',btn("close","Отмена")+btn("notify","Сохранить","primary"));return}
 if(cmd==="notify"){run("Настройка уведомлений",async()=>{st=await api("notify",{config:st.revision,email:$("#mail").value,confirmed:true});dialog.close();render()});return}
 if(cmd==="send"){if(dirty){notice("Сначала сохраните или сбросьте изменения");return}modal("Передать показания сейчас?",'<p>Будет выполнена реальная отправка с 20 по 24 число по Москве. Уже принятые показания пропускаются.</p>'+st.routes.map(r=>key(r.sn,portal(r)+" · "+r.account)).join(""),btn("close","Отмена")+btn("submitReadings","Передать","primary"));return}
 if(cmd==="submitReadings"){dialog.close();run("Передача показаний",async()=>{const res=await api("send",{config:st.revision,confirmed:true});st=res.state;checks=res.results;render()});return}
 if(cmd==="reset"){resetDraft();render();return}
 if(cmd==="logout"){if(allowDiscard())run("Выход",async()=>{await api("logout");dirty=false;location.reload()});return}
 if(cmd==="refresh"){if(allowDiscard())run("Загружаем данные из кабинетов…",refresh);return}
 if(cmd==="credentials"){
  if(!allowDiscard())return;
  modal(arg==="mes"?"Мосэнергосбыт":"SAURES",'<label>Логин<input id="account" autocomplete="off" value="'+E(st.logins[arg])+'"></label><label>Пароль<input id="pass" type="password" autocomplete="new-password"></label><p>Сначала проверим доступ, затем сохраним данные на сервере.</p>',btn("apply:"+arg,"Проверить и сохранить","primary"));return
 }
 if(cmd==="apply"){run("Проверяем доступ",async()=>{await api("credentials",{provider:arg,config:st.revision,login:$("#account").value,password:$("#pass").value});dialog.close();await refresh()});return}
 if(cmd==="qr"){if(allowDiscard())run("Запрашиваем QR",qrStart);return}
 if(cmd==="code"){poll($("#code").value);return}
 if(cmd==="preview"){run("Проверяем привязки",async()=>{
  preview=proposal();const res=await api("preview",preview);
  const removed=st.routes.filter(a=>!res.routes.some(b=>a.object===b.object&&a.meter===b.meter&&a.account===b.account&&a.counter===b.counter));
  modal("Подтвердите привязки",res.routes.map(r=>key((cat.objects.find(o=>o.id===r.object)?.label||r.object)+" · "+(r.kind||"Электричество")+" · "+r.sn,portal(r)+" · "+r.account+" · "+(targetOf(r)?.address||"")+" ["+r.indices.join(",")+"]")).join("")+
   (removed.length?'<p class="notice warn">Будут заменены или удалены связи приборов '+removed.map(r=>E(r.sn)).join(", ")+'</p>':"")+
   (res.routes.some(r=>r.type===13)?'<p class="notice warn">Отопление · экспериментальная передача. Сверьте номер и единицы Гкал.</p>':"")+
   '<p>Сохранение заменит список привязок. Отправка останется выключенной.</p>',btn("close","Назад")+btn("save","Сохранить привязки","primary"))
 });return}
 if(cmd==="save"){run("Сохраняем",async()=>{st=await api("save",{...preview,confirmed:true});checks=[];dialog.close();resetDraft();render();notice("Привязки сохранены. Отправка выключена.")});return}
 if(cmd==="pause"){run("Отключаем отправку",async()=>{st=await api("pause");render();notice("Автопередача отключена. Привязки можно изменить.")});return}
 if(cmd==="enable"){modal("Включить передачу?",'<p>После проверки реальная отправка будет разрешена. '+(st.timer?"Таймер активен.":"Таймер выключен. Для расписания запустите его на сервере.")+' Приборов: '+st.routes.length+'.</p>',btn("close","Отмена")+btn("activate","Включить","primary"));return}
 if(cmd==="check"||cmd==="activate"){
  if(dirty){notice("Сначала сохраните или сбросьте изменения");return}
  dialog.close();run("Сверяем показания без отправки…",async()=>{
   let res=await api(cmd==="activate"?"enable":"check",{config:st.revision,confirmed:cmd==="activate"});
   st=res.state;checks=res.results;navigate("schedule")
  })
 }
});
$("#auth").onsubmit=async ev=>{
 ev.preventDefault();$("#authError").textContent="";
 const form=ev.target;
 try{await api("login",Object.fromEntries(new FormData(form)));form.reset();await init()}
 catch(e){$("#authError").textContent=e.message}
};
async function init(){
 st=await api("state");$("#login").hidden=true;$("#shell").hidden=false;
 page="overview";cat={objects:[],targets:[],errors:{}};checks=[];resetDraft();render();await run("Загружаем объекты и показания…",refresh)
}
init().catch(e=>{$("#login").hidden=false;if(e.message!=="Войдите в кабинет")$("#authError").textContent=e.message});
window.addEventListener("beforeunload",e=>{if(dirty){e.preventDefault();e.returnValue=""}});

