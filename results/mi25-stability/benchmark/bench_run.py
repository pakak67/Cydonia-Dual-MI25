import sys,os,subprocess,time,urllib.request,hashlib,json,socket,threading
from pathlib import Path
from types import SimpleNamespace
D=Path(__file__).resolve().parent
R=D.parents[2]
sys.path.insert(0,str(R))
from forge.bench import Server,prompts
P=prompts(SimpleNamespace(root=R))
corpus=(R/'bench/prompts/corpus.txt').read_text()
M=json.loads((R/'run/models.json').read_text())['files']
assert os.environ['G9_SPLIT']=='1,0:23' and not os.getenv('G9_RSPLIT')
def check():
    assert not Path('/var/lib/study/HALT').exists()
    assert subprocess.call(['systemctl','is-active','--quiet','mi25-watchdog'])==0
    assert subprocess.call(['systemctl','is-active','--quiet','hg9-campaign'])!=0
    assert not list(Path('/sys/class/kfd/kfd/proc').iterdir())
devices=[next(Path(f'/sys/class/drm/card{i}/device/hwmon').glob('hwmon*')) for i in range(2)]
def sensors():
    for h in devices:
        assert int((h/'power1_cap').read_text())==115000000
        temps=[int((h/f'temp{i}_input').read_text())/1000 for i in (1,2,3)]
        assert all(0<t<lim for t,lim in zip(temps,[87,97,80]))
        yield temps+[int((h/'power1_input').read_text())/1e6]
def monitor(proc,mode):
    try:
        with (D/'thermal.jsonl').open('a') as f:
            while proc.poll() is None:
                assert not Path('/var/lib/study/HALT').exists()
                print(json.dumps([mode,time.time(),*sensors()]),file=f,flush=True)
                time.sleep(1)
    except Exception:
        proc.terminate()
        raise
start=int(time.time())
for mode in ('auto','off'):
    check()
    print(mode,list(sensors()),flush=True)
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0)); port=sock.getsockname()[1]
    args=['build/bin/g9-server',M['main']['path'],'--host','127.0.0.1','--port',str(port),'--alias','hg9','--ctx','196608','--mtp',('auto' if mode=='auto' else '0'),'--mtp-file',M['mtp']['path'] if mode=='auto' else 'none']
    t=time.monotonic()
    log=D/(mode+'.log')
    with log.open('w') as f:
        proc=subprocess.Popen(args,stdout=f,stderr=f)
        th=threading.Thread(target=monitor,args=(proc,mode),daemon=True);th.start()
        try:
            while True:
                assert proc.poll() is None and time.monotonic()-t<240
                try:
                    with urllib.request.urlopen(f'http://127.0.0.1:{port}/health',timeout=2) as r:
                        if r.status==200: break
                except OSError: time.sleep(.5)
            print('ready',mode,time.monotonic()-t,flush=True)
            server=SimpleNamespace(port=port,log_path=log,gpu=SimpleNamespace(abort=threading.Event()))
            def run(kind,i,j,m,n):
                a=Server.chat(server,m,n,timeout=180)
                text=a.pop('text')
                if kind=='warm': return
                assert a['predicted_ms']>0 and (kind.startswith('pp') or a['predicted_n']>=24)
                rate=1000*(a['prompt_n']/a['prompt_ms'] if kind.startswith('pp') else a['predicted_n']/a['predicted_ms'])
                row=dict(mode=mode,kind=kind,i=i,j=j,rate=rate,sha=hashlib.sha256(text.encode()).hexdigest(),**a)
                with (D/'samples.jsonl').open('a') as out: print(json.dumps(row),file=out)
                print(mode,kind,i,j,round(rate,1),flush=True)
            run('warm',0,0,[dict(role='user',content='Say hello.')],16)
            for k in ('code','prose','edit'):
                for i,p in enumerate(P[k]):
                    for j in range(P['reps']):run(k,i,j,p['messages'],p['max_tokens'])
            for k,reps in [('pp512',4),('pp2048',4),('pp8192',2)]:
                for j in range(reps):
                    run(k,0,j,[dict(role='user',content=f'[{j}-{k}] Reply with the word done.\n\n'+corpus[j*64:j*64+P['chars'][k]])],2)
        finally:
            proc.terminate()
            try:proc.wait(timeout=20)
            except subprocess.TimeoutExpired:proc.kill();proc.wait()
            th.join(3)
    check()
    kernel=subprocess.check_output(['journalctl','-k','--since=@'+str(start),'--no-pager'],text=True)
    (D/'kernel.log').write_text(kernel)
    assert not any(x in kernel.lower() for x in ['gpu reset','page fault','sq_intr: error','ring timeout','pcie bus error'])
