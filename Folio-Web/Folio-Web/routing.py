"""Hosted model routing. Credentials are separate from project and config data."""
import hashlib
import folio_monitor as monitor
import json
import threading
import time

from registry import CHAT, Stop, scope
from shared_ai import SiteFull,SONNET,write_with_claude
from shared_ai import NAME, LITE, PROVIDERS, Exhausted, Unavailable, authorize, complete, lite_config


def controls(st,c,keys):
    state=st.session_state
    name=c['chat']
    c['reuse']=st.checkbox('Reuse matching sources and AI replies in this project',
                           value=True,key='cfg_reuse',
                           help='Exact searches for 6 hours and responses for 24 hours. Turn off for fresh results.')
    c['switch']=st.checkbox('Automatically switch models',key='cfg_switch',disabled=c['free']) and not c['free']
    c['backups']={}
    if not c['switch']:return
    if name==NAME:
        st.caption('If your allowance runs out, try Folio Lite first. Both use the same shared budget.')
    st.caption('Choose personal backups in priority order. They may receive prompts, sources and conversation text and charge your account. Add keys by selecting each chat provider above, then return here.')
    available={}
    for n,(_,base) in CHAT.items():
        if n in PROVIDERS or n==name:continue
        key=state.get('cfg_secret'+scope(n,base),'').strip()
        if key:available[n]=key
    if available:
        selected=st.multiselect('Approved personal backups',list(available),key='cfg_backups_'+name)
        for n in selected:
            if n not in available:continue
            rate=st.number_input(n+' · upper estimate in USD per million tokens',0.,10000.,0.,format='%.4f',key='cfg_backup_rate_'+n)
            if not rate and not st.checkbox('Allow unpriced '+n+' backup calls outside the estimated dollar cap',key='cfg_backup_ok_'+n):
                st.caption(n+' skipped until you enter a rate or approve unpriced calls.')
                continue
            keys[n]=available[n]
            c['backups'][n]=rate
    route=[name]+([LITE] if name==NAME else [])+list(c['backups'])
    st.caption('Priority · '+' → '.join(route)+'. Connection tests use only the selected provider.')


def prepare(owner,c,keys,action,arg,settings,email):
    primary=c['chat']
    switch=c.get('switch') and not c['free'] and action not in ('Chat','Search','Embeddings')
    backups={n:rate for n,rate in c.get('backups',{}).items()
             if switch and n in CHAT and n not in PROVIDERS and n!=primary and keys.get(n)
             and isinstance(rate,(float,int)) and 0<=rate<=10000}
    clean={n:v for n,v in keys.items() if n not in CHAT or n==primary or n in backups}
    if action in ('Search','Embeddings'):
        return dict(c,backups={}),{n:v for n,v in clean.items() if n not in CHAT},arg
    candidates=[primary]+([LITE] if switch and primary==NAME else [])+list(backups)
    for n in candidates:
        model,base=CHAT[n]
        cfg=dict(c,chat=n,model=model,base=base,backups=backups)
        if n in PROVIDERS:
            try:
                clean=authorize(owner,cfg,clean,action,arg,settings,email)
            except Exhausted as exc:
                monitor.limit_event('site' if isinstance(exc,SiteFull) else 'daily')
                if n==candidates[-1]:raise
                continue
        else:
            clean={k:v for k,v in clean.items() if k not in PROVIDERS}
        if n==LITE and action not in ('Search','Embeddings'):
            cfg=lite_config(cfg)
            if action=='Panel':
                roles=[line for line in arg['roles'].splitlines() if line.strip()]
                arg=dict(arg,roles='\n'.join(roles[:2]))
        return cfg,clean,arg


def digest(*fields):
    return hashlib.sha256(json.dumps(fields,sort_keys=True,ensure_ascii=False).encode()).hexdigest()


def remember(cache,key,value,maximum):
    cache[key]=[time.time(),value]
    while len(cache)>maximum or len(json.dumps(cache))>64000:
        del cache[next(iter(cache))]


def lookup(cache,key,seconds):
    entry=cache.get(key)
    if entry and 0<=time.time()-entry[0]<seconds:return entry[1]


