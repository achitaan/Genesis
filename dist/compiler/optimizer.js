const readers = new Set(['len', 'get', 'lookup', 'getOr', 'contains', 'keys', 'hasField']);
function builtin(e, scope) {
    return e.kind === 'id' && !scope.has(e.name) ? e.name : undefined;
}
function fresh(e, scope) {
    if (e.kind === 'list')
        return 'list';
    if (e.kind === 'call') {
        const name = builtin(e.callee, scope);
        if (name === 'freq' && e.args.length === 1)
            return 'dict';
        if (name === 'dict' && !e.args.length)
            return 'dict';
        if ((name === 'range' || name === 'fill') && e.args.length === 2)
            return 'list';
        if (name && ['buffer', 'bytes', 'utf8', 'readBytes', 'diff', 'prefix', 'runs', 'words', 'ints'].includes(name) && e.args.length === 1)
            return 'list';
    }
}
// A reference may be stored, passed to unknown code or captured by a closure.
// An escape in a loop also invalidates earlier writes on the back edge. Undo
// the tentative decisions for the entire outermost loop sharing this binding.
function escape(owner) {
    if (!owner || owner.escaped)
        return;
    owner.escaped = true;
    if (owner.loopStart !== undefined)
        owner.writes.length = owner.loopStart;
}
function visit(e, scope, capture = false) {
    const walk = (x) => visit(x, scope, capture);
    // The operation produces an element, length, key list, etc. and does not
    // expose the container. In a closure, even a read counts as a capture.
    const borrow = (x) => {
        if (x.kind !== 'id' || capture)
            walk(x);
    };
    switch (e.kind) {
        case 'id': return escape(scope.get(e.name));
        case 'lit': return;
        case 'list': return e.items.forEach(walk);
        case 'record': return e.fields.forEach(f => walk(f.value));
        case 'unary': return walk(e.arg);
        case 'binary':
            walk(e.left);
            return walk(e.right);
        case 'call': {
            const name = builtin(e.callee, scope);
            walk(e.callee);
            e.args.forEach((arg, i) => {
                if (i === 0 && name && readers.has(name))
                    borrow(arg);
                else
                    walk(arg);
            });
            return;
        }
        case 'member': return e.field === 'length' ? borrow(e.obj) : walk(e.obj);
        case 'index':
            borrow(e.obj);
            return walk(e.index);
        case 'lambda': {
            const local = new Map(scope);
            for (const p of e.params)
                local.set(p.name, null);
            return visit(e.body, local, true);
        }
        case 'match':
            walk(e.subject);
            for (const arm of e.arms) {
                const local = new Map(scope);
                if (arm.binding)
                    local.set(arm.binding, null);
                visit(arm.value, local, capture);
            }
            return;
        default: return e;
    }
}
function write(s, scope) {
    const { target, value } = s;
    if (target.kind === 'index' && target.obj.kind === 'id') {
        const owner = scope.get(target.obj.name);
        if (owner?.kind === 'list') {
            visit(target.index, scope);
            visit(value, scope);
            if (!owner.escaped)
                owner.writes.push(s);
            return;
        }
    }
    if (target.kind === 'id' && value.kind === 'call') {
        const owner = scope.get(target.name);
        const first = value.args[0];
        const op = builtin(value.callee, scope);
        if (owner && first?.kind === 'id' && first.name === target.name &&
            (owner.kind === 'list' ? op === 'push' && value.args.length === 2
                : op === 'put' && value.args.length === 3)) {
            // In particular, push(xs, xs) must keep the previous version.
            for (const arg of value.args.slice(1))
                visit(arg, scope);
            if (!owner.escaped)
                owner.writes.push(s);
            return;
        }
    }
    // Unknown rebinding may introduce an alias even when the RHS is fresh.
    visit(target, scope);
    visit(value, scope);
}
/** Called once per function/test. Supply parameters, global functions and
 * variant names so their calls cannot be confused with built-ins. */
export function optimizedAssignments(body, shadowed = []) {
    const owners = [];
    function block(stmts, scope) {
        for (const s of stmts) {
            switch (s.kind) {
                case 'let': {
                    visit(s.value, scope);
                    const kind = s.mutable && fresh(s.value, scope);
                    if (kind && (!s.type || s.type === 'Bytes' || s.type.startsWith(kind === 'list' ? 'List<' : 'Dict<'))) {
                        const owner = { kind, escaped: false, writes: [] };
                        owners.push(owner);
                        scope.set(s.name, owner);
                    }
                    else
                        scope.set(s.name, null);
                    break;
                }
                case 'assign':
                    write(s, scope);
                    break;
                case 'expr':
                    visit(s.expr, scope);
                    break;
                case 'return':
                    if (s.value)
                        visit(s.value, scope);
                    break;
                case 'if':
                    visit(s.cond, scope);
                    // An escape on either path closes the optimization window.
                    block(s.then, new Map(scope));
                    block(s.else, new Map(scope));
                    break;
                case 'while':
                case 'for': {
                    const pending = [];
                    for (const owner of scope.values()) {
                        if (owner && !owner.escaped && owner.loopStart === undefined) {
                            owner.loopStart = owner.writes.length;
                            pending.push(owner);
                        }
                    }
                    const local = new Map(scope);
                    if (s.kind === 'for') {
                        visit(s.iter, scope); // A live iterator retains the old list.
                        local.set(s.name, null);
                    }
                    else
                        visit(s.cond, scope);
                    block(s.body, local);
                    for (const owner of pending)
                        owner.loopStart = undefined;
                    break;
                }
                case 'break':
                case 'continue': break;
                default: s;
            }
        }
    }
    const scope = new Map();
    for (const name of shadowed)
        scope.set(name, null);
    block(body, scope);
    return new Set(owners.flatMap(owner => owner.writes));
}
