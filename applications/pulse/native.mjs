const el=id=>document.getElementById(id)
async function history(){
 const rows=await (await fetch('/runs')).json()
 el('runs').textContent=rows.map(r=>r.ts.slice(0,19)+' UTC     '+r.count+' samples     p95 '+r.p95+' ms').join('\n')||'No runs saved yet.'
}
let revision=0
async function update(save){
 const seq=++revision
 try{
  const response=await fetch(save?'/runs':'/measure',{method:'POST',body:el('samples').value})
  const m=await response.json()
  if(save&&response.ok)await history()
  if(seq!==revision)return
  if(!response.ok){el('notice').textContent=m;return}
  for(const k of ['count','median','peak','p95'])el(k).textContent=m[k]
  m.bins.forEach((n,i)=>{el('bar'+i).style.height=(n*100/Math.max(...m.bins,1))+'%';el('label'+i).textContent=n})
  el('notice').textContent=save?'Saved locally':''
 }catch{el('notice').textContent='Unable to reach the local service'}
}
export async function main(){
 el('save').onclick=()=>update(true)
 el('samples').oninput=()=>update(false)
 await Promise.all([history(),update(false)])
}
