import test from 'node:test'
import assert from 'node:assert/strict'
import {execFileSync,spawnSync} from 'node:child_process'
import {resolve,join} from 'node:path'
import {existsSync,mkdtempSync,rmSync,readFileSync,writeFileSync,readdirSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {pathToFileURL} from 'node:url'
import {compile} from '../dist/compiler/index.js'
import {parse,format,compact} from '../dist/compiler/parser.js'
import {nativeSource} from '../dist/compiler/native.js'
const root=resolve(import.meta.dirname,'..')
const local=resolve(root,'../.tools/rust/bin/rustc')
const rustc=process.env.RUSTC||(existsSync(local)?local:'rustc')
const have=spawnSync(rustc,['--version']).status===0
const wasm=have&&existsSync(execFileSync(rustc,['--print','target-libdir','--target','wasm32-unknown-unknown'],{encoding:'utf8'}).trim())
function work(t,source){
  const dir=mkdtempSync(join(tmpdir(),'g4-test-'))
  t.after(()=>rmSync(dir,{recursive:true,force:true}))
  const file=join(dir,'main.gen')
  const write=s=>writeFileSync(file,s)
  write(source)
  const cli=(...args)=>{
    const r=spawnSync(process.execPath,[join(root,'dist/cli/main.js'),'--json',...args],{cwd:dir,encoding:'utf8',timeout:60000,env:{...process.env,RUSTC:rustc}})
    assert.ok(r.stdout,r.stderr)
    return JSON.parse(r.stdout)
  }
  const ok=(...args)=>{const r=cli(...args);assert.equal(r.ok,true,JSON.stringify(r));return r}
  return {dir,file,write,cli,ok,load:async(name)=>import(pathToFileURL(join(dir,name)))}
}
const shape=src=>JSON.stringify(parse(src),(k,v)=>['file','start','end','bodyStart','bodyEnd','column','line'].includes(k)?undefined:v)
test('compact grammar and formatter round-trip every application including collisions',()=>{
  const base=join(root,'applications')
  for(const name of readdirSync(base,{recursive:true}).filter(f=>f.endsWith('.gen'))){
    const orig=readFileSync(join(base,name),'utf8')
    const short=compact(orig)
    assert.equal(shape(short),shape(orig),name)
    assert.equal(shape(format(short)),shape(orig),name)
    assert.equal(compact(short),short,name)
  }
  const collision='type I{n:Int} fn number(i:I)->Int{i.n}'
  assert.equal(shape(compact(collision)),shape(collision))
  assert.ok(compact('fn count(a:List<Int>)->Int {var x=0;for y in a {x+=y;} x}').startsWith('@count(a:[I])I'))
})
test('short bodies, rename, front-end graph, stale patches and verification',t=>{
  const {ok,cli}=work(t,'@f(x:I)I=x*2\n@g(x:I)I=x |> f\n test "double" {assertEq(g(3),6)}')
  const q=ok('focus','f')
  assert.equal(q.source,'@f(x:I)I=x*2')
  assert.deepEqual(q.callers,['main.g'])
  const patch=(base,edit)=>{
    const p=mkdtempSync(join(tmpdir(),'patch4-'))
    t.after(()=>rmSync(p,{recursive:true,force:true}))
    writeFileSync(join(p,'edit.json'),JSON.stringify({base,edits:[edit]}))
    return cli('patch','--verify','--input',join(p,'edit.json'))
  }
  const r=patch(q.base,{op:'body',symbol:'f',source:'x+x'})
  assert.equal(r.applied,true,JSON.stringify(r))
  assert.equal(patch(q.base,{op:'body',symbol:'f',source:'x'}).diagnostics[0].code,'E_STALE')
  const rename=patch(r.base,{op:'rename',symbol:'f',to:'double'})
  assert.equal(rename.applied,true,JSON.stringify(rename))
  assert.match(ok('focus','g').source,/\|> double/)
})
test('external host effects and types, relative modules, asynchronous results and built-ins',async t=>{
  const {dir,cli,ok,write}=work(t,`
    extern async fn twice(x:Int)->Int from "./tools.mjs" "twice"
    extern fn base(x:Str)->Str from "node:path" "basename"
    async @main!host,io{print(base("a/b"));print(await twice(9))}
  `)
  writeFileSync(join(dir,'tools.mjs'),'export async function twice(n){return n*2}')
  assert.equal(ok('run').stdout,'b\n18\n')
  assert.equal(cli('check','--browser').diagnostics[0].code,'E_TARGET')
  ok('build','-o','app.mjs')
  assert.equal(execFileSync(process.execPath,[join(dir,'app.mjs')],{encoding:'utf8'}),'b\n18\n')
  write('extern fn bad(x:Str)->Int from "node:path" "basename"\n@main!io,host{print(bad("a"))}')
  assert.match(cli('run').stderr,/E_HOST_TYPE/)
  write('extern fn bad(x:Str)->Str from "node:path" "basename"\n@f(s:S)S=bad(s)')
  assert.equal(cli('check').diagnostics[0].code,'E_EFFECT')
  assert.equal(ok('run',join(root,'applications/interop')).stdout.trim(),'12.0')
})
test('mixed wasm, native generic helpers, closures and structured exchange',{skip:!wasm},async t=>{
  const code=`type Row {key: Str, score: Float, data:Bytes, flags:Dict<Bool>}
enum Payload { Missing, Rows(List<Row>) }
fn identity<T>(x:T)->T{x}
fn apply<T,U>(f:Fn<T,U>,x:T)->U{f(x)}
@roundTrip(p:Result<Option<Payload>,S>)Result<Option<Payload>,S>=identity(p)
@pick(xs:[I],i:I)I=xs[i]
@increment(a:I)I=apply(|x|x+1,a)
@bounded(n:I)I requires n>=0 ensures result>=0 {n}
@sliceEnd(s:S,i:I)S=slice(s,0,i)
async @slow()S!time{await sleep(1);"done"}
test "ok" {assertEq(increment(3),4);assertEq(await slow(),"done")}`
  const {ok,cli,load}=work(t,code)
  const names='roundTrip,pick,increment,bounded,sliceEnd'
  const r=ok('build','--wasm',names,'-o','app.mjs')
  assert.ok(r.wasmBytes>0)
  const app=await load('app.mjs')
  await app.$tests[0].run()
  const row={key:'λ😀\ud800',score:-1.5,data:Uint8Array.of(0,128,255),flags:{['__proto__']:false,x:true}}
  const payload={tag:'Ok',value:{tag:'Some',value:{tag:'Rows',value:[row]}}}
  assert.deepEqual(app.roundTrip(payload),payload)
  assert.deepEqual(app.roundTrip({tag:'Err',value:'error'}),{tag:'Err',value:'error'})
  assert.throws(()=>app.pick([1],2**32),/E_BOUNDS/)
  assert.equal(app.pick([3],0),3)
  assert.throws(()=>app.bounded(-1),/E_REQUIRES/)
  assert.throws(()=>app.increment(Number.MAX_SAFE_INTEGER),/E_INT_RANGE/)
  assert.throws(()=>app.increment(1.25),/E_WASM_TYPE/)
  assert.equal(app.increment(4),5)
  assert.equal(app.sliceEnd('abc',2**32),'abc')
  assert.equal(cli('build','--wasm','slow').diagnostics[0].code,'E_WASM')
  assert.equal(cli('build','--wasm','pick','--native').diagnostics[0].code,'E_USAGE')
})
test('bytes, bit operations, aliases and mixed SQL parameters',{skip:!have},t=>{
  const {ok,dir,cli,write}=work(t,`
    @main!io{
      b:=buffer(3)
      b[0]=255
      let old=b
      b[1]=128
      assertEq(hex(old),"ff0000")
      assertEq(hex(slice(b,0,2)),"ff80")
      assert(contains(b,128))
      assert(!contains(b,256))
      assert(fromUtf8(b).is_err)
      assertEq(fromUtf8(utf8("🌟")).value,"🌟")
      assertEq(unpack(b),[255,128,0])
      assertEq(add32(4294967295,1),0)
      assertEq(shr32(-1,31),1)
      assertEq(shl32(1,32),1)
      assertEq(and32(-1,or32(1,4)),5)
      assertEq(mul32(-1,-1),1)
      writeBytes("buf",b)
      print(hex(readBytes("buf")))
    }`)
  for(const args of [[],['--native']]){
    assert.equal(ok('run',...args).stdout,'ff8000\n')
    assert.deepEqual([...readFileSync(join(dir,'buf'))],[255,128,0])
  }
  write('@main{b:=buffer(1);b[0]=256}')
  assert.match(cli('run').stderr,/E_BYTE/)
  assert.match(cli('run','--native').stderr,/E_BYTE/)
  write('@main!db,io{print(json(dbQuery(":memory:","select ? as key, ? as n",["mixed",3])))}')
  assert.deepEqual(JSON.parse(ok('run').stdout),[{key:'mixed',n:3}])
})
test('cache detects source changes and corrupt artifacts and always reruns tests',{skip:!have},t=>{
  const {dir,write,ok}=work(t,'@main!io{print("first")}')
  const run=()=>ok('run','--native','--cache','cache')
  assert.equal(run().cache,'miss')
  assert.equal(run().cache,'hit')
  const f=readdirSync(join(dir,'cache')).find(n=>!n.endsWith('.sha256'))
  writeFileSync(join(dir,'cache',f),'damaged')
  assert.equal(run().cache,'miss')
  write('@main!io{print("second")}')
  const r=run()
  assert.equal(r.cache,'miss')
  assert.equal(r.stdout,'second\n')
})
test('range specializations preserve large, negative and boundary arithmetic',{skip:!have},t=>{
  const {dir,file,ok}=work(t,`
    @cost(a:I,b:I,n:I,start:I)I{
      x:=start
      i:=0
      while i<n {x=min(x,9007199254740991)+1+(a+i*b)%1021;i+=1}
      x
    }
    @main!io{
      for a in [0,12,-100,5199231,67108864] {
        for b in [0,100,65000,67108863] {
          print(cost(a,b,123,0))
        }
      }
    }`)
  const src=nativeSource(compile(file))
  assert.match(src,/4294967295i64/)
  assert.equal(ok('run','--native').stdout,ok('run').stdout)
})

