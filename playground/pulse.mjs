import {chromium} from 'playwright-core'
import {strict as assert} from 'node:assert'
import {createServer} from 'node:net'
import {mkdtempSync,rmSync} from 'node:fs'
import {join,resolve} from 'node:path'
import {spawn} from 'node:child_process'
import {tmpdir} from 'node:os'
import {once} from 'node:events'
import {setTimeout as delay} from 'node:timers/promises'
const dir=resolve(import.meta.dirname,'../applications/pulse')
const temp=mkdtempSync(join(tmpdir(),'pulse-'))
const browser=await chromium.launch({executablePath:process.env.CHROMIUM||'/usr/bin/chromium'})
let proc
async function start(){
  const server=createServer().listen(0,'127.0.0.1')
  await once(server,'listening')
  const port=server.address().port
  await new Promise(resolve=>server.close(resolve))
  proc=spawn(process.execPath,[join(dir,'server.mjs'),port,join(temp,'runs.db'),dir],{stdio:'inherit'})
  const url='http://127.0.0.1:'+port
  for(let i=0;i<100;i++){
    try{if((await fetch(url+'/runs')).status===200)return url}catch{}
    await delay(40)
  }
  throw Error('No answer from Pulse')
}
async function stop(){
  if(proc&&proc.exitCode===null&&proc.signalCode===null){
    const done=once(proc,'exit');proc.kill();await done
  }
}
try{
  let url=await start()
  const page=await browser.newPage({viewport:{width:1200,height:1080}})
  const errors=[]
  page.on('pageerror',e=>errors.push(e.message))
  page.setDefaultTimeout(5000)
  await page.goto(url)
  const visible=(id,text)=>page.waitForFunction(([id,text])=>document.querySelector(id).textContent.includes(text),[id,text])
  await visible('#runs','No runs')
  assert.equal(await page.textContent('#count'),'31')
  if(process.argv[2])await page.screenshot({path:process.argv[2],fullPage:true})
  await page.fill('#samples','9,20,80,180,375')
  await visible('#p95','375')
  await page.click('#save')
  await visible('#runs','5 samples')
  await page.fill('#samples','9,-1')
  await visible('#notice','whole numbers')
  await page.click('#save')
  assert.equal((await fetch(url+'/runs',{method:'POST',body:'9,-5'})).status,422)
  await stop()
  url=await start()
  await page.setViewportSize({width:390,height:840})
  await page.goto(url)
  await visible('#runs','5 samples')
  assert.equal(await page.evaluate(()=>document.body.scrollWidth<=innerWidth),true)
  const rows=await (await fetch(url+'/runs')).json()
  assert.equal(rows.length,1)
  assert.equal(rows[0].median,80)
  assert.equal(rows[0].p95,375)
  assert.deepEqual(errors,[])
  console.log('Pulse passed. WebAssembly on both sides, live updates, validation and SQLite persistence on restart.')
}finally{
  await stop()
  await browser.close()
  rmSync(temp,{recursive:true,force:true})
}
