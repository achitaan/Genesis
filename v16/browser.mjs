import {chromium} from '../playground/node_modules/playwright-core/index.mjs'
import assert from 'node:assert/strict'
const browser=await chromium.launch({executablePath:'/usr/bin/chromium'})
try{
 for(const width of [1350,390]){
  const page=await browser.newPage({viewport:{width,height:860}})
  page.setDefaultTimeout(6000)
  const errors=[]
  page.on('pageerror',e=>errors.push(e.message))
  await page.goto('http://127.0.0.1:'+process.argv[3])
  if(process.argv[2]==='pulse'){
   await page.fill('#samples','1,2,3')
   await page.waitForFunction(()=>document.querySelector('#median').textContent=='2')
   await page.click('#save')
   await page.waitForFunction(()=>document.querySelector('#notice').textContent.startsWith('Saved'))
   await page.waitForFunction(()=>document.querySelector('#runs').textContent.includes('3 samples'))
  }else{
   await page.fill('#title','Rock & Sky')
   await page.click('#Alpine')
   await page.waitForFunction(()=>decodeURIComponent(document.querySelector('#save').href).includes('Rock &amp; Sky')&&document.querySelector('#Alpine').getAttribute('aria-pressed')=='true')
   assert.equal(await page.getAttribute('#save','href'),await page.getAttribute('#preview','src'))
   const [download]=await Promise.all([page.waitForEvent('download'),page.click('#save')])
   assert.equal(download.suggestedFilename(),'contour.svg')
  }
  assert.deepEqual(errors,[])
  console.log(process.argv[2],width,'passed')
  await page.close()
 }
}finally{await browser.close()}
