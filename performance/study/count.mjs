// A visible-source proxy. The agent's actual token usage is unavailable.
import {createRequire} from 'node:module'
import {readFileSync,writeFileSync,readdirSync} from 'node:fs'
import {resolve,join} from 'node:path'
import {compact} from '../../dist/compiler/parser.js'
const root=import.meta.dirname
const req=createRequire(process.env.TOKENIZER_DIR?resolve(process.env.TOKENIZER_DIR,'load.cjs'):import.meta.url)
const {encode}=req('gpt-tokenizer/encoding/o200k_base')
const rows=['wave,language,brief_tokens,source_tokens,bytes,auto_compact_tokens']
for(const wave of ['a','b']){
  const path=join(root,'../submissions',wave)
  for(const lang of readdirSync(path).sort()){
    const dir=join(path,lang)
    const texts=readdirSync(dir).filter(f=>!f.endsWith('.md')).map(f=>readFileSync(join(dir,f),'utf8'))
    const brief=readFileSync(join(dir,'PROMPT.md'),'utf8')
    const tokens=xs=>xs.reduce((a,x)=>a+encode(x).length,0)
    rows.push([wave,lang,encode(brief).length,tokens(texts),Buffer.byteLength(texts.join('')),
      lang==='classic'||lang==='compact'?tokens(texts.map(x=>compact(x))):''].join(','))
  }
}
writeFileSync(join(root,'tokens.csv'),rows.join('\n')+'\n')
console.log(rows.join('\n'))

