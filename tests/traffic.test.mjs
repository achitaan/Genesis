import test from 'node:test'
import assert from 'node:assert/strict'
import {execFileSync} from 'node:child_process'
import {mkdtempSync,writeFileSync,rmSync} from 'node:fs'
import {join} from 'node:path'
import {tmpdir} from 'node:os'
const root = join(import.meta.dirname,'..')
const app = join(root, 'applications/traffic')
function cli(...args) {
  return JSON.parse(execFileSync(process.execPath,[join(root,'dist/cli/main.js'), ...args],
    {encoding:'utf8',timeout:15000}))
}
const report = (...args) => cli('run', app, '--', ...args)
function sample(t, data) {
  const dir = mkdtempSync(join(tmpdir(),'genesis-traffic-'))
  t.after(() => rmSync(dir, {recursive:true,force:true}))
  const path = join(dir,'log file.tsv')
  writeFileSync(path,data)
  return path
}

test('traffic verifies its contracts at runtime and ranks sample routes by breaches', () => {
  const suite = cli('verify', app, '--json')
  assert.equal(suite.passed, 3)
  const result = report(join(app,'requests.tsv'))
  assert.equal(result.requests,9)
  assert.equal(result.serverErrors,1)
  assert.equal(result.breachedRoutes,2)
  assert.deepEqual(result.routes[0],{route:'POST /checkout', requests:3, clientErrors:0,
    serverErrors:1, meanMs:415, p95Ms:812, maxMs:812, breaches:['p95Ms','serverErrorBps']})
  assert.equal(result.routes[2].clientErrors,1)
})

test('traffic accepts UTF-8, records physical line numbers, and rejects malformed decimals', t => {
  const path = sample(t,[
    '', 'GET /café\t200\t11', '__proto__\t599\t86400000', ' bad \t200\t1.1',
    's\t099\t1','s\t600\t1','\t400\t0','r\t200\t86400001','r\t200\t1\t',
    'r\t200\t+3','r\t200\t1234567890123456789','constructor\t100\t0'
  ].join('\r\n'))
  const result = report(path, '86400000', '10000')
  assert.equal(result.breachedRoutes,0)
  assert.deepEqual(result.routes.map(r=>r.route),['GET /café','__proto__','constructor'])
  assert.deepEqual(result.rejectedLines,[4,5,6,7,8,9,10,11])
})

test('traffic detects one extra server error and agrees with an independent p95 calculation', t => {
  const n = 20000
  const latency = Array.from({length:n},(_,i)=>(i*367)%1001)
  const rows = latency.map((ms,i)=>'a\t'+(i<=200 ? 503:200)+'\t'+ms)
  const p95 = [...latency].sort((a,b)=>a-b)[Math.ceil(n*.95)-1]
  const result = report(sample(t,rows.join('\n')), String(p95), '100')
  assert.deepEqual(result.routes[0],{route:'a',requests:n,clientErrors:0,serverErrors:201,
    meanMs:Math.floor(latency.reduce((s,n)=>s+n,0)/n), p95Ms:p95,maxMs:1000,breaches:['serverErrorBps']})
})

test('traffic reports command errors as JSON and handles empty files', t => {
  const path = sample(t,'')
  assert.match(report().error,/Usage/)
  assert.match(report(path,'1','10001').error,/basis points/)
  assert.match(report(path+'.missing').error,/does not exist/)
  assert.deepEqual(report(path),{budget:{p95Ms:250,serverErrorBps:100}, requests:0,
    serverErrors:0,breachedRoutes:0,rejectedLines:[],routes:[]})
})
