import test from 'node:test';
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { mkdtempSync, writeFileSync, readFileSync, existsSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const cli = fileURLToPath(new URL('../dist/cli/main.js',import.meta.url));
function project(t, files={}) {
  const cwd=mkdtempSync(join(tmpdir(),'genesis-cli-'));
  t.after(()=>rmSync(cwd,{recursive:true,force:true}));
  const write=(path,code)=>writeFileSync(join(cwd,path),code);
  const read=path=>readFileSync(join(cwd,path),'utf8');
  for(const [path,code] of Object.entries(files)) write(path,code);
  function exec(args,input) {
    return spawnSync(process.execPath,args,{cwd,input,encoding:'utf8',timeout:15000});
  }
  function query(args,input) {
    const r=exec([cli,'--json',...args],input);
    assert.ok(r.stdout,JSON.stringify({args,error:r.error,stderr:r.stderr}));
    const data=JSON.parse(r.stdout);
    assert.equal(r.status,data.ok ? 0 : 1,JSON.stringify(data));
    return data;
  }
  function ok(...args) {
    const result=query(args);
    assert.equal(result.ok,true,JSON.stringify(result));
    return result;
  }
  function patch(base,edits,...flags) {
    return query(['patch',...flags],JSON.stringify({base,edits}));
  }
  return {cwd,read,write,query,ok,exec,patch};
}

const lib='fn twice(n: Int) -> Int { n * 2 } // keep twice\n';
const app=`import "./lib.gen"
fn four(n: Int) -> Int { twice(twice(n)) }
fn main() -> Unit effects(io) { print(four(3)) }
test "four" { assertEq(four(2), 8) }
test "other" { assertEq("twice", "twice") }
`;

test('new scaffold checks, runs and builds a directly executable, importable module',async t=>{
  const {cwd,exec,query,ok,read}=project(t);
  assert.equal(ok('new','counter').name,'counter');
  assert.equal(query(['new','counter']).diagnostics[0].code,'E_PROJECT');
  assert.equal(ok('check','counter').files,1);
  assert.equal(ok('run','counter').stdout,'Hello, Genesis\n');
  assert.equal(ok('test','counter/genesis.json').passed,1);
  const result=ok('build','counter','-o','dist/main.mjs');
  assert.equal(result.output,join(cwd,'dist/main.mjs'));
  const first=read('dist/main.mjs');
  const direct=exec([result.output]);
  assert.equal(direct.status,0,direct.stderr);
  assert.equal(direct.stdout,'Hello, Genesis\n');
  assert.equal((await import(pathToFileURL(result.output).href)).greet('Ada'),'Hello, Ada');
  ok('build','counter','--output',result.output);
  assert.equal(first,read('dist/main.mjs'));
});

test('captured and plain run use the same argument list',t=>{
  const {ok,exec}=project(t,{'main.gen':'fn main() -> Unit effects(io) { print(join(args(), ",")) }'});
  const expected='--json,a b,4\n';
  const args=['run','--','--json','a b','4'];
  const r=exec([cli,...args]);
  assert.equal(r.status,0,r.stderr);
  assert.equal(r.stdout,expected);
  assert.equal(ok(...args).stdout,expected);
});

test('check emits structured failure and never writes build output',t=>{
  const {query,cwd}=project(t,{'main.gen':'fn f() -> Int { "bad" }'});
  const r=query(['build','-o','blocked.mjs']);
  assert.equal(r.ok,false);
  assert.equal(r.diagnostics[0].code,'E_TYPE');
  assert.equal(r.diagnostics[0].line,1);
  assert.equal(existsSync(join(cwd,'blocked.mjs')),false);
  assert.equal(query(['missing']).diagnostics[0].code,'E_USAGE');
  assert.equal(query(['patch','--timeout','0']).diagnostics[0].code,'E_USAGE');
});

test('dependency queries and affected tests span modules',t=>{
  const {ok}=project(t,{'main.gen':app,'lib.gen':lib});
  const r=ok('inspect','lib.twice');
  assert.equal(r.source,lib.split(' //')[0]);
  assert.equal(r.symbol.refs.length,2);
  assert.equal(r.base.length,64);
  assert.deepEqual(ok('callers','twice').callers.map(x=>x.id),['main.four']);
  assert.deepEqual(ok('context','main','--transitive').deps.map(x=>x.id).sort(),['lib.twice','main.four']);
  assert.deepEqual(ok('deps','main.gen','main.four').deps.map(x=>x.id),['lib.twice']);
  assert.equal(ok('test','--affected','twice').passed,1);
  assert.equal(ok('test').passed,2);
});

test('patch previews and commits resolved cross-file renames, preserving comments and literals',t=>{
  const {ok,patch,read}=project(t,{'main.gen':app,'lib.gen':lib});
  const {base}=ok('check');
  const edits=[{op:'rename',symbol:'lib.twice',to:'doubleIt'}];
  const preview=patch(base,edits,'--dry-run');
  assert.equal(preview.ok,true,JSON.stringify(preview));
  assert.equal(preview.applied,false);
  assert.equal(read('main.gen'),app);
  assert.equal(read('lib.gen'),lib);
  const committed=patch(base,edits);
  assert.equal(committed.applied,true,JSON.stringify(committed));
  assert.equal(committed.base,preview.nextBase);
  assert.ok(committed.affected.includes('main.main'));
  assert.equal(read('lib.gen'),lib.replace('twice','doubleIt'));
  assert.equal(read('main.gen'),app.replace('twice(twice(n))','doubleIt(doubleIt(n))'));
  assert.equal(ok('run').stdout,'12\n');
  assert.equal(patch(base,edits).diagnostics[0].code,'E_STALE');
});

test('compound patch rolls back on test, type or validation failures',t=>{
  const {ok,patch,read}=project(t,{'main.gen':app,'lib.gen':lib});
  const {base}=ok('check');
  function replace(body) { return {op:'replace',symbol:'twice',source:'fn twice(n: Int) -> Int { '+body+' }'}; }
  const add={op:'add',source:'fn identity(x: Int) -> Int { x }'};
  for(const [code,edits] of [
    ['E_TEST',[add,replace('3 * n')]],
    ['E_TYPE',[add,replace('"bad"')]],
    ['E_OVERLAP',[replace('n'),replace('n')]],
    ['E_EDIT',[{op:'add',file:'unknown.gen',source:'fn extra() -> Unit {}'}]],
    ['E_NAME',[{op:'remove',symbol:'twice'}]]
  ]) {
    const r=patch(base,edits);
    assert.ok(r.diagnostics.some(d=>d.code===code),JSON.stringify(r));
    assert.equal(read('main.gen'),app);
    assert.equal(read('lib.gen'),lib);
  }
  const r=patch(base,[add,replace('identity(n + n)')]);
  assert.equal(r.applied,true,JSON.stringify(r));
  assert.ok(read('main.gen').includes(add.source));
  assert.equal(ok('check').base,r.nextBase);
  assert.equal(patch(r.base,[replace('n + n'),{op:'remove',symbol:'identity'}]).applied,true);
  assert.ok(!read('main.gen').includes(add.source));
});

test('formatter produces stable AST-equivalent source without removing comments',t=>{
  const {ok,query,read}=project(t,{'main.gen':'fn f( x:Int)->Int{x+1} // note\n'});
  assert.equal(query(['fmt','--check']).diagnostics[0].code,'E_FORMAT');
  assert.equal(ok('fmt').changed.length,1);
  assert.ok(read('main.gen').includes('// note'));
  assert.equal(ok('fmt','--check').changed.length,0);
  assert.equal(ok('fmt').changed.length,0);
});

test('verify reports bounded samples and detects a violated postcondition',t=>{
  const {ok,query,write}=project(t,{'main.gen':'fn safe(x: Int) -> Int ensures result >= 0 { abs(x) }'});
  const good=ok('verify');
  assert.equal(good.propertyGroups,1);
  assert.ok(good.results[0].checks>=2);
  write('main.gen','fn unsafe(x: Int) -> Int ensures result >= 0 { x }');
  assert.equal(query(['verify']).diagnostics[0].code,'E_PROPERTY');
});

test('timed out or failed test processes cannot approve edits',t=>{
  const {ok,read,patch}=project(t,{'main.gen':lib});
  const result=patch(ok('check').base,[{op:'add',source:'test "hang" { while true {} }'}],'--timeout','250');
  assert.equal(result.diagnostics[0].code,'E_RUNNER',JSON.stringify(result));
  assert.equal(result.applied,false);
  assert.equal(read('main.gen'),lib);
});

test('manifest validates explicit local dependency paths and generated project is already formatted', t=>{
  const {ok,query,write}=project(t);
  ok('new');
  assert.equal(ok('fmt','--check').changed.length,0);
  write('genesis.json',JSON.stringify({name:'x',entry:'main.gen',dependencies:{lib:'./lib.gen'}}));
  assert.equal(query(['check']).diagnostics[0].code,'E_PROJECT');
  write('lib.gen',lib);
  write('main.gen',app);
  assert.equal(ok('check').files,2);
  write('genesis.json',JSON.stringify({name:'x',entry:'../outside.gen'}));
  assert.equal(query(['check']).diagnostics[0].code,'E_PROJECT');
});

test('renames cannot capture local bindings or consume a following test', t=>{
  const src='fn inc(n: Int) -> Int { n + 1 } test "valid" { assertEq(inc(1), 2) }\n'+
    'fn two(n: Int) -> Int { let other = |x: Int| x + 3; inc(n) }';
  const {ok,patch,read}=project(t,{'main.gen':src});
  const {base}=ok('check');
  const rejected=patch(base,[{op:'rename',symbol:'inc',to:'other'}]);
  assert.equal(rejected.diagnostics[0].code,'E_CAPTURE',JSON.stringify(rejected));
  assert.equal(read('main.gen'),src);
  const change=patch(base,[{op:'replace',symbol:'inc',source:'fn inc(n: Int) -> Int { n + 1 } // trailing'}]);
  assert.ok(change.applied,JSON.stringify(change));
  assert.equal(change.passed,1);
});

test('verification reports contracts outside the sample domain',t=>{
  const {ok}=project(t,{'main.gen':'fn total(xs: List<Int>) -> Int ensures result >= 0 { len(xs) }'});
  const result=ok('verify');
  assert.deepEqual(result.contracts,[{id:'main.total',requires:0,ensures:1,status:'runtime_only'}]);
  assert.equal(result.propertyGroups,0);
});

test('browser builds export functions without invoking main on import',async t=>{
  const {ok,query,write}=project(t,{'main.gen':lib+'fn main() -> Unit { assert(false) }'});
  const {output}=ok('build','--browser');
  const mod=await import(pathToFileURL(output).href);
  assert.equal(mod.twice(4),8);
  write('main.gen','fn main() -> Unit effects(io) { print("no") }');
  assert.equal(query(['check','--browser']).diagnostics[0].code,'E_TARGET');
});
