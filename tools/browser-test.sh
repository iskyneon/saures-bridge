#!/bin/bash
set -eu
d=$(mktemp -d)
trap 'rm -rf "$d"' EXIT
sed '/<\/script>/,$d' tools/mos-heat.html > "$d/test.html"
cat >> "$d/test.html" <<'HTML'
const sample={log:{entries:[{request:{url:"https://www.mos.ru/test/counters",method:"GET"},response:{status:200,content:{text:JSON.stringify({number:"123456"})}}}]}};
const files=new DataTransfer();
files.items.add(new File([JSON.stringify(sample)],"test.har"));
byId("file").files=files.files;
byId("serial").value="123456";
byId("analyze").onclick().then(()=>{
 if(byId("output").value.includes("$.number") && !byId("result").hidden)document.title="TEST_OK";
});
</script></body></html>
HTML
google-chrome --headless --disable-gpu --user-data-dir="$d/profile" --virtual-time-budget=5000 --dump-dom "file://$d/test.html" > "$d/dom"
grep -q '<title>TEST_OK</title>' "$d/dom"
