import test from 'node:test'
import assert from 'node:assert/strict'
import {spawnSync,execFileSync} from 'node:child_process'
import {mkdtempSync,writeFileSync,readFileSync,existsSync,rmSync} from 'node:fs'
import {join,resolve} from 'node:path'
import {tmpdir} from 'node:os'
import {compile} from '../../dist/compiler/index.js'
import {nativeSource} from '../../dist/compiler/native.js'
import {decide,checkCertificate} from '../../dist/compiler/kernel.js'
import {format,compact} from '../../dist/compiler/parser.js'
const root=resolve(import.meta.dirname,'../..')
const entry=join(root,'proof-test.gen')
const build=(src,opts={})=>compile(entry,{overrides:{[entry]:src},...opts})
const accept=src=>{
  const b=build(src)
  assert.deepEqual(b.diagnostics,[],src)
  assert.ok(b.code && b.proofs.length)
  for(const p of b.proofs)for(const step of p.steps)assert.ok(checkCertificate(step.cert))
  return b
}
const deny=(src,code='E_UNPROVED')=>{
  const b=build(src)
  assert.equal(b.code,'')
  assert.equal(b.diagnostics[0]?.code,code,src+' '+JSON.stringify(b.diagnostics))
  assert.throws(()=>nativeSource(b))
  return b.diagnostics[0]
}
function project(t,src){
  const cwd=mkdtempSync(join(tmpdir(),'genesis-06-'))
  t.after(()=>rmSync(cwd,{recursive:true,force:true}))
  const file=join(cwd,'main.gen')
  const write=s=>writeFileSync(file,s)
  write(src)
  function cli(args,input=''){
    const r=spawnSync(process.execPath,[join(root,'dist/cli/main.js'),'--json',...args],{
      cwd,input,encoding:'utf8',env:{...process.env,LEAN:'/does/not/exist'}})
    assert.ok(r.stdout,r.stderr)
    const out=JSON.parse(r.stdout)
    assert.equal(r.status,out.ok?0:1)
    return out
  }
  return {cwd,file,write,cli}
}

test('kernel checks both forms of evidence and rejects forged multipliers',()=>{
  const empty=decide([[0n,1n],[-1n,-1n]])
  assert.equal(empty.kind,'empty')
  assert.ok(checkCertificate(empty.cert))
  assert.equal(checkCertificate({...empty.cert,weights:['0','0']}),false)
  assert.equal(checkCertificate({...empty.cert,weights:['-1','1']}),false)
  const point=decide([[-40n,1n],[50n,-1n]])
  assert.equal(point.kind,'point')
  assert.ok(checkCertificate(point.cert))
  assert.equal(checkCertificate({...point.cert,point:['39']}),false)
  assert.equal(decide([[-1n,2n],[1n,-2n]]).kind,'unknown')
})

test('1200 random constraint systems checked against exhaustive integer enumeration',()=>{
  let seed=8042
  const rand=()=>BigInt(((seed=(1664525*seed+1013904223)>>>0)%9)-4)
  for(let n=0;n<1200;n++){
    const rows=[[3n,1n],[3n,-1n],[3n,0n,1n],[3n,0n,-1n]]
    for(let i=0;i<4;i++)rows.push([rand(),rand(),rand()])
    let valid=false
    for(let x=-3n;x<=3n;x++)for(let y=-3n;y<=3n;y++)
      if(rows.every(([c,a,b=0n])=>c+a*x+b*y>=0n))valid=true
    const r=decide(rows)
    if(r.kind!=='unknown'){
      assert.equal(r.kind==='point',valid)
      assert.ok(checkCertificate(r.cert))
    }
  }
})

test('functions with no postcondition must still be safe',()=>{
  assert.match(deny('@inc(x:I)I=x+1').message,/9007199254740991/)
  deny('@bad(x:I)I {x+1-1}')
  deny('@bad(x:I)I requires x+1>0 {x}')
  accept('@inc(x:I)I requires x<9007199254740991 {x+1}')
  accept('@square(x:I)I requires x>=-100 && x<=100 ensures result<=10000 {x*x}')
  deny('@square(x:I)I=x*x')
})

test('rare counterexamples and unsatisfiable domains are rejected',()=>{
  assert.match(deny('@id(x:I)I ensures result==x {if x==123456 {return 1} x}').message,/123456/)
  deny('@vacuous(x:I)I requires x>0 && x<0 ensures false {x}')
  deny('@vacuous(x:B)B requires x && !x {x}')
  deny('test "no" {assertEq(1,2)}')
  deny('@f(x:I)I {assert(x!=7) x}')
})

