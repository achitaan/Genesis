import test from 'node:test';
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { mkdtempSync, writeFileSync, readFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

const cli = fileURLToPath(new URL('../dist/cli/main.js',import.meta.url));

function fixture(t,files) {
  const cwd=mkdtempSync(join(tmpdir(),'genesis-edit2-'));
  t.after(()=>rmSync(cwd,{recursive:true,force:true}));
  const read=file=>readFileSync(join(cwd,file),'utf8');
  for(const [file,src] of Object.entries(files)) writeFileSync(join(cwd,file),src);
  function query(args,request) {
    const r=spawnSync(process.execPath,[cli,...args,'--json'],{
      cwd,encoding:'utf8',input:JSON.stringify(request),timeout:15000
    });
    assert.ok(r.stdout,r.stderr || String(r.error));
    const data=JSON.parse(r.stdout);
    assert.equal(r.status,data.ok?0:1,r.stdout);
    return data;
  }
  function ok(...args) {
    const result=query(args);
    assert.ok(result.ok,JSON.stringify(result));
    return result;
  }
  function patch(base,edits,...flags) { return query(['patch',...flags],{base,edits}); }
  return {read,query,ok,patch};
}

const body=(symbol,source)=>({op:'body',symbol,source});
const signature=`fn checked(x: Int) -> Int /* {ignore} */
    requires x == Box { value: x }.value
    ensures result >= 0 && "{" != "}"
    /* } */`;
const lib=`type Box { value: Int }
${signature} { abs(x) } /* after */ ;
fn untouched() -> Str { "}" }
`.replaceAll('\n','\r\n');
const main=`import "./lib.gen"
fn score(x: Int) -> Int { checked(x) }
fn serve(x: Int) -> Int { score(x) + 1 }
test "example" { assertEq(serve(1), 2) }
`;
const files={'main.gen':main,'lib.gen':lib};

test('focus returns a ready-to-patch base with source, dependency contracts and caller IDs',t=>{
  const {ok,query}=fixture(t,files);
  const view=ok('focus','main.gen','score');
  const ctx=ok('context','score');
  assert.deepEqual(view,{
    ok:true,command:'focus',base:ctx.base,id:'main.score',
    source:'fn score(x: Int) -> Int { checked(x) }',
    deps:{'lib.checked':signature.replaceAll('\n','\r\n')},
    callers:['main.serve']
  });
  assert.ok(JSON.stringify(view).length<JSON.stringify(ctx).length);
  const more=ok('focus','--entry','main.gen','main.score','--transitive');
  assert.equal(more.deps['lib.Box'],'type Box { value: Int }');
  assert.deepEqual(more.callers,['main.serve','main.test:example']);
  assert.equal(query(['focus']).diagnostics[0].code,'E_USAGE');
  assert.equal(query(['focus','missing']).diagnostics[0].code,'E_SYMBOL');
  assert.equal(query(['focus','score','--verify']).diagnostics[0].code,'E_USAGE');
});

test('body patch preserves exact headers and adjacent code across imports, braces and comments',t=>{
  const {ok,patch,read}=fixture(t,files);
  const {base,id}=ok('focus','checked');
  const edits=[body(id,'if x < 0 { return -x; }\nx // }')];
  const draft=patch(base,edits,'--verify','--dry-run');
  assert.ok(draft.ok,JSON.stringify(draft));
  assert.equal(draft.applied,false);
  assert.equal(draft.propertyGroups,1);
  assert.equal(draft.contracts[0].status,'sampled');
  assert.ok(draft.contracts[0].checks>1);
  assert.equal(read('lib.gen'),lib);
  const result=patch(base,edits,'--verify');
  assert.equal(result.applied,true,JSON.stringify(result));
  assert.equal(result.base,draft.nextBase);
  assert.deepEqual(result.changed,['lib.checked']);
  assert.ok(result.affected.includes('main.test:example'));
  assert.equal(read('lib.gen'),lib.replace('{ abs(x) }','{\r\n    if x < 0 { return -x; }\r\n    x // }\r\n}'));
  assert.equal(read('main.gen'),main);
  assert.equal(patch(base,edits).diagnostics[0].code,'E_STALE');
  assert.ok(ok('fmt').changed.length);
  ok('fmt','--check');
});

test('property gate blocks a semantic regression that the example test misses',t=>{
  const {ok,patch,read}=fixture(t,files);
  const {base,id}=ok('focus','lib.checked');
  const edits=[body(id,'x'),body('serve','1 + score(x)')];
  const examplesOnly=patch(base,edits,'--dry-run');
  assert.ok(examplesOnly.ok,JSON.stringify(examplesOnly));
  assert.equal(examplesOnly.passed,1);
  const checked=patch(base,edits,'--verify');
  assert.equal(checked.ok,false);
  assert.equal(checked.applied,false);
  assert.equal(checked.base,base);
  assert.equal(checked.diagnostics[0].code,'E_PROPERTY');
  assert.equal(checked.contracts[0].status,'failed');
  assert.equal(read('lib.gen'),lib);
  assert.equal(read('main.gen'),main);
});

test('body rejects declaration injection, unbalanced comments, invalid targets and conflicting edits',t=>{
  const {ok,patch,read}=fixture(t,files);
  const {base,id}=ok('focus','score');
  for(const [code,edits] of [
    ['E_EDIT',[body(id,'x } fn extra() -> Int { 2')]],
    ['E_PARSE',[body(id,'x } /*')]],
    ['E_PARSE',[body(id,'{ checked(x) }')]],
    ['E_EDIT',[body('Box','')]],
    ['E_EDIT',[body('main.test:example','')]],
    ['E_EDIT',[body(id,42)]],
    ['E_TYPE',[body(id,'"oops"')]],
    ['E_TEST',[body(id,'x + 1')]],
    ['E_OVERLAP',[body(id,'x'),body(id,'x')]]
  ]) {
    const result=patch(base,edits);
    assert.equal(result.diagnostics?.[0]?.code,code,JSON.stringify(result));
    assert.equal(read('main.gen'),main);
    assert.equal(read('lib.gen'),lib);
  }
});

test('empty body edits use true parser offsets and verified patches report uncovered contracts',t=>{
  const src='fn noop() -> Unit {/* old */} fn len2(xs: List<Int>) -> Int requires len(xs) > 0 { len(xs) }';
  const {ok,patch,read}=fixture(t,{'main.gen':src});
  const {base}=ok('focus','noop');
  const result=patch(base,[body('noop','')],'--verify');
  assert.ok(result.applied,JSON.stringify(result));
  assert.equal(result.contracts[0].status,'runtime_only');
  assert.equal(result.propertyGroups,0);
  assert.equal(read('main.gen'),src.replace('/* old */',''));
  const two=patch(result.base,[body('noop','assert(true)'),body('noop','')]);
  assert.equal(two.diagnostics[0].code,'E_OVERLAP');
});
