import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync, writeFileSync, existsSync, mkdtempSync, rmSync } from 'node:fs'
import { join, resolve } from 'node:path'
import { tmpdir } from 'node:os'
import { spawnSync } from 'node:child_process'
import { compile } from '../dist/compiler/index.js'
import { nativeSource } from '../dist/compiler/native.js'

const root=resolve(import.meta.dirname,'..')
const local=resolve(root,'../.tools/rust/bin/rustc')
const rustc=process.env.RUSTC||(existsSync(local)?local:'rustc')
const haveRust=spawnSync(rustc,['--version']).status===0
const native=(title,fn)=>test(title,{skip:!haveRust&&'Set RUSTC for native tests',timeout:120000},fn)
function work(t){
  const dir=mkdtempSync(join(tmpdir(),'genesis-native-'))
  t.after(()=>rmSync(dir,{recursive:true,force:true}))
  const file=join(dir,'main.gen'),bin=join(dir,'app')
  const run=(cmd,args,input)=>spawnSync(cmd,args,{input,encoding:'utf8',cwd:dir,timeout:60000,
    env:{...process.env,RUSTC:rustc}})
  const cli=(...args)=>{
    const r=run(process.execPath,[join(root,'dist/cli/main.js'),'--json',...args])
    assert.ok(r.stdout,r.stderr||String(r.error))
    return JSON.parse(r.stdout)
  }
  return {dir,file,bin,run,cli,write:source=>writeFileSync(file,source)}
}
function tree(code){
  const f=resolve('virtual.gen')
  const result=compile(f,{overrides:{[f]:code}})
  assert.deepEqual(result.diagnostics,[])
  return result
}
const program=String.raw`
fn line(s:Str,i:Int)->Str{upper(s)+"#"+str(i)}
fn solve(input:Str)->Str{
  let data=split(input,";");
  let header=data[0];
  var out:List<Str>=[];
  var seen:Dict<Bool>=dict();
  var i=1;
  while i<len(data){
    let fields=split(data[i],",");
    let key=fields[0];
    i+=1;
    if getOr(seen,key,false){continue;}
    seen=put(seen,key,true);
    if key=="" {continue;}
    out=push(out,line(key,i));
  }
  if len(out)==0{return header;}
  join(out,"|")
}
`
test('lowering recognizes safe projections, output streams and a membership set',()=>{
  const code=nativeSource(tree(program)).split("fn g_solve")[1]
  assert.match(code,/fields::<1>/)
  assert.match(code,/HashSet/)
  assert.match(code,/for stream_.* in parts/)
  assert.match(code,/write_line/)
  assert.doesNotMatch(code,/join\(&/)
  const nofusion=nativeSource(tree(program),'program',false).split('fn g_solve')[1]
  assert.doesNotMatch(nofusion,/fields::<1>|HashSet|write_line/)
})
test('shadowing, aliasing, computed separators and nonlinear cursors keep generic operations',()=>{
  const code=nativeSource(tree(String.raw`
    fn solve(input:Str)->Str{
      let split=|x:Str,y:Str| [y,x];
      let words=split(input,"!");
      var out:List<Str>=[];
      var seen:Dict<Bool>=dict();
      let old=seen;
      var i=0;
      while i<len(words){
        let s=words[i];
        i+=2;
        seen=put(seen,s,true);
        let before=out;
        out=push(out,s+str(len(before)));
      }
      join(out,input)
    }`)).split("fn g_solve")[1]
  assert.doesNotMatch(code,/fields::<|FieldTable|HashSet|for stream_|_buf/)
})
native('native output agrees with JavaScript and unfused lowering on 150 deterministic Unicode and empty-field cases',async t=>{
  const {dir,bin,run}=work(t)
  const build=tree(program)
  const js=await import('data:text/javascript;base64,'+Buffer.from(build.code).toString('base64'))
  const pool=['abc','a,b','ß','日本','𝄞','é','__proto__','constructor','',',,','  ','µ','👩‍💻']
  let n=71
  const rand=max=>(n=(Math.imul(n,1664525)+1013904223)>>>0)%max
  const inputs=Array.from({length:150},()=>Array.from({length:rand(30)},()=>pool[rand(pool.length)]).join(';'))
  const expected=inputs.map(s=>js.solve(s)).join('\n')+'\n'
  for(const optimize of [false,true]){
    const src=join(dir,'check.rs')
    writeFileSync(src,nativeSource(build,'library',optimize)+'\nfn main(){ for s in std::io::stdin().lines(){println!("{}", solve(&s.unwrap()));} }\n')
    const b=run(rustc,['--edition=2021','-Awarnings','-O',src,'-o',bin])
    assert.equal(b.status,0,b.stderr)
    const r=run(bin,[],inputs.join('\n')+'\n')
    assert.equal(r.status,0,r.stderr)
    assert.equal(r.stdout,expected)
  }
})
native('native CLI builds a standalone stdin filter and refuses unsafe output paths', t=>{
  const {write,bin,cli,run,file}=work(t)
  write(program)
  const build=cli('build','--native','-o',bin)
  assert.ok(build.ok,JSON.stringify(build))
  const r=run(bin,[],'header;a,1;b,2;a,3')
  assert.equal(r.stdout,'A#2|B#3')
  const original=readFileSync(bin)
  assert.equal(cli('build','--native','-o',file).diagnostics[0].code,'E_OUTPUT')
  assert.equal(cli('build','--native','--browser').diagnostics[0].code,'E_USAGE')
  write('fn main()->Unit effects(io){print(parseJson("42"))}')
  assert.equal(cli('build','--native','-o',bin).diagnostics[0].code,'E_NATIVE')
  assert.deepEqual(readFileSync(bin),original)
  assert.equal(cli('check').ok,true)
})
native('native checked arithmetic, bounds, UTF-16 units, aliases, contracts and split fallbacks',t=>{
  const {write,bin,cli,run}=work(t)
  write(String.raw`
    fn checked(x:Int)->Int requires x>=0 ensures result < 20 {x}
    fn solve(s:Str)->Str{
      if s=="overflow" {return str(9007199254740991*9007199254740991);}
      if s=="zero" {return str(1/0);}
      if s=="bound" {let xs=split(s,","); return xs[1];}
      if s=="pre" {return str(checked(-3));}
      if s=="post" {return str(checked(25));}
      if s=="missing" {return str(parseIntOpt(s).value);}
      let xs=split(s,",");
      let last=xs[len(xs)-1];
      let table=split(s,",");
      var i=0;
      var count=0;
      while i<len(table){count+=len(table[i]);i+=2;}
      var a=[1,2];let old=a;a[0]=5;
      var d:Dict<Int>=dict();
      d=put(d,"__proto__",3);
      let d0=d;d=put(d,"__proto__",4);
      let repeated=replace("a","","!");
      let txt="😀"+char(65);
      assertEq(len(txt),3);
      assertEq(ascii(txt[0]),55357);
      assertEq(join(split(txt,""),""),txt);
      assertEq(json(slice(txt,0,1)),"\"\\ud83d\"");
      assertEq(indexOf(txt,"A"),2);
      assertEq(slice(txt,-1,3),"A");
      assertEq(getOr(d0,"__proto__",0),3);
      assertEq(getOr(d,"__proto__",0),4);
      assertEq(old,[1,2]);
      assertEq(a,[5,2]);
      assertEq(repeated,"!a!");
      assertEq(-7/3,-2);
      str(count)+":"+last
    }`)
  const compiled=cli('build','--native','-o',bin)
  assert.ok(compiled.ok,JSON.stringify(compiled))
  const r=run(bin,[],'a,b,😀')
  assert.equal(r.status,0,r.stderr)
  assert.equal(r.stdout,'3:😀')
  for(const [arg,code] of Object.entries({overflow:'INT_RANGE',zero:'INT_RANGE',bound:'BOUNDS',pre:'REQUIRES',post:'ENSURES',missing:'UNWRAP'})){
    const r=run(bin,[],arg)
    assert.notEqual(r.status,0)
    assert.ok(r.stderr.includes('E_'+code),r.stderr)
  }
})
native('six application suites compile and pass with native tests',t=>{
  const {cli}=work(t)
  for(const app of ['minilang','ledger','pipeline','tasks','graph','traffic']){
    const r=cli('test',join(root,'applications',app),'--native')
    assert.ok(r.ok,JSON.stringify(r))
    assert.ok(r.passed>0)
  }
})

native('guarded numeric loops agree with the checked backend including overflow exits',async t=>{
  const {dir,bin,run}=work(t)
  const build=tree(String.raw`
    fn solve(input:Str)->Str{
      let fields=split(input,",");
      let n=int(fields[0]);
      let step=int(fields[1]);
      var total=int(fields[2]);
      var flags=[true,false];
      var j=-2;
      while j<n {flags=push(flags,false);j+=1;}
      var k=0;
      while k<=n {flags[k]=true;k+=step;}
      var i=0;
      var hits=0;
      while i<=n {
        if flags[i] { hits+=1; total+=i; }
        i+=1;
      }
      var more:List<Int>=[];
      i=0;
      while i<n {
        more=push(more,step*i+3);
        i+=1;
      }
      let first=sortInts(more);
      let reversed=reverse(more);
      let last=sortInts(reversed);
      assertEq(first,last);
      join([str(hits),str(total),str(i),str(j),str(k),str(len(flags)),str(sum(last))]," ")
    }
  `)
  const code=nativeSource(build,'library').split('fn g_solve')[1]
  for(const pattern of ['checked_if_active','try_reserve','step_by','let take=','67108863','sorted_ints((v_more).clone())','sorted_ints(v_reversed)'])
    assert.ok(code.includes(pattern),pattern+' missing in '+code)
  const js=await import('data:text/javascript;base64,'+Buffer.from(build.code).toString('base64'))
  const inputs=[]
  for(const n of [-5,-1,0,1,2,3,7,11,42,500,17000])
    for(const step of [1,2,5,19,100003])inputs.push([n,step,7].join(','))
  inputs.push('5,70000000,0','5,2,-9007199254740991')
  const expected=inputs.map(s=>js.solve(s)).join('\n')+'\n'
  for(const optimize of [false,true]){
    const src=join(dir,'numeric.rs')
    writeFileSync(src,nativeSource(build,'library',optimize)+'\nfn main(){for line in std::io::stdin().lines(){println!("{}",solve(&line.unwrap()));}}\n')
    const b=run(rustc,['--edition=2021','-Awarnings','-O',src,'-o',bin])
    assert.equal(b.status,0,b.stderr)
    const r=run(bin,[],inputs.join('\n')+'\n')
    assert.equal(r.status,0,r.stderr)
    assert.equal(r.stdout,expected)
    for(const bad of ['5,1,9007199254740991','4,9007199254740991,0','4,-1,0']){
      const fail=run(bin,[],bad+'\n')
      assert.notEqual(fail.status,0)
      assert.match(fail.stderr,bad==='4,-1,0'?/E_BOUNDS/:/E_INT_RANGE/)
    }
  }
})

native('sort narrowing is exact for wide and signed data and repeated uses',t=>{
  const {write,bin,cli,run}=work(t)
  write(String.raw`
    fn solve(s:Str)->Str{
        var data:List<Int>=[];
        var i=0;
        while i<=20000 {data=push(data,3);i+=1;}
        data[9000]=int(s);
        let sorted=sortInts(data);
        assertEq(data[9000],int(s));
        str(sorted[0])+" "+str(sorted[20000])
    }`)
  const b=cli('build','--native','-o',bin)
  assert.ok(b.ok,JSON.stringify(b))
  for(const n of [0,-7,3,4294967295,4294967296,Number.MAX_SAFE_INTEGER,-Number.MAX_SAFE_INTEGER]){
    const r=run(bin,[],String(n))
    assert.equal(r.status,0,r.stderr)
    assert.equal(r.stdout,Math.min(n,3)+' '+Math.max(n,3))
  }
})

