import { span } from './index.js';
const limit = 9007199254740991;
const safe = (x) => '((-9007199254740991 : Int) ≤ ' + x + ' ∧ ' + x + ' ≤ 9007199254740991)';
const and = (xs) => xs.length ? '(' + xs.join(' ∧ ') + ')' : 'True';
const implies = (a, b) => a === 'True' ? b : '(' + a + ' → ' + b + ')';
const op = new Map(Object.entries({ '+': '+', '-': '-', '*': '*', '<': '<', '<=': '≤', '>': '>', '>=': '≥',
    '==': '=', '!=': '≠', '&&': '∧', '||': '∨', '=>': '→' }));
function reject(at, message) {
    throw Object.assign(Error(message), { diagnostic: { ...span(at), code: 'E_PROOF_FRAGMENT', message } });
}
class Translation {
    build;
    obligations = [];
    stack = new Set();
    literals = new Set([0, 1, -1, limit, -limit]);
    budget = 16000;
    remaining = 1000000;
    constructor(build) {
        this.build = build;
    }
    check(guard, claim) {
        this.remaining -= guard.length + claim.length;
        if (this.remaining < 0)
            reject([...this.stack][0], 'Proof expansion limit exceeded');
        this.obligations.push(implies(guard, claim));
    }
    expr(x, env, guard) {
        if (--this.budget < 0 || guard.length > 32000)
            reject(x, 'Proof expansion limit exceeded');
        const t = this.build.expressionTypes.get(x);
        if (t !== 'Int' && t !== 'Bool')
            reject(x, 'Proofs require Int and Bool expressions');
        const visit = (e, g = guard) => this.expr(e, env, g);
        switch (x.kind) {
            case 'lit':
                if (typeof x.value === 'number' && Number.isSafeInteger(x.value)) {
                    this.literals.add(x.value);
                    return '(' + x.value + ' : Int)';
                }
                if (typeof x.value === 'boolean')
                    return x.value ? 'True' : 'False';
                break;
            case 'id':
                if (env.has(x.name))
                    return env.get(x.name);
                break;
            case 'unary':
                if (x.op === '-' || x.op === '!')
                    return '(' + (x.op === '!' ? '¬ ' : '-') + visit(x.arg) + ')';
                break;
            case 'binary': {
                const symbol = op.get(x.op);
                if (!symbol)
                    reject(x, 'Unsupported proof operator ' + x.op);
                const a = visit(x.left);
                const b = visit(x.right, ['&&', '=>', '||'].includes(x.op) ?
                    and([guard, x.op === '||' ? '(¬ ' + a + ')' : a]) : guard);
                if (a.length + b.length > 32000)
                    reject(x, 'Proof expression too large');
                const bool = this.build.expressionTypes.get(x.left) === 'Bool';
                const term = bool && ['==', '!='].includes(x.op) ?
                    '(' + (x.op === '!=' ? '¬ ' : '') + '(' + a + ' ↔ ' + b + '))' : '(' + a + ' ' + symbol + ' ' + b + ')';
                if (t === 'Int')
                    this.check(guard, safe(term));
                return term;
            }
            case 'call': {
                if (x.callee.kind !== 'id' || env.has(x.callee.name))
                    break;
                const n = x.callee.name;
                const args = x.args.map(a => visit(a));
                const fn = this.build.decls.find((d) => d.kind === 'fn' && d.name === n);
                if (fn)
                    return this.invoke(fn, args, guard, false).term;
                const [a, b] = args;
                if (n === 'abs')
                    return '(if ' + a + ' < 0 then -' + a + ' else ' + a + ')';
                if (n === 'min' || n === 'max')
                    return '(if ' + a + (n === 'min' ? ' ≤ ' : ' ≥ ') + b + ' then ' + a + ' else ' + b + ')';
            }
        }
        return reject(x, 'Unsupported proof expression ' + x.kind);
    }
    // Continue both arms with the original suffix and the updated outer
    // bindings. Reject local shadowing to keep scope restoration explicit.
    block(body, env, guard, tail, done) {
        for (const [i, s] of body.entries()) {
            if (--this.budget < 0)
                reject(s, 'Proof expansion limit exceeded');
            const last = tail && i === body.length - 1;
            if (s.kind === 'if') {
                const cond = this.expr(s.cond, env, guard);
                const next = (scope, path) => this.block(body.slice(i + 1), new Map([...env.keys()].map(k => [k, scope.get(k)])), path, tail, done);
                const yes = this.block(s.then, new Map(env), and([guard, cond]), last, next);
                const no = this.block(s.else, new Map(env), and([guard, '(¬ ' + cond + ')']), last, next);
                if (yes.length + no.length > 64000)
                    reject(s, 'Proof branch expansion too large');
                return '(if ' + cond + ' then ' + yes + ' else ' + no + ')';
            }
            if (s.kind === 'let') {
                if (env.has(s.name))
                    reject(s, 'Use distinct names in verified code');
                env.set(s.name, this.expr(s.value, env, guard));
            }
            else if (s.kind === 'assign' && s.target.kind === 'id') {
                env.set(s.target.name, this.expr(s.value, env, guard));
            }
            else if (s.kind === 'return' && s.value)
                return this.expr(s.value, env, guard);
            else if (s.kind === 'expr') {
                const term = this.expr(s.expr, env, guard);
                if (last)
                    return term;
            }
            else
                reject(s, 'Unsupported proof statement ' + s.kind);
        }
        return done(env, guard);
    }
    invoke(d, args, guard, root) {
        if (this.stack.has(d) || d.foreign || d.async || d.generics.length || d.effects.length ||
            ![d.ret, ...d.params.map(p => p.type)].every(t => t === 'Int' || t === 'Bool'))
            reject(d, 'Expected a pure, synchronous, nonrecursive scalar function');
        this.stack.add(d);
        const env = new Map(d.params.map((p, i) => [p.name, args[i]]));
        const requires = [];
        for (const req of d.requires) {
            const claim = this.expr(req, env, guard);
            if (!root)
                this.check(guard, claim);
            requires.push(claim);
            guard = and([guard, claim]);
        }
        const term = this.block(d.body, new Map(env), guard, true, () => reject(d, 'Proof path lacks a return'));
        env.set('result', root ? '(g_' + d.name + ' ' + args.join(' ') + ')' : term);
        for (const post of d.ensures)
            this.check(guard, this.expr(post, env, guard));
        this.stack.delete(d);
        return { term, requires };
    }
}
export function contracts(build) {
    return build.decls.filter((d) => d.kind === 'fn' && d.ensures.length > 0);
}
export function leanModule(build, base) {
    const targets = contracts(build);
    if (!targets.length)
        throw Object.assign(Error(), { diagnostic: { code: 'E_NO_CONTRACT', message: 'Add an ensures clause to prove a contract' } });
    const lines = ['import Std.Tactic', 'set_option autoImplicit false', 'open Classical', '-- Genesis project SHA-256 ' + base];
    const proofs = [];
    for (const d of targets) {
        const tx = new Translation(build);
        const name = d.name, args = d.params.map((_, i) => 'p' + i);
        const params = d.params.map((p, i) => '(' + args[i] + ' : ' + (p.type === 'Int' ? 'Int' : 'Prop') + ')').join(' ');
        const bounds = d.params.flatMap((p, i) => p.type === 'Int' ? [safe(args[i])] : []);
        const { term, requires } = tx.invoke(d, args, 'True', true);
        lines.push('', 'noncomputable def g_' + name + ' ' + params + ' : ' + (d.ret === 'Int' ? 'Int' : 'Prop') + ' :=', '  ' + term);
        if (requires.length) {
            // A concrete Lean-checked witness prevents proofs under contradictory
            // assumptions. Search is incomplete and failure is never a success.
            const choices = [...new Set([...tx.literals].flatMap(x => [x, -x, x + 1, x - 1]).filter(Number.isSafeInteger))];
            const rows = [];
            const add = (xs) => rows.push(d.params.map((p, i) => p.type === 'Int' ? '(' + xs[i] + ')' : xs[i] ? 'True' : 'False'));
            for (const x of choices.slice(0, 32))
                add(args.map(() => x));
            for (let k = 0; k < 24; k++)
                add(args.map((_, i) => choices[Math.floor(k / 3 ** i) % 3]));
            const statement = and([...bounds, ...requires]);
            lines.push('theorem feasible_' + name + ' : ' + (args.length ? '∃ ' + params + ', ' : '') + statement + ' := by');
            if (!args.length)
                lines.push('  decide');
            else
                lines.push('  first', ...[...new Set(rows.map(r => r.join(', ')))].map(r => '  | exact ⟨' + r + ', by decide⟩'));
            lines.push('#print axioms feasible_' + name);
        }
        lines.push('theorem valid_' + name + ' ' + params + ' :', '    ' + implies(and(bounds), and(tx.obligations)) + ' := by', '  try unfold g_' + name, "  repeat' first | omega | split | grind", '#print axioms valid_' + name);
        proofs.push({ name, postconditions: d.ensures.length, obligations: tx.obligations.length, feasibility: requires.length > 0 });
    }
    return { source: lines.join('\n') + '\n', proofs };
}
