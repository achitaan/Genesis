import test from 'node:test'
import assert from 'node:assert/strict'
import {execFileSync,spawnSync} from 'node:child_process'
import {mkdtempSync,rmSync,readFileSync,writeFileSync,existsSync} from 'node:fs'
import {join,resolve} from 'node:path'
import {tmpdir} from 'node:os'
import {format,compact} from '../dist/compiler/parser.js'
import {runtimeSource} from '../dist/runtime/library.js'

const root=resolve(import.meta.dirname,'..')
const installed=name=>join(root,'../.tools',name==='rustc'?'rust':'lean','bin',name)
const tool=name=>process.env[name.toUpperCase()]||(existsSync(installed(name))?installed(name):name)
const lean=tool('lean'),rustc=tool('rustc')
const has=command=>spawnSync(command,['--version']).status===0
const usingLean={skip:!has(lean)},usingRust={skip:!has(rustc)}

function project(t,source){
  const dir=mkdtempSync(join(tmpdir(),'genesis5-'))
  t.after(()=>rmSync(dir,{recursive:true,force:true}))
  const file=join(dir,'main.gen')
  const write=s=>writeFileSync(file,s)
  write(source)
  function cli(args,input=''){
    const proc=spawnSync(process.execPath,[join(root,'dist/cli/main.js'),...args,'--json'],
      {encoding:'utf8',cwd:dir,input,env:{...process.env,LEAN:lean,RUSTC:rustc}})
    assert.ok(proc.stdout,proc.stderr)
    const report=JSON.parse(proc.stdout)
    assert.equal(proc.status,report.ok?0:1)
    return report
  }
  function ok(args,input){
    const r=cli(args,input)
    assert.ok(r.ok,JSON.stringify(r))
    return r
  }
  const patch=(edit,...args)=>cli(['patch',...args],JSON.stringify({base:ok(['check']).base,edits:[edit]}))
  return {dir,file,write,cli,ok,patch}
}

test('anonymous filters survive formatting, snapshots, stdin and name expansion',t=>{
  const {dir,write,ok,patch}=project(t,'@=pack(diff(ints(s)))')
  const src=ok(['compact']).source
  write(format(compact(src)))
  const input='  9 +5\t3\n-4 '
  assert.equal(ok(['run'],input).stdout,'-4 -2 -7')
  const out=join(dir,'filter.mjs')
  ok(['build','-o',out])
  assert.equal(execFileSync(process.execPath,[out],{input,encoding:'utf8'}),'-4 -2 -7')
  assert.equal(patch({op:'rename',symbol:'solve',to:'changes'}).applied,true)
  assert.match(ok(['focus','changes']).source,/@changes\(s:S\)S/)
})

test('column operations preserve ASCII boundaries, reject malformed fields and check each intermediate',async()=>{
  for(const browser of [true,false]){
    const code=runtimeSource(browser)+'export default $rt'
    const rt=(await import('data:text/javascript;base64,'+Buffer.from(code).toString('base64'))).default
    for(const x of ['-','+','4.1','0xff','123x','\u00a01','9007199254740992'])assert.throws(()=>rt.ints(x))
    assert.deepEqual(rt.ints(''),[])
    assert.deepEqual(rt.words('a\u00a0b\t🙂\r\n'),['a\u00a0b','🙂'])
    assert.equal(rt.argmax([]),-1)
    assert.throws(()=>rt.nth([1],-1))
    assert.throws(()=>rt.prefix([Number.MAX_SAFE_INTEGER,1,-1]))
    assert.throws(()=>rt.diff([-Number.MAX_SAFE_INTEGER,1]))
  }
})

test('native, Node and mixed builds agree on signed, dense and empty columns',usingRust,t=>{
  const {ok,cli}=project(t,`@{
    xs:=ints(s)
    p:=prefix(xs)
    d:=freq(words("abc __proto__ abc"))
    pack([argmin(p),argmax(p),sum(runs(xs)),getOr(d,"abc",0),nth(xs,1),sortInts(xs)[2]])
  }
  test "columns" {
    assertEq(solve("3 -5 3 -1"),"1 0 4 2 -1 3")
    assertEq(argmin(ints("")),-1)
    assertEq(runs([1,1,-2,-2,1]),[2,2,1])
    assertEq(diff([1,4,-2]),[3,-6])
    assertEq(words("a\\t🙂\\nβ"),["a","🙂","β"])
    assertEq(nth(fill(5000,-5),3000),-5)
  }`)
  for(const flags of [[],['--native']])ok(['test',...flags])
  const xs=Array.from({length:12000},(_,i)=>(i*7)%61-30).join(' ')
  const expected=ok(['run'],xs).stdout
  assert.equal(ok(['run','--native'],xs).stdout,expected)
  const lib=execFileSync(rustc,['--print','target-libdir','--target','wasm32-unknown-unknown'],{encoding:'utf8'}).trim()
  if(existsSync(lib))assert.equal(ok(['run','--wasm','solve'],xs).stdout,expected)
  assert.equal(cli(['run','--native'],'1 2 3-4').ok,false)
})

