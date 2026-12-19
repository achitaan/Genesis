function pure(params, ret, ...generics) {
    return generics.length ? { params, ret, generics } : { params, ret };
}
function effect(name, params, ret = 'Unit') {
    return { params, ret, effects: [name] };
}
const signatures = {
    assert: pure(['Bool'], 'Unit'),
    assertEq: pure(['Any', 'Any'], 'Unit'),
    checkInts: pure(['Int', 'Int', 'Fn<Int,Bool>'], 'Unit'),
    checkLists: pure(['Int', 'Int', 'Fn<List<Int>,Bool>'], 'Unit'),
    str: pure(['Any'], 'Str'),
    int: pure(['Any'], 'Int'),
    float: pure(['Any'], 'Float'),
    parseIntOpt: pure(['Str'], 'Option<Int>'),
    min: pure(['T', 'T'], 'T', 'T'),
    max: pure(['T', 'T'], 'T', 'T'),
    abs: pure(['T'], 'T', 'T'),
    floor: pure(['Float'], 'Int'),
    ceil: pure(['Float'], 'Int'),
    round: pure(['Float'], 'Int'),
    sqrt: pure(['Float'], 'Float'),
    pow: pure(['Float', 'Float'], 'Float'),
    fill: pure(['Int', 'T'], 'List<T>', 'T'),
    buffer: pure(['Int'], 'Bytes'),
    bytes: pure(['List<Int>'], 'Bytes'),
    unpack: pure(['Bytes'], 'List<Int>'),
    utf8: pure(['Str'], 'Bytes'),
    fromUtf8: pure(['Bytes'], 'Result<Str,Str>'),
    hex: pure(['Bytes'], 'Str'),
    readBytes: effect('io', ['Str'], 'Bytes'),
    writeBytes: effect('io', ['Str', 'Bytes']),
    and32: pure(['Int', 'Int'], 'Int'),
    or32: pure(['Int', 'Int'], 'Int'),
    xor32: pure(['Int', 'Int'], 'Int'),
    shl32: pure(['Int', 'Int'], 'Int'),
    shr32: pure(['Int', 'Int'], 'Int'),
    add32: pure(['Int', 'Int'], 'Int'),
    mul32: pure(['Int', 'Int'], 'Int'),
    len: pure(['Any'], 'Int'),
    slice: pure(['T', 'Int', 'Int'], 'T', 'T'),
    contains: pure(['Any', 'Any'], 'Bool'),
    ints: pure(['Str'], 'List<Int>'),
    words: pure(['Str'], 'List<Str>'),
    pack: pure(['List<Int>'], 'Str'),
    diff: pure(['List<Int>'], 'List<Int>'),
    prefix: pure(['List<Int>'], 'List<Int>'),
    runs: pure(['List<Int>'], 'List<Int>'),
    argmin: pure(['List<Int>'], 'Int'),
    argmax: pure(['List<Int>'], 'Int'),
    nth: pure(['List<Int>', 'Int'], 'Int'),
    freq: pure(['List<Str>'], 'Dict<Int>'),
    split: pure(['Str', 'Str'], 'List<Str>'),
    join: pure(['List<Str>', 'Str'], 'Str'),
    trim: pure(['Str'], 'Str'),
    lower: pure(['Str'], 'Str'),
    upper: pure(['Str'], 'Str'),
    ascii: pure(['Str'], 'Int'),
    char: pure(['Int'], 'Str'),
    startsWith: pure(['Str', 'Str'], 'Bool'),
    endsWith: pure(['Str', 'Str'], 'Bool'),
    replace: pure(['Str', 'Str', 'Str'], 'Str'),
    indexOf: pure(['Str', 'Str'], 'Int'),
    repeat: pure(['Str', 'Int'], 'Str'),
    encodeUriComponent: pure(['Str'], 'Str'),
    range: pure(['Int', 'Int'], 'List<Int>'),
    push: pure(['List<T>', 'T'], 'List<T>', 'T'),
    concat: pure(['List<T>', 'List<T>'], 'List<T>', 'T'),
    get: pure(['List<T>', 'Int'], 'Option<T>', 'T'),
    reverse: pure(['List<T>'], 'List<T>', 'T'),
    sortInts: pure(['List<Int>'], 'List<Int>'),
    sortStrings: pure(['List<Str>'], 'List<Str>'),
    sortBy: pure(['List<T>', 'Fn<T,K>'], 'List<T>', 'T', 'K'),
    groupBy: pure(['List<T>', 'Fn<T,Str>'], 'Dict<List<T>>', 'T'),
    countBy: pure(['List<T>', 'Fn<T,Str>'], 'Dict<Int>', 'T'),
    sum: pure(['List<Int>'], 'Int'),
    uniqueStrings: pure(['List<Str>'], 'List<Str>'),
    any: pure(['List<T>', 'Fn<T,Bool>'], 'Bool', 'T'),
    every: pure(['List<T>', 'Fn<T,Bool>'], 'Bool', 'T'),
    find: pure(['List<T>', 'Fn<T,Bool>'], 'Option<T>', 'T'),
    flatMap: pure(['List<T>', 'Fn<T,List<U>>'], 'List<U>', 'T', 'U'),
    map: pure(['List<T>', 'Fn<T,U>'], 'List<U>', 'T', 'U'),
    filter: pure(['List<T>', 'Fn<T,Bool>'], 'List<T>', 'T'),
    fold: pure(['List<T>', 'U', 'Fn<U,T,U>'], 'U', 'T', 'U'),
    dict: pure([], 'Dict<Never>'),
    put: pure(['Dict<T>', 'Str', 'T'], 'Dict<T>', 'T'),
    lookup: pure(['Dict<T>', 'Str'], 'Option<T>', 'T'),
    getOr: pure(['Dict<T>', 'Str', 'T'], 'T', 'T'),
    unwrapOr: pure(['Option<T>', 'T'], 'T', 'T'),
    removeKey: pure(['Dict<T>', 'Str'], 'Dict<T>', 'T'),
    json: pure(['Any'], 'Str'),
    parseJson: pure(['Str'], 'Any'),
    tryJson: pure(['Str'], 'Result<Any,Str>'),
    field: pure(['Any', 'Str'], 'Any'),
    hasField: pure(['Any', 'Str'], 'Bool'),
    keys: pure(['Any'], 'List<Str>'),
    isoDate: pure(['Int'], 'Str'),
    parseDate: pure(['Str'], 'Int'),
    nowMillis: effect('time', [], 'Int'),
    sleep: effect('time', ['Int'], 'Promise<Unit>'),
    all: pure(['List<Promise<T>>'], 'Promise<List<T>>', 'T'),
    args: effect('io', [], 'List<Str>'),
    print: effect('io', ['Any']),
    readFile: effect('io', ['Str'], 'Str'),
    writeFile: effect('io', ['Str', 'Str']),
    exists: effect('io', ['Str'], 'Bool'),
    dbExec: effect('db', ['Str', 'Str', 'List<Any>'], 'Int'),
    dbQuery: effect('db', ['Str', 'Str', 'List<Any>'], 'List<Any>'),
    dbClose: effect('db', ['Str']),
    serve: effect('net', ['Int', 'Fn<Str,Str,Str,Any>']),
    fetchText: effect('net', ['Str'], 'Promise<Str>'),
    request: effect('net', ['Str', 'Str', 'Str'], 'Promise<Str>'),
    setText: effect('dom', ['Str', 'Str']),
    setValue: effect('dom', ['Str', 'Str']),
    value: effect('dom', ['Str'], 'Str'),
    setAttr: effect('dom', ['Str', 'Str', 'Str']),
    onClick: effect('dom', ['Str', 'Fn<Unit>']),
    onClickAsync: effect('dom', ['Str', 'Fn<Promise<Unit>>']),
    tryRequest: effect('net', ['Str', 'Str', 'Str'], 'Promise<Result<Str,Str>>'),
    onInput: effect('dom', ['Str', 'Fn<Str,Unit>']),
};
export const builtins = Object.assign(Object.create(null), signatures);
function instantiate(browser) {
    function fail(message) {
        throw new Error(message);
    }
    function size(n) {
        if (!Number.isSafeInteger(n) || n < 0 || n > 10000000)
            fail('E_SIZE');
        return n;
    }
    function serial(x) {
        return JSON.stringify(x, (_, v) => v instanceof Uint8Array ? Array.from(v) : v);
    }
    function show(x) {
        return typeof x === 'object' ? serial(x) : String(x);
    }
    function equal(a, b) {
        if (a === b)
            return true;
        if (!a || !b || typeof a !== 'object' || typeof b !== 'object')
            return false;
        if (Array.isArray(a) !== Array.isArray(b))
            return false;
        const keys = Object.keys(a);
        return keys.length === Object.keys(b).length &&
            keys.every(k => Object.hasOwn(b, k) && equal(a[k], b[k]));
    }
    function property(seed, count, sample, predicate) {
        if (!Number.isInteger(count) || count < 1 || count > 1_000_000) {
            fail('Property tests require between 1 and 1,000,000 samples');
        }
        // A fixed 32-bit LCG gives the same samples in browsers and Node.
        let state = seed >>> 0;
        function random() {
            state = (Math.imul(1664525, state) + 1013904223) >>> 0;
            return state;
        }
        for (let i = 0; i < count; i++) {
            const value = sample(i, random);
            const replay = 'seed=' + seed + ', trial=' + (i + 1) + ', input=' + show(value);
            try {
                if (predicate(value) !== true)
                    fail('predicate returned false');
            }
            catch (error) {
                fail('Counterexample (' + replay + '): ' + String(error));
            }
        }
    }
    function number(x) {
        if (typeof x !== 'number' || !Number.isFinite(x))
            fail('Expected a finite number');
        return x;
    }
    function fields(s) { return s.match(/[^\x09-\x0d\x20]+/g) ?? []; }
    function extreme(xs, largest) {
        let best = -1;
        for (let i = 0; i < xs.length; i++)
            if (i === 0 || (largest ? xs[i] > xs[best] : xs[i] < xs[best]))
                best = i;
        return best;
    }
    function integer(x) {
        const n = typeof x === 'string' && /^[+-]?\d+$/u.test(x.trim())
            ? Number(x) : Math.trunc(number(x));
        if (!Number.isSafeInteger(n))
            fail('Expected a safe integer');
        return n;
    }
    function items(x) {
        if (typeof x === 'string' || Array.isArray(x) || x instanceof Uint8Array)
            return x;
        return fail('Expected a string or list');
    }
    function list(xs) {
        if (!Array.isArray(xs))
            fail('Expected a list');
        return xs;
    }
    function stringKey(key) {
        if (typeof key !== 'string')
            fail('Expected a string key');
        return key;
    }
    function predicate(value) {
        if (typeof value !== 'boolean')
            fail('Expected a boolean predicate result');
        return value;
    }
    function hasField(x, key) {
        return x != null && typeof x === 'object' && Object.hasOwn(x, key);
    }
    function node() {
        if (browser || typeof process === 'undefined')
            fail('Requires a Node.js target');
        return process;
    }
    function filesystem() {
        return node().getBuiltinModule('node:fs');
    }
    // Reuse connections so :memory: and explicit BEGIN/COMMIT work across calls.
    const databases = new Map();
    function database(file) {
        let db = databases.get(file);
        if (!db) {
            const { DatabaseSync } = node().getBuiltinModule('node:sqlite');
            db = new DatabaseSync(file);
            databases.set(file, db);
        }
        return db;
    }
    function bind(values) {
        return values.map(v => {
            if (v === null || typeof v === 'number' || typeof v === 'string')
                return v;
            if (typeof v === 'boolean')
                return Number(v);
            return fail('Expected a SQL scalar parameter');
        });
    }
    async function request(method, url, body) {
        const verb = method.toUpperCase();
        const headers = { 'Content-Type': 'application/json' };
        const init = verb === 'GET' || verb === 'HEAD' ? {} : { headers, body };
        const response = await fetch(url, { method: verb, ...init });
        if (!response.ok) {
            await response.body?.cancel();
            fail('HTTP ' + response.status);
        }
        return response.text();
    }
    function serve(port, handler) {
        const http = node().getBuiltinModule('node:http');
        if (!Number.isInteger(port) || port < 1 || port > 65535)
            fail('Invalid HTTP port');
        const server = http.createServer(async (req, res) => {
            function reply(code, text, contentType = 'application/json') {
                if (typeof contentType !== 'string' || !['application/json', 'text/plain', 'text/html', 'text/css', 'text/javascript', 'image/svg+xml'].includes(contentType))
                    fail('Unsupported response content type');
                res.writeHead(code, { 'Content-Type': contentType + '; charset=utf-8', 'X-Content-Type-Options': 'nosniff' });
                res.end(text);
            }
            try {
                const parts = [];
                let size = 0;
                for await (const chunk of req) {
                    size += chunk.length;
                    if (size > 1048576) {
                        reply(413, '{"error":"request too large"}');
                        return;
                    }
                    parts.push(chunk);
                }
                const path = new URL(req.url ?? '/', 'http://localhost').pathname;
                const result = await handler(req.method ?? 'GET', path, Buffer.concat(parts).toString('utf8'));
                if (typeof result === 'string')
                    return reply(200, result);
                const { status, body } = result;
                if (typeof status !== 'number' || !Number.isInteger(status) ||
                    status < 200 || status > 599 || typeof body !== 'string')
                    fail('Invalid response');
                reply(status, body, result.contentType);
            }
            catch {
                if (!res.headersSent)
                    reply(500, '{"error":"internal error"}');
            }
        });
        server.listen(port, '127.0.0.1');
    }
    function element(id) {
        if (!browser || typeof document === 'undefined')
            fail('Requires a browser target');
        return document.getElementById(id) ?? fail('No element with ID ' + id);
    }
    function input(id) {
        const el = element(id);
        if (!('value' in el))
            fail('Expected a form control with ID ' + id);
        return el;
    }
    return {
        assert(ok) {
            if (ok !== true)
                fail('Assertion failed');
        },
        assertEq(actual, expected) {
            if (!equal(actual, expected)) {
                fail('Expected ' + show(expected) + ', received ' + show(actual));
            }
        },
        checkInts(seed, count, predicate) {
            const edges = [0, 1, -1, 32767, -32768];
            property(seed, count, (i, next) => edges[i] ?? (next() >> 16), predicate);
        },
        checkLists(seed, count, predicate) {
            const edges = [[], [0], [1, 1], [-1, 0, 1]];
            property(seed, count, (i, next) => edges[i] ??
                Array.from({ length: next() >>> 27 }, () => next() >> 24), predicate);
        },
        str: show,
        int: integer,
        ints: (s) => fields(s).map(x => /^[+-]?[0-9]+$/.test(x) ? integer(x) : fail('Expected decimal integer')),
        words: fields,
        pack: (xs) => xs.join(' '),
        diff: (xs) => xs.slice(1).map((x, i) => integer(x - xs[i])),
        prefix(xs) {
            let acc = 0;
            return xs.map(x => acc = integer(acc + x));
        },
        runs(xs) {
            const out = [];
            for (let i = 0; i < xs.length; i++) {
                if (!i || xs[i] !== xs[i - 1])
                    out.push(1);
                else
                    out[out.length - 1]++;
            }
            return out;
        },
        argmin: (xs) => extreme(xs, false),
        argmax: (xs) => extreme(xs, true),
        nth(xs, k) {
            if (!Number.isSafeInteger(k) || k < 0 || k >= xs.length)
                fail('E_BOUNDS');
            return xs.toSorted((a, b) => a - b)[k];
        },
        freq(xs) {
            const counts = new Map();
            for (const x of xs)
                counts.set(x, (counts.get(x) ?? 0) + 1);
            return Object.fromEntries(counts);
        },
        float(x) {
            return number(typeof x === 'string' && x.trim() ? Number(x) : x);
        },
        parseIntOpt(text) {
            try {
                return { tag: 'Some', value: integer(text) };
            }
            catch {
                return { tag: 'None' };
            }
        },
        min: (a, b) => Math.min(number(a), number(b)),
        max: (a, b) => Math.max(number(a), number(b)),
        abs: (x) => Math.abs(number(x)),
        floor: (x) => integer(Math.floor(number(x))),
        ceil: (x) => integer(Math.ceil(number(x))),
        round: (x) => integer(Math.round(number(x))),
        sqrt: (x) => number(Math.sqrt(number(x))),
        pow: (x, n) => number(Math.pow(number(x), number(n))),
        fill: (n, x) => new Array(size(n)).fill(x),
        buffer: (n) => new Uint8Array(size(n)),
        bytes: (xs) => Uint8Array.from(xs, n => {
            if (!Number.isInteger(n) || n < 0 || n > 255)
                fail("E_BYTE");
            return n;
        }),
        unpack: (xs) => Array.from(xs),
        utf8: (s) => new TextEncoder().encode(s),
        fromUtf8(xs) {
            try {
                return { tag: 'Ok', value: new TextDecoder("utf-8", { fatal: true, ignoreBOM: true }).decode(xs) };
            }
            catch {
                return { tag: 'Err', value: "Invalid UTF-8" };
            }
        },
        hex: (xs) => Array.from(xs, n => n.toString(16).padStart(2, "0")).join(""),
        readBytes: (p) => new Uint8Array(filesystem().readFileSync(p)),
        writeBytes(p, data) { filesystem().writeFileSync(p, data); },
        and32: (a, b) => (a & b) >>> 0,
        or32: (a, b) => (a | b) >>> 0,
        xor32: (a, b) => (a ^ b) >>> 0,
        shl32: (a, b) => (a << b) >>> 0,
        shr32: (a, b) => a >>> b,
        add32: (a, b) => ((a >>> 0) + (b >>> 0)) >>> 0,
        mul32: (a, b) => Math.imul(a, b) >>> 0,
        len: (x) => items(x).length,
        slice: (x, start, end) => items(x).slice(start, end),
        contains(x, item) {
            const xs = items(x);
            if (typeof xs === 'string') {
                return typeof item === 'string' ? xs.includes(item) : fail('Expected a substring');
            }
            return xs.some(el => equal(el, item));
        },
        split: (text, sep) => text.split(sep),
        join: (parts, sep) => parts.join(sep),
        trim: (text) => text.trim(),
        lower: (text) => text.toLowerCase(),
        upper: (text) => text.toUpperCase(),
        ascii: (text) => text.length ? text.charCodeAt(0) : fail('Expected a nonempty string'),
        char(code) {
            if (!Number.isInteger(code) || code < 0 || code > 65535)
                fail('Expected a UTF-16 code unit');
            return String.fromCharCode(code);
        },
        startsWith: (text, prefix) => text.startsWith(prefix),
        endsWith: (text, suffix) => text.endsWith(suffix),
        replace: (text, needle, replacement) => text.replaceAll(needle, () => replacement),
        indexOf: (text, needle) => text.indexOf(needle),
        repeat: (text, count) => text.repeat(count),
        encodeUriComponent: (text) => encodeURIComponent(text),
        range(start, end) {
            const n = Math.max(0, integer(end) - integer(start));
            if (n > 10_000_000)
                fail('range exceeds 10,000,000 elements');
            return Array.from({ length: n }, (_, i) => start + i);
        },
        push: (xs, x) => [...xs, x],
        concat: (xs, ys) => xs.concat(ys),
        get: (xs, i) => Number.isInteger(i) && i >= 0 && i < xs.length
            ? { tag: 'Some', value: xs[i] } : { tag: 'None' },
        reverse: (xs) => xs.toReversed(),
        sortInts: (xs) => xs.toSorted((a, b) => a - b),
        sortStrings: (xs) => xs.toSorted(),
        sortBy(xs, key) {
            // Evaluate once per element, in input order, even for singleton lists.
            let kind;
            const indexed = list(xs).map(x => {
                const k = key(x);
                if (typeof k !== 'string' && !Number.isSafeInteger(k))
                    fail('sortBy keys must be Str or Int');
                if (kind !== undefined && kind !== typeof k)
                    fail('sortBy keys must share a type');
                kind = typeof k;
                return { x, k };
            });
            indexed.sort((a, b) => a.k < b.k ? -1 : a.k > b.k ? 1 : 0);
            return indexed.map(item => item.x);
        },
        groupBy(xs, key) {
            const groups = new Map();
            for (const x of list(xs)) {
                const k = stringKey(key(x));
                const group = groups.get(k);
                if (group)
                    group.push(x);
                else
                    groups.set(k, [x]);
            }
            return Object.fromEntries(groups);
        },
        countBy(xs, key) {
            const counts = new Map();
            for (const x of list(xs)) {
                const k = stringKey(key(x));
                counts.set(k, (counts.get(k) ?? 0) + 1);
            }
            return Object.fromEntries(counts);
        },
        sum(xs) {
            let total = 0;
            for (const x of list(xs)) {
                if (typeof x !== 'number' || !Number.isSafeInteger(x))
                    fail('sum requires safe integers');
                total += x;
                if (!Number.isSafeInteger(total))
                    fail('E_INT_RANGE: overflow in sum');
            }
            return total;
        },
        uniqueStrings(xs) {
            const unique = new Set();
            for (const x of list(xs))
                unique.add(stringKey(x));
            return [...unique];
        },
        any: (xs, f) => list(xs).some(x => predicate(f(x))),
        every: (xs, f) => list(xs).every(x => predicate(f(x))),
        find(xs, f) {
            for (const x of list(xs))
                if (predicate(f(x)))
                    return { tag: 'Some', value: x };
            return { tag: 'None' };
        },
        flatMap(xs, f) {
            const out = [];
            for (const x of list(xs))
                for (const y of list(f(x)))
                    out.push(y);
            return out;
        },
        map: (xs, f) => xs.map(x => f(x)),
        filter: (xs, f) => xs.filter(x => f(x)),
        fold: (xs, init, f) => xs.reduce((acc, x) => f(acc, x), init),
        dict: () => ({}),
        put: (dict, key, value) => ({ ...dict, [key]: value }),
        lookup: (dict, key) => Object.hasOwn(dict, key)
            ? { tag: 'Some', value: dict[key] } : { tag: 'None' },
        getOr(dict, key, fallback) {
            if (!dict || typeof dict !== 'object' || Array.isArray(dict))
                fail('Expected a dictionary');
            return Object.hasOwn(dict, stringKey(key)) ? dict[key] : fallback;
        },
        unwrapOr(opt, fallback) {
            if (opt?.tag === 'Some' && Object.hasOwn(opt, 'value'))
                return opt.value;
            if (opt?.tag === 'None')
                return fallback;
            return fail('Expected Some(value) or None');
        },
        removeKey(dict, key) {
            const copy = { ...dict };
            delete copy[key];
            return copy;
        },
        json: (x) => serial(x) ?? fail('Value is not JSON'),
        parseJson: (text) => JSON.parse(text),
        tryJson(text) {
            try {
                return { tag: 'Ok', value: JSON.parse(text) };
            }
            catch {
                return { tag: 'Err', value: 'Invalid JSON' };
            }
        },
        field: (obj, key) => hasField(obj, key)
            ? obj[key] : fail('Missing field ' + key),
        hasField,
        keys: (obj) => Object.keys(obj),
        nowMillis: () => Date.now(),
        isoDate: (ms) => new Date(ms).toISOString(),
        parseDate(text) {
            if (!/^\d{4}-\d\d-\d\d(?:T\d\d:\d\d(?::\d\d(?:\.\d{1,3})?)?(?:Z|[+-]\d\d:\d\d))?$/u.test(text)) {
                fail('Expected an ISO date or date-time with offset');
            }
            return integer(Date.parse(text));
        },
        sleep(ms) {
            if (!Number.isInteger(ms) || ms < 0 || ms > 2147483647)
                fail('Invalid delay');
            return new Promise(resolve => setTimeout(resolve, ms));
        },
        async all(tasks) {
            const settled = await Promise.allSettled(tasks);
            return settled.map(item => {
                if (item.status === 'rejected')
                    throw item.reason;
                return item.value;
            });
        },
        args() {
            const argv = globalThis.__genesisArgs ?? node().argv.slice(2);
            return argv.slice(argv[0] === '--' ? 1 : 0);
        },
        print(x) { console.log(show(x)); },
        readFile: (path) => filesystem().readFileSync(path, 'utf8'),
        writeFile(path, contents) { filesystem().writeFileSync(path, contents, 'utf8'); },
        exists: (path) => filesystem().existsSync(path),
        dbExec(file, sql, params) {
            return Number(database(file).prepare(sql).run(...bind(params)).changes);
        },
        dbQuery(file, sql, params) {
            return database(file).prepare(sql).all(...bind(params));
        },
        dbClose(file) {
            databases.get(file)?.close();
            databases.delete(file);
        },
        serve,
        request,
        fetchText: (url) => request('GET', url, ''),
        setText(id, text) { element(id).textContent = text; },
        setValue(id, text) { input(id).value = text; },
        value: (id) => input(id).value,
        setAttr(id, name, value) {
            if (/^(?:on|srcdoc)/i.test(name) ||
                /^\s*(?:javascript|vbscript|data:text\/html):?/i.test(value.replace(/[\t\n\r]/g, ''))) {
                fail('Unsafe DOM attribute');
            }
            element(id).setAttribute(name, value);
        },
        onClick(id, handler) {
            element(id).addEventListener('click', () => handler());
        },
        onClickAsync(id, handler) {
            element(id).addEventListener('click', () => { void handler(); });
        },
        async tryRequest(method, url, body) {
            try {
                return { tag: 'Ok', value: await request(method, url, body) };
            }
            catch (e) {
                return { tag: 'Err', value: e instanceof Error ? e.message : String(e) };
            }
        },
        onInput(id, handler) {
            const control = input(id);
            control.addEventListener('input', () => handler(control.value));
        },
    };
}
export function runtimeSource(browser) {
    return 'const $rt = (' + instantiate.toString() + ')(' + (browser ? 'true' : 'false') + ');\n';
}
