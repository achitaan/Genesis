import type { Expr,Stmt } from './ast.js'
type Binding=Extract<Stmt,{kind:'let'}>
type Call=Extract<Expr,{kind:'call'}>
type Index=Extract<Expr,{kind:'index'}>
type ExprOrStmt=Expr|Stmt

// Only specialize bindings for which every use is known. Shadowing is a
// conservative bail-out, including match bindings and nested callbacks.
function inspect(tree:unknown, names:Set<string>, consume:(x:ExprOrStmt)=>boolean):boolean{
  if(!tree||typeof tree!=='object')return true
  if(Array.isArray(tree))return tree.every(n=>inspect(n,names,consume))
  const x=tree as ExprOrStmt
  if((x.kind==='let'||x.kind==='for')&&names.has(x.name))return false
  if(x.kind==='lambda'&&x.params.some(p=>names.has(p.name)))return false
  if(x.kind==='match'&&x.arms.some(a=>a.binding&&names.has(a.binding)))return false
  if(consume(x))return true
  if(x.kind==='id'&&names.has(x.name))return false
  return Object.values(tree).every(value=>inspect(value,names,consume))
}
function named(x:Expr|undefined,n:string){return x?.kind==='id'&&x.name===n}
function call(x:ExprOrStmt,n:string):x is Call{return x.kind==='call'&&named(x.callee,n)}
function noUse(tree:unknown,names:Set<string>){return inspect(tree,names,()=>false)}

export class NativeOptimizations {
  readonly fields=new Map<Binding,{size:number;sep:number;reverse:boolean}>()
  readonly tables=new Map<Binding,number>()
  readonly offsets=new Set<Index>()
  readonly indexes=new Map<Index,number>()
  readonly buffers=new Map<Binding,string>()
  readonly pushes=new Map<Stmt,Expr>()
  readonly joins=new Set<Call>()
  readonly lengths=new Set<Call>()
  readonly sets=new Set<Binding>()
  readonly inserts=new Set<Stmt>()
  readonly queries=new Set<Call>()
  readonly guards=new Map<Stmt,Expr>()
  readonly redundant=new Set<Stmt>()

  // A dictionary used only to mark membership is a set. If a successful
  // membership probe immediately skips an iteration and the next statement
  // inserts the same key, a single insertion returns exactly this condition.
  membership(binding:Binding,rest:Stmt[]){
    const name=binding.name
    if(['put','getOr','dict'].includes(name))return
    const writes:Stmt[]=[], reads:Call[]=[]
    const ok=inspect(rest,new Set([name,'put','getOr']),e=>{
      if(e.kind==='assign' && named(e.target,name) && call(e.value,'put') && named(e.value.args[0],name)){
        const [,key,val]=e.value.args
        if(val.kind==='lit'&&val.value===true&&noUse(key,new Set([name]))){writes.push(e);return true}
      }
      if(e.kind==='call'&&named(e.callee,'getOr')&&named(e.args[0],name)){
        const [,key,val]=e.args
        if(val.kind==='lit'&&val.value===false&&noUse(key,new Set([name]))){reads.push(e);return true}
      }
      return e.kind==='id'&&['put','getOr'].includes(e.name)
    })
    if(ok&&writes.length){
      this.sets.add(binding)
      writes.forEach(s=>this.inserts.add(s))
      reads.forEach(x=>this.queries.add(x))
    }
  }
  guard(s:Stmt,next:Stmt|undefined){
    if(s.kind!=='if'||s.else.length||s.cond.kind!=='call'||!this.queries.has(s.cond)||
       next?.kind!=='assign'||!this.inserts.has(next)||next.value.kind!=='call'||
       s.then.at(-1)?.kind!=='continue')return
    const [map,key]=s.cond.args
    if(map.kind!=='id'||key.kind!=='id'||!named(next.target,map.name)||
       !named(next.value.args[1],key.name))return
    this.guards.set(s,key)
    this.redundant.add(next)
  }

  readonly streams=new Map<Binding,number>()
  readonly streamLoops=new Map<Stmt,{list:string;sep:number;skip:number}>()
  readonly streamed=new Map<Index,{sep:number;head:boolean}>()

