// The native target consumes the same checked tree as the JavaScript backend.
// Generated names are prefixed. Data literals are encoded as numeric units.
import { readFileSync } from 'node:fs';
import { arithmetic, canMove, fill, reduction, reserve, stores } from './native-numeric.js';
import { strideLoop } from './proof.js';
import { NativeOptimizations } from './native-opt.js';
import { span } from './index.js';
const base = (t) => t.split('<')[0];
function params(t) {
    const start = t.indexOf('<');
    if (start < 0)
        return [];
    let n = 0, i = start + 1;
    const parts = [];
    for (let j = i; j < t.length - 1; j++) {
        if (t[j] === '<')
            n++;
        if (t[j] === '>')
            n--;
        if (!n && t[j] === ',') {
            parts.push(t.slice(i, j));
            i = j + 1;
        }
    }
    return [...parts, t.slice(i, -1)];
}
const isContainer = (t) => ['List', 'Dict', 'Bytes'].includes(base(t));
function literal(s) {
    const bytes = [];
    for (let i = 0; i < s.length; i++) {
        const c = s.charCodeAt(i);
        if (c < 128)
            bytes.push(c);
        else if (c < 2048)
            bytes.push(192 | (c >> 6), 128 | (c & 63));
        else
            bytes.push(224 | (c >> 12), 128 | ((c >> 6) & 63), 128 | (c & 63));
    }
    return 'lit(&[' + bytes.join(',') + '])';
}
function reject(at, message) {
    throw Object.assign(Error(message), { diagnostic: { ...(at ? span(at) : {}), code: 'E_NATIVE', message,
            suggestions: ['Use the JavaScript target for unsupported features.'] } });
}
export function nativeSource(build, mode = 'program', fuse = true, roots = []) {
    if (build.diagnostics.length)
        throw Object.assign(Error('Invalid program'), { diagnostic: build.diagnostics[0] });
    if (!build.proofs || build.decls.some(d => (d.kind === 'fn' || d.kind === 'test') &&
        !build.proofs.some(p => p.name === d.name && p.kind === d.kind)))
        throw Error('Missing Genesis proof coverage');
    return new Native(build, fuse).emit(mode, roots);
}
class Native {
    build;
    fuse;
    fns = new Map();
    types = new Map();
    hasText = new Set(['Str', 'Dict']);
    variants = new Map();
    current;
    seq = 0;
    opt = new NativeOptimizations();
    proven = new Set();
    narrow = new Set();
    consume = new Set();
    constructor(build, fuse) {
        this.build = build;
        this.fuse = fuse;
        for (const d of build.decls) {
            if (d.kind === 'fn')
                this.fns.set(d.name, d);
            if (d.kind === 'type' || d.kind === 'enum')
                this.types.set(d.name, d);
            if (d.kind === 'enum')
                for (const v of d.variants)
                    this.variants.set(v.name, d.name);
        }
        // Propagate text lifetimes through nested records and unions.
        for (let round = 0; round < this.types.size; round++) {
            const before = this.hasText.size;
            for (const d of this.types.values()) {
                const fields = d.kind === 'type' ? d.fields : d.variants;
                if (fields.some(f => f.type?.match(/\w+/g)?.some(t => this.hasText.has(t))))
                    this.hasText.add(d.name);
            }
            if (before === this.hasText.size)
                break;
        }
    }
    tag(name) {
        const en = this.variants.get(name);
        return en ? 'T_' + en + '::V_' + name : name;
    }
    type(t) {
        const b = base(t);
        if (this.current?.kind === 'fn' && this.current.generics.includes(b))
            return 'G_' + b;
        if (this.types.has(b))
            return 'T_' + b + (this.hasText.has(b) ? "<'a>" : "");
        const plain = new Map([['Unit', '()'], ['Bytes', 'Buf'], ['Str', "S<'a>"], ['Bool', 'bool'], ['Int', 'i64'], ['Float', 'f64'], ['Never', '_']]);
        if (plain.has(b))
            return plain.get(b);
        if (['List', 'Dict', 'Option', 'Result'].includes(b)) {
            const inside = params(t).map(x => this.type(x)).join(',');
            return b === 'Dict' ? `D<'a,${inside}>` : `${b === 'List' ? 'Vec' : b}<${inside}>`;
        }
        return reject(this.current, 'Native target does not support type ' + t);
    }
    t(x) { return this.build.expressionTypes.get(x) ?? 'Never'; }
    named(d) {
        const name = 'T_' + d.name, lt = this.hasText.has(d.name) ? "<'a>" : '';
        let def, json;
        if (d.kind === 'type') {
            def = 'struct ' + name + lt + '{' + d.fields.map(p => `f_${p.name}:${this.type(p.type)}`).join(',') + '}';
            const entries = d.fields.map(f => `format!("\\\"${f.name}\\\":{}",self.f_${f.name}.json())`);
            json = entries.length ? `format!("{{{}}}",[${entries.join(',')}].join(","))` : '"{}".into()';
        }
        else {
            def = 'enum ' + name + lt + '{' + d.variants.map(p => 'V_' + p.name + (p.type ? '(' + this.type(p.type) + ')' : '')).join(',') + '}';
            json = 'match self {' + d.variants.map(p => `Self::V_${p.name}${p.type ? '(v)' : ''}=>tagged("${p.name}",${p.type ? 'Some(v.json())' : 'None'})`).join(',') + '}';
        }
        return `#[derive(Clone,Debug,PartialEq)]\n${def}\nimpl${lt} Json for ${name}${lt} {fn json(&self)->String{${json}}}\n`;
    }
    isCall(x, n, env) {
        return x.kind === 'call' && x.callee.kind === 'id' && x.callee.name === n && !env.has(n) && !this.fns.has(n) && !this.variants.has(n);
    }
    // place() produces a readable expression. value() additionally takes ownership
    // of a snapshot, even when a later mutation can reach the original variable.
    place(x, env) {
        if (x.kind === 'id' && env.has(x.name))
            return env.get(x.name);
        if (x.kind === 'index' && this.opt.streamed.has(x)) {
            const it = this.opt.streamed.get(x);
            const list = this.place(x.obj, env);
            return it.head ? `parts(&${list},${it.sep}).next().expect("E_BOUNDS")` : `${list}_row`;
        }
        if (x.kind === 'index' && this.opt.offsets.has(x))
            return `(${this.place(x.obj, env)}).field(${this.value(x.index, env)})`;
        if (x.kind === 'index' && this.opt.indexes.has(x))
            return `(*${this.place(x.obj, env)}[${this.opt.indexes.get(x)}].as_ref().expect("E_BOUNDS"))`;
        if (x.kind === 'index' && this.t(x.obj) === 'Bytes')
            return `i64::from(*at(&${this.place(x.obj, env)}.0,${this.value(x.index, env)}))`;
        if (x.kind === 'index' && base(this.t(x.obj)) === 'List')
            return `(*at(&${this.place(x.obj, env)},${this.value(x.index, env)}))`;
        if (x.kind === 'member' && this.types.get(this.t(x.obj))?.kind === 'type')
            return `(${this.place(x.obj, env)}).f_${x.field}`;
        return this.value(x, env);
    }
    append(x, env, out) {
        if (x.kind === 'binary' && x.op === '+' && this.t(x) === 'Str')
            return this.append(x.left, env, out) + this.append(x.right, env, out);
        if (x.kind === 'call' && x.callee.kind === 'id' && !env.has(x.callee.name)) {
            const f = this.fns.get(x.callee.name);
            if (this.fuse && !f && ['lower', 'upper'].includes(x.callee.name) && !this.variants.has(x.callee.name))
                return `append_case(&mut ${out},&${this.place(x.args[0], env)},${x.callee.name === 'upper'});`;
            if (f && this.appendable(f)) {
                const args = x.args.map((a, i) => isContainer(f.params[i].type) ? '&' + this.place(a, env) : this.value(a, env, f.params[i].type));
                return `write_${f.name}(&mut ${out},${args.join(',')});`;
            }
        }
        if (this.isCall(x, 'str', env) && this.t(x.args[0]) === 'Int')
            return `write!(&mut ${out},"{}",${this.value(x.args[0], env)}).unwrap();`;
        return `${out}.extend_from_slice(&${this.place(x, env)});`;
    }
    value(x, env, expected) {
        const v = (e, t) => this.value(e, env, t);
        const p = (e) => this.place(e, env);
        const t = this.t(x);
        if (expected === 'Float' && t === 'Int')
            return `(${v(x)} as f64)`;
        switch (x.kind) {
            case 'lit':
                if (typeof x.value === 'string')
                    return literal(x.value);
                if (typeof x.value === 'boolean')
                    return String(x.value);
                return String(x.value) + (x.float ? 'f64' : 'i64');
            case 'id': {
                if (env.has(x.name))
                    return `(${p(x)}).clone()`;
                if (this.variants.has(x.name) || x.name === 'None')
                    return this.tag(x.name);
                if (this.fns.has(x.name))
                    return 'g_' + x.name;
                return reject(x, 'Unsupported function value ' + x.name);
            }
            case 'list': {
                const inner = params(expected || t)[0];
                return 'vec![' + x.items.map(a => v(a, inner)).join(',') + ']';
            }
            case 'record': {
                const d = this.types.get(x.name);
                if (d?.kind !== 'type')
                    return reject(x, 'Expected a record');
                return `T_${x.name}{${x.fields.map(f => 'f_' + f.name + ':' + v(f.value, d.fields.find(a => a.name === f.name)?.type)).join(',')}}`;
            }
            case 'unary':
                if (x.op === 'await')
                    return reject(x, 'Native execution is synchronous');
                return `(${x.op}(${v(x.arg)}))`;
            case 'binary': {
                if (t === 'Str' && x.op === '+') {
                    const out = 'buf' + this.seq++;
                    return `{let mut ${out}=Vec::with_capacity(32);${this.append(x, env, out)}Cow::Owned(${out})}`;
                }
                const asFloat = this.t(x.left) === 'Float' || this.t(x.right) === 'Float';
                const a = asFloat ? v(x.left, 'Float') : p(x.left), b = asFloat ? v(x.right, 'Float') : p(x.right);
                const op = x.op;
                if (op === '=>')
                    return `(!(${a})||(${b}))`;
                if (t === 'Int') {
                    // For a Mersenne modulus >= 2^27-1 the high half of any
                    // safe integer fits below the modulus. One correction suffices.
                    if (this.fuse && op === '%' && x.right.kind === 'lit' && typeof x.right.value === 'number') {
                        const k = Math.log2(x.right.value + 1);
                        if (k >= 27 && k <= 52 && Number.isInteger(k) && 2 ** k - 1 === x.right.value)
                            return `fold_rem::<${k}>(${a})`;
                    }
                    if (this.narrow.has(x))
                        return `i64::from((${a} as u32)%(${b} as u32))`;
                    if (this.proven.has(x))
                        return `((${a}) ${op} (${b}))`;
                    if (op === '+' || op === '-')
                        return `checked((${a}) ${op} (${b}))`;
                    const f = op === '*' ? 'mul' : op === '/' ? 'div' : 'rem';
                    return `${f}(${a},${b})`;
                }
                return `((${a}) ${op} (${b}))`;
            }
            case 'index': return this.t(x.obj) === 'Str' ? `index(&${p(x.obj)},${v(x.index)})` : `${p(x)}.clone()`;
            case 'member': {
                const obj = p(x.obj), field = x.field;
                if (this.types.get(this.t(x.obj))?.kind === 'type')
                    return `${p(x)}.clone()`;
                if (field === 'length')
                    return this.t(x.obj) === 'Str' ? `slen(&${obj})` : `(${obj}.len() as i64)`;
                if (['is_some', 'is_none', 'is_err', 'is_ok'].includes(field))
                    return `(${obj}).${field}()`;
                if (field === 'value')
                    return `(${obj}).as_ref().expect("E_UNWRAP").clone()`;
                if (field === 'error')
                    return `(${obj}).as_ref().expect_err("E_UNWRAP").clone()`;
                if (field === 'tag') {
                    const b = base(this.t(x.obj));
                    if (b === 'Option' || b === 'Result') {
                        const names = b === 'Option' ? ['is_some', 'Some', 'None'] : ['is_ok', 'Ok', 'Err'];
                        return `(if (${obj}).${names[0]}(){${literal(names[1])}}else{${literal(names[2])}})`;
                    }
                    const d = this.types.get(b);
                    if (d?.kind === 'enum')
                        return `(match &${obj}{${d.variants.map(k => this.tag(k.name) + (k.type ? '(_)' : '') + '=>' + literal(k.name)).join(',')}})`;
                }
                return reject(x, 'Unsupported member ' + field);
            }
            case 'match': {
                const arms = x.arms.map(a => {
                    const local = new Map(env);
                    if (a.binding)
                        local.set(a.binding, 'v_' + a.binding);
                    const d = this.types.get(this.t(x.subject));
                    const payload = ['Some', 'Ok', 'Err'].includes(a.name) || d?.kind === 'enum' && d.variants.find(t => t.name === a.name)?.type;
                    return this.tag(a.name) + (payload ? '(' + (a.binding ? 'v_' + a.binding : '_') + ')' : '') + '=>' + this.value(a.value, local, expected || t);
                });
                return `(match ${v(x.subject)}{${arms.join(',')}})`;
            }
            case 'lambda': {
                const hints = params(t), local = new Map(env);
                const args = x.params.map((a, i) => {
                    const name = 'v_' + a.name;
                    local.set(a.name, name);
                    return name + ':' + this.type(hints[i]);
                });
                return `(|${args.join(',')}|${this.value(x.body, local)})`;
            }
            case 'call': {
                if (x.callee.kind !== 'id')
                    return reject(x, 'Expected a named call');
                const n = x.callee.name;
                if (env.has(n))
                    return `(${env.get(n)})(${x.args.map(e => v(e)).join(',')})`;
                if (['Some', 'Ok', 'Err', 'None'].includes(n) || this.variants.has(n))
                    return this.tag(n) + (x.args.length ? '(' + v(x.args[0]) + ')' : '');
                const f = this.fns.get(n);
                if (f)
                    return `g_${n}(${x.args.map((e, i) => isContainer(f.params[i].type) ? '&' + p(e) : v(e, f.params[i].type)).join(',')})`;
                return this.builtin(x, n, env);
            }
        }
    }
    builtin(x, n, env) {
        const args = x.args;
        const [a, b, c] = args.map(e => this.place(e, env));
        const val = (i) => this.value(args[i], env);
        const typ = args.length ? this.t(args[0]) : '';
        const text = typ === 'Str';
        const show = () => text ? val(0) : `(${a}).text()`;
        if (this.opt.queries.has(x))
            return `${a}.contains(&${b})`;
        if (this.opt.joins.has(x))
            return `Cow::Owned(${a}_buf)`;
        if (this.opt.lengths.has(x))
            return `${a}_n`;
        if (this.fuse && (n === 'diff' || n === 'prefix') && this.isCall(args[0], 'ints', env))
            return `scan_owned(${a},${n === 'diff'})`;
        // A comparison to a literal cannot trap or observe side effects. Only
        // such predicates may move across checked additions. The order of
        // selected addends and all intermediate range checks stay intact.
        if (this.fuse && n === 'sum' && this.isCall(args[0], 'filter', env)) {
            const [list, pred] = args[0].args;
            if (pred.kind === 'lambda' && pred.params.length === 1 && pred.body.kind === 'binary') {
                const { left, right, op } = pred.body;
                if (left.kind === 'id' && left.name === pred.params[0].name && this.t(left) === 'Int' &&
                    ['>', '>=', '<', '<=', '==', '!='].includes(op) && right.kind === 'lit' && this.t(right) === 'Int')
                    return `(${this.place(list, env)}).iter().fold(0i64,|acc,&v|checked(acc+if v${op}${this.value(right, env)}{v}else{0}))`;
            }
        }
        switch (n) {
            case 'fill': return `{let n=size(${a});vec![${val(1)};n]}`;
            case 'buffer': return `Buf(vec![0u8;size(${a})])`;
            case 'bytes': return `Buf((${a}).iter().map(|&x|byte(x)).collect())`;
            case 'unpack': return `(${a}).0.iter().map(|&n|i64::from(n)).collect::<Vec<i64>>()`;
            case 'utf8': return `Buf(decode(&${a}).into_bytes())`;
            case 'fromUtf8': return `std::str::from_utf8(&(${a}).0).map(|s|own(s.to_owned())).map_err(|_|lit(b"Invalid UTF-8"))`;
            case 'hex': return `hex(&(${a}).0)`;
            case 'readBytes': return `Buf(std::fs::read(decode(&${a})).expect("readBytes"))`;
            case 'writeBytes': return `std::fs::write(decode(&${a}),&(${b}).0).expect("writeBytes")`;
            case 'and32':
            case 'or32':
            case 'xor32': {
                const op = n === 'and32' ? '&' : n === 'or32' ? '|' : '^';
                return `i64::from((${a} as u32) ${op} (${b} as u32))`;
            }
            case 'add32':
            case 'mul32':
            case 'shl32':
            case 'shr32':
                return `i64::from((${a} as u32).wrapping_${n.slice(0, 3)}(${b} as u32))`;
            case 'len': return text ? `slen(&${a})` : `((${a}).len() as i64)`;
            case 'int': return text ? `parse_int(&${a}).expect("Expected safe integer")` : typ === 'Int' ? a : typ === 'Float' ? `as_int(${a})` : reject(x, 'int expects text or a number');
            case 'float': return text ? `finite(decode(&${a}).trim().parse::<f64>().expect("Expected float"))` : ['Int', 'Float'].includes(typ) ? `finite(${a} as f64)` : reject(x, 'float expects text or a number');
            case 'parseIntOpt': return `parse_int(&${a})`;
            case 'str': return show();
            case 'json': return `own((${a}).json())`;
            case 'abs': return `(${a}).abs()`;
            case 'min':
            case 'max': return `(${a}).${n}(${this.value(args[1], env, typ)})`;
            case 'floor':
            case 'ceil': return `as_int((${a} as f64).${n}())`;
            case 'round': return `round_js(${a} as f64)`;
            case 'sqrt': return `finite((${a} as f64).sqrt())`;
            case 'pow': return `finite((${a} as f64).powf(${b} as f64))`;
            case 'ints': return `integers(&${a})`;
            case 'words': return `words(&${a})`;
            case 'pack': return `pack(&${a})`;
            case 'diff': return `(${a}).windows(2).map(|w|checked(w[1]-w[0])).collect::<Vec<i64>>()`;
            case 'prefix': return `prefix(&${a})`;
            case 'runs': return `runs(&${a})`;
            case 'argmax':
            case 'argmin': return `extreme(&${a},${n === 'argmax'})`;
            case 'nth': return `nth(${val(0)},${b})`;
            case 'freq':
                if (this.fuse && this.isCall(args[0], 'words', env))
                    return `word_counts(&${this.place(args[0].args[0], env)})`;
                return `counts(&${a},|s:S|s)`;
            case 'split': return `split(&${a},&${b})`;
            case 'join': return `join(&${a},&${b})`;
            case 'trim': return `{let text=&${a};sub(text,trimmed(text))}`;
            case 'lower':
            case 'upper': return `case(&${a},${n === 'upper'})`;
            case 'ascii': return `(units(&${a}).next().expect("Empty string") as i64)`;
            case 'char': return `chr(${a})`;
            case 'indexOf': return `index_of(&${a},&${b})`;
            case 'contains': return typ === 'Bytes' ? `{let xs=&(${a}).0;u8::try_from(${b}).is_ok_and(|v|xs.contains(&v))}` : text ? `find(&${a},&${b}).is_some()` : `(${a}).contains(&${b})`;
            case 'startsWith':
            case 'endsWith': return `(${a}).${n === 'startsWith' ? 'starts_with' : 'ends_with'}(&${b})`;
            case 'repeat': return `Cow::Owned((${a}).repeat(usize::try_from(${b}).expect("Bad count")))`;
            case 'replace': return `replace(&${a},&${b},&${c})`;
            case 'slice': return typ === 'Bytes' ? `{let xs=&(${a}).0;Buf(xs[bounds(xs.len(),${b},${c})].to_vec())}` : text ? `slice(&${a},${b},${c})` : `{let xs=&${a};xs[bounds(xs.len(),${b},${c})].to_vec()}`;
            case 'range': return `rng(${a},${b}).collect::<Vec<_>>()`;
            case 'push': return `{let mut data=${val(0)};data.push(${val(1)});data}`;
            case 'concat': return `{let mut data=${val(0)};data.extend_from_slice(&${b});data}`;
            case 'get': return `usize::try_from(${b}).ok().and_then(|k|(${a}).get(k).cloned())`;
            case 'sortStrings':
            case 'sortInts':
            case 'reverse': {
                const data = this.consume.has(x) ? a : val(0);
                if (n === 'sortInts' && this.fuse)
                    return `sorted_ints(${data})`;
                return `{let mut data=${data};data.${n === 'reverse' ? 'reverse' : 'sort_unstable'}();data}`;
            }
            case 'uniqueStrings': return `unique(&${a})`;
            case 'sortBy': return `stable(&${a},${b})`;
            case 'map': return `(${a}).iter().cloned().map(${b}).collect::<Vec<_>>()`;
            case 'filter':
            case 'find': return `(${a}).iter().cloned().${n}(|element|(${b})(element.clone()))${n === 'filter' ? '.collect::<Vec<_>>()' : ''}`;
            case 'flatMap': return `(${a}).iter().cloned().flat_map(${b}).collect::<Vec<_>>()`;
            case 'fold': return `(${a}).iter().cloned().fold(${val(1)},${c})`;
            case 'any':
            case 'every': return `(${a}).iter().cloned().${n === 'any' ? 'any' : 'all'}(${b})`;
            case 'sum': return `(${a}).iter().fold(0i64,|acc,item|checked(acc+item))`;
            case 'groupBy':
            case 'countBy': return `${n === 'groupBy' ? 'groups' : 'counts'}(&${a},${b})`;
            case 'dict': return 'D::new()';
            case 'getOr': return `(${a}).get(&${b}).cloned().unwrap_or(${val(2)})`;
            case 'unwrapOr': return `(${val(0)}).unwrap_or(${val(1)})`;
            case 'lookup': return `(${a}).get(&${b}).cloned()`;
            case 'put': return `{let mut data=${val(0)};data.put(${val(1)},${val(2)});data}`;
            case 'keys': return `(${a}).keys()`;
            case 'hasField': return `(${a}).get(&${b}).is_some()`;
            case 'removeKey': return `{let mut data=${val(0)};data.data.remove(&${b});data}`;
            case 'assert': return `assert!(${a})`;
            case 'assertEq': {
                const other = this.t(args[1]);
                const typed = (value, source, target) => source.includes('Never') && !target.includes('Never') ?
                    `{let expected:${this.type(target)}=${value};expected}` : value;
                if (typ === other && typ === 'List<Never>')
                    return '()';
                return `assert_eq!(${typed(a, typ, other)},${typed(b, other, typ)})`;
            }
            case 'print': return `println!("{}",decode(&${show()}))`;
            case 'args': return 'arg_list()';
            case 'readFile': return `read(&${a})`;
            case 'exists': return `std::path::Path::new(&decode(&${a})).exists()`;
            case 'writeFile': return `std::fs::write(decode(&${a}),decode(&${b})).expect("writeFile")`;
            default: return reject(x, 'Unsupported native operation ' + n);
        }
    }
    block(body, parent, ret, tail = false) {
        const env = new Map(parent);
        let code = '';
        for (const [i, s] of body.entries()) {
            if (this.opt.redundant.has(s))
                continue;
            this.opt.guard(s, body[i + 1]);
            const last = tail && ret !== 'Unit' && i === body.length - 1;
            const v = (e, type) => this.value(e, env, type);
            const p = (e) => this.place(e, env);
            switch (s.kind) {
                case 'let': {
                    const name = 'v_' + s.name;
                    const t = s.type ?? this.t(s.value);
                    const free = (n) => !env.has(n) && !this.fns.has(n) && !this.variants.has(n);
                    if (this.fuse && s.value.kind === 'call' && s.value.callee.kind === 'id' &&
                        ['sortInts', 'sortStrings', 'reverse'].includes(s.value.callee.name) && free(s.value.callee.name) &&
                        s.value.args[0].kind === 'id' && canMove(s.value.args[0], body, i))
                        this.consume.add(s.value);
                    if (this.fuse && t === 'Dict<Bool>' && s.mutable && this.isCall(s.value, 'dict', env) && ['put', 'getOr'].every(free)) {
                        this.opt.membership(s, body.slice(i + 1));
                        if (this.opt.sets.has(s)) {
                            code += `let mut ${name}:HashSet<S<'a>>=HashSet::new();`;
                            env.set(s.name, name);
                            break;
                        }
                    }
                    if (this.fuse && t === 'List<Str>') {
                        if (!s.mutable && this.isCall(s.value, 'split', env)) {
                            const sep = s.value.args[1];
                            if (sep.kind === 'lit' && typeof sep.value === 'string' && sep.value.length === 1 && sep.value.charCodeAt(0) < 128)
                                this.opt.split(s, body.slice(i + 1), sep.value.charCodeAt(0), free('len'));
                        }
                        if (s.mutable && ['join', 'push', 'len'].every(n => !env.has(n) && !this.fns.has(n) && !this.variants.has(n)))
                            this.opt.join(s, body.slice(i + 1));
                    }
                    if (this.opt.streams.has(s) && s.value.kind === 'call') {
                        const id = 'stream_' + this.seq++;
                        code += `let ${id}=${v(s.value.args[0])};`;
                        env.set(s.name, id);
                        break;
                    }
                    if (this.opt.tables.has(s) && s.value.kind === 'call') {
                        code += `let ${name}=FieldTable::new(${v(s.value.args[0])},${this.opt.tables.get(s)});`;
                        env.set(s.name, name);
                        break;
                    }
                    const fields = this.opt.fields.get(s);
                    if (fields && s.value.kind === 'call') {
                        code += `let ${name}=${fields.reverse ? 'last_fields' : 'fields'}::<${fields.size}>(&${p(s.value.args[0])},${fields.sep});`;
                        env.set(s.name, name);
                        break;
                    }
                    if (this.opt.buffers.has(s)) {
                        const buf = 'buf_' + this.seq++;
                        code += `let mut ${buf}_buf:Vec<u8>=Vec::new();let mut ${buf}_n=0i64;let ${buf}_sep=${literal(this.opt.buffers.get(s))};`;
                        env.set(s.name, buf);
                        break;
                    }
                    const annotation = base(t) === 'Fn' || /\bNever\b/.test(t) ? '' : ':' + this.type(t);
                    code += `let ${s.mutable ? 'mut ' : ''}${name}${annotation}=${v(s.value, s.type)};`;
                    env.set(s.name, name);
                    break;
                }
                case 'assign': {
                    const x = s.value;
                    if (s.target.kind === 'index' && s.target.obj.kind === 'id') {
                        const name = env.get(s.target.obj.name);
                        const bytes = this.t(s.target.obj) === 'Bytes';
                        code += `{let i=${v(s.target.index)};let val=${v(x)};set(&mut ${name}${bytes ? '.0' : ''},i,${bytes ? 'byte(val)' : 'val'});}`;
                        break;
                    }
                    if (s.target.kind !== 'id')
                        return reject(s, 'Unknown native assignment target');
                    const id = s.target.name, name = env.get(id);
                    if (this.opt.inserts.has(s) && x.kind === 'call') {
                        code += `${name}.insert(${v(x.args[1])});`;
                        break;
                    }
                    const push = this.opt.pushes.get(s);
                    if (push) {
                        code += `if ${name}_n>0{${name}_buf.extend_from_slice(&${name}_sep);}${name}_n+=1;`;
                        code += this.append(push, env, name + '_buf');
                        break;
                    }
                    // Vec and D are value types. The old value, if retained, was cloned
                    // when the alias was created. The current binding can always mutate.
                    if (x.kind === 'call' && x.args[0]?.kind === 'id' && x.args[0].name === id &&
                        (this.isCall(x, 'push', env) || this.isCall(x, 'put', env))) {
                        const values = x.args.slice(1).map((e, j) => `let a${j}=${v(e)};`).join('');
                        code += `{${values}${name}.${x.args.length === 2 ? 'push(a0)' : 'put(a0,a1)'};}`;
                    }
                    else {
                        code += `${name}=${v(x)};`;
                    }
                    break;
                }
                case 'return':
                    code += `return ${s.value ? v(s.value, ret) : '()'};`;
                    break;
                case 'expr':
                    code += last ? `return ${v(s.expr, ret)};` : v(s.expr) + ';';
                    break;
                case 'break':
                case 'continue':
                    code += s.kind + ';';
                    break;
                case 'if': {
                    const key = this.opt.guards.get(s);
                    const condition = key && s.cond.kind === 'call' ? `!${p(s.cond.args[0])}.insert(${v(key)})` : v(s.cond);
                    code += `if (${condition}){${this.block(s.then, env, ret, last)}}`;
                    if (s.else.length)
                        code += `else{${this.block(s.else, env, ret, last)}}`;
                    break;
                }
                case 'while': {
                    const scan = this.opt.streamLoops.get(s);
                    if (scan) {
                        const list = env.get(scan.list);
                        code += `for ${list}_row in parts(&${list},${scan.sep}).skip(${scan.skip}){${this.block(s.body, env, ret)}}`;
                    }
                    else {
                        const ordinary = () => `while (${v(s.cond)}){${this.block(s.body, env, ret)}}`;
                        if (!this.fuse) {
                            code += ordinary();
                            break;
                        }
                        const type = (x) => this.t(x);
                        const init = !env.has('push') && !this.fns.has('push') && !this.variants.has('push') && fill(s, type, env, v);
                        if (init) {
                            code += init;
                            break;
                        }
                        const sum = reduction(s, type, env, v) ?? stores(s, type, env, v);
                        if (sum) {
                            code += `if ${sum.guard}{${sum.fast}}else{${ordinary()}}`;
                            break;
                        }
                        if (!env.has('push') && !this.fns.has('push') && !this.variants.has('push'))
                            code += reserve(s, type, env, v);
                        const plan = arithmetic(s, type, env, !env.has('min') && !this.fns.has('min') && !this.variants.has('min'));
                        if (plan) {
                            const before = this.proven, previous = this.narrow;
                            this.narrow = plan.narrow;
                            this.proven = plan.proven;
                            const fast = ordinary();
                            this.proven = before;
                            this.narrow = previous;
                            code += `if ${plan.guard}{${fast}}else{${ordinary()}}`;
                        }
                        else
                            code += ordinary();
                    }
                    break;
                }
                case 'for': {
                    const plan = this.fuse && strideLoop(s);
                    if (plan) {
                        const delta = plan.series ? 'count*(count-1)/2' : `count*(${v(plan.factor)})`;
                        code += `{let lo=${v(plan.lo)};let hi=${v(plan.hi)};let count=(hi-lo).max(0);${env.get(plan.name)}${plan.op}=${delta};}`;
                        break;
                    }
                    const it = s.iter, local = new Map(env), name = 'v_' + s.name;
                    local.set(s.name, name);
                    let iter;
                    if (it.kind === 'call' && it.callee.kind === 'id' && it.callee.name === 'range' && this.isCall(it, 'range', env))
                        iter = `rng(${v(it.args[0])},${v(it.args[1])})`;
                    else if (this.isCall(it, 'split', env) && it.args[1].kind === 'lit' &&
                        typeof it.args[1].value === 'string' && it.args[1].value.length === 1 && it.args[1].value.charCodeAt(0) < 128) {
                        // Evaluate once and retain a snapshot even if the loop changes its source.
                        iter = `parts(&${v(it.args[0])},${it.args[1].value.charCodeAt(0)})`;
                    }
                    else if (this.t(it) === 'Bytes')
                        iter = `(${v(it)}).0.into_iter().map(i64::from)`;
                    else
                        iter = this.t(it) === 'Str' ? `codepoints(&${p(it)})` : v(it);
                    code += `for ${name} in ${iter} {${this.block(s.body, local, ret)}}`;
                    break;
                }
            }
            code += '\n';
        }
        return code;
    }
    appendable(d) {
        const s = d.body[0];
        return this.fuse && d.ret === 'Str' && d.body.length === 1 && s.kind === 'expr' &&
            s.expr.kind === 'binary' && s.expr.op === '+' && !d.requires.length && !d.ensures.length;
    }
    fn(d) {
        if (d.foreign)
            return reject(d, 'Use a mixed build for host bindings');
        if (d.async)
            return reject(d, 'Native target requires synchronous functions');
        const generics = ["'a", ...d.generics.map(n => 'G_' + n + ':Clone+std::fmt::Debug+PartialEq+Json')].join(',');
        const env = new Map();
        const args = d.params.map(p => {
            const name = 'v_' + p.name, borrow = isContainer(p.type);
            env.set(p.name, borrow ? '(*' + name + ')' : name);
            if (base(p.type) === 'Fn') {
                const args = params(p.type).map(t => this.type(t));
                const result = args.pop();
                return `${name}:impl Fn(${args.join(',')})->${result}+Clone`;
            }
            return name + ':' + (borrow ? '&' : '') + this.type(p.type);
        });
        const result = this.type(d.ret);
        let writer = '';
        if (this.appendable(d) && d.body[0].kind === 'expr') {
            const buffer = 'stream_' + this.seq++;
            writer = `fn write_${d.name}<${generics}>(mut ${buffer}:&mut Vec<u8>,${args.join(',')}){${this.append(d.body[0].expr, env, buffer)}}\n`;
        }
        const req = d.requires.map(e => `assert!(${this.value(e, env)},"E_REQUIRES ${d.name}");`).join('\n');
        const body = this.block(d.body, env, d.ret, true);
        env.set('result', '_result');
        const post = d.ensures.map(e => `assert!(${this.value(e, env)},"E_ENSURES ${d.name}");`).join('\n');
        return writer + `fn g_${d.name}<${generics}>(${args.join(',')})->${result}{\n${req}\n${post ? `let _result=(||->${result}{${body}})();${post}\n_result` : body}}\n`;
    }
    wire(d) {
        const lt = this.hasText.has(d.name) ? "<'a>" : '';
        let read, send;
        if (d.kind === 'type') {
            read = 'Self{' + d.fields.map(f => 'f_' + f.name + ':Wire::read_from(r)').join(',') + '}';
            send = d.fields.map(f => 'self.f_' + f.name + '.send(w);').join('');
        }
        else {
            read = 'match read_n(r){' + d.variants.map((v, i) => i + '=>Self::V_' + v.name + (v.type ? '(Wire::read_from(r))' : '')).join(',') + ',_=>trap("E_TAG")}';
            send = 'match self{' + d.variants.map((v, i) => 'Self::V_' + v.name + (v.type ? '(val)' : '') + '=>{write_n(' + i + ',w);' + (v.type ? 'val.send(w);' : '') + '}').join(',') + '}';
        }
        return `impl${lt} Wire for T_${d.name}${lt}{fn read_from(r:&mut &[u8])->Self{${read}}fn send(&self,w:&mut Vec<u8>){${send}}}\n`;
    }
    bridge(name, index) {
        const decl = this.fns.get(name);
        const setup = decl.params.map((p, i) => `let a${i}:${this.type(p.type)}=Wire::read_from(r);`).join('');
        const args = decl.params.map((p, i) => (isContainer(p.type) ? '&' : '') + 'a' + i).join(',');
        return `fn dispatch_${index}<'a>(r:&mut &[u8],w:&mut Vec<u8>){${setup}g_${name}(${args}).send(w);}
#[no_mangle] pub extern "C" fn call_${index}()->usize{exchange(dispatch_${index})}\n`;
    }
    emit(mode, roots) {
        const runtime = readFileSync(new URL('../../native/runtime.rs', import.meta.url), 'utf8');
        let code = '// Generated by Genesis 0.6.0\nmod genesis_rt {\n' + runtime + '\n';
        const tests = [];
        for (const d of this.build.decls) {
            this.current = d;
            if (d.kind === 'type' || d.kind === 'enum')
                code += this.named(d);
            if (d.kind === 'fn')
                code += this.fn(d);
            if (d.kind === 'test' && mode === 'test') {
                const name = 'test_' + tests.length;
                code += `fn ${name}<'a>(){${this.block(d.body, new Map(), 'Unit')}}\n`;
                tests.push(name + '();');
            }
        }
        if (mode === 'wasm') {
            code += readFileSync(new URL('../../native/wasm.rs', import.meta.url), 'utf8') + '\n';
            for (const t of this.types.values())
                code += this.wire(t);
            roots.forEach((n, i) => code += this.bridge(n, i));
            return code + '}\n';
        }
        const main = this.fns.get('main');
        const solve = this.fns.get('solve');
        const entry = solve?.params.length === 1 && solve.params[0].type === 'Str' && solve.ret === 'Str';
        if (entry)
            code += 'pub(super) fn invoke(stdin:&str)->String{if stdin.len()>u32::MAX as usize && stdin.encode_utf16().count()>u32::MAX as usize{trap("E_INPUT")}output(g_solve(input(stdin)))}\n';
        if (mode === 'test')
            code += `pub(super) fn start(){${tests.join('')}println!("${tests.length} passed");}\n`;
        else if (mode === 'program') {
            if (main && main.params.length === 0)
                code += 'pub(super) fn start(){g_main();}\n';
            else if (entry)
                code += 'pub(super) fn start(){use std::io::Read; let mut s=String::new();std::io::stdin().read_to_string(&mut s).unwrap();print!("{}",invoke(&s));}\n';
            else
                reject(main ?? solve, 'Expected main() or solve(input: Str) -> Str');
        }
        code += '}\n';
        if (entry)
            code += 'pub fn solve(input:&str)->String{genesis_rt::invoke(input)}\n';
        if (mode !== 'library')
            code += 'fn main(){genesis_rt::start()}\n';
        return code;
    }
}
