// Replay the checked-in evidence against the installed compiler and applications.
import {execFileSync} from 'node:child_process'
import {join,resolve} from 'node:path'
import assert from 'node:assert/strict'

const root=resolve(import.meta.dirname,'..')
for(const name of ['verified','certified','meter','tiered','pairs','samples']){
  const out=JSON.parse(execFileSync(process.execPath,[
    join(root,'dist/cli/main.js'),'prove',join(root,'applications',name),
    '--input',join(import.meta.dirname,name+'.gproof'),'--json'
  ],{encoding:'utf8',timeout:10000}))
  assert.ok(out.ok && out.replayed && out.checker==='Genesis')
  assert.ok(out.certified>0 && out.certified===out.proofs.length)
  const sum=key=>out.proofs.reduce((n,p)=>n+p[key],0)
  console.log(name, out.certified, 'declarations,',sum('obligations'),'obligations,',
    sum('certificates'),'arithmetic certificates replayed')
}
