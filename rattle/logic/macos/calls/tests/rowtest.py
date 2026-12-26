#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""rowtest.py ANTT, in the laid out logic/macos/calls: holds each row of macOS's calls against this Mac.

AnTT evaluates the table, and a C program then calls each function in four ways, each time in a fresh setup:
 A, B  buffers in the middle of pages filled with 0xA5, then 0x5A: which bytes changed, and all of them inside outputs?
 G     each buffer ends where an unmapped page begins, at the row's size: does the call still succeed?
 R     as G, and each buffer that the row only reads lies in a read-only page.
 W     for each buffer that the row lets the call write: a read-only page over its start, then over its end, at every
       fourth byte. The call fails when it writes there, also when it writes the bytes that were there already. So this
       finds the first and the last byte written, against the whole buffer when the row says that its size is fixed.
It also takes the result against the row's limit.

It tries one set of arguments for each row, on this Mac's version of macOS, and proves nothing. It does not try
buffers that overlap, holes in the middle of what is written, or a failed write that the call doesn't report.
It also holds what each call did to the descriptor table against `Table.antt` of `../../descriptors`: the numbers
that it opened and closed, and those that got another file. It sees what these calls with these arguments did.

`mutate.py` runs it on wrong rows."""
import os, re, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))

# What is no fault. A call may leave part of an output as it was: F_GETPATH writes only the path and its zero, and
# `nanosleep` writes what is left of the time only when a signal ends it.
EXPECTED = {"fcntl_getpath": "FILLS LESS THAN CLAIMED", "nanosleep": "FILLS LESS THAN CLAIMED",
    # The vectored calls and the messages are wrong as rows, since the memory is a list's buffers. `Behaves` leaves them
    # out, and here they show that such a row is caught.
    "readv": "WRITES THROUGH A POINTER", "preadv": "WRITES THROUGH A POINTER", "recvmsg": "WRITES THROUGH A POINTER",
    "writev": "READS THROUGH A POINTER", "pwritev": "READS THROUGH A POINTER", "sendmsg": "READS THROUGH A POINTER"}

def parse(text):
 rows=[]
 for r in re.split(r"record \{\s*name\s*=\s*",text)[1:]:
    name=re.match(r'"(\w+)"',r)[1]; sym=re.search(r'symbol = "(\w+)"',r)[1]
    res=re.search(r"result = [\w.]*\b(\w+);",r)[1]
    ks=re.search(r"kinds = (.*?); test",r)[1]; ks=re.sub(r"\b[A-Z]\w*(\.\w+)*\.","",ks)
    ks=[k.strip() for k in ks.split("∷")]; rows.append((name,sym,res,[k for k in ks if k!="[]"]))
 return rows
R={} # name: (setup, args) ; an arg is a C expression for scalars, a string for paths, a filler statement on p for inputs, None for outputs
F='int f=mk("f.tmp","hello world");'
def S(names,setup,*args):
    for n in names.split(): R[n]=(setup,list(args))
S("read",F,"f",None,"11"); S("write",F,"f",'memcpy(p,"abcdefg",7)',"7"); S("pread",F,"f",None,"5","3"); S("pwrite",F,"f",'memcpy(p,"abcdefg",7)',"7","3")
S("openat","", "AT_FDCWD",'"n.tmp"',"O_RDWR|O_CREAT|O_NOCTTY|O_CLOEXEC","0644"); S("close",F,"f"); S("dup2",F+'dup2(open(".",O_RDONLY),9);',"f","9"); S("lseek",F,"f","3","0")
S("fstat",F,"f",None); S("fstatat",F,"AT_FDCWD",'"f.tmp"',None,"0"); S("fsync fcntl_fullfsync",F,"f"); R["fcntl_fullfsync"]=(F,["f","F_FULLFSYNC"])
S("ftruncate",F,"f","4"); S("flock",F,"f","LOCK_EX"); S("fchmod",F,"f","0600"); S("fchmodat",F,"AT_FDCWD",'"f.tmp"',"0600","0")
S("fchown",F,"f","getuid()","getgid()"); S("fchownat",F,"AT_FDCWD",'"f.tmp"',"getuid()","getgid()","0")
T="struct timespec q[2]={{1000,5},{2000,7}};"
S("futimens",F+T,"f","PUT(p,q,sizeof q)"); S("utimensat",F+T,"AT_FDCWD",'"f.tmp"',"PUT(p,q,sizeof q)","0")
S("mkdirat",'rmdir("d.tmp");',"AT_FDCWD",'"d.tmp"',"0755"); S("unlinkat",F,"AT_FDCWD",'"f.tmp"',"0"); S("renameat",F,"AT_FDCWD",'"f.tmp"',"AT_FDCWD",'"g.tmp"')
S("renameatx_np",F+'unlink("g.tmp");',"AT_FDCWD",'"f.tmp"',"AT_FDCWD",'"g.tmp"',"RENAME_EXCL"); S("linkat",F+'unlink("g.tmp");',"AT_FDCWD",'"f.tmp"',"AT_FDCWD",'"g.tmp"',"0")
S("symlinkat",'unlink("s.tmp");','"f.tmp"',"AT_FDCWD",'"s.tmp"'); S("readlinkat",'unlink("s.tmp");symlink("0123456789","s.tmp");',"AT_FDCWD",'"s.tmp"',None,"10")
S("fchdir",'int f=open(".",O_RDONLY);',"f"); S("chdir","",'"."')
S("getattrlistbulk",F+'int d=open(".",O_RDONLY); struct attrlist q={ATTR_BIT_MAP_COUNT,0,ATTR_CMN_NAME|ATTR_CMN_RETURNED_ATTRS|ATTR_CMN_OBJTYPE,0,0,0,0};',"d","PUT(p,&q,24)",None,"400","0")
S("fcntl_getfd",F,"f","F_GETFD"); S("fcntl_setfd",F,"f","F_SETFD","1"); S("fcntl_getfl",F,"f","F_GETFL"); S("fcntl_setfl",F,"f","F_SETFL","O_NONBLOCK")
S("fcntl_getpath",F,"f","F_GETPATH",None); S("fcntl_dupfd_cloexec",F,"f","F_DUPFD_CLOEXEC","9")
S("ioctl_tiocgeta",'int m,f; openpty(&m,&f,0,0,0);',"f","TIOCGETA",None); S("ioctl_fionbio",'int f=socket(1,1,0);',"f","FIONBIO","*(int*)p=1")
S("pipe","",None); S("fcopyfile_data",F+'int g=mk("g.tmp",""); lseek(f,0,0);',"f","g","0","COPYFILE_DATA")
S("poll",'int v[2]; pipe(v); struct pollfd q[3]={{v[0],POLLIN,0},{v[1],POLLOUT,0},{-1,0,0}};','PUT(p,q,sizeof q)',"3","0")
S("kqueue","")
K='int k=kqueue(); int v[2]; pipe(v); struct kevent q[2]; EV_SET(q,v[1],EVFILT_WRITE,EV_ADD|EV_RECEIPT,0,0,side); EV_SET(q+1,v[0],EVFILT_READ,EV_ADD|EV_RECEIPT,0,0,side+64); struct timespec z={0,0};'
# Events that wait to be taken: the pipe can be written and read.
W=K+'write(v[1],"x",1); q[0].flags=q[1].flags=EV_ADD; kevent(k,q,2,0,0,0);'
S("kevent",W,"k","0","0",None,"2","PUT(p,&z,16)"); S("kevent_change",K+"q[0].flags=q[1].flags=EV_ADD;","k","PUT(p,q,sizeof q)","2","0","0","0")
S("socket","","2","1","0"); S("socketpair","","1","1","0",None)
A='struct sockaddr_in q={16,2,0,{htonl(0x7f000001)}}; int f=socket(2,1,0);'; L=A+'bind(f,(void*)&q,16); listen(f,3); socklen_t n=16; getsockname(f,(void*)&q,&n); int c=socket(2,1,0);'
CC=L+'connect(c,(void*)&q,16);'
S("bind",A,"f","PUT(p,&q,16)","16"); S("connect",L,"c","PUT(p,&q,16)","16"); S("listen",A,"f","3"); Z="*(int*)p=128"
S("accept",CC,"f",None,Z); S("getsockname",L,"f",None,Z); S("getpeername",CC,"c",None,Z); S("shutdown",CC,"c","1")
U='struct sockaddr_in q={16,2,0,{htonl(0x7f000001)}}; int f=socket(2,2,0), g=socket(2,2,0); socklen_t n=16; bind(f,(void*)&q,16); getsockname(f,(void*)&q,&n);'
S("recvfrom",U+'sendto(g,"0123456789",10,0,(void*)&q,16);',"f",None,"10","0",None,Z); S("sendto",U,"g",'memcpy(p,"abcdefg",7)',"7","0","PUT(p,&q,16)","16")
for n,(l,o,sock) in {"error":("SOL_SOCKET","SO_ERROR",2),"broadcast":("SOL_SOCKET","SO_BROADCAST",2),"rcvtimeo":("SOL_SOCKET","SO_RCVTIMEO",2),"sndtimeo":("SOL_SOCKET","SO_SNDTIMEO",2),"nodelay":("IPPROTO_TCP","TCP_NODELAY",1),"ip_ttl":("0","IP_TTL",2),"ip_multicast_ttl":("0","IP_MULTICAST_TTL",2),"ip_multicast_loop":("0","IP_MULTICAST_LOOP",2),"ipv6_multicast_loop":("41","IPV6_MULTICAST_LOOP",6)}.items():
    S("getsockopt_"+n,f"int f=socket({'30' if sock==6 else '2'},{1 if sock==1 else 2},0);","f",l,o,None,Z)
for n,(l,o,sock,v,z) in {"reuseaddr":("SOL_SOCKET","SO_REUSEADDR",2,"*(int*)p=1",4),"broadcast":("SOL_SOCKET","SO_BROADCAST",2,"*(int*)p=1",4),"nosigpipe":("SOL_SOCKET","SO_NOSIGPIPE",2,"*(int*)p=1",4),
 "rcvtimeo":("SOL_SOCKET","SO_RCVTIMEO",2,"*(struct timeval*)p=(struct timeval){1,0}",16),"sndtimeo":("SOL_SOCKET","SO_SNDTIMEO",2,"*(struct timeval*)p=(struct timeval){1,0}",16),"nodelay":("IPPROTO_TCP","TCP_NODELAY",1,"*(int*)p=1",4),
 "ip_ttl":("0","IP_TTL",2,"*(int*)p=9",4),"ip_multicast_ttl":("0","IP_MULTICAST_TTL",2,"*(int*)p=9",4),"ip_multicast_loop":("0","IP_MULTICAST_LOOP",2,"*(int*)p=0",4),
 "ip_add_membership":("0","IP_ADD_MEMBERSHIP",2,"M",8),"ip_drop_membership":("0","IP_DROP_MEMBERSHIP",3,"M",8),"ipv6_v6only":("41","IPV6_V6ONLY",6,"*(int*)p=1",4),"ipv6_multicast_loop":("41","IPV6_MULTICAST_LOOP",6,"*(int*)p=0",4),
 "ipv6_add_membership":("41","IPV6_JOIN_GROUP",6,"N",20),"ipv6_drop_membership":("41","IPV6_LEAVE_GROUP",7,"N",20)}.items():
    su=f"int f=socket({'30' if sock>5 else '2'},{1 if sock==1 else 2},0); struct ip_mreq m={{{{htonl(0xe0010203)}},{{htonl(0x7f000001)}}}}; struct ipv6_mreq w; memset(&w,0,20); inet_pton(30,\"ff01::1:3\",&w); w.ipv6mr_interface=if_nametoindex(\"lo0\");"
    if sock==3: su+="setsockopt(f,0,IP_ADD_MEMBERSHIP,&m,8);"
    if sock==7: su+="setsockopt(f,41,IPV6_JOIN_GROUP,&w,20);"
    S("setsockopt_"+n,su,"f",l,o,{"M":"PUT(p,&m,8)","N":"PUT(p,&w,20)"}.get(v,v),str(z))
S("getentropy","",None,"100"); S("clock_gettime","","0",None); S("nanosleep","struct timespec q={0,1000};","PUT(p,&q,16)",None); S("getpid getuid",""); S("sysconf","","58")
S("proc_pidpath","","getpid()",None,"1024"); S("sigprocmask_block","","1","int m=0;PUT(p,&m,4)","0")
V='struct iovec q[2]={{side,3},{side+8,4}};'
S("readv",F+V,"f","PUT(p,q,32)","2"); S("writev",F+V,"f","PUT(p,q,32)","2"); S("preadv",F+V,"f","PUT(p,q,32)","2","2"); S("pwritev",F+V,"f","PUT(p,q,32)","2","2")
W='int v[2]; socketpair(1,2,0,v); write(v[1],"0123456",7);'+V+'struct msghdr h; memset(&h,0,48); h.msg_iov=q; h.msg_iovlen=2;'
S("sendmsg",W,"v[0]","PUT(p,&h,48)","0"); S("recvmsg",W,"v[0]","PUT(p,&h,48)","0")
# Further calls, only for what they do to the descriptor table.
ALSO={"dup2":[("dup2_equal",F,["f","f"]),("dup2_unused",F,["f","9"])]}

# The rows whose function C declares with `...`.
FIXED=set()

def run_in(folder, rows, watch=False):
    missing=[r[0] for r in rows if r[0] not in R]; assert not missing,missing
    C=open(os.path.join(HERE,"rowtest.c.in"),encoding="utf-8").read(); body=[]
    calls=[(name,name,sym,res,ks,R[name]) for name,sym,res,ks in rows]
    if watch: calls+=[(other,name,sym,res,ks,(setup,args)) for name,sym,res,ks in rows for other,setup,args in ALSO.get(name,[])]
    for label,name,sym,res,ks,(setup,args) in calls:
        assert len(args)==len(ks),(name,ks,args)
        call=[];fill=[];scalar=[];raw=[]
        for i,(k,a) in enumerate(zip(ks,args)):
            w=k.split()[0].lstrip("(")
            if w in("narrow","wide"): call.append(f"({'int' if w=='narrow' else 'long'})({a})"); scalar.append(call[-1]); raw.append(f"upper((long)({a}))" if w=="narrow" else f"wide((long)({a}))"); continue
            scalar.append("-1")
            if w=="path": size=f"(strlen({a})+1)"; d=0; a=f"strcpy((char*)p,{a})"
            else:
                m=re.search(r"items (\d+) (\d+)",k); size=f"((size_t)({args[int(m[1])]})*{m[2]})" if m else re.search(r"fixed (\d+)",k)[1]
                d={"input":0,"output":1,"updated":2}[w]
            if a: a=a.replace("PUT(p,",f"put(p,{i},")
            fill.append(f"b[{i}]=place({i},{size},{d},how); {{unsigned char*p=b[{i}];(void)p;{a+';' if a else ''}}} seal({i});"); call.append(f"(void*)b[{i}]"); raw.append(f"(long)b[{i}]")
        limit={"zero":"1","small":"(1L<<31)","unsigned":"(1L<<32)","wide":"0"}[res]
        cast={"wide":"(long)","unsigned":"(long)(unsigned)"}.get(res,"(long)(int)")
        two=[i for i,k in enumerate(ks) if re.match(r"\(?output",k)]
        first,second=(scalar+["-1","-1"])[:2]
        filled=f"(const int*)b[{two[-1]}]" if name in ("pipe","socketpair") else "0"
        # The dirty call goes to libSystem's symbol, as a program of the table does: by the name of the one that takes all
        # its arguments in registers, where C declares the function with `...`.
        in_library=("__"+sym) if name in FIXED else sym
        loose=f'((long(*)({",".join(["long"]*len(raw)) or "void"}))dlsym(RTLD_DEFAULT,"{in_library}"))({", ".join(raw)})'
        body.append(f'static long t_{label}(int how,unsigned char**b){{ {setup} {" ".join(fill)} if(watching)snapshot(); side_before(); errno=77; long r=dirty?{cast.replace("(long)","(long)",1)}{loose}:{cast}{sym}({", ".join(call)}); side_after(); if(watching)report("{name}",r,{first},{second},{filled}); return r; }}')
        counted=[i for i,k in enumerate(ks) if re.match(r"\(?output",k) and k.endswith("true")]
        if label==name:         body.append(f'static const int c_{name}[]={{{"".join(str(i)+"," for i in counted)}-1}};')
    for name,sym,res,ks in rows:
        c=[]
        for i,k in enumerate(ks):
            full=int(bool(re.match(r"\(?output \(?fixed \d+\)? true",k))); c.append(f"{{0,{1<<20},{full}}}")
        body.append(f"static const struct claim w_{name}[8]={{{','.join(c) or '{0,0,0}'}}};")
    main="".join(f'one("{n}",t_{n},{ {"zero":"1","small":"(1L<<31)","unsigned":"(1L<<32)","wide":"0"}[res]},c_{n},w_{n});\n' for n,_,res,_ in rows)
    watched="".join(f"watch(t_{label});\n" for label,*_ in calls) if watch else ""
    dirtied="".join(f'compare("{name}",t_{name},how);\n' for name,_,_,ks in rows if any(k.split()[0].lstrip("(")=="narrow" for k in ks))
    program=os.path.join(folder,"rowtest")
    open(program+".c","w",encoding="utf-8").write(C.replace("//BODY\n","\n".join(body)+"\n",2).replace("//WATCH",watched).replace("//DIRTY",dirtied).replace("//MAIN",main))
    subprocess.run(["clang","-O1","-Wno-everything","-o",program,program+".c","-lutil"],check=True)
    if watch in ("dirty", "control"):
        out=subprocess.run([program,"dirty","1" if watch=="dirty" else "2"],cwd=folder,capture_output=True,text=True,check=True,timeout=300).stdout
        return [l.split()[1:] for l in out.splitlines() if l.startswith("DIRTY ")]
    if watch:
        out=subprocess.run([program,"descriptors"],cwd=folder,capture_output=True,text=True,check=True,timeout=300).stdout
        return [l for l in out.splitlines() if l.startswith("FDS ")]
    # The setups make their files where the program runs.
    out=subprocess.run([program],cwd=folder,capture_output=True,text=True,check=True,timeout=300).stdout
    found={l.split()[0]:(l[31:55].strip(),l) for l in out.splitlines() if l}
    assert set(found)=={r[0] for r in rows},("rows with no result",{r[0] for r in rows}-set(found))
    return found

def table(antt):
    """The rows of the table, as AnTT evaluates them, in one line."""
    ran = subprocess.run([antt, "nf", "--whole", "src/Calls.antt", "every_row"], capture_output=True, text=True)
    if ran.returncode: sys.exit(ran.stdout + ran.stderr)
    for r in re.split(r"record \{\s*name\s*=\s*", ran.stdout)[1:]:
        if re.search(r"fixed\s*=\s*(?:Option\.)?some", r): FIXED.add(re.match(r'"(\w+)"',r)[1])
    return " ".join(ran.stdout.split())

def run(rows):
    """For each row, how it ended and the whole line."""
    with tempfile.TemporaryDirectory() as folder:
        return run_in(folder, rows)

def descriptor_table():
    """The names that macOS's table of descriptors gives an effect (`../../descriptors/src/Table.antt`)."""
    text=open(os.path.join(HERE,"..","..","descriptors","src","Table.antt"),encoding="utf-8").read()
    def names(pattern):
        found=re.search(pattern,text); assert found,("Table.antt no longer reads as this test expects",pattern)
        return set(re.findall(r'"(\w+)"',found[1]))
    return {
        "one": names(r'is_like_openat = is_among \[([^]]*)\]\n') | names(r'returns_one = is_named ("\w+") request\.name \|\| is_like_openat\n'),
        "two": names(r'fills_two = is_among \[([^]]*)\]\n'),
        "replaces": names(r'replaces_one = is_among \[([^]]*)\] && not \(eqb \(argument 0\) \(argument 1\)\)\n'),
        "closes": names(r'is_close_of n = is_among \[([^]]*)\] && eqb \(argument 0\) n\n'),
    }