test('short circuit logic and branch-specific overflow checks',()=>{
  accept('@f(x:I)B ensures result {x==9007199254740991 || x+1>x}')
  deny('@f(x:I)B ensures result {x+1>x || x==9007199254740991}')
  accept('@f(x:I,b:B)I ensures result>=0 {if b {return abs(x)} max(x,0)}')
  accept('@f(x:I)I ensures result>=-2 && result<=2 {x%3}')
  deny('@f(x:I)I=x/0')
})

test('callers must discharge preconditions and helpers are checked universally',()=>{
  const pre='@g(x:I)I requires x>0 {x-1}\n'
  deny(pre+'@bad(x:I)I=g(x)')
  accept(pre+'@ok(x:I)I ensures result>=0 {if x>0 {g(x)} else {0}}')
  deny('@g(x:I)I=x+1 @ok()I=g(1)')
  deny('@main!io{print(1)} @unused(x:I)I ensures false {x}')
})

test('bounds obligations for parameters and literal lists',()=>{
  deny('@f(xs:[I])I=xs[0]')
  deny('@f(xs:[I],i:I)I requires i>=0 && i<=len(xs) {xs[i]}')
  accept('@f(xs:[I],i:I)I requires i>=0 && i<len(xs) {xs[i]}')
  accept('@f(i:I)I requires i>=0 && i<2 ensures result>=9 {[9,12][i]}')
  deny('@f(i:I)I requires i>=0 && i<2 ensures result==9 {[9,12][i]}')
})

test('induction proves entry, preservation, decrease and exit',()=>{
  const src=readFileSync(join(root,'applications/certified/main.gen'),'utf8')
  for(const s of [src,compact(src),format(src)])accept(s)
  for(const bad of [src.replace('right:=0','right:=1'),src.replace('right+=1','right+=2'),
    src.replace('decreases left','decreases n'),src.replace('decreases left','decreases -left'),
    src.replace('result==n','result<n')])deny(bad)
  deny('@f(){while true {}}','E_PROOF_FRAGMENT')
  deny('@f(x:I)I=f(x)','E_PROOF_FRAGMENT')
  deny('extern fn f(x:Int)->Int from "node:path" "join"','E_PROOF_FRAGMENT')
})

test('folding respects endpoint overflow, empty ranges, negative rates and shadowing',async()=>{
  const src='@f(n:I,k:I)I requires n>=-10 && n<=100 && k>=-15 && k<=15 {a:=5 for i:2..n {a-=k} a}'
  const fast=accept(src),slow=build(src,{optimize:false})
  const load=b=>import('data:text/javascript;base64,'+Buffer.from(b.code).toString('base64'))
  const [a,b]=await Promise.all([load(fast),load(slow)])
  for(let n=-10;n<=100;n++)for(let k=-15;k<=15;k++){
    assert.equal(a.f(n,k),5-Math.max(0,n-2)*k)
    assert.equal(a.f(n,k),b.f(n,k))
  }
  assert.throws(()=>a.f(0.5,1),/E_INPUT/)
  assert.throws(()=>a.f(101,1),/E_REQUIRES/)
  deny('@f(){a:=9007199254740991 for i:0..1 {a+=1}}')
  deny('@f(){a:=0 for i:0..10000001 {a+=1}}')
  deny('@f(){a:=0 for i:1..2 {a+=i}}','E_PROOF_FRAGMENT')
  deny('@f(){a:=1 for i:0..1 {a+=a}}','E_PROOF_FRAGMENT')
})

test('all command paths reject invalid imports before emitting any artifact',t=>{
  const {cwd,cli}=project(t,'import "./helper.gen"\n@main{}')
  writeFileSync(join(cwd,'helper.gen'),'@bad(n:I)I ensures result==n {n-1}')
  const file=join(cwd,'old.mjs')
  writeFileSync(file,'preserved')
  for(const args of [['check'],['run'],['verify'],['test'],['build','-o',file],
      ['build','--browser','-o','b.mjs'],['build','--native','-o','b.bin'],
      ['build','--wasm','bad','-o','w.mjs'],['build','--emit-rust','-o','b.rs']]){
    const r=cli(args)
    assert.equal(r.diagnostics[0].code,'E_UNPROVED')
    assert.match(r.diagnostics[0].file,/helper.gen/)
  }
  assert.equal(readFileSync(file,'utf8'),'preserved')
  for(const path of ['b.mjs','w.mjs','b.bin','b.rs'])assert.ok(!existsSync(join(cwd,path)))
})

