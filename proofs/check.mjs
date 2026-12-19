// Rebuild the Lean module from source, require byte identity with the saved
// artifact and check both modules with the local Lean kernel.
import { execFileSync } from 'node:child_process'
import { existsSync, mkdtempSync, readFileSync, rmSync } from 'node:fs'
import { join, resolve } from 'node:path'
import { tmpdir } from 'node:os'
import assert from 'node:assert/strict'

const root=resolve(import.meta.dirname,'..')
const local=resolve(root,'../.tools/lean/bin/lean')
const lean=process.env.LEAN||(existsSync(local)?local:'lean')
const run=(cmd,args)=>execFileSync(cmd,args,{encoding:'utf8',timeout:60000,env:{...process.env,LEAN:lean}})
const dir=mkdtempSync(join(tmpdir(),'genesis-check-'))
try{
  console.log(run(lean,['--version']).trim())
  const artifact=join(dir,'Verified.lean')
  const result=JSON.parse(run(process.execPath,[join(root,'dist/cli/main.js'),'prove',
    join(root,'applications/verified'),'-o',artifact,'--json']))
  assert.ok(result.ok&&result.proofs.length===3)
  assert.equal(readFileSync(artifact,'utf8'),readFileSync(join(import.meta.dirname,'Verified.lean'),'utf8'))
  for(const file of ['Verified.lean','Fold.lean']){
    const report=run(lean,[join(import.meta.dirname,file)])
    assert.doesNotMatch(report,/sorryAx/)
    console.log(report.split('\n').filter(x=>x.includes('axioms')).join('\n'))
  }
}finally{rmSync(dir,{recursive:true,force:true})}
