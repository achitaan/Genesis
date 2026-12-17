import {test} from 'node:test'
import assert from 'node:assert/strict'
import {resolve} from 'node:path'
import {compile} from '../dist/compiler/index.js'
import {format} from '../dist/compiler/parser.js'
const file = resolve('inferred.gen')
function check(source) { return compile(file, {overrides:{[file]:source}}) }
async function load(source) {
  const result = check(source)
  assert.deepEqual(result.diagnostics,[])
  assert.equal(result.code,check(source).code)
  return import('data:text/javascript;base64,' + Buffer.from(result.code).toString('base64'))
}

test('infer parameters from nested callbacks, captures and typed bindings',async()=>{
  const src=`
    fn f(rows:List<List<Int>>) -> List<Int> {
        let twice: Fn<Int,Int> = |x| x * 2;
        let n = 5;
        map(rows,|row| fold(row,n,|acc,x| acc + twice(x)))
    }
  `
  const result=check(src)
  const types=result.symbols[0].expressions.filter(x=>x.kind==='lambda').map(x=>x.type)
  assert.deepEqual(types,['Fn<Int,Int>','Fn<Int,Int,Int>','Fn<List<Int>,Int>'])
  assert.deepEqual((await load(src)).f([[2,3],[]]),[15,5])
  assert.deepEqual((await load(format(src))).f([[2,3],[]]),[15,5])
})
test('callsite inference sees a later generic input and survives cache hits', async()=>{
  const mod=await load(`
    fn apply<T,U>(f:Fn<T,U>, x:T) -> U { f(x) }
    fn first() -> Str { apply(|x| upper(x), "hello") }
    fn second() -> Int { apply(|x| x+1, 42) }
  `)
  assert.equal(mod.first(),'HELLO')
  assert.equal(mod.second(),43)
})
test('cannot silently infer missing parameter types or wrong arity',()=>{
  for(const [src,code] of [
    ['let id = |x| x','E_INFER'],
    ['map([],|x| x)','E_INFER'],
    ['filter([1], |x| x + 1)','E_TYPE'],
    ['map([1], |x,y| x)','E_INFER'],
    ['sum(map([1], |x| str(x)))','E_TYPE'],
    ['sortBy([1], |x| x > 0)','E_TYPE']
  ]){
    const result=check('fn f() -> Unit { '+src+' }')
    assert.equal(result.code,'')
    assert.ok(result.diagnostics.some(d=>d.code===code),src)
  }
})
test('compound assignments reuse integer checks and reject non-local targets',async()=>{
  const source=`
    fn calc(n:Int) -> Int {
      var x=n; x+=2; x*=7; x-=1; x/=2; x%=10; x
    }
    fn label() -> Str { var s="gen"; s+="esis"; s }
  `
  const mod=await load(format(source))
  assert.equal(mod.calc(-8),-1)
  assert.equal(mod.label(),'genesis')
  assert.throws(()=>mod.calc(Number.MAX_SAFE_INTEGER),/E_INT_RANGE/)
  for(const src of ['let x=1; x+=2','var xs=[1]; xs[0]+=2','var x=3; x+="s"']){
    assert.equal(check('fn f() -> Unit { '+src+' }').code,'',src)
  }
})
test('record literals and braces in contracts survive signature extraction',()=>{
  const signature='fn f(x:Int) -> Int requires Box { value:x }.value == x && "}" != "{"'
  const src='type Box { value:Int } '+signature+' { x + 1 };'
  const result=check(src)
  assert.deepEqual(result.diagnostics,[])
  assert.equal(result.symbols[1].signature,signature)
  const fn=result.decls[1]
  assert.equal(src.slice(fn.bodyStart,fn.bodyEnd),' x + 1 ')
})