test('proof records replay without external tools and reject mutations and stale sources',t=>{
  const source='@id(x:I)I requires x>0 ensures result>=1 {x}'
  const {cwd,cli,write}=project(t,source)
  const file=join(cwd,'id.gproof')
  const original=cli(['prove','-o',file])
  assert.equal(original.checker,'Genesis')
  const replay=()=>cli(['prove','--input',file])
  assert.ok(replay().replayed)
  const data=JSON.parse(readFileSync(file,'utf8'))
  const step=data.proofs[0].steps.find(s=>s.cert.weights)
  step.cert.weights=step.cert.weights.map(()=>'0')
  writeFileSync(file,JSON.stringify(data))
  assert.equal(replay().diagnostics[0].code,'E_CERTIFICATE')
  assert.ok(cli(['prove','-o','fresh.gproof']).ok)
  write(source+' // changed')
  assert.equal(cli(['prove','--input','fresh.gproof']).diagnostics[0].code,'E_CERTIFICATE')
})

test('edits cannot weaken contracts or commit unproved bodies, and can repair a broken file',t=>{
  const src='@id(x:I)I ensures result==x {x}'
  const {cli,file,write}=project(t,src)
  const edit=(op,source)=>cli(['patch'],JSON.stringify({base:cli(['focus','id']).base,edits:[{op,symbol:'id',source}]}))
  assert.equal(edit('body','if x==550 {return 1} x').diagnostics[0].code,'E_UNPROVED')
  assert.equal(edit('replace','@id(x:I)I ensures true {0}').diagnostics[0].code,'E_PROOF_CHANGE')
  assert.equal(readFileSync(file,'utf8'),src)
  write(src.replace('{x}','{0}'))
  assert.ok(edit('body','x').applied)
  assert.ok(cli(['check']).ok)
})

test('all preview applications compile and run their certified tests on Node',()=>{
  for(const app of ['verified','meter','certified','tiered','pairs','samples']){
    const path=join(root,'applications',app)
    const output=execFileSync(process.execPath,[join(root,'dist/cli/main.js'),'test',path,'--json'])
    assert.ok(JSON.parse(output).passed)
  }
})

const compiler=process.env.RUSTC||resolve(root,'../.tools/rust/bin/rustc')
const rustc=existsSync(compiler)?compiler:'rustc'
const hasRust=spawnSync(rustc,['--version']).status===0
test('native and WebAssembly execute certified bodies and preserve the rate calculation',{skip:!hasRust},()=>{
  const cli=join(root,'dist/cli/main.js')
  const env={...process.env,RUSTC:rustc}
  for(const app of ['meter','tiered','certified','verified','pairs','samples']){
    const r=JSON.parse(execFileSync(process.execPath,[cli,'test',join(root,'applications',app),'--native','--json'],{env}))
    assert.ok(r.passed)
  }
  const lib=execFileSync(rustc,['--print','target-libdir','--target','wasm32-unknown-unknown'],{encoding:'utf8'}).trim()
  if(existsSync(lib)){
    const result=execFileSync(process.execPath,[cli,'run',join(root,'applications/tiered'),'--wasm','price'],
      {env,input:'8900123',encoding:'utf8'})
    assert.equal(result,String(5+11*8900123))
  }
})

test('dynamic rates preserve every bounded positive and negative increment',async()=>{
  const src='@f(n:I,k:I)I requires n>=0 && n<=20 && k>=-20 && k<=20 ensures result==n*k {a:=0 for i:0..n {a+=k} a}'
  const fast=accept(src)
  const a=await import('data:text/javascript;base64,'+Buffer.from(fast.code).toString('base64'))
  for(let n=0;n<=20;n++)for(let k=-20;k<=20;k++)assert.equal(a.f(n,k),n*k||0)
  deny(src.replace('a+=k','a-=k'))
  deny(src.replace('k<=20','k<=9007199254740991'))
  deny('@bad(x:I)I requires x>0 && x<20 ensures result==x*x+1 {x*x}')
})

test('a proof timeout or unsupported construct cannot be turned into acceptance',()=>{
  deny('@f(a:B,b:B,c:B,d:B,e:B,f:B,g:B,h:B,i:B)B{true}','E_PROOF_LIMIT')
  deny('@f(x:I)I requires x==0 && x!=0 {x}')
  deny('@bad(n:I)I {x:=0 while x<n invariant x>=0 decreases n-x {x+=2} x}','E_UNPROVED')
})

