const pairs = new Set([":=", "|>", "..", "==", "!=", ">=", "<=", "->", "=>", "&&", "||", "+=", "-=", "*=", "/=", "%="]);
function fail(file, token, message, expected) {
    const { start, end, line, column } = token;
    const diagnostic = {
        code: "E_PARSE", file, start, end, line, column, message,
        ...(expected ? { expected, received: token.text || "end of input" } : {}),
    };
    throw Object.assign(new Error(message), { diagnostic });
}
function lex(source, file) {
    const tokens = [];
    let pos = 0, line = 1, column = 1;
    function advance() {
        if (source[pos++] === "\n") {
            line++;
            column = 1;
        }
        else
            column++;
    }
    while (pos < source.length) {
        const ch = source[pos];
        if (/\s/.test(ch)) {
            advance();
            continue;
        }
        const start = pos;
        const token = { kind: "symbol", text: "", start, end: start + 1, line, column };
        const pair = source.slice(start, start + 2);
        advance();
        if (pair === "//") {
            token.kind = "comment";
            while (pos < source.length && source[pos] !== "\n" && source[pos] !== "\r")
                advance();
        }
        else if (pair === "/*") {
            token.kind = "comment";
            advance();
            while (pos < source.length && !source.startsWith("*/", pos))
                advance();
            if (pos === source.length)
                fail(file, token, "Unterminated block comment");
            advance();
            advance();
        }
        else if (ch === '"') {
            token.kind = "string";
            while (pos < source.length && source[pos] !== '"') {
                if (source[pos] === "\n" || source[pos] === "\r")
                    fail(file, token, "Unterminated string literal");
                if (source[pos] === "\\")
                    advance();
                if (pos < source.length)
                    advance();
            }
            if (pos === source.length)
                fail(file, token, "Unterminated string literal");
            advance();
            try {
                JSON.parse(source.slice(start, pos));
            }
            catch {
                fail(file, token, "Invalid escape or control character in string literal");
            }
        }
        else if (/[A-Za-z_]/.test(ch)) {
            token.kind = "name";
            while (pos < source.length && /[A-Za-z_0-9]/.test(source[pos]))
                advance();
        }
        else if (/[0-9]/.test(ch)) {
            token.kind = "number";
            while (pos < source.length && /[0-9]/.test(source[pos]))
                advance();
            if (source[pos] === "." && /[0-9]/.test(source[pos + 1])) {
                advance();
                while (pos < source.length && /[0-9]/.test(source[pos]))
                    advance();
            }
            if (source[pos] === "e" || source[pos] === "E") {
                advance();
                if (source[pos] === "+" || source[pos] === "-")
                    advance();
                if (!/[0-9]/.test(source[pos]))
                    fail(file, token, "Missing exponent digits");
                while (pos < source.length && /[0-9]/.test(source[pos]))
                    advance();
            }
            if (pos < source.length && /[a-zA-Z_]/.test(source[pos]))
                fail(file, token, "Invalid number literal");
        }
        else if (pairs.has(pair)) {
            advance();
        }
        else if (!"@(){}[],:;.+-*/%=!<>|".includes(ch)) {
            fail(file, token, `Unexpected character ${JSON.stringify(ch)}`);
        }
        token.text = source.slice(start, pos);
        token.end = pos;
        tokens.push(token);
    }
    tokens.push({ kind: "end", text: "", start: pos, end: pos, line, column });
    return tokens;
}
const precedence = new Map([
    ["=>", 1], ["||", 2], ["&&", 3], ["==", 4], ["!=", 4],
    ["<", 5], [">", 5], ["<=", 5], [">=", 5],
    ["+", 6], ["-", 6], ["*", 7], ["/", 7], ["%", 7],
]);
const shortTypes = new Map([["Int", "I"], ["Float", "F"], ["Bool", "B"], ["Str", "S"], ["Unit", "U"], ["Any", "A"]]);
const fullTypes = new Map([...shortTypes].map(([k, v]) => [v, k]));
class Parser {
    compact = false;
    shorten = false;
    pos = 0;
    tokens;
    raw;
    file;
    constructor(source, file) {
        this.file = file;
        this.raw = lex(source, file);
        this.tokens = this.raw.filter(t => t.kind !== "comment");
    }
    peek(ahead = 0) {
        return this.tokens[this.pos + ahead] ?? this.tokens[this.tokens.length - 1];
    }
    span(first) {
        const { start, line, column } = first;
        return { file: this.file, start, end: this.tokens[this.pos - 1].end, line, column };
    }
    accept(text, role) {
        if (this.peek().text !== text)
            return false;
        if (role)
            this.peek().role = role;
        this.pos++;
        return true;
    }
    expected(what) {
        const token = this.peek();
        const seen = token.kind === "end" ? "end of input" : JSON.stringify(token.text);
        fail(this.file, token, "Expected " + what + ", found " + seen, what);
    }
    expect(text, role) {
        if (!this.accept(text, role))
            this.expected(text);
    }
    name() {
        if (this.peek().kind !== "name")
            this.expected("identifier");
        return this.tokens[this.pos++].text;
    }
    string() {
        if (this.peek().kind !== "string")
            this.expected("string literal");
        return JSON.parse(this.tokens[this.pos++].text);
    }
    // Split the token in "let xs: List<Int>=[]" only when closing a type.
    close(text) {
        if (text === ">" && this.peek().text === ">=") {
            const token = this.peek();
            const eq = { ...token, text: "=", start: token.start + 1, column: token.column + 1 };
            token.text = ">";
            token.end--;
            this.tokens.splice(this.pos + 1, 0, eq);
            this.raw.splice(this.raw.indexOf(token) + 1, 0, eq);
        }
        return this.accept(text, text === ">" ? "closeType" : text === "|" ? "closePipe" : undefined);
    }
    separated(end, item) {
        const items = [];
        while (!this.close(end)) {
            items.push(item());
            if (this.close(end))
                break;
            this.expect(",");
        }
        return items;
    }
    type() {
        if (this.accept("[")) {
            const item = this.type();
            this.expect("]");
            return "List<" + item + ">";
        }
        const token = this.peek();
        const raw = this.name();
        const name = this.compact ? fullTypes.get(raw) ?? raw : raw;
        if (this.shorten && shortTypes.has(name))
            token.short = shortTypes.get(name);
        if (!this.accept("<", "openType"))
            return name;
        const open = this.tokens[this.pos - 1];
        if (this.peek().text === ">")
            this.expected("type argument");
        const inner = this.separated(">", () => this.type());
        if (this.shorten && name === "List" && inner.length === 1) {
            token.short = "";
            open.short = "[";
            this.tokens[this.pos - 1].short = "]";
        }
        return name + "<" + inner.join(",") + ">";
    }
    param() {
        const name = this.name();
        this.expect(":");
        return { name, type: this.type() };
    }
    declarations() {
        const result = [];
        while (this.peek().kind !== "end") {
            this.peek().newline = "declaration";
            this.compact = this.shorten = false;
            const decl = this.declaration();
            if (this.accept(";"))
                decl.end = this.tokens[this.pos - 1].end;
            result.push(decl);
        }
        return result;
    }
    declaration() {
        const start = this.peek();
        if (this.accept("import")) {
            const path = this.string();
            return { ...this.span(start), kind: "import", path };
        }
        if (this.accept("type")) {
            const name = this.name();
            this.expect("{");
            const fields = this.separated("}", () => this.param());
            return { ...this.span(start), kind: "type", name, fields };
        }
        if (this.accept("enum")) {
            const name = this.name();
            this.expect("{");
            const variants = this.separated("}", () => {
                const name = this.name();
                if (!this.accept("(", "call"))
                    return { name };
                const type = this.type();
                this.expect(")");
                return { name, type };
            });
            return { ...this.span(start), kind: "enum", name, variants };
        }
        if (this.accept("test")) {
            const name = this.string();
            const body = this.block();
            return { ...this.span(start), kind: "test", name, body };
        }
        const external = this.accept("extern");
        const async = this.accept("async");
        const head = this.peek();
        this.compact = !external && this.accept("@", "prefix");
        if (!this.compact)
            this.expect("fn");
        this.shorten = !external;
        if (this.shorten)
            head.short = "@";
        // Anonymous filters have a stable public interface for pipelines.
        const filter = this.compact && !async && ["{", "="].includes(this.peek().text);
        const name = filter ? "solve" : this.name();
        const generics = this.accept("<", "openType") ? this.separated(">", () => this.name()) : [];
        const params = filter ? [{ name: "s", type: "Str" }] : this.compact && this.peek().text !== "(" ? [] : this.parameters();
        const arrow = this.peek();
        if (!this.compact || arrow.text === "->") {
            this.expect("->");
            if (this.shorten)
                arrow.short = "";
        }
        const ret = filter ? "Str" : this.compact && ["{", "!", "=", "effects", "requires", "ensures"].includes(this.peek().text) ? "Unit" : this.type();
        if (external) {
            this.expect("from");
            const module = this.string(), member = this.string();
            const loc = this.span(start);
            return { ...loc, kind: "fn", bodyStart: loc.end, bodyEnd: loc.end, name, generics, params, ret, async,
                effects: ["host"], requires: [], ensures: [], body: [], foreign: { module, member } };
        }
        const effects = this.accept("effects") ? this.effects() : [];
        if (!effects.length && this.accept("!")) {
            do
                effects.push(this.name());
            while (this.accept(","));
        }
        const requires = [], ensures = [];
        while (this.peek().text === "requires" || this.peek().text === "ensures") {
            this.peek().newline = "contract";
            const contracts = this.tokens[this.pos++].text === "requires" ? requires : ensures;
            contracts.push(this.expression(1, true));
            this.accept(";");
        }
        if (requires.length || ensures.length)
            this.peek().newline = "body";
        const bodyStart = this.peek().end;
        let body, bodyEnd;
        if (this.accept("=")) {
            const expr = this.expression();
            body = [{ file: this.file, start: expr.start, line: expr.line, column: expr.column, end: this.tokens[this.pos - 1].end, kind: "expr", expr }];
            bodyEnd = this.tokens[this.pos - 1].end;
        }
        else {
            body = this.block();
            bodyEnd = this.tokens[this.pos - 1].start;
        }
        return { ...this.span(start), kind: "fn", bodyStart, bodyEnd, name, generics, params, ret, async, effects, requires, ensures, body };
    }
    parameters() {
        this.expect("(", "call");
        return this.separated(")", () => this.param());
    }
    effects() {
        this.expect("(", "call");
        return this.separated(")", () => this.name());
    }
    block() {
        this.expect("{", "openBlock");
        const body = [];
        while (!this.accept("}", "closeBlock")) {
            if (this.peek().kind === "end")
                this.expected("}");
            this.peek().newline = "statement";
            const stmt = this.statement();
            if (this.accept(";"))
                stmt.end = this.tokens[this.pos - 1].end;
            body.push(stmt);
        }
        return body;
    }
    statement() {
        const start = this.peek();
        const shorthand = start.kind === "name" && [":=", ":"].includes(this.peek(1).text);
        if (shorthand || this.accept("let") || this.accept("var")) {
            const name = this.name();
            const type = this.accept(":") ? this.type() : undefined;
            const op = this.peek();
            this.expect(shorthand && !type ? ":=" : "=");
            if (!shorthand && start.text === "var") {
                start.short = "";
                if (!type)
                    op.short = ":=";
            }
            const value = this.expression();
            return { ...this.span(start), kind: "let", mutable: shorthand || start.text === "var", name, type, value };
        }
        if (this.accept("return")) {
            const value = [";", "}"].includes(this.peek().text) ? undefined : this.expression();
            return { ...this.span(start), kind: "return", value };
        }
        if (this.accept("break"))
            return { ...this.span(start), kind: "break" };
        if (this.accept("continue"))
            return { ...this.span(start), kind: "continue" };
        if (this.accept("if")) {
            const cond = this.expression(1, true);
            const then = this.block();
            let other = [];
            if (this.accept("else"))
                other = this.peek().text === "if" ? [this.statement()] : this.block();
            return { ...this.span(start), kind: "if", cond, then, else: other };
        }
        if (this.accept("while")) {
            const cond = this.expression(1, true);
            const invariants = [];
            while (this.accept("invariant"))
                invariants.push(this.expression(1, true));
            const decreases = this.accept("decreases") ? this.expression(1, true) : undefined;
            const body = this.block();
            return { ...this.span(start), kind: "while", cond, body, ...(invariants.length ? { invariants } : {}), decreases };
        }
        if (this.accept("for")) {
            const name = this.name();
            let iter;
            if (this.accept(":")) {
                const lo = this.expression();
                this.expect("..");
                const hi = this.expression(1, true);
                const loc = this.span(start);
                iter = { ...loc, kind: "call", callee: { ...loc, kind: "id", name: "range" }, args: [lo, hi] };
            }
            else {
                this.expect("in");
                iter = this.expression(1, true);
            }
            const body = this.block();
            return { ...this.span(start), kind: "for", name, iter, body };
        }
        const expr = this.expression();
        if (["+=", "-=", "*=", "/=", "%="].includes(this.peek().text)) {
            if (expr.kind !== "id")
                fail(this.file, start, "Compound assignment requires a local variable");
            const op = this.tokens[this.pos++].text[0];
            const right = this.expression();
            const value = { ...this.span(start), kind: "binary", op, left: expr, right };
            return { ...this.span(start), kind: "assign", target: expr, value };
        }
        if (this.accept("=")) {
            if (expr.kind !== "id" && expr.kind !== "index" && expr.kind !== "member")
                fail(this.file, start, "Invalid assignment target");
            const value = this.expression();
            return { ...this.span(start), kind: "assign", target: expr, value };
        }
        return { ...this.span(start), kind: "expr", expr };
    }
    expression(min = 1, header = false) {
        const start = this.peek();
        let left = this.prefix(header);
        for (;;) {
            if (this.accept("(", "call")) {
                const args = this.separated(")", () => this.expression());
                left = { ...this.span(start), kind: "call", callee: left, args };
            }
            else if (this.accept("[", "call")) {
                const index = this.expression();
                this.expect("]");
                left = { ...this.span(start), kind: "index", obj: left, index };
            }
            else if (this.accept(".")) {
                const field = this.name();
                left = { ...this.span(start), kind: "member", obj: left, field };
            }
            else if (min === 1 && this.accept("|>")) {
                const fn = this.peek(), name = this.name();
                const callee = { ...this.span(fn), kind: "id", name };
                const args = this.accept("(", "call") ? this.separated(")", () => this.expression()) : [];
                left = { ...this.span(start), kind: "call", callee, args: [left, ...args] };
            }
            else {
                const op = this.peek().text;
                const power = precedence.get(op);
                if (!power || power < min)
                    break;
                this.pos++;
                const right = this.expression(op === "=>" ? power : power + 1, header);
                left = { ...this.span(start), kind: "binary", op, left, right };
            }
        }
        return left;
    }
    prefix(header) {
        const start = this.peek();
        if (this.accept("(")) {
            const expr = this.expression();
            this.expect(")");
            return expr;
        }
        if (this.accept("-", "prefix") || this.accept("!", "prefix") || this.accept("await")) {
            const arg = this.expression(8, header);
            return { ...this.span(start), kind: "unary", op: start.text, arg };
        }
        if (this.accept("[")) {
            const items = this.separated("]", () => this.expression());
            return { ...this.span(start), kind: "list", items };
        }
        if (this.accept("|", "openPipe") || this.accept("||", "openPipe")) {
            const params = start.text === "||" ? [] : this.separated("|", () => {
                const name = this.name();
                return this.accept(":") ? { name, type: this.type() } : { name };
            });
            const body = this.expression(1, header);
            return { ...this.span(start), kind: "lambda", params, body };
        }
        if (this.accept("match")) {
            const subject = this.expression(1, true);
            this.expect("{", "openBlock");
            const arms = this.separated("}", () => {
                this.peek().newline = "statement";
                const name = this.name();
                let binding;
                if (this.accept("(", "call")) {
                    binding = this.name();
                    this.expect(")");
                }
                this.expect("=>");
                return { name, binding, value: this.expression() };
            });
            this.tokens[this.pos - 1].role = "closeBlock";
            return { ...this.span(start), kind: "match", subject, arms };
        }
        if (start.kind === "string") {
            const value = this.string();
            return { ...this.span(start), kind: "lit", value };
        }
        if (start.kind === "number") {
            this.pos++;
            const value = Number(start.text);
            if (!Number.isFinite(value))
                fail(this.file, start, "Number out of range");
            const float = /[.eE]/.test(start.text);
            return { ...this.span(start), kind: "lit", value, ...(float ? { float: true } : {}) };
        }
        if (this.accept("true") || this.accept("false")) {
            return { ...this.span(start), kind: "lit", value: start.text === "true" };
        }
        if (start.kind !== "name")
            this.expected("expression");
        const name = this.name();
        // A brace after "if ok" or "match value" belongs to the surrounding construct.
        if (this.peek().text === "{" && (!header || this.peek(2).text === ":")) {
            this.pos++;
            const fields = this.separated("}", () => {
                const name = this.name();
                this.expect(":");
                return { name, value: this.expression() };
            });
            return { ...this.span(start), kind: "record", name, fields };
        }
        return { ...this.span(start), kind: "id", name };
    }
}
export function parse(source, file = "<input>") {
    return new Parser(source, file).declarations();
}
// This is an output representation for models. The source on disk is
// never changed. Reparse every candidate, including type-name collisions.
export function compact(source, file = "<input>") {
    const parser = new Parser(source, file);
    const tree = parser.declarations();
    const key = (v) => JSON.stringify(v, (k, x) => ["file", "start", "end", "line", "column", "bodyStart", "bodyEnd"].includes(k) ? undefined : x);
    const shape = key(tree);
    for (const shorten of [true, false]) {
        let out = "", prev = "";
        for (const t of parser.raw) {
            if (t.kind === "comment" || t.kind === "end")
                continue;
            const text = shorten ? t.short ?? t.text : t.text;
            if (!text)
                continue;
            const pair = prev.slice(-1) + text[0];
            if (out && t.newline === "declaration")
                out += "\n";
            else if (/^\w\w$/.test(pair) || pairs.has(pair) || pair === "/*" || pair === "//" || /^\d\.$/.test(pair))
                out += " ";
            out += text;
            prev = text;
        }
        try {
            if (key(parse(out, file)) === shape)
                return out + "\n";
        }
        catch { }
    }
    return source;
}
function separate(left, right) {
    if (left.kind === "comment" || right.kind === "comment")
        return true;
    if ([")", "]", ",", ":", ";", "."].includes(right.text))
        return false;
    if (["(", "[", "."].includes(left.text))
        return false;
    if (left.text === "{" && right.text === "}")
        return false;
    if (right.role === "call" || right.role === "openType" || right.role === "closeType" || right.role === "closePipe")
        return false;
    if (left.role === "prefix" || left.role === "openType" || (left.role === "openPipe" && left.text === "|"))
        return false;
    return true;
}
// Grammar roles distinguish calls from grouping, generic types from comparisons
// and record fields from statements. Neither comments nor strings get re-escaped.
export function format(source, file = "<input>") {
    const parser = new Parser(source, file);
    parser.declarations();
    const lines = [];
    let indent = 0, line = "";
    let previous, lastLine = 0;
    function flush() {
        if (line)
            lines.push(line);
        line = "";
    }
    for (const token of parser.raw) {
        if (token.kind === "end")
            break;
        const comment = token.kind === "comment";
        const closing = token.role === "closeBlock";
        if (closing)
            indent--;
        if (token.newline || (closing && previous?.role !== "openBlock")
            || ((comment || previous?.kind === "comment") && token.line > lastLine))
            flush();
        if (token.newline === "declaration" && previous && previous.kind !== "comment"
            && ["fn", "async", "test"].includes(token.text))
            lines.push("");
        if (!line)
            line = "    ".repeat(indent + Number(token.newline === "contract"));
        else if (previous && separate(previous, token))
            line += " ";
        line += token.text;
        if (token.role === "openBlock")
            indent++;
        if (comment && token.text.startsWith("//"))
            flush();
        previous = token;
        lastLine = token.line + (comment ? token.text.split("\n").length - 1 : 0);
    }
    flush();
    return lines.length ? lines.join("\n") + "\n" : "";
}