def descriptors(rows, says):
    """What differs between what each call did to the descriptor table and what `Table.antt` says of its row. A row
    that isn't named there has to leave the table alone, and a row that is named has to be seen doing what it says."""
    with tempfile.TemporaryDirectory() as folder:
        lines=run_in(folder, rows, watch=True)
    wrong=[];seen=set()
    for line in lines:
        name=line.split()[1]
        r,a0,a1=(int(x) for x in line.split()[2:5])
        did={k:{int(x) for x in v.split(",") if x} for k,v in (w.split("=") for w in line.split()[5:])}
        opened,closed,changed=did["o"],did["c"],did["x"]
        expect=[set(),set(),set()]
        if name in says["closes"]:
            expect[1]={a0}
            if closed=={a0}: seen.add(name)
            if r<0 and not closed: expect[1]=set()
        elif r<0: pass
        elif name in says["one"]:
            expect[0]={r}
            seen.add(name)
        elif name in says["replaces"] and a0!=a1:
            # It was open before, and now has another file, or it wasn't open.
            expect=[set(),set(),{a1}] if changed else [{a1},set(),set()]
            if changed=={a1}: seen.add(name)
        elif name in says["two"]:
            expect[0]=did["f"]
            if len(did["f"])==2: seen.add(name)
        if [opened,closed,changed]!=expect: wrong.append(line)
    named=set().union(*says.values())
    wrong+=[f"named in Table.antt and not seen: {n}" for n in sorted(named-seen)]
    wrong+=[f"no line from the call: {n}" for n in sorted({r[0] for r in rows}-{l.split()[1] for l in lines})]
    return len(lines),wrong

