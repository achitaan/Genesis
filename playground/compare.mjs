import { chromium } from 'playwright-core'
import {readFileSync} from 'node:fs'
import assert from 'node:assert/strict'
const browser = await chromium.launch({executablePath:process.env.CHROMIUM || '/usr/bin/chromium'})
try {
  const html=readFileSync(new URL('Genesis.html',import.meta.url),'utf8')
  for(const width of [1380,390]){
    const p=await browser.newPage({viewport:{width,height:880},offline:true})
    p.setDefaultTimeout(6000)
    const errors=[]
    p.on('pageerror',e=>errors.push(e.message))
    await p.setContent(html)
    const menu=p.locator('#example')
    const choices=await menu.locator('option').allTextContents()
    for(const name of choices){
      await menu.selectOption({label:name})
      const error=name==='Fix a type error'?'E_TYPE':name==='Find the counterexample'?'E_UNPROVED':''
      await p.locator(error?'.diagnostic':'.resultline').first().waitFor()
      const text=await p.locator('#output').innerText()
      assert.ok(text.includes(error||'Run successful'),name+' '+text)
      if(name==='Loop speed'){
        assert.ok(text.includes('3000005'))
        await p.locator('#opt').uncheck()
        await p.getByText(/Printed outputs match/).waitFor()
        assert.ok(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth))
        console.log(width,await p.locator('.perf').innerText())
      }
    }
    assert.deepEqual(errors,[])
    console.log('All '+choices.length+' examples passed at width '+width)
    await p.close()
  }
}finally{await browser.close()}
