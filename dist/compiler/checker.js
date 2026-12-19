import { strideLoop } from './proof.js';
import { bindHost } from '../runtime/host.js';
import { builtins } from '../runtime/library.js';
import { span } from './index.js';
import { optimizedAssignments } from './optimizer.js';
const q = JSON.stringify;
const nameJS = (s) => '$g_' + s;
const v = (type, code) => ({ type, code });
const numeric = (s) => s === 'Int' || s === 'Float';
const base = (s) => s.split('<')[0];
const fn = (ps, out) => 'Fn<' + [...ps, out].join(',') + '>';
const split = (s) => {
    const i = s.indexOf('<');
    if (i === -1)
        return [];
    const parts = [];
    let n = 0, start = i + 1;
    for (let j = start; j < s.length - 1; j++) {
        if (s[j] === '<')
            n++;
        if (s[j] === '>')
            n--;
        if (n === 0 && s[j] === ',') {
            parts.push(s.slice(start, j));
            start = j + 1;
        }
    }
    return [...parts, s.slice(start, -1)];
};
function sub(t, m) {
    return t.replace(/[a-zA-Z_]\w*/g, (x) => m.get(x) ?? x);
}
function fits(t, r) {
    if (t === r || t === 'Any' || r === 'Any' || r === 'Never' || (t === 'Float' && r === 'Int'))
        return true;
    const a = split(t), b = split(r);
    return base(t) === base(r) && a.length === b.length && a.every((x, i) => fits(x, b[i]));
}
function bind(t, r, m) {
    if (m.has(t)) {
        if (m.get(t) === 'Never' || m.get(t) === 'Any')
            m.set(t, r);
        return;
    }
    if (base(t) === base(r))
        split(t).forEach((x, i) => bind(x, split(r)[i] ?? 'Any', m));
}
function merge(a, b) {
    if (a === 'Never' || a === 'Any')
        return b;
    if (b === 'Never' || b === 'Any' || a === b)
        return a;
    if (numeric(a) && numeric(b))
        return 'Float';
    if (base(a) === base(b) && split(a).length)
        return (base(a) +
            '<' +
            split(a)
                .map((x, i) => merge(x, split(b)[i] ?? 'Any'))
                .join(',') +
            '>');
    return a;
}
const arities = new Map(Object.entries({
    Int: 0,
    Float: 0,
    Str: 0,
    Bool: 0,
    Bytes: 0,
    Unit: 0,
    Any: 0,
    List: 1,
    Dict: 1,
    Option: 1,
    Promise: 1,
    Result: 2,
    Fn: -1,
}));
const effects = new Set(['io', 'net', 'db', 'time', 'dom', 'host']);
export class Checker {
    optimize;
    relocatable;
    out;
    info;
    browser;
    current;
    fns = new Map();
    records = new Map();
    enums = new Map();
    tags = new Map([
        ['Some', { type: 'Option', payload: 'T' }],
        ['None', { type: 'Option' }],
        ['Ok', { type: 'Result', payload: 'T' }],
        ['Err', { type: 'Result', payload: 'E' }],
    ]);
    fnDecl;
    uid = 0;
    asyncAllowed = true;
    contract = false;
    emitted = new WeakMap();
    owned = new Set();
    ownedCalls = new WeakSet();
    constructor(out, info, browser, optimize = true, relocatable = false) {
        this.optimize = optimize;
        this.relocatable = relocatable;
        this.out = out;
        this.info = info;
        this.browser = browser;
        for (const d of out.decls) {
            if (d.kind === 'fn')
                this.fns.set(d.name, d);
            if (d.kind === 'type')
                this.records.set(d.name, d);
            if (d.kind === 'enum') {
                this.enums.set(d.name, d);
                for (const t of d.variants) {
                    if (this.tags.has(t.name))
                        this.error(d, 'E_DUPLICATE', 'Duplicate variant ' + t.name);
                    this.tags.set(t.name, { type: d.name, payload: t.type });
                }
            }
        }
    }
    error(at, code, message, more = {}) {
        this.out.diagnostics.push({
            ...span(at),
            symbol: this.current?.id,
            node: this.current?.id + '@' + at.start,
            code,
            message,
            ...more,
        });
    }
    expect(at, t, r) {
        if (!fits(t, r))
            this.error(at, 'E_TYPE', 'Expected ' + t + ', received ' + r, {
                expected: t,
                received: r,
                suggestions: t === 'Str' ? ['str(...)'] : t === 'Int' ? ['int(...)'] : [],
            });
    }
    dep(d, ref) {
        if (!d)
            return;
        const s = this.info.get(d);
        if (this.current.id !== s.id && !this.current.deps.includes(s.id))
            this.current.deps.push(s.id);
        if (ref)
            s.refs.push(span(ref));
    }
    valid(s, p) {
        const b = base(s), args = split(s);
        const d = this.records.get(b) ?? this.enums.get(b);
        this.dep(d);
        const n = d || this.fnDecl?.generics.includes(b) ? 0 : arities.get(b);
        if (n === undefined || (n < 0 ? args.length === 0 : args.length !== n))
            this.error(p, 'E_TYPE_NAME', 'Unknown or malformed type ' + s);
        args.forEach((a) => this.valid(a, p));
    }
    effect(es, at) {
        for (const e of es ?? []) {
            if (this.contract || (this.fnDecl && !this.fnDecl.effects.includes(e)))
                this.error(at, 'E_EFFECT', 'Undeclared effect ' + e, { suggestions: ['effects(' + e + ')'] });
            if (this.browser && ['io', 'db'].includes(e) && this.current.kind !== 'test')
                this.error(at, 'E_TARGET', 'Node effect ' + e + ' unavailable in browser');
        }
    }
    signature(name, at) {
        const f = this.fns.get(name);
        if (f) {
            this.dep(f, at);
            return {
                params: f.params.map((p) => p.type),
                effects: f.effects,
                generics: f.generics,
                ret: f.async ? 'Promise<' + f.ret + '>' : f.ret,
            };
        }
        if (Object.hasOwn(builtins, name))
            return builtins[name];
    }
    tagType(name, payload) {
        if (name === 'Some' || name === 'None')
            return 'Option<' + (payload ?? 'Never') + '>';
        if (name === 'Ok')
            return 'Result<' + payload + ',Never>';
        if (name === 'Err')
            return 'Result<Never,' + payload + '>';
        return this.tags.get(name).type;
    }
    expr(x, env, expected) {
        const value = this.infer(x, env, expected);
        this.emitted.set(x, value.code);
        this.out.expressionTypes.set(x, value.type);
        this.current.expressions.push({ start: x.start, end: x.end, kind: x.kind, type: value.type });
        return value;
    }
    infer(x, env, expected) {
        const ex = (e) => this.expr(e, env);
        const bad = (message, code = 'E_EXPR') => {
            this.error(x, code, message);
            return v('Any', 'undefined');
        };
        switch (x.kind) {
            case 'lit': {
                if (typeof x.value === 'number' && !x.float && !Number.isSafeInteger(x.value))
                    this.error(x, 'E_RANGE', 'Integer outside safe range');
                return v(typeof x.value === 'number'
                    ? x.float
                        ? 'Float'
                        : 'Int'
                    : typeof x.value === 'boolean'
                        ? 'Bool'
                        : 'Str', q(x.value));
            }
            case 'id': {
                const b = env.get(x.name);
                if (b)
                    return b;
                const t = this.tags.get(x.name);
                if (t) {
                    this.dep(this.enums.get(t.type));
                    if (t.payload)
                        return bad('Missing payload for ' + x.name);
                    return v(this.tagType(x.name), '({tag:' + q(x.name) + '})');
                }
                const s = this.signature(x.name, x);
                if (s) {
                    this.effect(s.effects, x);
                    return v(fn(s.params, s.ret), this.fns.has(x.name) ? nameJS(x.name) : '$rt.' + x.name);
                }
                const options = [...env.keys(), ...this.fns.keys(), ...Object.keys(builtins)];
                this.error(x, 'E_NAME', 'Unknown name ' + x.name, {
                    suggestions: options.filter((n) => n.slice(0, 2) === x.name.slice(0, 2)).slice(0, 4),
                });
                return v('Any', 'undefined');
            }
            case 'record': {
                const d = this.records.get(x.name);
                if (!d)
                    return bad('Unknown record ' + x.name);
                this.dep(d);
                const seen = new Set();
                const fields = x.fields.map((f) => {
                    const a = ex(f.value), z = d.fields.find((z) => z.name === f.name);
                    if (!z || seen.has(f.name))
                        this.error(x, 'E_FIELD', 'Unexpected or duplicate field ' + f.name);
                    if (z)
                        this.expect(f.value, z.type, a.type);
                    seen.add(f.name);
                    return '[' + q(f.name) + ']:' + a.code;
                });
                for (const f of d.fields)
                    if (!seen.has(f.name))
                        this.error(x, 'E_FIELD', 'Missing field ' + f.name);
                return v(x.name, '({' + fields.join(',') + '})');
            }
            case 'list': {
                if (expected === 'List<Any>')
                    return v(expected, '[' + x.items.map(e => ex(e).code).join(',') + ']');
                let type = 'Never';
                const items = x.items.map((e) => {
                    const a = ex(e);
                    if (type !== 'Never' && !fits(type, a.type) && !fits(a.type, type))
                        this.expect(e, type, a.type);
                    type = merge(type, a.type);
                    return a.code;
                });
                return v('List<' + type + '>', '[' + items.join(',') + ']');
            }
            case 'lambda': {
                const scope = new Map(env);
                if (new Set(x.params.map((p) => p.name)).size !== x.params.length)
                    this.error(x, 'E_DUPLICATE', 'Duplicate lambda parameter');
                // Resolve abbreviated parameters from the call site, never mutate cached syntax.
                const hint = expected && base(expected) === 'Fn' ? split(expected).slice(0, -1) : [];
                const params = x.params.map((p, i) => {
                    if (p.type) {
                        this.valid(p.type, x);
                        return p.type;
                    }
                    if (!hint[i] || /\bNever\b/.test(hint[i])) {
                        this.error(x, 'E_INFER', 'Annotate lambda parameter ' + p.name, { suggestions: [p.name + ': Type'] });
                        return 'Any';
                    }
                    return hint[i];
                });
                const args = x.params.map((p, i) => {
                    const code = '$v' + this.uid++;
                    scope.set(p.name, { mut: false, type: params[i], code });
                    return code;
                });
                const allow = this.asyncAllowed;
                this.asyncAllowed = false;
                const b = this.expr(x.body, scope);
                this.asyncAllowed = allow;
                return v(fn(params, b.type), '((' + args.join(',') + ')=>' + b.code + ')');
            }
            case 'call': {
                const n = x.callee.kind === 'id' && !env.has(x.callee.name) ? x.callee.name : '';
                const tag = this.tags.get(n);
                if (tag) {
                    const args = x.args.map(ex);
                    this.dep(this.enums.get(tag.type));
                    if (args.length !== (tag.payload ? 1 : 0))
                        return bad('Invalid payload for ' + n);
                    if (tag.payload && this.enums.has(tag.type))
                        this.expect(x, tag.payload, args[0].type);
                    return v(this.tagType(n, args[0]?.type), '({tag:' + q(n) + (args.length ? ',value:' + args[0].code : '') + '})');
                }
                let s = this.signature(n, x.callee), code = '';
                if (s) {
                    this.effect(s.effects, x);
                    code = this.fns.has(n) ? nameJS(n) : '$rt.' + n;
                }
                else {
                    const f = ex(x.callee), ts = split(f.type);
                    if (base(f.type) !== 'Fn')
                        return bad('Expected function, got ' + f.type);
                    s = { ret: ts.pop() ?? 'Any', params: ts };
                    code = f.code;
                }
                // Type data arguments first so a callback can use a later argument's type.
                // The generated JavaScript still evaluates every argument in source order.
                const m = new Map((s.generics ?? []).map((g) => [g, 'Never']));
                const args = new Array(x.args.length);
                for (const deferred of [false, true]) {
                    x.args.forEach((a, i) => {
                        if ((a.kind === 'lambda' && a.params.some(p => !p.type)) !== deferred)
                            return;
                        const t = s.params[i];
                        args[i] = this.expr(a, env, t ? sub(t, m) : undefined);
                        if (t)
                            bind(t, args[i].type, m);
                    });
                }
                if (s.params.length !== args.length)
                    this.error(x, 'E_ARITY', 'Expected ' + s.params.length + ' arguments, got ' + args.length);
                if (!this.fns.has(n) && args.length) {
                    const t = args[0].type;
                    if (['min', 'max', 'abs'].includes(n) && !numeric(t) && t !== 'Any')
                        this.error(x, 'E_TYPE', n + ' expects numbers');
                    if (['slice', 'len', 'contains'].includes(n) && !['Str', 'List', 'Bytes', 'Any'].includes(base(t)))
                        this.error(x, 'E_TYPE', n + ' expects a string or a list');
                    if (n === 'contains' && args.length === 2)
                        this.expect(x.args[1], t === 'Str' ? 'Str' : t === 'Bytes' ? 'Int' : (split(t)[0] ?? 'Any'), args[1].type);
                }
                if (!this.fns.has(n) && n === 'sortBy' && args[1] &&
                    !['Str', 'Int', 'Any', 'Never'].includes(m.get('K')))
                    this.error(x.args[1], 'E_TYPE', 'sortBy keys must be Str or Int');
                if (this.ownedCalls.has(x) && !this.fns.has(n)) {
                    if (n === 'push')
                        code = '$pushOwned';
                    if (n === 'put')
                        code = '$putOwned';
                }
                s.params.forEach((t, i) => {
                    if (args[i])
                        this.expect(x.args[i], sub(t, m), args[i].type);
                });
                return v(sub(s.ret, m), code + '(' + args.map((a) => a.code).join(',') + ')');
            }
            case 'member': {
                const a = ex(x.obj), t = base(a.type), f = x.field;
                const field = this.records.get(t)?.fields.find((y) => y.name === f);
                if (field)
                    return v(field.type, a.code + '[' + q(f) + ']');
                if (t === 'Any')
                    return v('Any', '$field(' + a.code + ',' + q(f) + ')');
                if ((t === 'List' || t === 'Str' || t === 'Bytes') && f === 'length')
                    return v('Int', a.code + '.length');
                if (['Option', 'Result'].includes(t) || this.enums.has(t)) {
                    const ts = split(a.type);
                    if (f === 'tag')
                        return v('Str', a.code + '.tag');
                    const variant = { is_ok: 'Ok', is_err: 'Err', is_some: 'Some', is_none: 'None' }[f];
                    if (variant && this.tags.get(variant)?.type === t)
                        return v('Bool', '(' + a.code + '.tag===' + q(variant) + ')');
                    if ((f === 'value' && ts.length) || (f === 'error' && t === 'Result'))
                        return v(f === 'error' ? ts[1] : ts[0], '$unwrap(' + a.code + ',' + q(f === 'error' ? 'Err' : t === 'Option' ? 'Some' : 'Ok') + ')');
                }
                return bad('Unknown field ' + f + ' on ' + a.type, 'E_FIELD');
            }
            case 'index': {
                const a = ex(x.obj), i = ex(x.index);
                if (a.type !== 'Any' && a.type !== 'Str' && a.type !== 'Bytes' && base(a.type) !== 'List')
                    return bad('Cannot index ' + a.type);
                this.expect(x.index, 'Int', i.type);
                return v(a.type === 'Str' ? 'Str' : a.type === 'Bytes' ? 'Int' : (split(a.type)[0] ?? 'Any'), '$at(' + a.code + ',' + i.code + ')');
            }
            case 'unary': {
                const a = ex(x.arg);
                if (x.op === 'await') {
                    if (!this.asyncAllowed ||
                        this.contract ||
                        (this.fnDecl && !this.fnDecl.async) ||
                        base(a.type) !== 'Promise')
                        return bad('await requires a promise inside async fn', 'E_AWAIT');
                    return v(split(a.type)[0], '(await ' + a.code + ')');
                }
                if (x.op === '!')
                    this.expect(x, 'Bool', a.type);
                else if (!numeric(a.type))
                    this.expect(x, 'Int', a.type);
                return v(x.op === '!' ? 'Bool' : a.type, '(' + x.op + '(' + a.code + '))');
            }
            case 'binary': {
                const a = ex(x.left), b = ex(x.right), op = x.op;
                const raw = '(' + a.code + ' ' + op + ' ' + b.code + ')';
                if (['&&', '||', '=>'].includes(op)) {
                    this.expect(x.left, 'Bool', a.type);
                    this.expect(x.right, 'Bool', b.type);
                    return v('Bool', op === '=>' ? '(!' + a.code + '||' + b.code + ')' : raw);
                }
                if (op === '==' || op === '!=') {
                    if (!fits(a.type, b.type) && !fits(b.type, a.type))
                        this.expect(x, a.type, b.type);
                    return v('Bool', (op === '!=' ? '!' : '') + '$eq(' + a.code + ',' + b.code + ')');
                }
                const cmp = ['<', '>', '<=', '>='].includes(op);
                if (a.type === 'Str' && b.type === 'Str' && (cmp || op === '+'))
                    return v(cmp ? 'Bool' : 'Str', raw);
                if ((!numeric(a.type) && a.type !== 'Any') || (!numeric(b.type) && b.type !== 'Any'))
                    return bad('Invalid ' + op + ' for ' + a.type + ' and ' + b.type);
                if (cmp)
                    return v('Bool', raw);
                const ret = merge(a.type, b.type);
                return v(ret, ret === 'Int' ? '$int(' + (op === '/' ? 'Math.trunc(' + raw + ')' : raw) + ')' : raw);
            }
            case 'match': {
                const a = ex(x.subject), t = base(a.type), ts = split(a.type);
                const variants = [...this.tags].filter(([n, z]) => z.type === t).map(([n]) => n);
                if (!variants.length)
                    return bad('Cannot match ' + a.type);
                const todo = new Set(variants), id = '$match' + this.uid++;
                const allow = this.asyncAllowed;
                this.asyncAllowed = false;
                let ret = 'Never', code = '';
                for (const arm of x.arms) {
                    const n = arm.name, local = new Map(env);
                    this.dep(this.enums.get(t));
                    if (!todo.size || (n !== '_' && !todo.has(n)))
                        this.error(x, 'E_PATTERN', 'Unreachable or unknown variant ' + n);
                    if (n === '_')
                        todo.clear();
                    else
                        todo.delete(n);
                    if (arm.binding) {
                        let type = this.tags.get(n)?.payload;
                        if (!type)
                            this.error(x, 'E_PATTERN', 'No payload on ' + n);
                        if (t === 'Option' || t === 'Result')
                            type = ts[n === 'Err' ? 1 : 0];
                        local.set(arm.binding, { type: type ?? 'Any', mut: false, code: id + '.value' });
                    }
                    const b = this.expr(arm.value, local);
                    if (ret !== 'Never' && !fits(ret, b.type) && !fits(b.type, ret))
                        this.expect(x, ret, b.type);
                    ret = merge(ret, b.type);
                    code += (n === '_' ? 'default' : 'case ' + q(n)) + ':return ' + b.code + ';';
                }
                if (todo.size)
                    this.error(x, 'E_MATCH', 'Missing variants: ' + [...todo].join(', '), { suggestions: [...todo] });
                this.asyncAllowed = allow;
                return v(ret, '((' + id + ')=>{switch(' + id + '.tag){' + code + '}})(' + a.code + ')');
            }
        }
    }
    block(body, parent, tail = false, loop = false) {
        const env = new Map(parent), locals = new Set();
        let code = '', returns = false;
        const ret = this.fnDecl?.ret ?? 'Unit';
        for (const [i, s] of body.entries()) {
            const ex = (e) => this.expr(e, env);
            const last = tail && i === body.length - 1 && ret !== 'Unit';
            switch (s.kind) {
                case 'let': {
                    const a = this.expr(s.value, env, s.type);
                    if (s.type) {
                        this.valid(s.type, s);
                        this.expect(s.value, s.type, a.type);
                    }
                    if (locals.has(s.name))
                        this.error(s, 'E_DUPLICATE', 'Duplicate binding ' + s.name);
                    locals.add(s.name);
                    const id = '$v' + this.uid++;
                    const type = s.type ?? a.type;
                    if (s.mutable && /\bNever\b/.test(type) && !s.type)
                        this.error(s, 'E_INFER', 'Annotate mutable ' + s.name + ' with its full type');
                    env.set(s.name, { code: id, type, mut: s.mutable });
                    code += (s.mutable ? 'let ' : 'const ') + id + '=' + a.code + ';';
                    break;
                }
                case 'assign': {
                    const t = s.target;
                    const b = t.kind === 'id'
                        ? env.get(t.name)
                        : t.kind === 'index' && t.obj.kind === 'id'
                            ? env.get(t.obj.name)
                            : undefined;
                    if (!b || !b.mut) {
                        this.error(t, 'E_IMMUTABLE', 'Assignment requires a mutable local binding');
                        break;
                    }
                    this.out.expressionTypes.set(t.kind === 'index' ? t.obj : t, b.type);
                    const owned = this.owned.has(s);
                    if (owned && t.kind === 'id')
                        this.ownedCalls.add(s.value);
                    const a = this.expr(s.value, env, t.kind === 'index' ? split(b.type)[0] : b.type);
                    if (t.kind === 'index') {
                        const idx = ex(t.index);
                        if (base(b.type) !== 'List' && b.type !== 'Bytes')
                            this.error(t, 'E_INDEX', 'Indexed assignment requires List or Bytes');
                        this.expect(t.index, 'Int', idx.type);
                        this.expect(s.value, b.type === 'Bytes' ? 'Int' : split(b.type)[0] ?? 'Any', a.type);
                        code += b.code + (owned ? '=$setOwned(' : '=$with(') + b.code + ',' + idx.code + ',' + a.code + ');';
                    }
                    else {
                        this.expect(s.value, b.type, a.type);
                        code += b.code + '=' + a.code + ';';
                    }
                    break;
                }
                case 'if': {
                    const c = ex(s.cond);
                    this.expect(s.cond, 'Bool', c.type);
                    const t = this.block(s.then, env, last, loop), f = this.block(s.else, env, last, loop);
                    code += 'if(' + c.code + '){' + t.code + '}else{' + f.code + '}';
                    returns ||= t.returns && f.returns;
                    break;
                }
                case 'while': {
                    const c = ex(s.cond);
                    this.expect(s.cond, 'Bool', c.type);
                    this.contract = true;
                    for (const inv of s.invariants ?? [])
                        this.expect(inv, 'Bool', ex(inv).type);
                    if (s.decreases)
                        this.expect(s.decreases, 'Int', ex(s.decreases).type);
                    this.contract = false;
                    code += 'while(' + c.code + '){' + this.block(s.body, env, false, true).code + '}';
                    break;
                }
                case 'for': {
                    const a = ex(s.iter), scope = new Map(env), id = '$v' + this.uid++;
                    if (!['List', 'Str', 'Bytes', 'Any'].includes(base(a.type)))
                        this.error(s.iter, 'E_ITER', 'Expected List or Str');
                    scope.set(s.name, {
                        mut: false,
                        type: a.type === 'Str' ? 'Str' : a.type === 'Bytes' ? 'Int' : (split(a.type)[0] ?? 'Any'),
                        code: id,
                    });
                    const body = this.block(s.body, scope, false, true).code;
                    const stride = this.optimize && strideLoop(s);
                    if (stride && env.has(stride.name)) {
                        // The proof gate checks the range, product and both endpoints.
                        const lo = this.emitted.get(stride.lo), hi = this.emitted.get(stride.hi);
                        const delta = stride.series ? '$count*($count-1)/2' : '$count*(' + this.emitted.get(stride.factor) + ')';
                        code += '{const $lo=' + lo + ',$hi=' + hi + ',$count=Math.max(0,$hi-$lo);' +
                            env.get(stride.name).code + stride.op + '=' + delta + ';}';
                    }
                    else
                        code += 'for(const ' + id + ' of ' + a.code + '){' + body + '}';
                    break;
                }
                case 'return': {
                    const a = s.value ? ex(s.value) : v('Unit', 'undefined');
                    this.expect(s, ret, a.type);
                    code += 'return ' + a.code + ';';
                    returns = true;
                    break;
                }
                case 'break':
                case 'continue':
                    if (!loop)
                        this.error(s, 'E_LOOP', s.kind + ' outside a loop');
                    code += s.kind + ';';
                    break;
                case 'expr': {
                    const a = ex(s.expr);
                    if (last) {
                        this.expect(s, ret, a.type);
                        code += 'return ' + a.code + ';';
                        returns = true;
                    }
                    else {
                        if (base(a.type) === 'Promise')
                            this.error(s, 'E_AWAIT', 'Unused promise. Await it or join it with all.');
                        code += a.code + ';';
                    }
                }
            }
            code += '\n';
        }
        return { code, returns };
    }
    emit() {
        const code = [], tests = [], properties = [];
        if ([...this.fns.values()].some(f => f.foreign)) {
            const types = Object.fromEntries([...this.records, ...this.enums].map(([name, f]) => [name, f.kind === 'enum' ? { variants: f.variants } : { fields: f.fields }]));
            code.push('const $bind = (' + bindHost.toString() + ');const $types=JSON.parse(' + q(q(types)) + ');');
        }
        const unique = (ns, d) => {
            if (new Set(ns).size !== ns.length)
                this.error(d, 'E_DUPLICATE', 'Duplicate name in declaration');
        };
        for (const d of this.out.decls) {
            if (d.kind === 'import')
                continue;
            this.current = this.info.get(d);
            this.fnDecl = d.kind === 'fn' ? d : undefined;
            if (d.kind === 'test') {
                tests.push('{name:' + q(this.current.id) + ',run:async()=>{' + this.block(d.body, new Map()).code + '}}');
                continue;
            }
            if (arities.has(d.name) ||
                this.tags.has(d.name) ||
                ['true', 'false', 'match', 'await', 'then'].includes(d.name))
                this.error(d, 'E_RESERVED', 'Reserved name ' + d.name);
            if (d.kind === 'type') {
                unique(d.fields.map((f) => f.name), d);
                for (const f of d.fields)
                    this.valid(f.type, d);
                continue;
            }
            if (d.kind === 'enum') {
                for (const t of d.variants)
                    if (t.type)
                        this.valid(t.type, d);
                continue;
            }
            for (const e of d.effects)
                if (!effects.has(e))
                    this.error(d, 'E_EFFECT', 'Unknown effect ' + e);
            const env = new Map();
            unique(d.params.map((p) => p.name), d);
            unique(d.generics, d);
            for (const g of d.generics)
                if (arities.has(g) || this.records.has(g) || this.enums.has(g))
                    this.error(d, 'E_GENERIC', 'Type name already defined ' + g);
            for (const p of d.params) {
                this.valid(p.type, d);
                env.set(p.name, { code: '$v' + this.uid++, type: p.type, mut: false });
            }
            this.valid(d.ret, d);
            if (d.foreign) {
                const { module, member } = d.foreign;
                if (!module || !member || !member.split('.').every(n => /^[A-Za-z_$][\w$]*$/.test(n)) ||
                    (module !== 'global' && !/^(?:node:|\.\.?\/|@?[\w-])/.test(module)) ||
                    d.generics.length || [...d.params.map(p => p.type), d.ret].some(t => /\bPromise\b/.test(t)))
                    this.error(d, 'E_HOST', 'Use a concrete host signature and async for a promise');
                if (this.browser && module !== 'global')
                    this.error(d, 'E_TARGET', 'Browser externs must use global');
                const n = nameJS(d.name);
                const source = this.relocatable || module === 'global' ? '' : d.file;
                code.push('const ' + n + '=await $bind(' + q(module) + ',' + q(member) + ',' + q(source) + ',import.meta.url,' +
                    q(d.params.map(p => p.type)) + ',' + q(d.ret) + ',' + d.async + ',$types);export {' + n + ' as ' + d.name + '};');
                continue;
            }
            const args = [...env.values()].map((b) => b.code);
            this.contract = true;
            const pres = d.requires.map((x) => {
                const c = this.expr(x, env);
                this.expect(x, 'Bool', c.type);
                return c.code;
            });
            const postEnv = new Map(env);
            postEnv.set('result', { mut: false, type: d.ret, code: '$result' });
            const posts = d.ensures.map((x) => {
                const c = this.expr(x, postEnv);
                this.expect(x, 'Bool', c.type);
                return c.code;
            });
            this.contract = false;
            this.owned = this.optimize ? optimizedAssignments(d.body, [...env.keys(), ...this.fns.keys(), ...this.tags.keys()]) : new Set();
            const b = this.block(d.body, env, true);
            if (d.ret !== 'Unit' && !b.returns)
                this.error(d, 'E_RETURN', 'Missing return in ' + d.name);
            const contract = (xs, k) => xs
                .map((x, i) => 'if(!(' +
                x +
                '))throw new Error(' +
                q('E_' + k + ' ' + this.current.id + ' #' + (i + 1)) +
                ');')
                .join('\n');
            const wrapped = posts.length
                ? 'const $result=' +
                    (d.async ? 'await (async' : '(') +
                    '()=>{' +
                    b.code +
                    '})();' +
                    contract(posts, 'ENSURES') +
                    'return $result;'
                : b.code;
            const n = nameJS(d.name);
            code.push((d.async ? 'async ' : '') +
                'function ' +
                n +
                '(' +
                args.join(',') +
                '){' +
                d.params.map((p, i) => {
                    const a = args[i];
                    const guard = p.type === 'Int' ? 'Number.isSafeInteger(' + a + ')' :
                        p.type === 'Bool' ? 'typeof ' + a + '==="boolean"' : p.type === 'Str' ? 'typeof ' + a + '==="string"' :
                            p.type === 'List<Int>' ? 'Array.isArray(' + a + ')&&(' + a + '=Array.from(' + a + ')).every(Number.isSafeInteger)' : 'true';
                    return 'if(!(' + guard + '))throw new TypeError("E_INPUT ' + p.name + '");';
                }).join('') +
                contract(pres, 'REQUIRES') +
                wrapped +
                '}\nexport {' +
                n +
                ' as ' +
                d.name +
                '};');
            if (posts.length &&
                !d.effects.length &&
                !d.generics.length &&
                d.params.every((p) => ['Bool', 'Str', 'Int', 'Float'].includes(p.type))) {
                const samples = d.params.map((p) => p.type === 'Str'
                    ? ['', 'a', 'two words', '0', 'é']
                    : p.type === 'Bool'
                        ? [true, false]
                        : [-2, -1, 0, 1, 2, 7, 42]);
                properties.push('{name:' +
                    q(this.current.id) +
                    ',run:async()=>{let count=0;for(const [' +
                    args.join(',') +
                    '] of $sample(' +
                    q(samples) +
                    ')){if(' +
                    [...pres.map((s) => '(' + s + ')'), 'true'].join('&&') +
                    '){await ' +
                    n +
                    '(' +
                    args.join(',') +
                    ');count++}}if(!count)throw Error("No samples met preconditions");return count}}');
            }
        }
        return (code.join('\n') +
            '\nexport const $tests=[' +
            tests.join(',') +
            '];\nexport const $verify=[' +
            properties.join(',') +
            '];');
    }
}
// Construct generated modules without embedding the compiler or a package path.
export const helpers = String.raw `
function $int(n){if(!Number.isSafeInteger(n))throw new RangeError("E_INT_RANGE: division by zero or overflow");return n}
function $at(a,i){if(!Number.isSafeInteger(i)||i<0||i>=a.length)throw new RangeError("E_BOUNDS: "+i);return a[i]}
function $with(a,i,x){$at(a,i);if(a instanceof Uint8Array&&(!Number.isInteger(x)||x<0||x>255))throw RangeError('E_BYTE');return a.with(i,x)}
function $setOwned(a,i,x){$at(a,i);if(a instanceof Uint8Array&&(!Number.isInteger(x)||x<0||x>255))throw RangeError("E_BYTE");a[i]=x;return a}
function $pushOwned(a,x){a.push(x);return a}
function $putOwned(d,k,v){
 Object.defineProperty(d,k,{value:v,enumerable:true,writable:true,configurable:true});return d
}
function $field(a,k){if(a==null||!Object.hasOwn(a,k))throw Error("E_FIELD: "+k);return a[k]}
function $unwrap(a,t){if(a.tag!==t)throw Error("E_UNWRAP: expected "+t);return a.value}
function $eq(a,b){
 if(a===b)return true
 if((a instanceof Uint8Array)!==(b instanceof Uint8Array))return false
 if(!a||!b||typeof a!=="object"||typeof b!=="object"||Array.isArray(a)!==Array.isArray(b))return false
 return Object.keys(a).length===Object.keys(b).length&&Object.keys(a).every(k=>Object.hasOwn(b,k)&&$eq(a[k],b[k]))
}
function* $sample(sets){
 const size=Math.min(128,sets.reduce((n,x)=>n*x.length,1))
 for(let i=0;i<size;i++){
  let n=i;yield sets.map(xs=>{const v=xs[n%xs.length];n=Math.floor(n/xs.length);return v})
 }
}
`;