class Router:
    def __init__(self,job,engine,action,error_text,declined):
        self.job=job
        self.engine=engine
        self.error_text=error_text
        self.declined=declined
        self.test=action=='Chat'
        self.claude=job.c['chat']==NAME and job.c.get('claude_writing',False)
        self.reuse=job.c.get('reuse',True) and action not in ('Chat','Improve','Section','Retry interviews','Polish')
        self.names=[job.c['chat']]
        if not self.test and job.c.get('switch') and not job.c['free']:
            self.names.extend(n for n in job.c.get('backups',{}) if n not in self.names
                              and n in CHAT and n not in PROVIDERS and job.keys.get(n))
        self.index=0
        self.locks=[threading.Lock() for _ in range(64)]

    def personal(self,name,messages,limit,role):
        j=self.job
        model,base=CHAT[name]
        j.reserve(name,len(json.dumps(messages,ensure_ascii=False).encode())+limit+128)
        params=dict(api_key=j.keys[name],timeout=100,num_retries=0,max_tokens=limit,cache=False)
        if base:params['api_base']=base
        try:
            if self.engine is None:
                # A saved interview needs only the provider, not STORM's article runner.
                import litellm
                params['cache']={'no-cache':True,'no-store':True}
                response=litellm.completion(model=model,messages=messages,**params)
                result=[response.choices[0].message.content]
                usage=response.get('usage') or {}
            else:
                client=self.engine.LitellmModel(model=model,cache=False,max_tokens=limit)
                result=client(messages=messages,**params)
                usage=client.history[-1]['usage']
            if not result or not result[0]:raise ValueError()
            with j.lock:
                j.p['usage'][name]['reported']+=usage.get('total_tokens',0)
            return result
        except ImportError:raise
        except Exception as exc:
            status=getattr(exc,'status_code',None)
            monitor.count(j,'api_errors','personal_errors','rate_limits' if status==429 else None)
            if status in (429,500,502,503,504) or type(exc).__name__ in (
                    'RateLimitError','APIConnectionError','Timeout','APITimeoutError','ServiceUnavailableError'):
                raise Unavailable(name+' temporarily unavailable.') from None
            j.failure=name+' · '+role+' · '+self.error_text(exc)
            raise Stop(j.failure) from None

    def __call__(self,role,messages,limit):
        j=self.job
        fingerprint=digest(role,messages,limit)
        # Coalesce duplicate requests without holding the project lock over I/O.
        with self.locks[int(fingerprint[:4],16)%len(self.locks)]:
            while True:
                with j.lock:
                    j.guard()
                    index=self.index
                    name=self.names[index]
                    use_claude=self.claude and name==NAME and (self.test or role in ('Writing','Polishing','Synthesis'))
                    key=digest(name,SONNET if use_claude else CHAT[name],fingerprint)
                    if self.reuse:
                        hit=lookup(j.p.get('_answers',{}),key,86400)
                        if hit:
                            j.event('Reused '+name+' reply · '+role)
                            return list(hit)
                try:
                    result=(write_with_claude(j,messages,limit,self.test) if use_claude
                            else complete(j,messages,limit,self.test) if name in PROVIDERS
                            else self.personal(name,messages,limit,role))
                except Unavailable as exc:
                    with j.lock:
                        if use_claude and not self.test:
                            if self.claude:
                                monitor.count(j,'fallbacks')
                                self.claude=False
                                j.event('Claude unavailable · continuing with GPT-5.4 mini')
                            continue
                        if index==self.index:
                            if index+1>=len(self.names):
                                j.failure=str(exc)
                                raise
                            monitor.count(j,'fallbacks')
                            self.index+=1
                            j.event('Switched from '+name+' to '+self.names[self.index]+' · provider unavailable')
                    continue
                if self.reuse and result[0].strip() and not self.declined(result[0]):
                    with j.lock:remember(j.p.setdefault('_answers',{}),key,list(result),32)
                return result


def search_cached(search,query,exclude,kwargs,fetch):
    from registry import order
    from search import on_topic
    j=search.j
    c,p=j.c,j.p
    if not c.get('reuse',True) or p.get('test') or p.get('action') in ('Search','Improve','Retry interviews'):
        return fetch(query,exclude,**kwargs)
    with search.lock:
        fields=['mode','wiki','domains','start','end','k','limit','multi','strict']
        key=digest(p['topic'],query,order(c),[c.get(k) for k in fields],sorted(exclude or []),
                   sorted(kwargs.get('required_terms') or []))
        refs=lookup(p.get('_queries',{}),key,21600)
        if refs:
            rows=[p['sources'].get(i) for i in refs]
            if all(r and r['text'] and not r['excluded'] and r['url'] not in (exclude or [])
                   and on_topic(p['topic'],r) for r in rows):
                j.event(f'Reused {len(rows)} matching sources')
                return [dict(url=r['url'],title=r['title'],description=r['kind'],snippets=[r['text']]) for r in rows]
        result=fetch(query,exclude,**kwargs)
        if result:
            ids={r['url']:i for i,r in p['sources'].items()}
            with j.lock:
                remember(p.setdefault('_queries',{}),key,[ids[r['url']] for r in result],64)
        return result