def upper_halves(rows):
    """Each row with a 32-bit argument, called with other things in the upper halves of those arguments' registers:
    whether it fails, with which `errno`, and what it answers, are to be what they are with clean registers."""
    with tempfile.TemporaryDirectory() as folder:
        calls=run_in(folder, rows, watch="dirty")
    with tempfile.TemporaryDirectory() as folder:
        control=run_in(folder, rows, watch="control")
    wrong=[]
    for name,clean,dirty,clean_error,dirty_error in calls:
        clean,dirty=int(clean),int(dirty)
        same = clean==dirty or name in ("getpid",) and clean>0 and dirty>0
        if not same or clean_error!=dirty_error: wrong.append(f"{name}: {clean} (errno {clean_error}) became {dirty} (errno {dirty_error})")
    if all(clean==dirty and e==f for _,clean,dirty,e,f in control):
        wrong.append("the control, which dirties 64-bit numbers too, changed nothing")
    return len(calls),wrong

def header_of_messages():
    """What `SystemCalls` says of `recvmsg`'s header, which no row says (`msghdr.c`)."""
    with tempfile.TemporaryDirectory() as folder:
        program = os.path.join(folder, "msghdr")
        subprocess.run(["clang", "-Wall", "-Werror", os.path.join(HERE, "msghdr.c"), "-o", program], check=True)
        return subprocess.run([program]).returncode

def main():
    rows = parse(table(os.path.abspath(sys.argv[1])))
    if len(rows) < 60: sys.exit(f"read only {len(rows)} rows")
    found = run(rows)
    for name, _, _, _ in rows: print(found[name][1])
    wrong = [name for name, (ended, _) in found.items() if ended != EXPECTED.get(name, "ok")]
    print(f"{len(rows)} functions, {len(wrong)} wrong" + "".join(f" {name}" for name in wrong))
    calls, differ = descriptors(rows, descriptor_table())
    for line in differ: print("descriptors:", line)
    print(f"{calls} calls against Table.antt, {len(differ)} differ")
    dirtied, changed = upper_halves(rows)
    for line in changed: print("upper halves:", line)
    print(f"{dirtied} rows with dirty upper halves, {len(changed)} changed")
    sys.exit(1 if header_of_messages() or wrong or differ or changed else 0)

if __name__ == "__main__": main()
