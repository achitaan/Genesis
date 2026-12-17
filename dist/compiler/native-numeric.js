function someNode(tree, f) {
    if (!tree || typeof tree !== 'object')
        return false;
    return f(tree) || Object.values(tree).some(x => someNode(x, f));
}
function id(x, n) { return x.kind === 'id' && x.name === n; }
function nonnegative(x) {
    return x.kind === 'lit' && !x.float && typeof x.value === 'number' && Number.isSafeInteger(x.value) && x.value >= 0;
}
// Only consume a list defined in this block. Parameters and values captured
// by an enclosing loop may be needed again even without another lexical use.
export function canMove(xs, body, pos) {
    const before = body.slice(0, pos);
    return before.some(s => s.kind === 'let' && s.name === xs.name) &&
        !someNode(before, x => x.kind === 'lambda') &&
        !someNode(body.slice(pos + 1), x => x.kind === 'id' && x.name === xs.name);
}
function induction(s, type) {
    const c = s.cond, last = s.body.at(-1);
    if (c.kind !== 'binary' || !['<', '<='].includes(c.op) || c.left.kind !== 'id' ||
        type(c.left) !== 'Int' || type(c.right) !== 'Int' ||
        !(c.right.kind === 'id' || nonnegative(c.right)) || id(c.right, c.left.name))
        return;
    const i = c.left.name;
    if (last?.kind !== 'assign' || !id(last.target, i) || last.value.kind !== 'binary' ||
        last.value.op !== '+' || !id(last.value.left, i) || !nonnegative(last.value.right) || last.value.right.value !== 1)
        return;
    return { i, limit: c.right, inclusive: c.op === '<=', step: last.value };
}
export function fill(s, type, env, emit) {
    const info = induction(s, type), first = s.body[0];
    if (!info || s.body.length !== 2 || first.kind !== 'assign' || first.target.kind !== 'id')
        return;
    const { i, limit, inclusive } = info;
    const x = first.value, xs = first.target.name;
    if (x.kind !== 'call' || !id(x.callee, 'push') || x.args.length !== 2 || !id(x.args[0], xs) ||
        x.args[1].kind !== 'lit' || !['List<Int>', 'List<Bool>'].includes(type(x.args[0])))
        return;
    const array = env.get(xs), cursor = env.get(i);
    // Both endpoints are safe integers. The difference fits i64. Preserve
    // old elements on entry, no-op on an empty interval, and leave i visible.
    return `{let end=checked_if_active(${cursor},${emit(limit)},${inclusive});` +
        `if end>${cursor}{let n=(${array}.len() as i64)+(end-${cursor});${array}.resize(usize::try_from(n).expect("E_BOUNDS"),${emit(x.args[1])});${cursor}=end;}}`;
}
const max = 67108863; // (2^26 - 1)^2 < half of the safe integer range.
// A conditional sum over flags can be expressed as a branchless reduction.
// Check all preconditions once. The caller emits the original checked loop
// for out-of-range values, invalid indices or unsupported forms.
export function reduction(s, type, env, emit) {
    const info = induction(s, type), test = s.body[0];
    if (!info || s.body.length !== 2 || test.kind !== 'if' || test.else.length || !test.then.length)
        return;
    const { i, limit, inclusive } = info;
    const invert = test.cond.kind === 'unary' && test.cond.op === '!';
    const flag = invert && test.cond.kind === 'unary' ? test.cond.arg : test.cond;
    if (flag.kind !== 'index' || flag.obj.kind !== 'id' || type(flag.obj) !== 'List<Bool>' || !id(flag.index, i))
        return;
    const cursor = env.get(i), xs = env.get(flag.obj.name);
    const terms = [], guards = [], seen = new Set();
    for (const stmt of test.then) {
        if (stmt.kind !== 'assign' || stmt.target.kind !== 'id')
            return;
        const n = stmt.target.name, acc = env.get(n), x = stmt.value;
        if (seen.has(n) || n === i || id(limit, n) || x.kind !== 'binary' || x.op !== '+' ||
            !id(x.left, n) || type(x) !== 'Int')
            return;
        seen.add(n);
        if (!id(x.right, i) && !(nonnegative(x.right) && x.right.value <= max))
            return;
        guards.push(`(${acc}).unsigned_abs() <= (LIMIT as u64 / 2)`);
        terms.push(`${acc} += take * ${id(x.right, i) ? 'idx' : emit(x.right)};`);
    }
    const end = `(${emit(limit)} + ${inclusive ? 1 : 0}i64)`;
    return {
        guard: `${cursor} >= 0 && ${cursor} < ${end} && ${end} <= ${max} && ${end} <= (${xs}).len() as i64 && ${guards.join(' && ')}`,
        fast: `let end=${end};for (k,&flag) in (${xs})[${cursor} as usize..end as usize].iter().enumerate(){let idx=${cursor}+k as i64;let take=(${invert ? '!' : ''}flag) as i64;${terms.join('')}}${cursor}=end;`
    };
}
// Version straight-line loops containing an induction-variable product.
// Every leaf of a specialized subtree is constant, invariant or the loop
// counter. Prove bounds using BigInt so the proof cannot itself round.
export function arithmetic(s, type, env, builtinMin) {
    const info = induction(s, type);
    if (!info || info.inclusive || !s.body.every(st => st.kind === 'assign') ||
        someNode(s.body, x => x.kind === 'lambda' || x.kind === 'match'))
        return;
    const { i, limit, step } = info;
    const writes = new Set();
    for (const st of s.body.slice(0, -1)) {
        if (st.kind === 'assign' && st.target.kind === 'id')
            writes.add(st.target.name);
    }
    if (writes.has(i) || limit.kind === 'id' && writes.has(limit.name))
        return;
    const guards = new Set([i]);
    if (limit.kind === 'id')
        guards.add(limit.name);
    else if (limit.value > max)
        return;
    const proven = new Set(), narrow = new Set();
    const extra = new Set();
    // An upper bound for a nonnegative monotone expression in the induction
    // variable. Use only on already-proven addition and multiplication trees.
    function endpoint(x) {
        if (nonnegative(x))
            return x.value + 'i64';
        if (x.kind === 'id')
            return x.name === i ?
                (limit.kind === 'id' ? env.get(limit.name) : limit.value + 'i64') : env.get(x.name);
        if (x.kind !== 'binary' || !proven.has(x) || !['+', '*'].includes(x.op))
            return;
        const a = endpoint(x.left), b = endpoint(x.right);
        if (a && b)
            return `(${a}${x.op}${b})`;
    }
    let product = false;
    const bound = (x) => {
        if (type(x) !== 'Int')
            return;
        if (nonnegative(x))
            return BigInt(x.value);
        if (x.kind === 'id' && env.has(x.name) && !writes.has(x.name)) {
            guards.add(x.name);
            return BigInt(max);
        }
        if (x.kind === 'binary' && x.op === '%' && nonnegative(x.right) && x.right.value > 0) {
            const upper = bound(x.left);
            if (upper === undefined)
                return;
            const end = endpoint(x.left);
            if (end && x.right.value <= 4294967295) {
                if (upper > 4294967295n)
                    extra.add(`${end}<=4294967295i64`);
                narrow.add(x);
            }
            proven.add(x);
            return BigInt(x.right.value - 1);
        }
        if (x.kind !== 'binary' || !['+', '*'].includes(x.op))
            return;
        const a = bound(x.left), b = bound(x.right);
        if (a === undefined || b === undefined)
            return;
        const v = x.op === '+' ? a + b : a * b;
        if (v > BigInt(Number.MAX_SAFE_INTEGER))
            return;
        proven.add(x);
        if (x.op === '*' && someNode(x, y => y.kind === 'id' && y.name === i))
            product = true;
        return v;
    };
    someNode(s.body, x => {
        if (x.kind === 'binary')
            bound(x);
        return false;
    });
    if (!product)
        return;
    // A single update of the form x = min(x,y) + delta (or x += delta)
    // grows by at most delta per iteration. Every intermediate sum is bounded
    // by the final bound because all addends have been proved nonnegative.
    for (const st of s.body.slice(0, -1)) {
        if (st.kind !== 'assign' || st.target.kind !== 'id' || type(st.value) !== 'Int')
            continue;
        const name = st.target.name;
        if (s.body.filter(a => a.kind === 'assign' && id(a.target, name)).length !== 1)
            continue;
        const path = [];
        let base = st.value, delta = 0n;
        while (base.kind === 'binary' && base.op === '+') {
            const amount = bound(base.right);
            if (amount === undefined)
                break;
            delta += amount;
            path.push(base);
            base = base.left;
        }
        if (!path.length || !(id(base, name) || builtinMin && base.kind === 'call' && id(base.callee, 'min') &&
            base.args.length === 2 && id(base.args[0], name)))
            continue;
        const space = BigInt(Number.MAX_SAFE_INTEGER) - delta * BigInt(max);
        if (space < 0n)
            continue;
        extra.add(`${env.get(name)}<=${space}i64`);
        path.forEach(x => proven.add(x));
    }
    proven.add(step);
    // This order is important. Only evaluate the endpoint after checking every leaf.
    return { proven, narrow, guard: [...[...guards].map(n => `(${env.get(n)} as u64)<=${max}`), ...extra].join(' && ') };
}
// Preallocate before a counted append loop. Keep the original checked body,
// including all assignments and side effects. A bounded speculative reserve
// avoids requesting a massive allocation before an early failure.
export function reserve(s, type, env, emit) {
    const info = induction(s, type);
    if (!info || s.body.some(x => x.kind !== 'assign'))
        return '';
    const { i, limit, inclusive } = info;
    let target;
    for (const st of s.body.slice(0, -1)) {
        if (st.kind !== 'assign' || st.target.kind !== 'id')
            return '';
        const name = st.target.name, x = st.value;
        if (name === i || id(limit, name))
            return '';
        if (x.kind === 'call' && id(x.callee, 'push') && id(x.args[0], name) &&
            ['List<Int>', 'List<Bool>', 'List<Float>'].includes(type(x.args[0])))
            target = name;
    }
    if (!target)
        return '';
    return `{let count=${emit(limit)}-${env.get(i)}+${inclusive ? 1 : 0};if (1..=4194304).contains(&count){let _=${env.get(target)}.try_reserve(count as usize);}}`;
}
// A strided literal store can check its slice once and then walk it safely.
// No observable intermediate state exists, apart from the final cursor.
export function stores(s, type, env, emit) {
    const c = s.cond, [write, step] = s.body;
    if (s.body.length !== 2 || c.kind !== 'binary' || !['<', '<='].includes(c.op) ||
        c.left.kind !== 'id' || type(c.left) !== 'Int' || type(c.right) !== 'Int' ||
        !(c.right.kind === 'id' || nonnegative(c.right)) || id(c.right, c.left.name))
        return;
    const i = c.left.name;
    if (write.kind !== 'assign' || write.target.kind !== 'index' || write.target.obj.kind !== 'id' ||
        !id(write.target.index, i) || write.value.kind !== 'lit' ||
        !['List<Int>', 'List<Bool>'].includes(type(write.target.obj)) ||
        step.kind !== 'assign' || !id(step.target, i) || step.value.kind !== 'binary' ||
        step.value.op !== '+' || !id(step.value.left, i))
        return;
    const stride = step.value.right;
    if (!(nonnegative(stride) || stride.kind === 'id' && !id(stride, i)) || type(stride) !== 'Int')
        return;
    const end = `(${emit(c.right)} + ${c.op === '<=' ? 1 : 0}i64)`;
    const cursor = env.get(i), xs = env.get(write.target.obj.name), delta = emit(stride);
    // Both end and stride are capped, so the final increment also fits.
    return {
        guard: `${cursor} >= 0 && ${cursor} < ${end} && ${end} <= ${max} && ${end} <= (${xs}).len() as i64 && (1..=${max}).contains(&${delta})`,
        fast: `let end=${end};let step=${delta};for slot in (${xs})[${cursor} as usize..end as usize].iter_mut().step_by(step as usize){*slot=${emit(write.value)};}${cursor}+=((end-${cursor}+step-1)/step)*step;`
    };
}
