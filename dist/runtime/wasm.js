// The emitted ES module embeds this function after type erasure. No dependency
// on the compiler, filesystem, network or Node for the browser target.
export function instantiateWasm(base64, types, signatures) {
    const module = new WebAssembly.Module(Uint8Array.from(atob(base64), x => x.charCodeAt(0)));
    function fresh() {
        const exports = new WebAssembly.Instance(module).exports;
        exports.begin();
        return exports;
    }
    let instance = fresh();
    const schemas = new Map();
    function schema(t) {
        if (schemas.has(t))
            return schemas.get(t);
        const start = t.indexOf('<'), name = start < 0 ? t : t.slice(0, start);
        const args = [];
        let d = 0, i = start + 1;
        if (start >= 0)
            for (let j = i; j < t.length; j++) {
                if (!d && (t[j] === ',' || t[j] === '>')) {
                    args.push(t.slice(i, j));
                    i = j + 1;
                }
                if (t[j] === '<')
                    d++;
                if (t[j] === '>')
                    d--;
            }
        const named = Object.hasOwn(types, t) ? types[t] : undefined;
        const result = { name };
        schemas.set(t, result);
        if (name === 'List' || name === 'Dict')
            result.inner = schema(args[0]);
        if (named?.fields)
            result.fields = named.fields.map((f) => [f.name, schema(f.type)]);
        const variants = name === 'Option' ? [{ name: 'None' }, { name: 'Some', type: args[0] }] :
            name === 'Result' ? [{ name: 'Ok', type: args[0] }, { name: 'Err', type: args[1] }] : named?.variants;
        if (variants)
            result.variants = variants.map((v) => [v.name, v.type ? schema(v.type) : null]);
        return result;
    }
    function invoke(index, params, ret, args) {
        let bytes = new Uint8Array(256), view = new DataView(bytes.buffer), pos = 0;
        function reserve(n) {
            if (pos + n > 0xffffffff)
                throw RangeError('E_WASM_SIZE');
            if (pos + n > bytes.length) {
                const next = new Uint8Array(Math.max(pos + n, bytes.length * 2));
                next.set(bytes);
                bytes = next;
                view = new DataView(bytes.buffer);
            }
        }
        function count(n) { reserve(4); view.setUint32(pos, n, true); pos += 4; }
        function put(t, v) {
            switch (t.name) {
                case 'Unit':
                    if (v === undefined)
                        return;
                    break;
                case 'Bool':
                    if (typeof v === 'boolean') {
                        reserve(1);
                        bytes[pos++] = +v;
                        return;
                    }
                    break;
                case 'Float':
                case 'Int':
                    if (t.name === 'Int' ? !Number.isSafeInteger(v) : !Number.isFinite(v))
                        break;
                    reserve(8);
                    view.setFloat64(pos, v, true);
                    pos += 8;
                    return;
                case 'Bytes':
                    if (!(v instanceof Uint8Array))
                        break;
                    count(v.length);
                    reserve(v.length);
                    bytes.set(v, pos);
                    pos += v.length;
                    return;
                case 'Str':
                    if (typeof v !== 'string')
                        break;
                    count(v.length);
                    reserve(v.length * 2);
                    for (let i = 0; i < v.length; i++, pos += 2)
                        view.setUint16(pos, v.charCodeAt(i), true);
                    return;
                case 'List':
                    if (!Array.isArray(v))
                        break;
                    count(v.length);
                    for (let i = 0, n = v.length; i < n; i++)
                        put(t.inner, v[i]);
                    return;
                case 'Dict': {
                    if (!v || typeof v !== 'object' || Array.isArray(v))
                        break;
                    const keys = Object.keys(v);
                    count(keys.length);
                    for (const k of keys) {
                        put(schema('Str'), k);
                        put(t.inner, v[k]);
                    }
                    return;
                }
                default: {
                    if (!v || typeof v !== 'object')
                        break;
                    if (t.fields) {
                        for (const [k, f] of t.fields) {
                            if (!Object.hasOwn(v, k))
                                throw TypeError('E_WASM_FIELD ' + k);
                            put(f, v[k]);
                        }
                        return;
                    }
                    const tag = t.variants.findIndex(([key]) => key === v.tag);
                    if (tag < 0)
                        break;
                    count(tag);
                    const payload = t.variants[tag][1];
                    if (payload)
                        put(payload, v.value);
                    return;
                }
            }
            throw TypeError('E_WASM_TYPE ' + t.name);
        }
        function size() { const n = view.getUint32(pos, true); pos += 4; return n; }
        function get(t) {
            switch (t.name) {
                case 'Unit': return undefined;
                case 'Bool': return !!view.getUint8(pos++);
                case 'Float':
                case 'Int': {
                    const x = view.getFloat64(pos, true);
                    pos += 8;
                    return x;
                }
                case 'Bytes': {
                    const n = size();
                    const b = bytes.slice(pos, pos + n);
                    pos += n;
                    return b;
                }
                case 'Str': {
                    const n = size();
                    let s = '';
                    for (let i = 0; i < n; i++, pos += 2)
                        s += String.fromCharCode(view.getUint16(pos, true));
                    return s;
                }
                case 'List': return Array.from({ length: size() }, () => get(t.inner));
                case 'Dict': return Object.fromEntries(Array.from({ length: size() }, () => [get(schema('Str')), get(t.inner)]));
                default: {
                    if (t.fields)
                        return Object.fromEntries(t.fields.map(([k, f]) => [k, get(f)]));
                    const [tag, payload] = t.variants[size()];
                    return payload ? { tag, value: get(payload) } : { tag };
                }
            }
        }
        if (args.length !== params.length)
            throw TypeError('E_WASM_ARITY');
        for (let i = 0; i < args.length; i++)
            put(params[i], args[i]);
        // Finish walking the JS input before exposing any wasm memory, including
        // for callers that provide getters or proxies.
        const w = instance;
        try {
            const input = w.prepare(pos) >>> 0;
            new Uint8Array(w.memory.buffer, input, pos).set(bytes.subarray(0, pos));
            const ptr = w['call_' + index]() >>> 0, length = w.output_len() >>> 0;
            bytes = new Uint8Array(w.memory.buffer, ptr, length);
            view = new DataView(bytes.buffer, ptr, length);
            pos = 0;
            const result = get(ret);
            if (pos !== length)
                throw Error('E_WASM_LENGTH');
            return result;
        }
        catch (cause) {
            // A panic aborts a wasm call without unwinding Rust borrows. Never
            // resume that instance and never replay the call on a different target.
            instance = fresh();
            let error = '';
            try {
                const ptr = w.error_ptr() >>> 0, n = w.error_len() >>> 0;
                error = new TextDecoder().decode(new Uint8Array(w.memory.buffer, ptr, n));
            }
            catch { }
            throw Error('E_WASM_TRAP ' + (error || String(cause)), { cause });
        }
    }
    return signatures.map(({ params, ret }, i) => {
        const p = params.map(schema), r = schema(ret);
        return (...xs) => invoke(i, p, r, xs);
    });
}
