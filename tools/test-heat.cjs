const assert=require("node:assert/strict");
const fs=require("node:fs");
const vm=require("node:vm");
const html=fs.readFileSync(__dirname+"/mos-heat.html","utf8");
const ctx=vm.createContext({document:{getElementById:()=>({})},URL,URLSearchParams,atob,TextDecoder});
vm.runInContext(html.split("<script>")[1].split("</script>")[0],ctx);
const serial="76543210";
const body=JSON.stringify({payload:{counters:[{number:serial,address:"private",indications:[12.345]}]}});
function inspect(content,host="www.mos.ru"){
  const entry={request:{url:"https://"+host+"/api/v1/counters/123456789?code=private",method:"POST",
     headers:[{name:"Cookie",value:"private"}],postData:{text:"ajaxModule=Guis&ajaxAction=getCountersInfo&paycode=private",mimeType:"application/x-www-form-urlencoded"}},
     response:{status:200,content}};
  const out=ctx.inspectHar({log:{entries:[entry]}},serial);
  for(const s of ["private",serial,"123456789","12.345"])assert(!out.includes(s));
  return out;
}
for(const content of [{text:body},{text:Buffer.from(body).toString("base64"),encoding:"base64"}]){
 const out=inspect(content);
 assert(out.includes("$.payload.counters[].number"));
 assert(out.includes("ajaxAction=getCountersInfo"));
}
assert(inspect({}).includes("Совпадений по номеру: 0"));
assert(inspect({text:body},"mos.ru.example.org").includes("Запросов mos.ru: 0"));
assert(inspect({text:"<div>"+serial+"</div>"}).includes("Номер найден в тексте"));
console.log("HAR checks passed");
assert(ctx.inspectHar({log:{entries:[]}},serial).includes("Журнал пуст"));
assert(inspect({text:body},"api2.mos.ru").includes("Запросов mos.ru: 1"));
assert(inspect({text:body},"data.example.org").includes("$.payload.counters[].number"));
assert(!inspect({text:body},"login.mos.ru").includes(serial));
assert(!inspect({text:body},"login.mos.ru").includes("$.payload"));
assert(!inspect({text:"unrelated"},"data.example.org").includes("example.org"));
assert(inspect({mimeType:"application/json"}).includes("Тексты ответов отсутствуют"));
assert(ctx.inspectHar({log:{entries:[{}]}},serial).includes("ошибок разбора: 1"));
