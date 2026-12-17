// This function is embedded only in modules declaring foreign functions.
// External modules are trusted dependencies and may themselves have effects.
export async function bindHost(module, member, source, output, params, result, wait, types) {
    let obj;
    if (module === 'global')
        obj = globalThis;
    else {
        const url = process.getBuiltinModule('node:url');
        const origin = source ? url.pathToFileURL(source).href : output;
        const spec = module.startsWith('.') ? new URL(module, origin).href :
            module.startsWith('node:') ? module :
                source ? url.pathToFileURL(process.getBuiltinModule('node:module').createRequire(origin).resolve(module)).href : module;
        obj = await import(spec);
    }
    const path = member.split('.');
    const key = path.pop();
    for (const part of path)
        obj = obj[part];
    const method = obj?.[key];
    if (typeof method !== 'function')
        throw Error('E_HOST_EXPORT ' + module + ' ' + member);
    function validate(t, x) {
        const parts = [];
        let b = t.indexOf('<'), i = b + 1, d = 0;
        if (b >= 0)
            for (let j = i; j < t.length; j++) {
                if (!d && (t[j] === ',' || t[j] === '>')) {
                    parts.push(t.slice(i, j));
                    i = j + 1;
                }
                if (t[j] === '<')
                    d++;
                if (t[j] === '>')
                    d--;
            }
        const kind = b === -1 ? t : t.slice(0, b);
        const named = Object.hasOwn(types, t) ? types[t] : null;
        const object = x !== null && typeof x === 'object' && !Array.isArray(x);
        const fail = () => { throw TypeError('E_HOST_TYPE ' + member + ' expected ' + t); };
        switch (kind) {
            case 'Any': return x;
            case 'Int':
                if (Number.isSafeInteger(x))
                    return x;
                break;
            case 'Float':
                if (Number.isFinite(x))
                    return x;
                break;
            case 'Bool':
                if (typeof x === 'boolean')
                    return x;
                break;
            case 'Bytes':
                if (x instanceof Uint8Array)
                    return new Uint8Array(x);
                break;
            case 'Str':
                if (typeof x === 'string')
                    return x;
                break;
            case 'Unit': return undefined;
            case 'Fn':
                if (typeof x === 'function')
                    return x;
                break;
            case 'List':
                if (Array.isArray(x))
                    return Array.from(x, item => validate(parts[0], item));
                break;
            case 'Dict':
                if (object)
                    return Object.fromEntries(Object.keys(x).map(k => [k, validate(parts[0], x[k])]));
                break;
            default: {
                if (!object)
                    break;
                if (named?.fields)
                    return Object.fromEntries(named.fields.map((f) => {
                        if (!Object.hasOwn(x, f.name))
                            fail();
                        return [f.name, validate(f.type, x[f.name])];
                    }));
                const tags = kind === 'Option' ? [{ name: 'None' }, { name: 'Some', type: parts[0] }] :
                    kind === 'Result' ? [{ name: 'Ok', type: parts[0] }, { name: 'Err', type: parts[1] }] : named?.variants;
                const tag = tags?.find((item) => item.name === x.tag);
                if (tag)
                    return tag.type ? { tag: x.tag, value: validate(tag.type, x.value) } : { tag: x.tag };
            }
        }
        return fail();
    }
    return (...args) => {
        if (args.length !== params.length)
            throw TypeError('E_HOST_ARITY ' + member);
        const out = method.apply(obj, args.map((x, i) => validate(params[i], x)));
        return wait ? Promise.resolve(out).then(x => validate(result, x)) : validate(result, out);
    };
}
