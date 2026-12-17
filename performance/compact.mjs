// Verify the converter on existing source files independently of the timed agents.
import {readFileSync,readdirSync,writeFileSync} from 'node:fs'
import {join,relative} from 'node:path'
import {fileURLToPath} from 'node:url'
import {createRequire} from 'node:module'
import {strict as assert} from 'node:assert'
import {compile} from '../dist/compiler/index.js'
import {nativeSource} from '../dist/compiler/native.js'
import {compact,parse} from '../dist/compiler/parser.js'
const base=fileURLToPath(new URL('../',import.meta.url))
const req=createRequire(process.env.TOKENIZER_DIR?join(process.env.TOKENIZER_DIR,'load.cjs'):import.meta.url)
const {encode}=req('gpt-tokenizer/encoding/o200k_base')
const shape=text=>JSON.stringify(parse(text),(k,v)=>['file','start','end','bodyStart','bodyEnd','line','column'].includes(k)?undefined:v)
const rows=[]
for(const folder of ['applications','performance/regression','performance/submissions','performance/compute/genesis']){
  const dir=join(base,folder)
  const files=readdirSync(dir,{recursive:true}).filter(n=>n.endsWith('.gen')).sort()
  for(const name of files){
    const path=join(dir,name)
    const source=readFileSync(path,'utf8')
    const text=compact(source,path)
    assert.equal(shape(text),shape(source),name)
    const browser=name==='pulse/ui.gen'||name.startsWith('press/')
    const a=compile(path,{browser})
    const b=compile(path,{browser,overrides:{[path]:text}})
    assert.equal(a.diagnostics.length,0,JSON.stringify(a.diagnostics))
    assert.equal(b.diagnostics.length,0,JSON.stringify(b.diagnostics))
    assert.equal(a.code,b.code,name)
    let native=false,compiled
    try{compiled=nativeSource(a,'library')}catch(error){if(error.diagnostic?.code!=='E_NATIVE')throw error}
    if(compiled){
      assert.equal(compiled,nativeSource(b,'library'),name)
      native=true
    }
    rows.push([relative(base,path),encode(source).length,encode(text).length,Number(native)])
  }
}
console.log('Same tree and JavaScript',rows.length,'Same Rust source',rows.filter(r=>r[3]).length)
console.log('Original tokens',rows.reduce((s,r)=>s+r[1],0),'Compact tokens',rows.reduce((s,r)=>s+r[2],0))
writeFileSync(join(base,'performance/compact.csv'),['file,original,compact,identical_rust_source',...rows.map(r=>r.join(','))].join('\n')+'\n')

