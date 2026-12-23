"""Exercise the native release and verify failures never reach the backend."""

import subprocess as sp
from pathlib import Path
import tempfile
import random
import itertools

root = Path(__file__).resolve().parent
compiler = root / "genesis"
if not __debug__:
    raise SystemExit("assertions required")

with tempfile.TemporaryDirectory() as dir:
    tmp = Path(dir)
    source = tmp / "main.gen"

    def invoke(*args, ok=True):
        p = sp.run(
            [compiler, *args], capture_output=True, text=True, cwd=tmp, timeout=30
        )
        assert p.returncode == int(not ok), (args, p.stderr, p.stdout)
        return p.stdout if ok else p.stderr

    for d in (
        "verified",
        "pairs",
        "certified",
        "meter",
        "tiered",
        "samples",
        "native07",
        "transfer07",
    ):
        print(d, invoke("test", root.parent / "applications" / d).strip(), flush=True)
    source.write_text(r'test "parse" {assertEq(unwrapOr(parseIntOpt("\n5"),0),5)}')
    assert invoke("test", source) == "1 passed\n"
    negative = [
        "@f(x:I)I ensures result==x {if x>0 {if x==7 {return 6}} x}",
        "@f(xs:[I])I {for i,x in xs {if x>0 {return x}} 0}",
        "@f(xs:[I])I {n:=0 for i,x in xs invariant n==i {n+=2} n}",
        "@f(xs:[I])I {n:=0 for i,x in xs {n+=x} n}",
        "type Row { n:Int } @f(x:I)Row requires x>=0 ensures result.n>=0 decreases x {f(x)}",
        '@http(x:I)S!io{""}',
        '@http(a:S,b:S,c:S)S!io requires a=="GET" {b}',
        '@f()I=satAdd(9007199254740991,2) test "saturation" {assertEq(f(),2)}',
        "@f(x:I)I requires x!=0 {10/x} @main{f(0)}",
        r'test "bad parser" {assertEq(unwrapOr(parseIntOpt("\n5"),0),0)}',
        (root.parent / "applications/transfer07/main.gen")
        .read_text()
        .split("test ")[0]
        .replace("cents:b.cents+amount", "cents:b.cents"),
        "type Row { n:Int } @f(x:Row)I=x.n+1",
        "type Row { n:Int } @f(x:Row)B=x==x",
        "@f(x:I)I=x+1",
        "@f(x:I)I=x/0",
        "@f(x:I)I ensures result==x {if x==123456 {return 42} x}",
        "@f(x:I)I requires x>1 && x<1 {x}",
        "@f(xs:[I])I=xs[0]",
        "@f(xs:[I])I {ys:=xs ys[len(xs)]=0 1}",
        "@f(x:I)I requires x>2 {x} @main{f(0)}",
        "@f(x:I)I requires x>=0 ensures result==x decreases x {f(x)}",
        "@f(x:I)I requires x>=0 ensures result==x decreases x {if x==0 {return 1} f(x-1)+1}",
        "@f(x:I)I=f(x)",
        "@f(){while true {}}",
        "@f(){x:=1 while x>0 invariant x>=0 decreases x {x=x}}",
        "@f(){x:=1 while x>0 invariant x>=0 decreases x {x-=2}}",
        "@f(){x:=1 while x>0 invariant x>=2 decreases x {x-=1}}",
        "@f(){x:=9007199254740991 for i:0..1 {x+=1}}",
        "@f(){x:=0 for i:0..10000001 {x+=1}}",
        "@f(){x:=0 for i:0..3 {x+=x}}",
        "@f(){let n=2 n+=1}",
        "@f(n:I)I=sum(fill(n,n))",
        "@f(xs:[I])I=sum(xs)",
        '@f(s:S)S=readTextOr(s,"")',
        "@f()I=await g() @g()I=1",
        "async fn f()->Int {1} @main{f()}",
        '@main{} test "bad" {assert(false)}',
        "@unused()I ensures false {1} @main{}",
        "@f()I {let x:Bool=4 x}",
        "@f(a:I)I requires a>=0 {a} @main{f(-1)}",
        "@f(n:I)I requires n>0 ensures result>0 {if n>1 {return 1} 0}",
    ]
    (tmp / "bad.gen").write_text("@unsafe(x:I)I=x*x")
    negative.append('import "./bad.gen" @main{}')
    for src in negative:
        source.write_text(src)
        error = invoke("build", source, "-o", "artifact", ok=False)
        assert "native backend" not in error and not (tmp / "artifact").exists(), src
    for cmd in ["check", "prove", "ir", "test", "run"]:
        assert "E_UNPROVED" in invoke(cmd, source, ok=False)
    source.write_text('@main!io{for i,x in numbers("1 2 3") {print(x)}}')
    ir = invoke("ir", source)
    assert (
        "define internal i64 @fn_main" in ir
        and "br i1" in ir
        and "getelementptr i64" in ir
    )
    assert invoke("run", source) == "1\n2\n3\n"
    print(len(negative), "rejected before emission")
    source.write_text('import "./ok.gen" @main!io{print(absval(-1))}')
    (tmp / "ok.gen").write_text(
        "@absval(x:I)I ensures result>=0 {if x<0 {-x} else {x}}"
    )
    assert invoke("run", source) == "1\n"
    source.write_text("""@main!io{
      if tryWriteText("data","test"){print(readTextOr("data",""))}
      print(len(readBytesOrEmpty("data")))
      print(readTextOr("missing","default"))
    }""")
    assert invoke("run", source) == "test\n4\ndefault\n"
    source.write_text("@=pack(numbers(s))")
    invoke("build", source, "-o", "values")
    rng = random.Random(308)
    for n in [1, 2, 100, 10000]:
        xs = [rng.randint(-100000000, 100000000) for _ in range(n)]
        data = "\t ".join(map(str, xs))
        assert sp.check_output([tmp / "values"], text=True, input=data) == " ".join(
            map(str, xs)
        )
    for text in [
        "+12345678 -99999999 +0000000000001 100000000 -100000000",
        "01234567 98765432 000000012345678",
    ]:
        assert sp.check_output([tmp / "values"], text=True, input=text) == " ".join(
            map(str, map(int, text.split()))
        )
    for text in [
        "bad",
        "1234567x9",
        "00000000100000001",
        "12345678x",
        "1é345678",
        "123456789",
        "1:345678",
        "-",
        "+++1",
        "100000001",
        "-100000001",
        "1 2 3x",
        "+",
        "--1",
        "",
    ]:
        assert sp.check_output([tmp / "values"], text=True, input=text) == ""
    print("imports, file effects, decimal parser and buffered output passed")
    # Compare speculative scalar scans against materialized lists. A bad
    # final token must discard completed batches, including boolean changes.
    loop = """total:=7;last:=0;positive:=false
    for i,x in numbers(s)
    invariant total>=7-i*100000000 && total<=7+i*100000000
    invariant last>=0 && last<=i {
      total+=x; last=i+1;positive=x>0
    }
    if positive {total-=1}
    pack([total,last])"""
    for mode in ["scan", "materialized"]:
        body = (
            loop
            if mode == "scan"
            else "let xs=numbers(s);" + loop.replace("numbers(s)", "xs")
        )
        source.write_text("@{" + body + "}")
        assert ("@rt_scanNext" in invoke("ir", source)) == (mode == "scan")
        invoke("build", source, "-o", mode)
    for n in (0, 1, 1023, 1024, 1025, 2048, 10001):
        xs = [rng.randint(-100000000, 100000000) for _ in range(n)]
        text = " ".join(map(str, xs))
        for suffix in ("", "  ", " x", " 100000001"):
            expected = (
                "7 0"
                if suffix.strip()
                else f"{7 + sum(xs) - int(bool(xs) and xs[-1] > 0)} {n}"
            )
            for mode in ("scan", "materialized"):
                assert (
                    sp.check_output([tmp / mode], input=text + suffix, text=True)
                    == expected
                )
    assert sp.check_output([tmp / "scan"], input=b"1 " * 10000001) == b"7 0"
    source.write_text('@main!io{for i,x in numbers("1 2 invalid"){print(x)}}')
    assert "@rt_scanNext" not in invoke("ir", source) and not invoke("run", source)
    for offset in range(16378, 16388):
        for end, want in [
            (b"-13 +002 0 999", b"994 4"),
            (b"+", b"7 0"),
            (b"-1x", b"7 0"),
        ]:
            assert sp.check_output([tmp / "scan"], input=b" " * offset + end) == want
    assert sp.check_output([tmp / "scan"], input=b"1 -" + b"0" * 42000 + b"2") == b"6 2"
    print("streaming and fallback semantics passed")
    source.write_text(
        "@[total,positive,peak]{total+=x;if x>0 {positive+=1} peak=max(x,peak)}"
    )
    explanation = invoke("prove", source)
    assert (
        "positive <= 0 + 1*i" in explanation
        and "total >= 0 - 100000000*i" in explanation
    )
    invoke("build", source, "-o", "inferred")
    assert sp.check_output([tmp / "inferred"], input=b"5 -10 15 1") == b"11 3 15"
    for bad in [
        "@[a=9007199254740991]{a+=1}",
        "@[n]{n+=1;assert(n<2)}",
        "@[a]{a+=x*x}",
        "@[n]{if i==9000 {n=1/0}}",
        "@f(xs:[I])I ensures result==0 {n:=0 for i,x in xs {n+=1} n}",
        "@[a]{a+=1} @bad(n:I)I=n/0",
    ]:
        source.write_text(bad)
        assert "E_UNPROVED" in invoke("build", source, "-o", "invalid", ok=False)
        assert not (tmp / "invalid").exists()
    print("inference and 6 additional rejection checks passed")
    source.write_text(r"""@main!io{
      let d=table()
      for i,row in split("a,b\nc,d\ne,f,g,h,i,j,k,l","\n"){
        let cols=split(row,",")
        let key=item(cols,0)
        put(d,key,item(cols,1))
        print(len(cols))
      }
      print(lookup(d,"a")+lookup(d,"c")+lookup(d,"e"))
    }""")
    ir = invoke("ir", source)
    assert (
        "@rt_cursor" in ir
        and "@rt_splitLocal" in ir
        and "call void @llvm.lifetime.end" in ir
    )
    assert invoke("run", source) == "2\n2\n8\nbdf\n"
    source.write_text(r"""@main!io{
       kept:=""; fields:=split("",","); title:=""
       for i,row in split("first,one\nsecond,two","\n"){
         let parts=split(row,",")
         let vals=split(row,",")
         if i==0 {kept=row;fields=parts;title=item(vals,1)}
       }
       print(kept);print(item(fields,0));print(title)
       let d=table();put(d,"x","old");let old=lookup(d,"x");put(d,"x","new");print(old)
       collect(d,"x",7);let xs=column(d,"x");collect(d,"x",8);print(xs)
    }""")
    assert "@rt_cursor" not in invoke("ir", source)
    assert invoke("run", source) == "first,one\nfirst\none\nold\n7\n"
    source.write_text(r"""@main!io{
      for i,x in split("a||b||||","||"){print(x)}
      for j,y in split("ab",""){print(y)}
      print(nat("9007199254740992",9007199254740991))
      print(nat("0009",9))
    }""")
    assert invoke("run", source) == "a\nb\n\n\na\nb\n-1\n9\n"
    print("temporary lifetimes, escaping snapshots and delimiters passed")

    cap = """@cap(xs:[I])[I]
      requires len(xs)<=100000
      ensures len(result)==len(xs)
      ensures forall(k,len(result),result[k]==max(0,xs[k]))
    {
      out:=xs
      for i,x in xs
        invariant len(out)==len(xs)
        invariant forall(k,i,out[k]==max(0,xs[k]))
      {out[i]=max(0,x)}
      out
    }
    @main!io{print(cap([3,-1,7]))}"""
    source.write_text(cap)
    assert invoke("run", source) == "3 0 7\n"
    for bad in [
        cap.replace("out[i]=max(0,x)", "out[i]=x"),
        cap.replace("result[k]", "result[k+1]"),
        "@f()I ensures forall(k,-1,true){1}",
        "@f(k:I)I ensures forall(k,1,k==0){k}",
        "@f()B{forall(k,4,true)}",
        "@f()I ensures forall(k,1,foo(k)==0){1} @foo(n:I)I=n",
        '@f()I=len(lines("data"))',
        '@[a] rows(","){a+=num(1,9007199254740991)}',
    ]:
        source.write_text(bad)
        assert "Genesis rejected" in invoke("build", source, "-o", "invalid", ok=False)
        assert not (tmp / "invalid").exists()
    print("quantified list contract and 8 additional rejections passed")
    source.write_text(r'@[n,total] rows(","){n+=1;total=satAdd(total,num(1,9999))}')
    assert "@rt_input" not in invoke("ir", source)
    invoke("build", source, "-o", "rows")
    for data, want in [
        (b"", b"0 0"),
        (b" \n\n", b"0 0"),
        (b"a,4\r\nb,5", b"2 9"),
        (b"x" * 130001 + b",4\na,7,2,3,4,5,6,7,8\n", b"2 11"),
    ]:
        assert sp.check_output([tmp / "rows"], input=data) == want
    source.write_text(r'@{a:="";for i,line in split(s,"\n"){if i==0 {a=line}} a}')
    assert "@rt_input" in invoke("ir", source)
    invoke("build", source, "-o", "retain")
    assert sp.check_output([tmp / "retain"], input=b"first\nsecond") == b"first"
    (tmp / "rows.txt").write_bytes(b"a\r\nb\na\n")
    source.write_text(r"""@main!io{
      let d=table()
      for i,row in lines("rows.txt"){append(d,row,str(i));collect(d,row,i)}
      let old=built(d,"a");append(d,"a","x")
      print(old);print(built(d,"a"));print(sortedColumn(d,"a"));print(built(d,""))
    }""")
    assert "@rt_fileCursor" in invoke("ir", source)
    assert invoke("run", source) == "02\n02x\n0 2\n3\n"
    source.write_text(r"""@main!io{
      saved:=""
      for i,row in lines("rows.txt"){if i==1 {saved=row}}
      print(saved);print(len(lines("rows.txt")))
    }""")
    assert "@rt_fileCursor" not in invoke("ir", source)
    assert invoke("run", source) == "b\n4\n"
    print(
        "streamed rows, CRLF, long records, stable table keys and escaping rows passed"
    )
    source.write_text(r"""@main!io{
      print("rows="+query(":memory:","SELECT 2 AS n",""))
      print("bad="+query(":memory:","invalid sql",""))
    }""")
    assert "@rt_prefixedQuery" in invoke("ir", source)
    assert invoke("run", source) == 'rows=[{"n":2}]\nbad=null\n'
    print("prefixed SQLite responses and failure fallback passed")
    # Inner file scans return scalar records. Each reader must release its own
    # objects without invalidating the caller's path, summary or prior lists.
    (tmp / "manifest").write_text("rows.txt\nrows.txt\n")
    source.write_text(r"""type Stats { n:I }
    @count(path:S)Stats!io{
      n:=0
      for i,line in lines(path){if trim(line)!="" {n+=1}}
      Stats{n:n}
    }
    @main!io{
      let old=[44];total:=0
      for i,path in lines("manifest"){
        if path!="" {let info=count(path);total=satAdd(total,info.n)}
      }
      print(old);print(total)
    }""")
    assert invoke("ir", source).count("call i64 @rt_fileCursor") == 2
    assert invoke("run", source) == "44\n6\n"
    source.write_text(r"""@store(d:D,x:S)I{put(d,"value",x);1}
    @main!io{let d=table()
      for i,line in lines("rows.txt"){if i==0{let count=store(d,line)}}
      print(lookup(d,"value"))
    }""")
    assert "@rt_fileCursor" not in invoke("ir", source)
    assert invoke("run", source) == "a\n"
    print("nested reader arenas and escaping helper arguments passed")
    source.write_text(r"""@checked(x:I)I ensures result==x {
        if x>0 {if x==7 {return 7} if x==9 {return 9}}
        x
    }
    @main!io{
      let t=table()
      print(checked(7));print(checked(9));print(checked(-9))
      bump(t,"a",9007199254740991);bump(t,"a",1);bump(t,"a",-3)
      print(tally(t,"a"));print(tally(t,"missing"))
      collect(t,"a",65535);collect(t,"a",1)
      print(columnRank(t,"a",0,9));print(columnSum(t,"a"))
      collect(t,"a",65536);collect(t,"a",-8)
      print(columnSize(t,"a"));print(columnMax(t,"a",0))
      print(columnRank(t,"a",1,9));print(columnRank(t,"a",4,9))
      print(pack(column(t,"a")));print(columnSum(t,"a"))
      print(ceilMulDiv(9007199254740991,9007199254740990,9007199254740991))
      print(ceilMulDiv(9007199254740991,2,1))
      print(ceilMulDiv(2,4,3));print(ceilMulDiv(2,2,0));print(ceilMulDiv(-1,1,1))
      let v="quoted\"";print("first"+v+"middle"+v+"end")
    }""")
    assert invoke("run", source).splitlines() == [
        "7",
        "9",
        "-9",
        "999999999999997",
        "0",
        "1",
        "65536",
        "4",
        "65536",
        "1",
        "9",
        "65535 1 65536 -8",
        "131064",
        "9007199254740990",
        "9007199254740991",
        "3",
        "-1",
        "-1",
        'firstquoted"middlequoted"end',
    ]
    print(
        "nested exits, counters, rank snapshots, rounded products and string joins passed"
    )
    # Let row-local parsing and formatting release intermediate storage while
    # table values and snapshots survive buffer reuse and dictionary updates.
    source.write_text(r"""@round(x:I)I{ceilMulDiv(x,13,10)}
    @render(f:T)S{pack([round(nat(item(f,1),100)),len(f)])}
    @{
      let d=table()
      for i,line in split(s,"\n"){
        let f=words(line)
        if len(f)>1 {
          put(d,item(f,0),render(f))
          if i==0 {put(d,"old",lookup(d,"k"))}
        }
      }
      lookup(d,"old")+" "+lookup(d,"k")+" "+lookup(d,"z")
    }""")
    ir = invoke("ir", source)
    assert "@rt_input" not in ir and "@rt_putCopy" in ir
    invoke("build", source, "-o", "stream-table")
    data = b"k 10\nz 25\n" + b"k 1\n" * 25000 + b"k 2\n"
    assert sp.check_output([tmp / "stream-table"], input=data) == b"13 2 3 2 33 2"
    print("streamed text helpers and retained dictionary snapshots passed")
    # A materialized sequence outlives each row's temporary arena. Exercise
    # rehash, long and empty keys, overwritten values and mixed column data.
    source.write_text(r"""@{
      #data
      $data[""]="empty"
      let old=keys(data)
      let rows=split(s,"\n")
      for row in rows {
        let f=words(row)
        if len(f)==2 {
          let key=item(f,0)
          $data[key]=item(f,1)
          ?data[key]+=1
          collect(data,key,1)
          append(data,key,".")
        }
      }
      let first=$data["a"]
      $data["a"]="new"
      first+$data["a"]+$data[""]+built(data,"a")+pack([len(old),len(keys(data)),?data["a"],columnSum(data,"a")])
    }""")
    ir = invoke("ir", source)
    assert "@rt_restoreRow" in ir and "@rt_putCopy" in ir
    invoke("build", source, "-o", "compact")
    data = (
        "a one\n"
        + "X" * 5000
        + " long\n"
        + "".join(f"k{i} v{i}\n" for i in range(5000))
        + "a two"
    )
    assert (
        sp.check_output([tmp / "compact"], input=data, text=True)
        == "twonewempty..1 5003 2 2"
    )
    source.write_text(
        r"""@{let rows=words(s); saved:="";for row in rows {saved=row+"!"} saved}"""
    )
    assert "@rt_restoreRow" not in invoke("ir", source)
    for bad in [
        '@{#d;?d["x"]+="bad";""}',
        '@{#d;$d["x"]=1;""}',
        '@{#d;?d["x"]+=1/0;""}',
        '@{#d;d=table();""}',
    ]:
        source.write_text(bad)
        invoke("build", source, "-o", "forbidden", ok=False)
        assert not (tmp / "forbidden").exists()
    print("compact dictionaries, rollback, escaping text and syntax rejection passed")
    source.write_text(r"""@{
      #d
      for line in split(s,"\n"){
        let f=words(line)
        append(d,"out",f[0]+":"+f[7]+":"+f[-1]+"\n")
      }
      built(d,"out")
    }""")
    ir = invoke("ir", source)
    assert "@rt_wordsLocal" in ir and "call i64 @rt_append(" not in ir
    invoke("build", source, "-o", "output")
    assert (
        sp.check_output([tmp / "output"], input=b"x\na b c d e f g h\n")
        == b"x::\na:h:\n::\n"
    )
    source.write_text(
        r"""@{#d;append(d,"a",s);if s=="x"{return "error"}built(d,"a")}"""
    )
    assert "call i64 @rt_append(" in invoke("ir", source)
    invoke("build", source, "-o", "early")
    assert sp.check_output([tmp / "early"], input=b"x") == b"error"
    source.write_text(r"""@{
      #d
      ?d["abcdefg"]+=-15
      $d["abcdefg"]="first"
      let snap=$d["abcdefg"]
      $d["abcdefg"]="second"
      ?d["abcdefg"]+=2
      $d["abcdefgh"]="long"
      ?d["abcdefgh"]+=-4
      append(d,"abcdefgh","b")
      ?d[""]+=-9007199254740991
      snap+$d["abcdefg"]+$d["abcdefgh"]+built(d,"abcdefgh")+pack([?d["abcdefg"],?d["abcdefgh"],?d[""]])
    }""")
    invoke("build", source, "-o", "mixed")
    assert (
        sp.check_output([tmp / "mixed"], input=b"")
        == b"firstsecondlongb-13 -4 -1000000000000000"
    )
    source.write_text("@{let a=words(s);a[true]}")
    invoke("check", source, ok=False)
    print(
        "local word spans, output guards, compact mixed entries and typed token indexing passed"
    )

    source.write_text(r'''@{
      #o
      for i,f in rows(s){
        if len(f)==0 {o<<"blank\n"}
        else if edge("x a b\ny c\nx z",f[0],f[1]) {
          o<<pack([i,flag(oneOf(f[1],"a z")),nat(f[2])])+"\n"
        } else {o<<"no\n"}
      }
      text(o)+numbered(window(words("zero a b c"),1,10),2)
    }''')
    invoke("build",source,"-o","compact14")
    assert sp.check_output([tmp/"compact14"],input=b"x a 12\r\nx z x\ny c 3\nx aa 1\n")==b"0 1 12\n1 1 -1\n2 0 3\nno\nblank\n0 a b\n1 c"
    for bad in ["@{#a;a<<1;text(a)}","@{str(nat(s,9007199254740991)+1)}",
                "@{for f in rows(s){assert(len(f)>0)} s}",
                "@{str(flag(2))}",'@{numbered(s,1)}']:
        source.write_text(bad)
        invoke("build",source,"-o","artifact",ok=False)
        assert not (tmp/"artifact").exists()
    # Projection includes non-consecutive and missing fields. Compare
    # against ordinary independent tables by making one reference escape.
    join = r'''@{
      let lines=split(s,"\n")
      #n,x,y,out
      for i,line in lines {
        let f=words(line)
        if i>=1 && len(f)>0 {
          let key=f[0]+f[1]
          ?n[key]+=2
          $x[key]=f[4]
          $y[key]=f[2]
        }
      }
      for id in words(lines[0]){
        let k="P"+id
        out<<str(?n[k])+":"+$x[k]+":"+$y[k]+"\n"
      }
      text(out)
    }'''
    ids = ["q"*i for i in range(1,45)] + [str(i) for i in range(200)]
    observations = ["P "+k+" "+str(i)+" _ "+k for i,k in enumerate(ids)]
    observations += ["P q dup", "P qq", "P q latest _ newer", "P", ""]
    data = (" ".join(ids+["absent"])+"\n"+"\r\n".join(observations)).encode()
    expected = {}
    for line in observations:
        f = line.split()+[""]*5
        k = f[1]
        expected[k] = (expected.get(k,(0,))[0]+2,f[4],f[2])
    want = "".join("%d:%s:%s\n"%expected.get(k,(0,"","")) for k in ids+["absent"])
    for mode,program in [
        ("fused",join),
        ("aliased",join.replace("for i,line","let alias=x;for i,line")),
        ("incremental",join.replace("let key=", "let delta=2;let key=").replace("+=2","+=delta")),
        ("streamed",join.replace("in lines",r'in split(s,"\n")')),
    ]:
        source.write_text(program)
        ir = invoke("ir",source)
        assert ("@rt_ingest" in ir)==(mode=="fused")
        assert ("@rt_findPair" in ir)==(mode!="aliased")
        invoke("build",source,"-o",mode+"14")
        assert sp.check_output([tmp/(mode+"14")],input=data).decode()==want
    print("row binding, business rules, projection fusion and join fallbacks passed")

    # Inference proposes contracts. Both body and every caller are checked.
    source.write_text(r'''@twice(n)=n*2
    @sum7(t:T)I ensures result==7*len(t) {
      total=0
      for x in t {total+=7}
      total
    }
    @{
      a=words(s)
      if len(a)>0 {first=a[0];emit(first,twice(4),sum7(a))}
      for i,k in a {emit(i,k)}
    }''')
    report = invoke("prove",source)
    assert "inferred twice requires" in report and "7*" in report
    invoke("build",source,"-o","simple")
    assert sp.check_output([tmp/"simple"],input=b"x y")==b"x 8 14\n0 x\n1 y\n"
    assert sp.check_output([tmp/"simple"],input=b"")==b""
    for bad in (
        "@twice(n)=n*2 @main{twice(9007199254740991)}",
        "@f(n)=n+1 @g(n:I)I=f(n)",
        "@f(n)=1/n",
        "@f(n:I)I=n+1",
        "@f(n:I)I{n=1;n}",
        "@{let x=3;x=4;emit(x)}",
        "@{x=1;x=s;emit(x)}",
        "@{if s==s {x=5} emit(x)}",
        "@{for k in words(s){k=s} s}",
        "@{for k in words(s){x=3} emit(x)}",
        "@{emit(nat(s)*10)}",
        "@{emit(true)}",
    ):
        source.write_text(bad)
        invoke("build",source,"-o","artifact",ok=False)
        assert not (tmp/"artifact").exists()
    print("inferred helper domains, adaptive loop bounds, scopes and emit checks passed")

    # All signed field widths, mixed delimiters and malformed bytes must
    # agree with the materialized reference, including batch rollback.
    atoms = ["0","9","01","42","999","-4","-09","-73","+3","+01"]
    dense = " ".join(" ".join(xs) for xs in itertools.product(atoms,repeat=3))
    for data in [dense, dense.replace(" ", "\t"), dense+" -1000 42",
                 dense+" 42\r\n-42", "1 2 3 "*12000+"-101"]:
        values = list(map(int,data.split()))
        expected = f"{7+sum(values)-int(values[-1]>0)} {len(values)}".encode()
        assert sp.check_output([tmp/"scan"],input=data.encode())==expected
    for bad in [b"-",b"--1",b"1-2",b"0x3",b"3\x00",b"\xff",b"\x801"]:
        for pos in range(12):
            data = b"2 "*pos+bad+b" 3 4 -5 16 701 35 "*3
            assert sp.check_output([tmp/"scan"],input=data)==b"7 0"
    print("vector decimal parsing, malformed tokens and rollback passed")
    source.write_text(r'''@{
      source=split(s,"\n")
      data=indexRows(source,1,2)
      ?hits,misses
      ?hits["ok"]=4
      ?hits["ok"]+=1
      #states
      ids=words("a b a")
      selected=[]
      if len(ids)>1 {selected=window(ids,0,2)}
      emit(repeatAt(ids),missingAt(ids,words("a")),len(selected),
           ?data["x y"],$data["x y"],tallies(hits,"ok absent"))
      ok=advance(states,"a","red","bad","red green")
      emit(flag(ok),$states["a"])
      emit(flag(advance(states,"a","red","green","red green")),$states["a"])
      emit(missingAt(ids,ids),repeatAt(selected),?data["xy z"],?data["x yz"])
    }''')
    invoke("build",source,"-o","library")
    data=b"x y skipped\nx y a\nx\nx   y b\nxy z 2\nx yz 3\n"
    assert sp.check_output([tmp/"library"],input=data)==(
        b"2 1 2 2 x   y b 5 0\n0 red\n1 green\n3 2 1 1\n")
    source.write_text(r'''@{
      #d
      for i,x in numbers(s) {collect(d,"k",x)}
      emit(columnRank(d,"k",234,-1),columnRank(d,"k",0,-1),
           getInt(column(d,"k"),0,-1))
    }''')
    invoke("build",source,"-o","rank15")
    for limit in (25,5000,100000):
        xs=[rng.randrange(limit) for _ in range(1024)]
        assert sp.check_output([tmp/"rank15"],input=" ".join(map(str,xs)).encode())==(
            f"{sorted(xs)[234]} {min(xs)} {xs[0]}\n".encode())
    print("indexed rows, selection, state transitions and rank snapshots passed")

    # A name set on every continuing path stays visible after the branch.
    source.write_text(r'''@pick(x:I)I requires 0<=x<=9 ensures 1<=result<=10 {
      if x==0 {n=10} elif x==1 {if x>5 {n=1} else {n=2}} else {n=x}
      n
    }
    @{
      f=words(s)
      m=f[0]
      if m=="all" {t=f z=true}
      elif m=="none" {return "none"}
      elif m=="first" {
        k=nat(f[1])
        if not 0<=k<=len(f) {return "range"}
        t=window(f,0,k)
        z=false
      } else {return "bad"}
      for x in t {
        if len(x)>3 {c="long" w=1} else {c="short" w=2}
        ?n[c]+=w
      }
      emit(len(t),flag(z),tallies(n,"long short"),pick(1))
    }''')
    invoke("build",source,"-o","paths")
    for data,want in ((b"all abcd",b"2 1 1 2 2\n"),(b"first 2 abcd",b"2 0 1 2 2\n"),
                      (b"none",b"none"),(b"first x",b"range"),(b"",b"bad")):
        assert sp.check_output([tmp/"paths"],input=data)==want
    for bad in (
        '@{if s=="a" {n=1} emit(n)}',
        '@{if s=="a" {n=1} elif s=="b" {n=2} emit(n)}',
        '@{if s=="a" {n=1} else {n="x"} emit(n)}',
        '@{if s=="a" {n=1} else {let n=2} emit(n)}',
        '@{if s=="a" {for x in words(s) {n=1}} else {n=2} emit(n)}',
        '@f(x:I)I ensures result>0 {if x>0 {n=x} else {n=0} n}',
    ):
        source.write_text(bad)
        invoke("build",source,"-o","artifact",ok=False)
        assert not (tmp/"artifact").exists(), bad
    source.write_text('@{if s=="a" {n=1 emit(n)} else {n=2 emit(n)} n="later" emit(n)}')
    invoke("build",source,"-o","sibling")
    assert sp.check_output([tmp/"sibling"],input=b"a")==b"1\nlater\n"
    print("branch results, early exits and 6 scope rejections passed")

    # Counters stop at 10^15, so ordinary sums of reads stay provable.
    source.write_text(r'''@{
      ?t["a"]=9007199254740991
      ?t["b"]-=9007199254740991
      ?t["c"]+=nat("1000000000000000")
      ?t["c"]+=nat("1000000000000000")
      ?t["d"]=5
      ?t["d"]-=7
      emit(?t["a"],?t["b"],?t["c"],?t["d"]-?t["a"]-?t["b"]-1)
      emit(nat("1000000000000001"),nat("1000000000000001",9007199254740991))
    }''')
    invoke("build",source,"-o","counters")
    assert sp.check_output([tmp/"counters"],input=b"")==(
        b"1000000000000000 -1000000000000000 1000000000000000 -3\n-1 1000000000000001\n")

    # Ordering agrees with Python's stable sort on integers and text.
    source.write_text(r'''@{
      for [p,x:0..99,y:0..9] in rows(s,2) by -x,p {
        if x<0 {continue}
        emit(p,x,y)
        ?n[p]+=1
        $last[p]=str(y)
      }
      emit("-")
      for i,p in sortedKeys(n) by ?n[p],$last[p] {emit(i,p)}
      for f in rows(s,2) by len(f) {log<<str(len(f))}
      emit(text(log))
    }''')
    invoke("build",source,"-o","ordered")
    for size in (0,1,7,400,5000):
        rows=[]
        for _ in range(size):
            rows.append(rng.choice(["", "  ", f"p{rng.randrange(40)} {rng.randrange(105)} {rng.randrange(9)}",
                                    f"key{rng.randrange(9)}longer {rng.randrange(99)} {rng.randrange(9)}"]))
        good=[r.split() for r in rows if r.strip() and int(r.split()[1])<100]
        good=sorted(good,key=lambda r:(-int(r[1]),r[0]))
        count,last={},{}
        for p,x,y in good: count[p]=count.get(p,0)+1; last[p]=y
        want=["%s %s %s"%tuple(r) for r in good]+["-"]
        want+=[f"{i} {p}" for i,p in enumerate(sorted(sorted(count),key=lambda p:(count[p],last[p])))]
        tail=sorted(len(r.split()) for r in rows)
        got=sp.check_output([tmp/"ordered"],input="\n".join(["junk 1","more"]+rows).encode()).decode().split("\n")
        text="".join(map(str,tail)) or "0"*(size==0)
        # Splitting text after the skipped lines yields no row when none remain.
        assert got[:-2]==want and got[-2]==("" if size==0 else text), (size, got[-3:], text)

    # Capped products match exact arithmetic and a table may share a name
    # with a field, a loop variable or a local.
    source.write_text(r'''@{
      total=0
      for i,[kind,a,b,d] in rows(s) {
        x=nat(a) y=nat(b) z=nat(d)
        emit(mul(x,y),mul(0-x,y),mulDiv(x,y,z),mulDivUp(x,y,z),mulDiv(x,y,7)+mulDivUp(x,y,7)-mul(x,y))
        ?i[kind]+=1
        $kind[kind]=a
        ?total["n"]+=1
        total=i
      }
      for k in sortedKeys(i) {emit(k,?i[k],$kind[k],flag(k in kind))}
      emit(total,?total["n"],mulDiv(5,5,0),mulDiv(0-1,5,1))
    }''')
    invoke("build",source,"-o","products")
    cap=10**15
    clip=lambda v:max(-cap,min(cap,v))
    data=[(rng.choice("pq"),*(rng.choice((0,1,7,999,10**9,10**15,rng.randrange(10**rng.randrange(1,16)))) for _ in range(3))) for _ in range(400)]
    want,seen=[],{}
    for k,x,y,z in data:
        down=lambda d:clip(x*y//d) if d else -1
        up=lambda d:clip(-(-x*y//d)) if d else -1
        want.append(f"{clip(x*y)} {clip(-x*y)} {down(z)} {up(z)} {down(7)+up(7)-clip(x*y)}")
        seen[k]=(seen.get(k,(0,))[0]+1,x)
    want+=[f"{k} {n} {x} 1" for k,(n,x) in sorted(seen.items())]+[f"399 400 -1 -1"]
    got=sp.check_output([tmp/"products"],input="\n".join(" ".join(map(str,r)) for r in data).encode()).decode()
    assert got=="\n".join(want)+"\n"
    source.write_text(r'''@down(a:I,b:I)I requires 0<=a<=9999 and 0<=b<=9999
      ensures result*7<=a*b and result*7>a*b-7 {mulDiv(a,b,7)}
    @times(a:I,b:I)I requires 0<=a<=9999 and 0<=b<=9999 ensures result==a*b {mul(a,b)}
    test "exact" {assertEq(down(3,5),2) assertEq(times(3,5),15)}''')
    assert invoke("test",source)=="1 passed\n"
    for bad in (
        "@f(a:I,b:I)I requires 0<=a<=9999 and 0<=b<=9999 ensures result*7>=a*b {mulDiv(a,b,7)}",
        "@f(a:I,b:I)I ensures result==0-1 or result>0 {mulDiv(a,b,7)}",
        "@f(a:I,b:I)I requires a>=0 and b>=0 ensures result==a*b {mul(a,b)}",
        "@{?n[s]+=1 emit(5/?n[s])}",
        "@{x=1 $x[s]=s emit(sortedKeys(x)+1)}",
    ):
        source.write_text(bad)
        invoke("build",source,"-o","artifact",ok=False)
        assert not (tmp/"artifact").exists(), bad
    print("capped products, separate table names and 5 rejections passed")
    source.write_text(r'''@{
      line=""
      for i,w in words(s) {
        if w=="-" {continue}
        line+=w+","
        $t[str(i%2)]+=w
        $t["n"+w]+=str(i)+";"
      }
      emit(line,$t["0"],$t["1"])
      for k in sortedKeys(t) {emit(k,$t[k])}
    }''')
    invoke("build",source,"-o","append")
    tokens=[rng.choice(("-","a","B","cc"*20)) for _ in range(300)]
    line,table="",{}
    for i,w in enumerate(tokens):
        if w=="-":
            continue
        line+=w+","
        for k,v in ((str(i%2),w),("n"+w,f"{i};")):
            table[k]=table.get(k,"")+v
    got=sp.check_output([tmp/"append"],input=" ".join(tokens).encode()).decode()
    assert got=="\n".join([f"{line} {table['0']} {table['1']}"]+[f"{k} {v}" for k,v in sorted(table.items())])+"\n"
    for bad in (
        "@{$t[s]+=1 emit($t[s])}",
        "@{$t[s]-=s emit($t[s])}",
        "@{x=s x+=1 emit(x)}",
        "@{x=s x-=s emit(x)}",
    ):
        source.write_text(bad)
        invoke("build",source,"-o","artifact",ok=False)
        assert not (tmp/"artifact").exists(), bad
    print("text appends and 4 rejections passed")
    # Bounds next to an unrelated nonlinear fact once took the verifier close to
    # a minute and could crash the solver when its timeout fired.
    source.write_text(r'''@{
      l=split(s,"\n")
      rate=nat(trim(l[0]),20000)
      for [side,id,p:1..1000000,q:1..10000,kind] in rows(s,1) {
        if min(p,q)<1 {emit("bad",id) continue}
        if side=="buy" {sign=1 other="sell"} else {sign=0-1 other="buy"}
        ?left[id]=q
        ?price[id]=p
        if kind=="all" {
          ?z["can"]=0
          for o in words($book[other]) {if ?left[o]>0 and ?key[o]<=sign*p {?z["can"]+=?left[o]}}
          if ?z["can"]<q {emit("killed",id) continue}
        }
        for o in words($book[other]) by ?key[o] {
          if ?left[o]>0 and ?left[id]>0 and ?key[o]<=sign*p {
            k=min(?left[o],?left[id])
            value=mul(k,?price[o])
            fee=min(value,mulDivUp(value,max(0,rate),10000))
            ?left[o]-=k
            ?left[id]-=k
            ?z["fees"]+=fee
            ?z["sum"]+=value
            emit(id,o,k,fee)
          }
        }
        if ?left[id]>0 {$book[side]+=" "+id ?key[id]=0-sign*p}
      }
      emit(?z["fees"],?z["sum"]/max(1,?z["fees"]))
    }''')
    sp.run([root/"genesis","build",source,"-o",tmp/"nonlinear"],check=True,capture_output=True,timeout=30)
    got=sp.check_output([tmp/"nonlinear"],input=b"25\nsell a 100 5\nsell b 99 2\nbuy c 100 9 all\nbuy d 100 4 all\nbuy e x 1\n").decode()
    assert got=="killed c\nd b 2 1\nd a 2 1\nbad e\n2 199\n"
    source.write_text(r'''@{
      for [id,q:1..1000,c:0..1000000] in rows(s) {
        u=max(0,min(q,?sold[id]))
        ?sold[id]+=1-u
        ?val[id]+=0-u*c
        ?prof[id]+=0-u*c
      }
      for id in sortedKeys(sold) {emit(id,?sold[id],?val[id],?prof[id])}
    }''')
    sp.run([root/"genesis","build",source,"-o",tmp/"twice"],check=True,capture_output=True,timeout=30)
    assert sp.check_output([tmp/"twice"],input=b"a 5 10\na 5 10\na 1 7\n").decode()=="a 1 -17 -17\n"
    print("bounds beside nonlinear facts passed")

    # Every path through continue matches the same program in Python.
    source.write_text(r'''@{
      for i,[a,b:0..9] in rows(s) {
        if b<0 {emit(i,"skip") continue}
        if a=="x" {
          if b>5 {continue}
          k=1
        } elif a=="y" {k=2} else {if b==0 {continue} k=3}
        ?t[a]+=k
        for w in words("p q") {if w=="p" {continue} emit(i,a,k,w)}
      }
      emit(tallies(t,"x y z"))
    }''')
    invoke("build",source,"-o","skips")
    data=[(rng.choice("xyz"),rng.randrange(12)) for _ in range(300)]
    want,t=[],dict(x=0,y=0,z=0)
    for i,(a,b) in enumerate(data):
        if b>9: want.append(f"{i} skip"); continue
        if a=="x":
            if b>5: continue
            k=1
        elif a=="y": k=2
        else:
            if b==0: continue
            k=3
        t[a]+=k; want.append(f"{i} {a} {k} q")
    want.append(f"{t['x']} {t['y']} {t['z']}")
    assert sp.check_output([tmp/"skips"],input="\n".join(f"{a} {b}" for a,b in data).encode()).decode()=="\n".join(want)+"\n"
    for bad in (
        "@{continue}",
        "@{for w in words(s) {if w==s {continue emit(1)}}}",
        "@{for w in words(s) {if w==s {k=1} else {if w!=s {continue}} emit(k)}}",
        "@{for w in words(s) by words(w) {emit(w)}}",
        "@{for x in numbers(s) by x {emit(x)}}",
        "@{for w in words(s) by -w {emit(w)}}",
        "@{for f in rows(s,1,2) {emit(len(f))}}",
        "@{emit(?t[s]*10) ?t[s]=1}",
        "@{x=0 for w in words(s) {x+=?t[w] ?t[w]=1} emit(x)}",
        "@order_by(s:S)S=s @{order_by(s)}",
        "@{for [a:0..9] in rows(s) by 10/a {emit(a)}}",
    ):
        source.write_text(bad)
        invoke("build",source,"-o","artifact",ok=False)
        assert not (tmp/"artifact").exists(), bad
    print("counter limits, ordered loops, skipped rows and 11 rejections passed")

    # Genesis 1.6 surface forms expand to the ordinary checked language.
    source.write_text(r'''@cost(a,b)=ceilMulDiv(a,b*3,100)
    @{
      for i,[id,kg:1..500,zone:0..9] in rows(s) {
        if min(kg,zone)<0 {emit(i,id,"bad")}
        elif not 2<=kg<=499 or id in "x y" {emit(i,"edge")}
        else {
          c=cost(kg,zone+2)
          ?seen[id]+=1
          $last[id]=str(zone)
          log<<id
          emit(i,id,c+cost(kg,300)+25,max(kg,zone,7),satAdd(kg,zone,1))
        }
      }
      for id in sortedKeys(seen) {
        emit(id,?seen[id],flag($last[id] in "7 8 9"),flag(id not in seen),
             flag("zz" in seen),flag("zz" not in seen and true))
      }
      emit(text(log))
    }''')
    invoke("build",source,"-o","fields")
    data=b"a 5 3\n\n \t\nb 501 1\nb 0 1\nb 5 10\nb -1 1\nb\nx 9 9\nc 1 1\na 7 8 extra\r\nq 3 0"
    assert sp.check_output([tmp/"fields"],input=data)==(
        b"0 a 71 7 9\n3 b bad\n4 b bad\n5 b bad\n6 b bad\n7 b bad\n"
        b"8 edge\n9 edge\n10 a 91 8 16\n11 q 53 7 4\n"
        b"a 2 1 0 0 1\nq 1 0 0 0 1\naaq\n")
    source.write_text(r'''@inside(a:I,b:I,n:I)B ensures result==(a>=0 && a<b && b<=n) {0<=a<b<=n}
    @lowest(a:I,b:I,c:I)I ensures result<=a and result<=b and result<=c {min(a,b,c)}
    @bill(c:I,t:I)I requires 0<=c<=64000 and 0<=t<=90000
      ensures result>=0 {ceilMulDiv(504576*c+7,t,12800000)+1620}
    @half(x:I)I requires 0<=x<=100 ensures 2*result>=x {ceilMulDiv(x,1,2)}
    test "forms" {
      assert(inside(0,1,1)) assert(not inside(1,1,1))
    }''')
    assert invoke("test",source)=="1 passed\n"
    # A table first written inside a branch belongs to the whole function,
    # and each call starts with a fresh one.
    source.write_text(r'''@last(s:S)S {if s=="a" {$t["k"]="yes"} $t["k"]}
    @{emit(last("a"),last("b")+".")}''')
    invoke("build",source,"-o","implicit")
    assert sp.check_output([tmp/"implicit"],input=b"")==b"yes .\n"
    # Quotients are abstracted for sums, then recovered for exact contracts.
    source.write_text(r'''@rate(c,m)=504576*max(c,125)+83375*max(m,128)
    @part(c,m,t)=ceilMulDiv(rate(c,m),t,12800000)
    @exact(a:I,b:I)I requires 0<=a<=1000 and 0<=b<=1000
      ensures result*7>=a*b and result*7<a*b+7 {ceilMulDiv(a,b,7)}
    @{
      for [c:1..64000,t:1..86400,n:1..10] in rows(s) {
        if min(c,t,n)>0 {
          total=part(c,512,t)+2*part(c,512,300)+part(250,1024,t+720)+1620
          emit(total,total*n)
        }
      }
    }''')
    invoke("build",source,"-o","charge")
    assert sp.check_output([tmp/"charge"],input=b"100 60 3\n64000 86400 10")==(
        b"19964 59892\n221221984 2212219840\n")
    # A user function keeps its own arity and the fold leaves it alone.
    source.write_text('@min(a:I,b:I,c:I)I=b test "own min" {assertEq(min(1,2,3),2)}')
    assert invoke("test",source)=="1 passed\n"
    for bad in (
        "@{emit(?typo[s])}",                                   # read only table
        "@{for [a,b:5..2] in rows(s){emit(a,b)} }",            # empty range
        "@{for [a:0..99999999999999999] in rows(s){emit(a)} }",
        "@{for [a,a] in rows(s){emit(a)} }",
        "@{for [a] in words(s){emit(a)} }",
        "@{for [a:0..9] in rows(s){emit(a[0])} }",
        "@{for [a] in rows(s){n=1} emit(n)}",
        "@{for [a:0..9] in rows(s){emit(10/a)} }",             # may be zero
        "@{for [a:1..9] in rows(s){emit(10/(a+1))} }",         # -1 if invalid
        "@{for [a:0..9007199254740991] in rows(s){emit(a+1)} }",
        "@{if 1<nat(s)<3 {emit(1)} emit(2)}",                  # repeated call
        "@{if s in words(s) {emit(1)} emit(2)}",
        "@{x=1 if s in x {emit(1)} emit(2)}",
        "@{emit(min(1))}",
        "@f(c:I,t:I)I requires 0<=c and 0<=t {ceilMulDiv(c,t,2)+1}",
        "@f(a:I,b:I)I requires 0<=a<=99 and 0<=b<=99 ensures result*7>a*b {ceilMulDiv(a,b,7)}",
        "@f(a:I,b:I)I requires a<=99 and 0<=b<=99 ensures result>=0 {ceilMulDiv(a,b,7)}",
        "@f(a:I,b:I)I requires 0<=a<=99 and 0<=b<=99 {10/(ceilMulDiv(a,b,7)-14)}",
        "@g(x)=x*x @f(x)=g(x) @{emit(f(nat(s)))}",
        "@half(x:I)I requires 0<=x<=100 ensures 2*result==x {ceilMulDiv(x,1,2)}",
    ):
        source.write_text(bad)
        invoke("build",source,"-o","artifact",ok=False)
        assert not (tmp/"artifact").exists(), bad
    print("named fields, word operators, chained comparisons, implicit tables and 20 rejections passed")
