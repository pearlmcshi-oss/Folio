import json, os, sqlite3, uuid, re, sys, subprocess, threading, time
from datetime import datetime
from pathlib import Path
from registry import Stop, check, LOCAL_SERVERS, PERSONAL

ROOT=Path(__file__).resolve().parent
HOME=Path(os.getenv('FOLIO_HOME',Path.home()/'.foliodesk'))
HOME.mkdir(exist_ok=True,parents=True)
from contextlib import contextmanager
@contextmanager
def db():
    con=sqlite3.connect(HOME/'library.db',timeout=15)
    con.execute('create table if not exists projects(id primary key, data, stamp, job, cancel, heartbeat)')
    try:
        with con:yield con
    finally:con.close()
def now():return datetime.now().isoformat(timespec='seconds')

def bookmark(source,topic):
    import hashlib
    from search import canonical
    url=canonical(source['url'])
    if re.fullmatch(r'folio:[0-9a-f]{64}',source['url']):url=source['url']
    if not url:raise Stop('This source has no usable link.')
    row={k:source.get(k,'') for k in ('title','authors','publication','date','doi','text','kind','pmid','citations')}
    identity=url
    if source.get('library_mode') in ('Excerpt','Full text'):
        row['library_mode']=source['library_mode']
        identity+='\n'+row['library_mode']+'\n'+row['text']
    return dict(row,id=hashlib.sha256(identity.encode()).hexdigest(),url=url,topic=topic,saved=now())

def bookmark_table(d):
    d.execute('create table if not exists bookmarks(id text primary key,data text,stamp text)')

def save_source(source,topic):
    row=bookmark(source,topic)
    with db() as d:
        bookmark_table(d)
        d.execute('insert or ignore into bookmarks values(?,?,?)',(row['id'],json.dumps(row),row['saved']))

def saved_sources():
    with db() as d:
        bookmark_table(d)
        return [json.loads(s) for s, in d.execute('select data from bookmarks order by stamp desc,rowid desc')]

def remove_source(key):
    with db() as d:
        bookmark_table(d)
        d.execute('delete from bookmarks where id=?',(key,))
def declined(reply):
    reply=reply.replace('*','').replace('_',' ')
    return bool(re.search(
        r"\b(?:i|we)\s+(?:cannot|can['’]t|can not|could not|am unable to|are unable to)\s+"
        r"(?:(?:definitively|reliably|fully|directly|confidently|accurately)\s+)?"
        r"(?:answer|ansewr|find|identify|determine|rank|establish|verify|provide|name|list|say whether|summari[sz]e|confirm|cite|substantiate|give|assess|support|extract)\b"
        r"|\b(?:evidence|passages?|excerpts?|sources?|material|summary|text|entry)\b[^.!?\n]{0,100}"
        r"\b(?:do(?:es)? not|don['’]t|doesn['’]t|fail(?:s)? to)\s+(?:include|mention|provide|address|contain|discuss|cover|answer|establish)\b"
        r"|\b(?:neither (?:source|passage)|none of the (?:sources|excerpts))\s+(?:directly )?(?:address|mention|provide|discuss)"
        r"|\bNO[ _]EVIDENCE\b|^\W*no (?:relevant |supporting )?evidence\b"
        r"|(?:insufficient|not enough) (?:evidence|information|context) to answer"
        r"|no usable sources came back",reply,re.I))

def unanswered(turn):
    reply=(turn.get('agent_utterance') or '').strip()
    return not turn.get('search_results') or not reply or declined(reply)

def body_headings(text):
    return [h.strip() for h in re.findall(r'(?m)^# +(.+)$',text)
            if h.strip().casefold() not in ('introduction','lead section')
            and not h.strip().casefold().startswith(('summary','conclusion'))]

def missing_sections(outline,text):
    actual={h.casefold() for h in body_headings(text)}
    return [h for h in body_headings(outline) if h.casefold() not in actual]

def interview_turns(p):
    return [t for item in p.get('research',[]) for t in item['dlg_turns']]
def uid():return uuid.uuid4().hex
def new(topic,co=False):
    return dict(id=uid(),topic=topic,title=topic,co=co,status='Ready',sources={},events=[],usage={},turns=[],outline='',versions=[],stale=False,links={},created=now())
def save(p):
    with db() as d:
        if not d.execute("insert into projects values(?,?,?,'',0,0) on conflict(id) do update set data=excluded.data,stamp=excluded.stamp where job=''",
            (p['id'],json.dumps(p),now())).rowcount:raise Stop('This project is busy.')
def library():
    with db() as d:
        return [(json.loads(v),stamp,job) for v,stamp,job in d.execute('select data,stamp,job from projects order by stamp desc')]
def read(i):
    with db() as d:
        row=d.execute('select data,job,cancel,heartbeat from projects where id=?',(i,)).fetchone()
        if row:
            p,j,c,t=row
            if j and time.time()-t>600:
                finish(i,j,'Interrupted · restart the unfinished stage explicitly','error')
                return read(i)
            return json.loads(p),j,c
    return None,'',0
def finish(i,j,status,outcome='done'):
    with db() as d:
        d.execute("""update projects set data=json_set(data,'$.status',?,'$.outcome',?),
                    job='',cancel=0 where id=? and job=?""",(status,outcome,i,j))
def pause(i,job):
    with db() as d:
        d.execute("update projects set cancel=1 where id=? and job=? and job!=''",(i,job))
def delete(i):
    with db() as d:d.execute("delete from projects where id=? and job=''",(i,))
def version(p,body,manual=False):
    if not body.strip():raise Stop('Empty draft. Check model output and source availability.')
    p['versions'].append(dict(text=body,manual=manual,date=now(),revision=len(p['turns']),outline=p['outline']))
    p['stale']=False

