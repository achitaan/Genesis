// Genesis proof checker. Values are affine integer expressions, path-local
// booleans, concrete strings, abstract text/list lengths or Unit. Every
// discarded path must carry a checked contradiction.
import { combine, decide } from './kernel.js';
function list(v) {
    if (!v || typeof v !== 'object' || Array.isArray(v) || v.text)
        throw Error('Expected an integer list');
    return v;
}
const L = 9007199254740991n;
const neg = (x) => x.map(v => -v);
const sub = (x, y) => combine(x, y, 1n, -1n);
const minusOne = (x) => combine(x, [-1n]);
const constant = (x) => x.slice(1).every(n => n === 0n);
const row = (v) => {
    if (!Array.isArray(v))
        throw Error('Expected symbolic integer');
    return v;
};
function fail(x, reason, code = 'E_PROOF_FRAGMENT') {
    const { file, line, column, start, end } = x;
    throw Object.assign(Error(reason), { diagnostic: { file, line, column, start, end, code, message: reason } });
}
function bind(p, name, v) {
    return { ...p, env: new Map(p.env).set(name, v) };
}
const one = (p, v) => [{ p, v }];
const supported = new Set(['Int', 'Bool', 'Str', 'List<Int>', 'List<Never>', 'Unit']);
export function contracts(build) {
    return build.decls.filter((d) => d.kind === 'fn' && !!(d.ensures.length || d.requires.length));
}
// A constant-stride accumulator is monotone. Proving its entry and exit
// values bound the entire induction. Only rewrite the exact checked shape.
export function strideLoop(s) {
    const it = s.iter, st = s.body[0];
    if (it.kind !== 'call' || it.callee.kind !== 'id' || it.callee.name !== 'range' || it.args.length !== 2 ||
        s.body.length !== 1 || st.kind !== 'assign' || st.target.kind !== 'id' || st.target.name === s.name)
        return;
    const e = st.value;
    if (e.kind !== 'binary' || !['+', '-'].includes(e.op) || e.left.kind !== 'id' || e.left.name !== st.target.name)
        return;
    const factor = e.right;
    if (factor.kind === 'id') {
        if (factor.name === st.target.name)
            return;
        if (factor.name === s.name && (it.args[0].kind !== 'lit' || it.args[0].value !== 0))
            return;
    }
    else if (factor.kind !== 'lit' || factor.float || typeof factor.value !== 'number')
        return;
    return { name: st.target.name, op: e.op, factor, series: factor.kind === 'id' && factor.name === s.name, lo: it.args[0], hi: it.args[1] };
}
class Search {
    build;
    root;
    stack = new Set();
    labels = [];
    limit = 12000;
    proof;
    constructor(build, root) {
        this.build = build;
        this.root = root;
        this.proof = { name: root.name, kind: root.kind, postconditions: root.kind === 'fn' ? root.ensures.length : 0,
            obligations: 0, steps: [], loops: 0 };
    }
    tick(x) {
        if (--this.limit < 0 || this.proof.steps.length > 2048)
            fail(x, 'Proof search budget exhausted', 'E_PROOF_LIMIT');
    }
    variable(x, label) {
        if (this.labels.length >= 64)
            fail(x, 'Too many symbolic values', 'E_PROOF_LIMIT');
        this.labels.push(label);
        return [...Array(this.labels.length).fill(0n), 1n];
    }
    premises(p, ...facts) {
        return { ...p, facts: [...p.facts, ...facts.filter(r => !constant(r) || r[0] < 0n)] };
    }
    bounded(p, n, lo = -L, hi = L) {
        return this.premises(p, sub(n, [lo]), sub([hi], n));
    }
    // Each inequality is >= 0. Its integer complement is -f-1 >= 0.
    possible(p, x, rule, required = false) {
        this.tick(x);
        const result = decide(p.facts);
        if (result.kind === 'empty') {
            this.proof.steps.push({ line: x.line, rule, cert: result.cert });
            return false;
        }
        if (required) {
            const detail = result.kind === 'point' ? result.point.map((v, i) => this.labels[i] + '=' + v).join(', ') : '';
            fail(x, this.root.name + ' cannot prove ' + rule + (detail ? ' (possible values ' + detail + ')' : ''), 'E_UNPROVED');
        }
        return true;
    }
    require(p, x, n, rule) {
        this.proof.obligations++;
        if (constant(n) && n[0] >= 0n)
            return;
        this.possible(this.premises(p, minusOne(neg(n))), x, rule, true);
    }
    safe(p, x, n) {
        this.require(p, x, combine(n, [L]), 'Int lower bound');
        this.require(p, x, sub([L], n), 'Int upper bound');
        return n;
    }
    quotients = new Map();
    divide(p, x, l, r, remainder = false) {
        if (constant(l))
            return one(p, [remainder ? l[0] % r : l[0] / r]);
        // Truncation toward zero uniquely fixes the quotient given the sign
        // and strict magnitude bound on the remainder.
        const key = l.join() + '/' + r;
        const quotient = this.quotients.get(key) ?? this.variable(x, 'quotient');
        this.quotients.set(key, quotient);
        const rem = sub(l, quotient.map(z => z * r));
        return this.split(p, x, l).map(s => {
            const mag = s.v ? rem : neg(rem);
            return { p: this.premises(s.p, mag, minusOne(sub([r], mag))), v: remainder ? rem : quotient };
        });
    }
    products = new Map();
    // Enclose nonlinear terms with sign-independent interval arithmetic.
    // Bounds come only from single-variable facts. Reuse a fresh symbol for
    // an identical product so repeated occurrences remain correlated.
    interval(p, n) {
        let lower = n[0], upper = n[0];
        for (let i = 1; i < n.length; i++) {
            if (!n[i])
                continue;
            let lo = -L, hi = L;
            for (const r of p.facts) {
                if (!r[i] || !r.every((x, j) => !j || j === i || x === 0n))
                    continue;
                if (r[i] === 1n && -r[0] > lo)
                    lo = -r[0];
                if (r[i] === -1n && r[0] < hi)
                    hi = r[0];
            }
            lower += n[i] * (n[i] > 0n ? lo : hi);
            upper += n[i] * (n[i] > 0n ? hi : lo);
        }
        return [lower, upper];
    }
    multiply(p, x, l, r) {
        if (constant(l) || constant(r))
            return { p, v: this.safe(p, x, constant(l) ? r.map(z => z * l[0]) : l.map(z => z * r[0])) };
        if (this.readingPre)
            fail(x, 'Cannot use abstract products to witness a precondition');
        const bounds = this.interval(p, l).flatMap(a => this.interval(p, r).map(b => a * b));
        const lo = bounds.reduce((a, b) => a < b ? a : b), hi = bounds.reduce((a, b) => a > b ? a : b);
        if (lo < -L || hi > L)
            fail(x, 'Cannot prove multiplication fits Int. Bound both operands.', 'E_UNPROVED');
        const key = [l.join(), r.join()].sort().join('*');
        const value = this.products.get(key) ?? this.variable(x, 'product');
        this.products.set(key, value);
        const path = this.bounded(p, value, lo, hi);
        return { p: path, v: this.safe(path, x, value) };
    }
    split(p, x, n) {
        if (constant(n))
            return one(p, n[0] >= 0n);
        const out = [];
        for (const v of [true, false]) {
            const path = this.premises(p, v ? n : minusOne(neg(n)));
            if (this.possible(path, x, 'unreachable branch'))
                out.push({ p: path, v });
        }
        return out;
    }
    compare(p, x, a, b, op) {
        if (Array.isArray(a) && Array.isArray(b)) {
            const n = sub(a, b);
            if (op === '==' || op === '!=') {
                return this.split(p, x, n).flatMap(t => t.v ?
                    this.split(t.p, x, neg(n)).map(q => ({ p: q.p, v: q.v === (op === '==') })) : one(t.p, op === '!='));
            }
            return this.split(p, x, op === '<' ? minusOne(neg(n)) : op === '>' ? minusOne(n) : op === '<=' ? neg(n) : n);
        }
        if (op === '==' || op === '!=') {
            if (a !== b && ((a !== null && typeof a === 'object') || (b !== null && typeof b === 'object')))
                fail(x, 'Unsupported structural comparison');
            return one(p, (a === b) === (op === '=='));
        }
        return fail(x, 'Only integer ordering is modeled');
    }
    check(p, x, v, rule) {
        this.proof.obligations++;
        if (v !== true)
            this.possible(p, x, rule, true);
    }
    args(p, xs) {
        let values = [{ p, args: [] }];
        for (const x of xs)
            values = values.flatMap(t => this.expr(t.p, x).map(q => ({ p: q.p, args: [...t.args, q.v] })));
        return values;
    }
    bounds(p, x, i, length) {
        this.require(p, x, i, 'index >= 0');
        this.require(p, x, minusOne(sub(length, i)), 'index < length');
    }
    // A read is stable for an unchanged list at the same symbolic index.
    // Updates create a distinct list. Unknown aliases lose information.
    reads = new WeakMap();
    read(p, x, a, i) {
        this.bounds(p, x, i, a.length);
        if (a.fill)
            return one(p, a.fill);
        if (a.start)
            return one(p, this.safe(p, x, combine(a.start, i)));
        if (a.items)
            return a.items.flatMap((v, j) => {
                const n = sub(i, [BigInt(j)]);
                const q = this.premises(p, n, neg(n));
                return this.possible(q, x, 'unreachable index') ? one(q, v) : [];
            });
        if (a.update && sub(i, a.update.index).every(n => n === 0n))
            return one(p, a.update.value);
        if (this.readingPre)
            fail(x, 'Use list lengths in preconditions');
        const known = this.reads.get(a) ?? new Map();
        const value = known.get(i.join()) ?? this.variable(x, 'element');
        known.set(i.join(), value);
        this.reads.set(a, known);
        return one(this.bounded(p, value), value);
    }
    expr(p, x) {
        this.tick(x);
        const type = this.build.expressionTypes.get(x);
        if (!type || !supported.has(type))
            fail(x, 'Unmodeled expression type ' + type);
        switch (x.kind) {
            case 'lit': return one(p, typeof x.value === 'number' ? [BigInt(x.value)] : x.value);
            case 'id':
                if (p.env.has(x.name))
                    return one(p, p.env.get(x.name));
                break;
            case 'list': return this.args(p, x.items).map(t => ({ p: t.p, v: { length: [BigInt(t.args.length)], items: t.args.map(row) } }));
            case 'member':
                if (x.field === 'length')
                    return this.expr(p, x.obj).flatMap(t => this.length(t.p, x, t.v));
                break;
            case 'index':
                return this.args(p, [x.obj, x.index]).flatMap(t => {
                    const [a, b] = t.args, i = row(b);
                    if (typeof a === 'string' || a && typeof a === 'object' && !Array.isArray(a) && a.text) {
                        const len = typeof a === 'string' ? [BigInt(a.length)] : a.length;
                        this.bounds(t.p, x, i, len);
                        if (typeof a === 'string' && constant(i))
                            return one(t.p, a[Number(i[0])]);
                        return one(t.p, { text: true, length: [1n] });
                    }
                    return this.read(t.p, x, list(a), i);
                });
            case 'unary':
                if (x.op === '!' || x.op === '-')
                    return this.expr(p, x.arg).map(t => ({ p: t.p, v: x.op === '!' ? !t.v : neg(row(t.v)) }));
                break;
            case 'binary': return this.expr(p, x.left).flatMap(t => {
                const a = t.v, op = x.op;
                if (op === '&&' && a === false)
                    return one(t.p, false);
                if (op === '||' && a === true || op === '=>' && a === false)
                    return one(t.p, true);
                return this.expr(t.p, x.right).flatMap(u => {
                    const b = u.v, q = u.p;
                    if (['&&', '||', '=>'].includes(op))
                        return one(q, b);
                    if (['<', '<=', '>', '>=', '==', '!='].includes(op))
                        return this.compare(q, x, a, b, op);
                    if (type === 'Str' && op === '+') {
                        if (typeof a === 'string' && typeof b === 'string' && a.length + b.length <= 1000000)
                            return one(q, a + b);
                        const len = (v) => row(this.length(q, x, v)[0].v);
                        const length = combine(len(a), len(b));
                        this.require(q, x, sub([L], length), 'string length');
                        return one(q, { text: true, length });
                    }
                    const l = row(a), r = row(b);
                    if (op === '/' || op === '%') {
                        this.require(q, x, minusOne(r), 'positive constant divisor');
                        if (!constant(r))
                            fail(x, 'Only constant divisors are supported');
                        return this.divide(q, x, l, r[0], op === '%');
                    }
                    if (op === '*')
                        return [this.multiply(q, x, l, r)];
                    if (op !== '+' && op !== '-')
                        fail(x, 'Unknown binary operator');
                    const n = op === '+' ? combine(l, r) : sub(l, r);
                    return one(q, this.safe(q, x, n));
                });
            });
            case 'call': {
                if (x.callee.kind !== 'id' || p.env.has(x.callee.name))
                    break;
                const n = x.callee.name;
                const fn = this.build.decls.find((d) => d.kind === 'fn' && d.name === n);
                const opt = x.args[0];
                if (!fn && n === 'unwrapOr' && opt?.kind === 'call' && opt.callee.kind === 'id' && opt.callee.name === 'parseIntOpt' &&
                    !p.env.has('parseIntOpt') && !this.build.decls.some(d => d.kind === 'fn' && d.name === 'parseIntOpt')) {
                    // A total conversion with an explicit fallback. At an unknown
                    // boundary consider EVERY safe integer, even malformed input.
                    return this.args(p, [opt.args[0], x.args[1]]).flatMap(t => {
                        const [s, fallback] = t.args;
                        if (typeof s === 'string' && /^[+-]?[0-9]+$/.test(s)) {
                            const v = Number(s);
                            return one(t.p, Number.isSafeInteger(v) ? [BigInt(v)] : fallback);
                        }
                        if (this.readingPre)
                            fail(x, 'Unknown text cannot witness a precondition');
                        const value = this.variable(x, 'parsed');
                        return one(this.bounded(t.p, value), value);
                    });
                }
                return this.args(p, x.args).flatMap(({ p: q, args }) => {
                    if (fn)
                        return this.invoke(fn, q, args, false);
                    const [a, b] = args;
                    switch (n) {
                        case 'assert':
                            this.check(q, x, a, 'assertion');
                            return one(q, null);
                        case 'assertEq': return this.compare(q, x, a, b, '==').flatMap(t => {
                            this.check(t.p, x, t.v, 'assertEq');
                            return one(t.p, null);
                        });
                        case 'print': return one(q, null);
                        case 'len': return this.length(q, x, a);
                        case 'fill': {
                            const length = row(a);
                            this.require(q, x, length, 'nonnegative allocation');
                            this.require(q, x, sub([10000000n], length), 'allocation limit');
                            return one(q, { length, fill: row(b) });
                        }
                        case 'range': {
                            const length = sub(row(b), row(a));
                            this.require(q, x, sub([10000000n], length), 'range length <= 10000000');
                            return this.split(q, x, length).map(t => ({ p: t.p, v: { length: t.v ? length : [0n], start: row(a) } }));
                        }
                        case 'push':
                        case 'concat': {
                            const seq = list(a), length = combine(seq.length, n === 'push' ? [1n] : list(b).length);
                            this.require(q, x, sub([4294967295n], length), 'maximum list length');
                            if (n === 'push')
                                return one(q, { length, update: { index: seq.length, value: row(b) } });
                            return one(q, { length });
                        }
                        case 'sortInts':
                        case 'reverse': return one(q, { length: list(a).length });
                        case 'argmin':
                        case 'argmax': {
                            if (this.readingPre)
                                fail(x, 'Use list lengths in preconditions');
                            const length = list(a).length;
                            return this.split(q, x, minusOne(length)).flatMap(t => {
                                if (!t.v)
                                    return one(t.p, [-1n]);
                                const i = this.variable(x, n);
                                return one(this.premises(t.p, i, minusOne(sub(length, i))), i);
                            });
                        }
                        case 'nth': {
                            if (this.readingPre)
                                fail(x, 'Use list lengths in preconditions');
                            this.bounds(q, x, row(b), list(a).length);
                            const value = this.variable(x, 'nth');
                            return one(this.bounded(q, value), value);
                        }
                        case 'str': {
                            if (typeof a === 'string' || typeof a === 'boolean')
                                return one(q, String(a));
                            if (Array.isArray(a)) {
                                if (constant(a))
                                    return one(q, String(a[0]));
                                if (this.readingPre)
                                    fail(x, 'Abstract text cannot witness a precondition');
                                const length = this.variable(x, 'digits');
                                return one(this.bounded(q, length, 1n, 17n), { length, text: true });
                            }
                            return fail(x, 'Only integer, boolean and text rendering are supported');
                        }
                        case 'abs': return this.split(q, x, row(a)).map(t => ({ p: t.p, v: t.v ? a : neg(row(a)) }));
                        case 'min':
                        case 'max': return this.split(q, x, sub(row(a), row(b))).map(t => ({ p: t.p, v: t.v === (n === 'max') ? a : b }));
                        default: return fail(x, 'No proof rule for ' + n);
                    }
                });
            }
        }
        return fail(x, 'No proof rule for ' + x.kind);
    }
    length(p, x, v) {
        if (typeof v === 'string')
            return one(p, [BigInt(v.length)]);
        if (v && typeof v === 'object' && !Array.isArray(v))
            return one(p, v.length);
        return fail(x, 'Expected a list or text');
    }
    loop(p, s) {
        if (s.iter.kind === 'list') {
            if (p.env.has(s.name))
                fail(s, 'Use a distinct loop variable');
            this.proof.loops++;
            return this.expr(p, s.iter).flatMap(t => {
                let paths = [t.p];
                for (const item of list(t.v).items) {
                    paths = paths.flatMap(q => q.exit !== undefined ? [q] :
                        this.block([bind(q, s.name, item)], s.body, false).map(out => ({
                            ...out, env: new Map([...q.env.keys()].map(k => [k, out.env.get(k)]))
                        })));
                }
                return paths;
            });
        }
        const plan = strideLoop(s);
        if (!plan || p.env.has('range') || this.build.decls.some(d => d.kind === 'fn' && d.name === 'range'))
            fail(s, 'Use a single constant-stride accumulator or a while loop with an invariant');
        this.proof.loops++;
        return this.args(p, [plan.lo, plan.hi]).flatMap(t => {
            const n = sub(row(t.args[1]), row(t.args[0]));
            this.require(t.p, s, sub([10000000n], n), 'range length <= 10000000');
            const start = row(p.env.get(plan.name));
            return this.split(t.p, s, n).flatMap(({ p: q, v }) => {
                if (!v)
                    return [q];
                // For 0..n the prefix at k is k*(k-1)/2. Its first difference
                // is k, nonnegative throughout the range, so endpoints suffice.
                const factor = plan.series ? minusOne(n) : plan.factor.kind === 'id' ?
                    row(p.env.get(plan.factor.name)) : [BigInt(plan.factor.value)];
                const product = this.multiply(q, s, n, factor);
                const changes = plan.series ? this.divide(product.p, s, row(product.v), 2n) : [product];
                return changes.map(({ p: after, v: change }) => {
                    const end = this.safe(after, s, combine(start, row(change), 1n, plan.op === '+' ? 1n : -1n));
                    return bind(after, plan.name, end);
                });
            });
        });
    }
    induct(p, s) {
        const inv = s.invariants, rank = s.decreases;
        if (!inv?.length || !rank)
            fail(s, 'while requires invariant and decreases clauses');
        if (this.readingPre)
            fail(s, 'An abstract loop cannot provide a concrete precondition witness');
        this.proof.loops++;
        const assume = (start, rule) => {
            let paths = [start];
            for (const x of inv)
                paths = paths.flatMap(q => this.expr(q, x).flatMap(t => {
                    if (rule)
                        this.check(t.p, x, t.v, rule);
                    return t.v ? [t.p] : [];
                }));
            return paths;
        };
        assume(p, 'invariant on entry');
        // Replace every outer binding modified on any path by a fresh value.
        // Facts about earlier versions, including the original parameters,
        // stay valid. No facts about the new values survive except their type.
        const writes = new Set();
        const collect = (body) => {
            for (const st of body) {
                if (st.kind === 'assign') {
                    const dst = st.target.kind === 'index' ? st.target.obj : st.target;
                    if (dst.kind === 'id' && p.env.has(dst.name))
                        writes.add(dst.name);
                }
                if (st.kind === 'if') {
                    collect(st.then);
                    collect(st.else);
                }
                if (st.kind === 'for' || st.kind === 'while')
                    collect(st.body);
            }
        };
        collect(s.body);
        let arbitrary = p;
        for (const name of writes) {
            if (!Array.isArray(p.env.get(name)))
                fail(s, 'Loop-carried bindings must be integers');
            const value = this.variable(s, name + '@loop');
            arbitrary = bind(this.bounded(arbitrary, value), name, value);
        }
        const exits = [];
        for (const h of assume(arbitrary))
            for (const cond of this.expr(h, s.cond)) {
                if (!cond.v) {
                    exits.push(cond.p);
                    continue;
                }
                for (const before of this.expr(cond.p, rank)) {
                    this.require(before.p, rank, row(before.v), 'nonnegative loop measure');
                    for (const q of this.block([before.p], s.body, false)) {
                        if (q.exit !== undefined)
                            fail(s, 'Return inside an inductive loop is unsupported');
                        for (const end of assume(q, 'invariant after one iteration'))
                            for (const after of this.expr(end, rank))
                                this.require(after.p, rank, minusOne(sub(row(before.v), row(after.v))), 'strictly decreasing loop measure');
                    }
                }
            }
        return exits;
    }
    block(paths, body, tail) {
        for (const [i, s] of body.entries()) {
            const last = tail && i === body.length - 1;
            paths = paths.flatMap(p => {
                if (p.exit !== undefined)
                    return [p];
                this.tick(s);
                switch (s.kind) {
                    case 'let':
                        if (p.env.has(s.name) || s.type && !supported.has(s.type))
                            fail(s, 'Use distinct supported local bindings');
                        return this.expr(p, s.value).map(t => bind(t.p, s.name, t.v));
                    case 'assign': {
                        const target = s.target;
                        if (target.kind === 'index' && target.obj.kind === 'id') {
                            const name = target.obj.name, seq = list(p.env.get(name));
                            return this.args(p, [target.index, s.value]).map(t => {
                                const index = row(t.args[0]);
                                this.bounds(t.p, target, index, seq.length);
                                return bind(t.p, name, { length: seq.length, update: { index, value: row(t.args[1]) } });
                            });
                        }
                        if (target.kind !== 'id')
                            fail(s, 'Unsupported assignment target');
                        return this.expr(p, s.value).map(t => bind(t.p, target.name, t.v));
                    }
                    case 'expr': return this.expr(p, s.expr).map(t => last ? { ...t.p, exit: t.v } : t.p);
                    case 'return': return s.value ? this.expr(p, s.value).map(t => ({ ...t.p, exit: t.v })) : [{ ...p, exit: null }];
                    case 'if': return this.expr(p, s.cond).flatMap(t => this.block([t.p], t.v ? s.then : s.else, last)
                        .map(q => ({ ...q, env: new Map([...p.env.keys()].map(k => [k, q.env.get(k)])) })));
                    case 'for': return this.loop(p, s);
                    case 'while': return this.induct(p, s);
                    default: return fail(s, 'No proof rule for ' + s.kind);
                }
            });
        }
        return paths;
    }
    invoke(d, p, args, root) {
        if (this.stack.has(d) || d.foreign || d.async || d.generics.length || d.effects.some(e => e !== 'io') ||
            ![d.ret, ...d.params.map(a => a.type)].every(t => supported.has(t)))
            fail(d, 'Expected a nonrecursive, synchronous function over supported types');
        this.stack.add(d);
        const env = new Map(d.params.map((a, i) => [a.name, args[i]]));
        let inputs = [{ env, facts: p.facts }];
        for (const req of d.requires) {
            this.readingPre++;
            inputs = inputs.flatMap(q => this.expr(q, req).flatMap(t => {
                if (!root)
                    this.check(t.p, req, t.v, 'precondition of ' + d.name);
                return t.v ? [t.p] : [];
            }));
            this.readingPre--;
        }
        const result = [];
        for (const input of inputs) {
            if (root && d.requires.length && !this.inhabited) {
                const r = decide(input.facts);
                if (r.kind === 'point') {
                    this.inhabited = true;
                    this.proof.steps.push({ line: d.line, rule: 'precondition witness', cert: r.cert });
                }
            }
            const outputs = this.block([input], d.body, d.ret !== 'Unit');
            for (const out of outputs) {
                if (out.exit === undefined && d.ret !== 'Unit')
                    fail(d, 'Missing result on a proof path');
                const v = out.exit ?? null;
                let posts = [bind({ env, facts: out.facts }, 'result', v)];
                for (const post of d.ensures) {
                    posts = posts.flatMap(q => this.expr(q, post).map(t => {
                        this.check(t.p, post, t.v, 'postcondition of ' + d.name);
                        return t.p;
                    }));
                }
                result.push({ p: { env: p.env, facts: out.facts }, v });
            }
        }
        this.stack.delete(d);
        return result;
    }
    readingPre = 0;
    inhabited = false;
    run() {
        const d = this.root;
        const initial = { facts: [], env: new Map() };
        if (d.kind === 'test')
            this.block([initial], d.body, false);
        else {
            let inputs = [initial];
            for (const a of d.params) {
                if (a.type === 'Bool') {
                    if (inputs.length >= 256)
                        fail(d, 'Boolean path budget exceeded', 'E_PROOF_LIMIT');
                    inputs = inputs.flatMap(p => [bind(p, a.name, false), bind(p, a.name, true)]);
                }
                else if (a.type === 'Int') {
                    const n = this.variable(d, a.name);
                    inputs = inputs.map(p => bind(this.bounded(p, n), a.name, n));
                }
                else if (a.type === 'List<Int>' || a.type === 'Str') {
                    const length = this.variable(d, a.name + '.length');
                    inputs = inputs.map(p => bind(this.bounded(p, length, 0n, 4294967295n), a.name, { length, text: a.type === 'Str' }));
                }
                else
                    fail(d, 'Unsupported input type ' + a.type);
            }
            for (const p of inputs)
                this.invoke(d, p, d.params.map(a => p.env.get(a.name)), true);
            if (d.requires.length && !this.inhabited)
                fail(d, 'No verified precondition witness for ' + d.name, 'E_UNPROVED');
        }
        return this.proof;
    }
}
export function certify(build) {
    return build.decls.flatMap(d => d.kind === 'fn' || d.kind === 'test' ? [new Search(build, d).run()] : []);
}
