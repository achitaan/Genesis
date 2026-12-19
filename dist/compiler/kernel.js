export function combine(x, y, a = 1n, b = 1n) {
    const z = [];
    for (let i = 0; i < Math.max(x.length, y.length); i++)
        z.push(a * (x[i] ?? 0n) + b * (y[i] ?? 0n));
    return z;
}
function dot(row, point) {
    let n = row[0];
    for (let i = 1; i < row.length; i++)
        n += row[i] * point[i - 1];
    return n;
}
export function checkCertificate(c) {
    try {
        const rows = c.rows.map(r => r.map(BigInt));
        if (rows.some(r => !r.length))
            return false;
        if (c.weights && !c.point) {
            if (rows.length !== c.weights.length)
                return false;
            let sum = [0n];
            for (const [i, row] of rows.entries()) {
                const w = BigInt(c.weights[i]);
                if (w < 0n)
                    return false;
                sum = combine(sum, row, 1n, w);
            }
            return sum[0] < 0n && sum.slice(1).every(x => x === 0n);
        }
        if (c.point && !c.weights) {
            const point = c.point.map(BigInt);
            return rows.every(r => r.length <= point.length + 1 && dot(r, point) >= 0n);
        }
    }
    catch { }
    return false;
}
function floor(n, d) { return n / d - (n % d < 0n ? 1n : 0n); }
export function decide(rows) {
    if (rows.length > 192 || rows.some(r => r.length > 65))
        return { kind: 'unknown' };
    const width = Math.max(1, ...rows.map(r => r.length));
    const point = Array(width - 1).fill(0n);
    // Most obligations follow directly from a single complementary bound.
    // Test that pair before constructing a full elimination matrix.
    const last = rows.at(-1);
    if (last) {
        const refute = (i) => {
            const cert = { rows: rows.map(r => r.map(String)), weights: rows.map((_, j) => j === i || j === rows.length - 1 ? '1' : '0') };
            if (!checkCertificate(cert))
                throw Error('Invalid direct refutation');
            return { kind: 'empty', cert };
        };
        if (last[0] < 0n && last.slice(1).every(n => !n))
            return refute(rows.length - 1);
        for (let i = 0; i < rows.length - 1; i++) {
            if (rows[i][0] + last[0] >= 0n)
                continue;
            let opposite = true;
            for (let j = 1; j < width; j++)
                if ((rows[i][j] ?? 0n) !== -(last[j] ?? 0n)) {
                    opposite = false;
                    break;
                }
            if (opposite)
                return refute(i);
        }
    }
    const levels = [];
    let lines = rows.map((row, i) => ({ row, weights: rows.map((_, j) => i === j ? 1n : 0n) }));
    let budget = 5000;
    for (let k = width - 1; k >= 0; k--) {
        const plus = [], minus = [], next = new Map();
        for (const line of lines) {
            const { row, weights } = line;
            if (row.slice(1).every(x => x === 0n)) {
                if (row[0] < 0n) {
                    const cert = { rows: rows.map(r => r.map(String)), weights: weights.map(String) };
                    if (!checkCertificate(cert))
                        throw Error('Invalid linear refutation');
                    return { kind: 'empty', cert };
                }
                continue;
            }
            const a = row[k] ?? 0n;
            if (a > 0n)
                plus.push(line);
            else if (a < 0n)
                minus.push(line);
            else
                next.set(row.join(), line);
        }
        if (!k)
            break;
        levels[k] = [...plus, ...minus];
        // Fourier-Motzkin projection. Each derived inequality retains its
        // nonnegative linear combination of the ORIGINAL premises.
        for (const p of plus)
            for (const n of minus) {
                if (--budget < 0)
                    return { kind: 'unknown' };
                const a = -n.row[k], b = p.row[k];
                const row = combine(p.row, n.row, a, b);
                if (row.some(x => x > 1n << 512n || x < -(1n << 512n)))
                    return { kind: 'unknown' };
                next.set(row.join(), { row, weights: combine(p.weights, n.weights, a, b) });
            }
        lines = [...next.values()];
    }
    // Integer back-substitution can fail even when the real relaxation
    // is nonempty. Never infer validity from failure to find an example.
    for (let k = 1; k < width; k++) {
        let lower, upper;
        for (const { row } of levels[k]) {
            const a = row[k], c = dot(row, point);
            if (a > 0n) {
                const n = -floor(c, a);
                if (lower === undefined || n > lower)
                    lower = n;
            }
            else {
                const n = floor(c, -a);
                if (upper === undefined || n < upper)
                    upper = n;
            }
        }
        if (lower !== undefined && upper !== undefined && lower > upper)
            return { kind: 'unknown' };
        point[k - 1] = lower !== undefined && lower > 0n ? lower : upper !== undefined && upper < 0n ? upper : 0n;
    }
    const cert = { rows: rows.map(r => r.map(String)), point: point.map(String) };
    if (!checkCertificate(cert))
        throw Error('Invalid integer witness');
    return { kind: 'point', cert, point };
}