def local_inventory(name):
    import requests
    from registry import CHAT
    url=CHAT[name][1]+'/models'
    try:
        with requests.Session() as session:
            session.trust_env=False
            response=session.get(url,timeout=3,allow_redirects=False)
            if response.status_code!=200:raise ValueError()
            return {m['id'] for m in response.json()['data']}
    except requests.ConnectionError:
        raise Stop(f'{name} is not reachable at {url}. Start the local server or choose another provider under Research settings.') from None
    except (requests.RequestException,KeyError,ValueError,TypeError):
        raise Stop(f'Could not list models at {url}. Check that {name} is ready and allows local API access.') from None

def check_local(c,action,co=False):
    if action=='Search' or (action=='Ask' and not co):return
    needed={}
    if action!='Embeddings' and c['chat'] in LOCAL_SERVERS:
        models=[c['model']]
        if action!='Chat':models.extend(c['roles'].values())
        needed[c['chat']]=[m.removeprefix('openai/') for m in models if m]
    if action not in ('Chat','Section','Polish','Retry interviews') and c['embed'] in LOCAL_SERVERS:
        needed.setdefault(c['embed'],[]).append(c['emodel'])
    for name,models in needed.items():
        available=local_inventory(name)
        for model in models:
            if model not in available and not (name=='Ollama' and model+':latest' in available):
                raise Stop(f'{name} does not list {model}. Load it or select an installed model under Research settings.')

def launch(p,c,keys,action,arg=''):
    check(c,keys,action if action in ('Search','Chat','Embeddings') else 'Run')
    check_local(c,action,p['co'])
    i,j=p['id'],uid()
    with db() as d:
        d.execute("insert or ignore into projects values(?,?,?,'',0,0)",(i,json.dumps(p),now()))
        local_cpu=int(c['chat']==PERSONAL and action not in ('Search','Embeddings'))
        ok=d.execute("""update projects set job=?,cancel=0,heartbeat=?,
            data=json_set(data,'$.status','Starting','$.outcome','running','$.action',?,'$.local_cpu',?)
            where id=? and job=''""",(j,time.time(),action,local_cpu,i)).rowcount
        if not ok:raise Stop('Already running.')
    def run():
        try:
            env={k:v for k,v in os.environ.items() if not re.search('KEY|SECRET|TOKEN|PASSWORD|PROXY|OPENAI|ANTHROPIC|AZURE|LITELLM|GOOGLE|AWS',k.upper())}
            env.update(PYTHONUTF8='1',PYTHONHASHSEED='123',HF_HUB_OFFLINE='1',LITELLM_LOCAL_MODEL_COST_MAP='True',DSP_CACHEBOOL='false')
            subprocess.run([sys.executable,str(ROOT/'worker.py')],input=json.dumps([i,j,c,keys,action,arg]).encode(),cwd=ROOT,env=env,
                           stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=7200,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        except subprocess.TimeoutExpired:
            finish(i,j,'Worker reached its two-hour limit. Completed stages were saved.','error')
        finally:finish(i,j,'Worker stopped · check installation before retrying the last checkpoint','error')
    threading.Thread(target=run,daemon=True).start()

class Job:
    def __init__(self,i,j,c,keys):
        self.p=read(i)[0]
        self.c,self.keys,self.j=c,keys,j
        self.lock=threading.RLock()
        self.calls=self.tokens=self.cost=0
        self.failure=''
        self.p['events'].append(now()+' · Job '+j+' · '+c['chat']+' · '+c['model'])
    def guard(self):
        if self.failure:raise Stop(self.failure)
        with db() as d:
            state=d.execute('select cancel from projects where id=? and job=?',(self.p['id'],self.j)).fetchone()
            if not state:raise Stop('Job no longer active')
            if state[0]:
                self.failure='Paused · resume from the last completed stage'
                raise Stop(self.failure)
    def event(self,msg):
        with self.lock:
            self.p['events'].append(now()+' · '+msg)
            self.p['status']=msg
            def clean(value):
                if isinstance(value,str):
                    for secret in self.keys.values():
                        if secret:value=value.replace(secret,'[redacted]')
                elif isinstance(value,dict):return {k:clean(v) for k,v in value.items()}
                elif isinstance(value,(list,tuple)):return [clean(v) for v in value]
                return value
            payload=json.dumps(clean(self.p) if any(self.keys.values()) else self.p,ensure_ascii=False,default=str)
            with db() as d:
                d.execute('update projects set data=?,stamp=?,heartbeat=? where id=? and job=?',(payload,now(),time.time(),self.p['id'],self.j))
            self.guard()
    def reserve(self,name,tokens,free=False):
        with self.lock:
            self.guard()
            c=self.c
            price=0 if free else (c.get('backups',{}).get(name,c['rate'])*tokens/1000000 if tokens else c['searchrate'])
            approved=name in ('Gemini','Groq','You.com') and name in c.get('credit_services',[])
            if name in c.get('backups',{}):
                approved=c.get('switch') and c['backups'][name]==0
            if not free and (c['free'] or not price and not (c['unknown'] or approved)):
                self.failure=name+' · unknown price or free-only block. Set estimated rates or allow unpriced calls.'
            if self.calls>=c['calls'] or self.tokens+tokens>c['tokens'] or self.cost+price>c['budget']:
                self.failure='Job limit reached before '+name+' · increase request, token or cost limit to continue.'
            self.guard()
            self.calls+=1
            self.tokens+=tokens
            self.cost+=price
            v=self.p['usage'].setdefault(name,dict(calls=0,reserved=0,estimate=0,unknown=False,reported=0))
            v['calls']+=1
            v['reserved']+=tokens
            v['estimate']+=price
            v['unknown']|=not free and not price
            self.event(f'{name} · request {self.calls}')
