import { compile } from '../dist/compiler/index.js'
import { nativeSource } from '../dist/compiler/native.js'
import {writeFileSync} from 'node:fs'
const [input,output,mode='library'] = process.argv.slice(2)
const build=compile(input)
if(build.diagnostics.length)throw Error(JSON.stringify(build.diagnostics))
writeFileSync(output,mode==='js'?build.code:nativeSource(build,mode))
