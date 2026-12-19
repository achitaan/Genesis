import { compile } from '../dist/compiler/index.js';
import { builtins } from '../dist/runtime/library.js';

const unavailable = Object.keys(builtins).filter(name => name !== 'print' && builtins[name].effects?.length);
const maxOutput = 64 * 1024;
const maxSource = 256 * 1024;
const message = error => String(error?.message ?? error).slice(0, 2048);

function policy(decls) {
  for (const obj of decls) {
    let problem;
    if (obj.kind === 'fn') {
      if (obj.name === 'then') problem = 'The module export then is reserved by dynamic import.';
      if (obj.name === 'main' && obj.params.length) problem = 'Use a main function without arguments.';
      if (obj.effects.some(e => e !== 'io')) problem = 'Only pure code and effects(io) for print are available here.';
    }
    if (problem) return [{code:'E_PLAYGROUND', line:obj.line, column:obj.column, message:problem}];
  }
  return [];
}

async function run(source, optimize = true) {
  const response = {ok:false, code:'', symbols:[], tests:[], output:'', diagnostics:[]};
  const previous = console.log;
  let url;
  try {
    if (typeof source !== 'string' || source.length > maxSource) throw Error('Use a source string of up to 262,144 characters.');
    const result = compile('/main.gen', {optimize, overrides:{'/main.gen':source}});
    response.symbols = result.symbols;
    if (result.diagnostics.length) {
      response.diagnostics = result.diagnostics.slice(0, 64);
      return response;
    }
    response.diagnostics = policy(result.decls);
    if (response.diagnostics.length) return response;
    response.proofs=result.proofs.map(p=>({name:p.name,obligations:p.obligations,steps:p.steps.length}));
    response.code = result.code;
    // Keep the compiler output intact for display. The executable copy also
    // blocks host calls reached indirectly from callbacks and embedded tests.
    const blockHost = '\nfor(const name of ' + JSON.stringify(unavailable) + ') {' +
      'Object.defineProperty($rt,name,{get(){throw Error(name + " is unavailable in the playground");}});' +
      '} Object.freeze($rt);';
    url = URL.createObjectURL(new Blob([result.code, blockHost], {type:'text/javascript'}));
    const module = await import(url);
    console.log = (...pieces) => {
      const line = pieces.join(' ') + '\n';
      if (response.output.length + line.length > maxOutput) {
        response.output += line.slice(0, Math.max(0, maxOutput - response.output.length));
        throw Error('Output exceeded 65,536 characters.');
      }
      response.output += line;
    };
    const begin = performance.now();
    if (module.main) await module.main();
    response.mainTime = performance.now() - begin;
    response.optimized = optimize;
    for (const test of module.$tests) {
      try {
        await test.run();
        response.tests.push({name:test.name,ok:true});
      } catch (error) {
        response.tests.push({name:test.name,ok:false,error:message(error)});
      }
    }
    response.ok = response.tests.every(test => test.ok);
    for (const test of response.tests) {
      if (!test.ok) response.diagnostics.push({code:'E_TEST',message:test.name + ': ' + test.error});
    }
  } catch (error) {
    response.diagnostics.push({code:'E_RUNTIME', message:message(error)});
  } finally {
    console.log = previous;
    if (url) URL.revokeObjectURL(url);
  }
  return response;
}

self.onmessage = async ({data}) => self.postMessage(await run(data?.source, data?.optimize));