test('arithmetic series is equivalent to its loop over the whole small domain',async()=>{
  const load=b=>import('data:text/javascript;base64,'+Buffer.from(b.code).toString('base64'))
  for(const op of ['+','-']){
    const source='@f(n:I)I requires n>=-2 && n<=1000 {s:=1 for i:0..n {s'+op+'=i} s}'
    const fast=accept(source)
    const slow=build(source,{optimize:false})
    const [a,b]=await Promise.all([load(fast),load(slow)])
    let reference=1
    for(let n=-2;n<=1000;n++){
      if(n>0)reference+=(op==='+'?1:-1)*(n-1)
      assert.equal(a.f(n),reference)
      assert.equal(b.f(n),reference)
    }
  }
  deny('@bad(n:I)I requires n>=0 && n<=5 {s:=9007199254740990 for i:0..n {s+=i} s}')
  deny('@bad(n:I)I requires n>0 && n<=5 ensures result==n*(n+1)/2 {s:=0 for i:0..n {s+=i} s}')
  deny('@bad(n:I)I requires n>0 && n<=5 {s:=0 for i:1..n {s+=i} s}','E_PROOF_FRAGMENT')
})

test('JavaScript boundary snapshots integer lists before proving assumptions are used',async()=>{
  const b=accept('@pick(xs:[I])I requires len(xs)>0 {xs[0]}')
  const m=await import('data:text/javascript;base64,'+Buffer.from(b.code).toString('base64'))
  let reads=0
  const xs=[0]
  Object.defineProperty(xs,0,{get(){return ++reads===1?7:0.25}})
  assert.equal(m.pick(xs),7)
  assert.throws(()=>m.pick(xs),/E_INPUT/)
  assert.throws(()=>m.pick(Array(2)),/E_INPUT/)
})

test('proved list operations preserve lengths, values and bounds',async()=>{
  const src=readFileSync(join(root,'applications/samples/main.gen'),'utf8')
  const b=accept(src)
  const m=await import('data:text/javascript;base64,'+Buffer.from(b.code).toString('base64'))
  for(let n=1;n<=32;n++){
    const xs=Array.from({length:n},(_,i)=>i%7-3)
    const baseline=xs.slice()
    for(let k=0;k<n;k++){
      const updated=m.correct(xs,k,11)
      assert.deepEqual(xs,baseline)
      assert.deepEqual(updated,xs.with(k,11))
      assert.equal(m.peak(updated),k)
      assert.equal(m.positives(updated),updated.filter(x=>x>0).length)
    }
  }
  deny(src.replace('out[i]=x','out[i]=1'))
  deny(src.replace('n+=1','n+=2'))
  deny(src.replace('len(xs)>0','len(xs)>=0'))
  deny(src.replace('i<len(xs)','i<=len(xs)'))
  deny('@f(xs:[I])I {i:=0 ys:=xs while i<len(ys) invariant i>=0 decreases len(ys)-i {ys[i]=2 i+=1} i}','E_PROOF_FRAGMENT')
  accept('@f(xs:[I])I requires len(xs)>0 ensures result==xs[0] {xs[0]}')
  deny('@f(xs:[I])I requires len(xs)>1 ensures result==xs[1] {xs[0]}')
  accept('@f(xs:[I],x:I)[I] requires len(xs)<4294967295 ensures result[len(xs)]==x {push(xs,x)}')
  deny('@f(xs:[I],x:I)[I] {push(xs,x)}')
  accept('@f(x:I)I ensures result==x {fill(2,x)[1]}')
  deny('@f(x:I)I {fill(x,0)[0]}')
  accept('@f(x:I)I requires x>0 && x<=10 ensures result==x-1 {range(0,x)[x-1]}')
  accept('@f(xs:[I])I ensures result==len(xs) {len(sortInts(reverse(concat(xs,[]))))}')
  accept('@f(xs:[I])I requires len(xs)>0 {nth(xs,0)}')
  deny('@f(xs:[I])I {nth(xs,len(xs))}')
  accept('@f()I ensures result==6 {n:=0 for i in [1,2,3] {n+=i} n}')
  deny('@f()I ensures result==5 {n:=0 for i in [1,2,3] {n+=i} n}')
  accept('@f(s:S,i:I)S requires i>=0 && i<len(s) ensures len(result)==1 {s[i]}')
  deny('@f(s:S)S {s[0]}')
})