  // Prove a unit-stride cursor before bypassing random access storage. Keep
  // the original increment so the cursor's value after the loop is observable.
  stream(binding:Binding,rest:Stmt[],sep:number){
    const list=binding.name
    if(list==='len')return false
    const j=rest.findIndex(s=>s.kind==='while' && s.cond.kind==='binary' && s.cond.op==='<' &&
      call(s.cond.right,'len')&&named(s.cond.right.args[0],list))
    const loop=rest[j]
    if(!loop || loop.kind!=='while'||loop.cond.kind!=='binary'||loop.cond.left.kind!=='id')return false
    const cursor=loop.cond.left.name
    let skip=-1
    for(let i=j-1;i>=0;i--){
      const x=rest[i]
      if((x.kind==='let'&&x.name===cursor)||(x.kind==='assign'&&named(x.target,cursor))){
        if(x.value.kind==='lit'&&(x.value.value===0||x.value.value===1))skip=x.value.value
        break
      }
      if(!noUse(x,new Set([cursor])))return false
    }
    if(skip<0||cursor===list||cursor==='len')return false
    const step=loop.body.findIndex(x=>x.kind==='assign'&&named(x.target,cursor)&&x.value.kind==='binary'&&
      x.value.op==='+'&&named(x.value.left,cursor)&&x.value.right.kind==='lit'&&x.value.right.value===1)
    if(step<0)return false
    const head:Index[]=[],current:Index[]=[]
    if(!inspect(rest.slice(0,j),new Set([list,'len']),e=>{
      if(e.kind==='index'&&named(e.obj,list)&&e.index.kind==='lit'&&e.index.value===0){head.push(e);return true}
      return e.kind==='id'&&e.name==='len'
    }))return false
    if(!noUse(rest.slice(j+1),new Set([list])))return false
    let valid=true
    for(const [i,s] of loop.body.entries()){
      if(i===step)continue
      if(!inspect(s,new Set([list,cursor]),e=>{
        if((e.kind==='assign'&&named(e.target,cursor))||(i<step&&e.kind==='continue'))valid=false
        if(i<step&&e.kind==='index'&&named(e.obj,list)&&named(e.index,cursor)){current.push(e);return true}
        return e.kind==='id'&&e.name===cursor
      }))return false
    }
    if(!valid||!current.length)return false
    this.streams.set(binding,sep)
    this.streamLoops.set(loop,{list,sep,skip})
    head.forEach(e=>this.streamed.set(e,{sep,head:true}))
    current.forEach(e=>this.streamed.set(e,{sep,head:false}))
    return true
  }

  // Local split results with fixed numeric indices need no heap allocation.
  // Store absence as None so unused missing fields do not eagerly trap.
  split(binding:Binding,rest:Stmt[],sep:number,allowLen:boolean){
    if(allowLen&&this.stream(binding,rest,sep))return
    const accesses:[Index,number,boolean][]=[]
    const ok=inspect(rest,new Set([binding.name,'len']),e=>{
      if(e.kind==='index' && named(e.obj,binding.name) && e.index.kind==='lit' &&
         typeof e.index.value==='number' && !e.index.float && e.index.value<12){
        accesses.push([e,e.index.value,false])
        return true
      }
      if(allowLen&&e.kind==='index'&&named(e.obj,binding.name)&&e.index.kind==='binary'&&
         e.index.op==='-'&&call(e.index.left,'len')&&named(e.index.left.args[0],binding.name)&&
         e.index.right.kind==='lit'&&typeof e.index.right.value==='number'&&
         !e.index.right.float&&e.index.right.value>0&&e.index.right.value<=12){
        accesses.push([e,e.index.right.value-1,true])
        return true
      }
      return e.kind==='id' && e.name==='len' && binding.name!=='len'
    })
    if(!ok||!accesses.length||accesses.some(a=>a[2]!==accesses[0][2])){
      // If only element and length reads escape, keep offsets into the
      // original text instead of allocating one string descriptor per field.
      const indexes:Index[]=[]
      const uses=new Set([binding.name,'len'])
      if(binding.name==='len')return
      const onlyReads=inspect(rest,uses,e=>{
        if(e.kind==='index'&&named(e.obj,binding.name)&&noUse(e.index,new Set([binding.name]))){
          indexes.push(e);return true
        }
        if(allowLen&&call(e,'len')&&named(e.args[0],binding.name))return true
        if(e.kind==='member'&&e.field==='length'&&named(e.obj,binding.name))return true
        return e.kind==='id'&&e.name==='len'
      })
      if(onlyReads&&indexes.length){
        this.tables.set(binding,sep)
        indexes.forEach(e=>this.offsets.add(e))
      }
      return
    }
    const size=1+Math.max(...accesses.map(a=>a[1]))
    this.fields.set(binding,{size,sep,reverse:accesses[0][2]})
    for(const [x,index] of accesses)this.indexes.set(x,index)
  }

  // Fuse a private List<Str> with its terminal join. Only permit a literal
  // separator, reads of the element count, and append-only updates.
  join(binding:Binding,rest:Stmt[]){
    if(!binding.mutable||binding.value.kind!=='list'||binding.value.items.length)return
    const name=binding.name
    if(['join','len','push'].includes(name))return
    const tail=rest.at(-1)
    if(!tail||(tail.kind!=='return'&&tail.kind!=='expr'))return
    const final=tail.kind==='return'?tail.value:tail.expr
    if(!final||!call(final,'join')||!named(final.args[0],name))return
    const sep=final.args[1]
    if(sep.kind!=='lit'||typeof sep.value!=='string')return
    const writes:[Stmt,Expr][]=[]
    const reads:Call[]=[]
    const ok=inspect(rest.slice(0,-1),new Set([name,'push','join','len']),e=>{
      if(e.kind==='assign'&&named(e.target,name)&&call(e.value,'push')&&named(e.value.args[0],name)){
        if(!noUse(e.value.args[1],new Set([name])))return false
        writes.push([e,e.value.args[1]])
        return true
      }
      if(call(e,'len')&&named(e.args[0],name)){reads.push(e);return true}
      // Calls unrelated to the accumulator may still reference it in arguments.
      if(e.kind==='id'&&['len','push','join'].includes(e.name))return true
      return false
    })
    if(!ok||!writes.length)return
    this.buffers.set(binding,sep.value)
    for(const [node,value] of writes)this.pushes.set(node,value)
    for(const e of reads)this.lengths.add(e)
    this.joins.add(final)
  }
}
