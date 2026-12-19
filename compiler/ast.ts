export type Span = { file: string; start: number; end: number; line: number; column: number }
export type Diagnostic = Partial<Span> & {
  code: string
  message: string
  expected?: string
  received?: string
  symbol?: string
  suggestions?: string[]
  node?: string
}
export type SymbolInfo = Span & {
  name: string
  id: string
  kind: string
  signature: string
  deps: string[]
  refs: Span[]
  expressions: { start: number; end: number; kind: string; type: string }[]
  hash: string
  effects: string[]
}
export type Param = { name: string; type: string }
export type Decl = Span &
  (
    | { kind: 'import'; path: string }
    | { kind: 'type'; name: string; fields: Param[] }
    | { kind: 'enum'; name: string; variants: { name: string; type?: string }[] }
    | {
        kind: 'fn'
        name: string
        generics: string[]
        params: Param[]
        ret: string
        async: boolean
        effects: string[]
        foreign?: { module: string; member: string }
        bodyStart: number
        bodyEnd: number
        requires: Expr[]
        ensures: Expr[]
        body: Stmt[]
      }
    | { kind: 'test'; name: string; body: Stmt[] }
  )
export type Stmt = Span &
  (
    | { kind: 'let'; mutable: boolean; name: string; type?: string; value: Expr }
    | { kind: 'assign'; target: Expr; value: Expr }
    | { kind: 'return'; value?: Expr }
    | { kind: 'if'; cond: Expr; then: Stmt[]; else: Stmt[] }
    | { kind: 'while'; cond: Expr; body: Stmt[]; invariants?: Expr[]; decreases?: Expr }
    | { kind: 'for'; name: string; iter: Expr; body: Stmt[] }
    | { kind: 'break' | 'continue' }
    | { kind: 'expr'; expr: Expr }
  )
export type Expr = Span &
  (
    | { kind: 'lit'; float?: boolean; value: string | boolean | number }
    | { kind: 'id'; name: string }
    | { kind: 'list'; items: Expr[] }
    | { kind: 'record'; name: string; fields: { name: string; value: Expr }[] }
    | { kind: 'unary'; op: string; arg: Expr }
    | { kind: 'binary'; op: string; left: Expr; right: Expr }
    | { kind: 'call'; callee: Expr; args: Expr[] }
    | { kind: 'member'; obj: Expr; field: string }
    | { kind: 'index'; obj: Expr; index: Expr }
    | { kind: 'lambda'; params: { name: string; type?: string }[]; body: Expr }
    | { kind: 'match'; subject: Expr; arms: { name: string; binding?: string; value: Expr }[] }
  )
