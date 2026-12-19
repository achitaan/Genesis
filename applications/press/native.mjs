const el=id=>document.getElementById(id)
const fields=['title','palette','height','sun','spacing'], palettes=['Ember','Alpine','Indigo','Mist']
let revision=0
async function render(){
 const seq=++revision
 const response=await fetch('/poster',{method:'POST',body:fields.map(k=>el(k).value).join('\n')})
 const url='data:image/svg+xml;charset=utf-8,'+encodeURIComponent(await response.text())
 if(seq!==revision||!response.ok)return
 el('preview').src=el('save').href=url
 for(const p of palettes)el(p).setAttribute('aria-pressed',String(p===el('palette').value))
 for(const [field,target] of [['height','amount'],['sun','sunx'],['spacing','space']])el(target).textContent=el(field).value
}
export function main(){
 fields.forEach(k=>el(k).oninput=render)
 palettes.forEach(k=>el(k).onclick=()=>{el('palette').value=k;render()})
 el('shuffle').onclick=()=>{
  el('height').value=10+(+el('height').value*5+31)%111
  el('sun').value=140+(+el('sun').value*11+5)%441
  el('spacing').value=5+(+el('spacing').value+2)%20
  render()
 }
 el('reset').onclick=()=>{fields.forEach((k,i)=>el(k).value=['Painted Hills','Ember',61,470,11][i]);render()}
 el('reset').onclick()
}