test('optimized remainder agrees with signed remainder across bit widths and boundaries',usingRust,t=>{
  const m=Number.MAX_SAFE_INTEGER
  const {ok}=project(t,'test "mod" {'+Array.from({length:26},(_,i)=>{
    const d=2**(27+i)-1
    return [0,1,-1,d,d+1,-d+1,m,-m,m-3].map(n=>'assertEq('+n+'%'+d+','+Number(BigInt(n)%BigInt(d))+')').join('\n')
  }).join('\n')+'}')
  ok(['test','--native'])
})

test('Lean verifies a standalone artifact, nonempty input domains and the arithmetic optimization',usingLean,t=>{
  const {dir,ok,cli}=project(t,readFileSync(join(root,'applications/verified/main.gen'),'utf8'))
  const file=join(dir,'Proof.lean')
  const report=ok(['prove','-o',file])
  assert.equal(report.proofs.length,3)
  const src=readFileSync(file,'utf8')
  assert.ok(src.includes(report.base))
  assert.doesNotMatch(src,/sorry|admit|native_decide/)
  for(const f of [file,join(root,'proofs/Fold.lean')]){
    assert.doesNotMatch(execFileSync(lean,[f],{encoding:'utf8'}),/sorryAx/)
  }
  assert.equal(cli(['prove','-o',file]).ok,false)
})

test('proof failure is distinct from sampled success and prevents edits',usingLean,t=>{
  const original='@id(x:I)I ensures result==x {x}'
  const {file,cli,ok,patch,write}=project(t,original)
  const bad='if x==123456 {return 1} x'
  write(original.replace('{x}','{'+bad+'}'))
  ok(['verify'])
  assert.equal(cli(['prove']).diagnostics[0].code,'E_UNPROVED')
  write(original)
  assert.equal(patch({op:'body',symbol:'id',source:bad},'--prove').diagnostics[0].code,'E_UNPROVED')
  assert.equal(patch({op:'replace',symbol:'id',source:'@id(x:I)I ensures true {0}'},'--prove').diagnostics[0].code,'E_PROOF_CHANGE')
  assert.equal(readFileSync(file,'utf8'),original)
  assert.equal(patch({op:'body',symbol:'id',source:'y:=x if x<0 {y= -(-x)} y'},'--prove').applied,true)
})

test('overflow, failed call preconditions and impossible contracts cannot earn proofs',usingLean,t=>{
  const {write,cli,ok}=project(t,'@f(x:I)I ensures result==x {if x<9007199254740991 {return x+1-1} x}')
  ok(['prove'])
  for(const src of [
    '@f(x:I)I ensures result==x {x+1-1}',
    '@f(x:I)I requires x<0 && x>1 ensures false {x}',
    '@g(x:I)I requires x>=0 {x} @f(x:I)I ensures result==x {g(x)}',
    '@f(x:I)I ensures x+1>x {x}'
  ]){
    write(src)
    assert.equal(cli(['prove']).diagnostics[0].code,'E_UNPROVED',src)
  }
})

test('proof coverage fails closed on empty and unsupported targets',t=>{
  const {write,cli}=project(t,'@f(x:I)I {x}')
  assert.equal(cli(['prove']).diagnostics[0].code,'E_NO_CONTRACT')
  for(const src of ['@f(x:I)I ensures true {while false {} x}','@f(x:I)I ensures true {f(x)}','@f(x:S)S ensures result==x {x}']){
    write(src)
    assert.equal(cli(['prove']).diagnostics[0].code,'E_PROOF_FRAGMENT')
  }
})

test('proof gate also protects the meaning of calls inside contracts',t=>{
  const {patch}=project(t,'@spec(x:I)I {x} @id(x:I)I ensures result==spec(x) {x}')
  assert.equal(patch({op:'body',symbol:'spec',source:'0'},'--prove').diagnostics[0].code,'E_PROOF_CHANGE')
})

test('optimized decimal reader and fused scans agree with a separate integer oracle',usingRust,t=>{
  const {ok,dir}=project(t,`@{
    xs:=ints(s)
    ds:=diff(ints(s))
    ps:=prefix(ints(s))
    pack([len(xs),sum(filter(xs,|v|v>=0)),sum(ds),ps[len(ps)-1]])
  }`)
  const program=join(dir,'columns')
  ok(['build','--native','-o',program])
  let seed=5291
  const random=n=>{seed=(1664525*seed+1013904223)>>>0;return seed%n}
  for(let i=0;i<40;i++){
    const xs=Array.from({length:79},()=>random(10**random(10))*(random(2)?1:-1))
    const input=xs.map(n=>(n<0?'-':random(2)?'+':'')+'0'.repeat(random(4))+Math.abs(n))
      .join([' ','\v','\f','\t','\n','  \r\n'][i%6])
    const sum=a=>a.reduce((x,y)=>x+y,0)
    const expected=[xs.length,sum(xs.filter(n=>n>=0)),xs.at(-1)-xs[0],sum(xs)].join(' ')
    assert.equal(execFileSync(program,{input,encoding:'utf8'}),expected)
  }
  for(const x of ['-','+','3+4','12z','10\u00a0','1234567$','12345678x','9007199254740992','9007199254740991 1 -1']){
    assert.notEqual(spawnSync(program,{input:x+' 1 2 3 4 5 6 7 8 9'}).status,0,x)
  }
})
