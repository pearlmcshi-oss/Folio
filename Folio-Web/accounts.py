"""Hosted Folio only. Resolve Google identity before accessing any account data."""
import hashlib,json,os,re,sqlite3,subprocess,sys,tempfile,threading,time,zlib
from pathlib import Path
import streamlit as st
from google.cloud import firestore
from google.api_core.exceptions import AlreadyExists,FailedPrecondition,NotFound
from registry import Stop,check,CHAT,WEB,ACADEMIC
from desk import new,uid,now,version,unanswered,interview_turns,body_headings,missing_sections,bookmark

def identify(claims,*,session=False):
    # Only Streamlit's signed OIDC session can outlive the original Google token.
    # Never accept a raw expired credential or reuse it to access Google services.
    expires=int(claims.get('exp') or 0)
    sub=claims.get('sub')
    email=claims.get('email','').strip().casefold()
    if (claims.get('iss') not in ('accounts.google.com','https://accounts.google.com')
        or not isinstance(sub,str) or not sub or claims.get('email_verified') is not True
        or not email or expires<=0 or (expires<=time.time() and not session)
        ):
        raise Stop('Sign in with a verified Google account. Your session may have expired.')
    if 'Gemini' in CHAT:
        allowed=st.secrets.get('access',{}).get('adult_emails',[])
        if not isinstance(allowed,list) or email not in {x.strip().casefold() for x in allowed if isinstance(x,str)}:
            raise Stop('This Gemini workspace is restricted to approved adult accounts.')
    return hashlib.sha256(('google:'+sub).encode()).hexdigest()

@st.cache_resource
def client():
    from google.oauth2.service_account import Credentials
    creds=Credentials.from_service_account_info(dict(st.secrets['firestore_service']))
    return firestore.Client(project=creds.project_id,credentials=creds)

def track_page(page,studio=''):
    """Only constant route names may enter the analytics script."""
    routes={'Sign in':'sign-in','Home':'home','Discover':'discover','My Library':'library',
            'Source Library':'sources','Settings & Help':'settings','Support':'support',
            'Conversation':'workspace/conversation','Mind Map':'workspace/map',
            'Outline':'workspace/outline','Article':'workspace/article','Sources':'workspace/sources'}
    routes['New Session']={'storm':'new-article','costorm':'roundtable','articles':'my-articles'}.get(studio,'research-desk')
    if page not in routes:return
    st.html("""<script>
    (() => {
      const route = "FOLIO_ROUTE";
      if (window.folioLastRoute === route) return;
      const first = !window.folioLastRoute;
      const locationFor = name => window.location.origin + '/' + name;
      const details = {
        page_title: 'Folio · ' + route.replace(/[-/]/g,' '),
        page_location: locationFor(route),
        page_referrer: first ? '' : locationFor(window.folioLastRoute)
      };
      window.folioLastRoute = route;
      const layer = window.dataLayer = window.dataLayer || [];
      window.gtag = window.gtag || function(){layer.push(arguments)};
      window.gtag('set', details);
      if (first) {
        layer.push({'gtm.start':Date.now(),event:'gtm.js'});
        const script = document.createElement('script');
        script.async = true;
        script.referrerPolicy = 'no-referrer';
        script.src = 'https://www.googletagmanager.com/gtm.js?id=GTM-5PRKTSR4';
        document.head.appendChild(script);
      }
      layer.push({event:'folio_page_view',folio_page:route,...details});
    })();
    </script>""".replace('FOLIO_ROUTE',routes[page]),unsafe_allow_javascript=True)

def authenticate():
    if not st.user.get('is_logged_in',False):
        import study
        track_page('Sign in')
        study.intro(st,False)

        if 'Gemini' in CHAT:
            st.info('Gemini workspace · Approved adults only · Professional or business use')
        st.write('Sign in with Google to save your articles, discussions and sources in your own library.')
        try:
            auth=st.secrets['auth']
            configured=(len(auth.get('cookie_secret',''))>=32 and not auth['cookie_secret'].startswith('REPLACE_')
                        and auth.get('server_metadata_url')=='https://accounts.google.com/.well-known/openid-configuration'
                        and 'firestore_service' in st.secrets)
        except (FileNotFoundError,KeyError):configured=False
        if configured:
            if st.button('Continue with Google',type='primary'):st.login()
        else:
            st.warning('The site owner needs to configure Google sign-in.')
        st.caption('Keep cookies enabled to stay signed in on your device. Sign out on shared devices.')
        with st.expander('Privacy and free usage'):
            st.caption('When enabled, Sentry receives error types, code locations, operation names and timings. Folio excludes prompts, papers and API keys from these reports.')
            st.write('Google provides your name, email and account identifier. Folio uses your account identifier to separate projects, discussions and templates in Firestore. The site owner administers that database. Do not enter confidential content.')
            st.write('Search queries go to the selected services. AI writing sends your prompts and evidence to your chosen provider. You can search without a model key. AI keys pass through the server for this session. Never enter a key you cannot trust the operator with.')
            st.write('Use My Library to delete projects. Free hosting and database limits are shared. Keep the tab open during research and download important work.')
        st.divider()
        st.caption('Folio uses Google Tag Manager for page analytics. The page event uses screen names and excludes research text and account details.')
        study.findings(st)
        if configured and st.button('Sign in to start researching',type='primary'):st.login()
        st.stop()
    try:store()
    except Stop as e:
        st.warning(str(e))
        if st.button('Switch Google account'):st.logout()
        st.stop()

def store():
    if not st.user.get('is_logged_in',False):raise Stop('Sign in to continue.')
    owner=identify(st.user.to_dict(),session=True)
    if st.session_state.get('_owner')!=owner:
        st.session_state.clear()
        st.session_state['_owner']=owner
    return Library(client(),owner)

def pack(p):
    data=zlib.compress(json.dumps(p,ensure_ascii=False,default=str).encode())
    if len(data)>950000 and ('_answers' in p or '_queries' in p):
        return pack({k:v for k,v in p.items() if k not in ('_answers','_queries')})
    if len(data)>950000:raise Stop('Project too large for cloud storage. Export your existing work and start a new project.')
    return data

def unpack(data):
    return json.loads(zlib.decompress(data['body']))

class Library:
    def __init__(self,db,owner):
        self.db=db
        self.account=db.collection('folioUsers').document(owner)
        self.projects=self.account.collection('projects')
        self.bookmarks=self.account.collection('bookmarks')

    def save_source(self,source,topic):
        row=bookmark(source,topic)
        try:self.bookmarks.document(row['id']).create(dict(body=pack(row),stamp=row['saved']))
        except AlreadyExists:pass

    def saved_sources(self):
        return [unpack(s.to_dict()) for s in self.bookmarks.order_by('stamp',direction='DESCENDING').stream()]

    def remove_source(self,key):
        if not re.fullmatch('[a-f0-9]{64}',key):raise Stop('Invalid bookmark.')
        self.bookmarks.document(key).delete()

    def ref(self,i):
        if not re.fullmatch('[a-f0-9]{32}',i):raise Stop('Invalid project.')
        return self.projects.document(i)

    def write(self,i,p,job=''):
        ref=self.ref(i)
        snap=ref.get()
        if snap.exists and snap.get('job'):raise Stop('This project is busy.')
        row=dict(body=pack(p),stamp=now(),job=job,cancel=False,heartbeat=time.time())
        try:
            if snap.exists:ref.update(row,option=self.db.write_option(last_update_time=snap.update_time))
            else:ref.create(row)
        except (FailedPrecondition,AlreadyExists,NotFound):raise Stop('Project changed. Refresh and retry.') from None

    def read(self,i):
        ref=self.ref(i)
        snap=ref.get()
        if not snap.exists:return None,'',False
        row=snap.to_dict()
        p=unpack(row)
        if row['job'] and time.time()-row['heartbeat']>600:
            p.update(status='Interrupted · retry from the last checkpoint',outcome='error')
            try:ref.update(dict(body=pack(p),job='',cancel=False),option=self.db.write_option(last_update_time=snap.update_time))
            except FailedPrecondition:pass
            return self.read(i)
        return p,row['job'],row['cancel']

    def listing(self):
        return [(unpack(r),r['stamp'],r['job']) for r in
                (s.to_dict() for s in self.projects.order_by('stamp',direction='DESCENDING').stream())]

    def delete(self,i):
        ref=self.ref(i)
        snap=ref.get()
        if snap.exists and not snap.get('job'):
            ref.delete(option=self.db.write_option(last_update_time=snap.update_time))

    def pause(self,i,job):
        ref=self.ref(i)
        snap=ref.get()
        if snap.exists and job and snap.get('job')==job:
            try:ref.update({'cancel':True},option=self.db.write_option(last_update_time=snap.update_time))
            except FailedPrecondition:raise Stop('The job changed. Try pausing again.') from None

    def checkpoint(self,i,job,p,done):
        ref=self.ref(i)
        for _ in range(3):
            snap=ref.get()
            if not snap.exists or snap.get('job')!=job:raise Stop('Job no longer active.')
            fields=dict(body=pack(p),stamp=now(),heartbeat=time.time())
            if done:fields.update(job='',cancel=False)
            try:
                ref.update(fields,option=self.db.write_option(last_update_time=snap.update_time))
                return snap.get('cancel')
            except FailedPrecondition:continue
        raise Stop('Project changed during research.')

def save(p):store().write(p['id'],p)
def save_source(source,topic):store().save_source(source,topic)
def saved_sources():return store().saved_sources()
def remove_source(key):store().remove_source(key)
def read(i):return store().read(i)
def library():return store().listing()
def pause(i,j):store().pause(i,j)
def delete(i):store().delete(i)
def templates():return (store().account.get().to_dict() or {}).get('templates',[])
def add_template(t):store().account.set({'templates':firestore.ArrayUnion([t])},merge=True)

def verified_email():
    claims=st.user.to_dict()
    if not st.user.get('is_logged_in',False):raise Stop('Sign in to continue.')
    identify(claims,session=True)
    return claims['email']

def allowance(name):
    from shared_ai import daily_limits
    return daily_limits(name,st.secrets.get('folio_ai',{}),verified_email())

def show_allowance(name):
    from shared_ai import DAY,LITE
    from datetime import datetime
    owner=store()
    try:
        row=owner.account.collection('limits').document('lite' if name==LITE else 'shared').get().to_dict() or {}
    except Exception:
        st.warning('Unable to check the allowance right now.')
        return
    if row.get('day')!=datetime.now(DAY).date().isoformat():row={}
    st.write('Remaining today · '+' · '.join(f'{max(0,limit-row.get(kind,0))} {kind}' for kind,limit in allowance(name).items()))

def launch(p,c,keys,action,arg=''):
    check(c,keys,action if action in ('Search','Chat','Embeddings') else 'Run')
    if (c['chat'] not in CHAT or (c['model'],c['base'])!=CHAT[c['chat']] or c['roles']
        or c['embed']!='Local lexical' or not set(c['sources'])<=set(WEB+ACADEMIC)):
        raise Stop('Unsupported hosted configuration.')
    if len(p['topic'])>1200 or len(json.dumps(arg))>10000 or len(c['instructions'])>3000:
        raise Stop('Shorten the topic, question or instructions for this shared site.')
    owner=store()
    pool=slots()
    if not pool.acquire(blocking=False):raise Stop('The free server is busy with another research job. Please try again shortly.')
    job=uid()
    p=dict(p,status='Starting',outcome='running',action=action,local_cpu=False)
    def task():
        try:run_job(owner,p,job,c,keys,action,arg,backup,claude)
        finally:pool.release()
    try:
        from routing import prepare,PROVIDERS
        primary=c['chat']
        settings=st.secrets.get('folio_ai',{}) if primary in PROVIDERS else {}
        # Article follow-ups retrieve sources only. Co-STORM asks the model.
        route_action='Search' if action=='Ask' and not p['co'] else action
        if action in ('Ask','Panel') or (action=='Start' and p['co'] and not p.get('open_panel')):
            from paper_check import identifiers
            question=p['topic'] if action=='Start' else arg.get('question','') if action=='Panel' else arg
            if p.get('paper_focus') or identifiers(question):route_action='Search'
        c,keys,arg=prepare(owner,c,keys,route_action,arg,settings,verified_email())
        backup=claude=None
        from shared_ai import NAME,claude_settings
        if c['chat']==NAME and c.get('claude_writing') and route_action not in ('Search','Embeddings'):
            claude=claude_settings(settings,action)
        else:
            c.pop('claude_writing',None)
        if c['chat'] in PROVIDERS and keys.get(c['chat'])==settings.get('openai_api_key','').strip():
            from shared_ai import backup_settings,plan
            pool2=backup_settings(settings)
            if pool2:backup=(*pool2,plan(route_action,arg,c['chat'])[2])
        if c['chat']!=primary:
            p['events']=p['events']+[f"Allowance reached · switched from {primary} to {c['chat']}"]
            st.toast('Switched to '+c['chat']+' for this job')
        owner.write(p['id'],p,job)
        threading.Thread(target=task,daemon=True).start()
    except Exception:
        pool.release()
        raise

@st.cache_resource
def slots():
    return threading.BoundedSemaphore(1)

def run_job(owner,p,job,c,keys,action,arg,backup=None,claude=None):
    """Each subprocess sees a scratch database containing only this project."""
    i=p['id']
    try:
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'library.db'
            con=sqlite3.connect(path)
            try:
                with con:
                    con.execute('create table projects(id primary key,data,stamp,job,cancel,heartbeat)')
                    con.execute('insert into projects values(?,?,?,?,0,?)',(i,json.dumps(p),now(),job,time.time()))
                env={k:os.environ[k] for k in ('PATH','SYSTEMROOT','TEMP','TMP','LANG','LD_LIBRARY_PATH','SENTRY_DSN','SENTRY_ENVIRONMENT','SENTRY_RELEASE') if k in os.environ}
                env.update(OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1',HOME=tmp,USERPROFILE=tmp,FOLIO_HOME=tmp,PYTHONUTF8='1',LITELLM_LOCAL_MODEL_COST_MAP='True',
                           HF_HUB_OFFLINE='1',DSP_CACHEBOOL='false',PYTHONHASHSEED='123')
                start=time.monotonic()
                with subprocess.Popen([sys.executable,str(Path(__file__).with_name('worker.py').resolve())],
                        cwd=tmp,env=env,stdin=subprocess.PIPE,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL) as proc:
                    try:
                        def write_line(value):
                            proc.stdin.write((json.dumps(value)+'\n').encode())
                            proc.stdin.flush()
                        write_line([i,job,c,keys,action,arg,bool(backup)])
                        pending={n:v for n,v in [('backup',backup),('claude',claude)] if v}
                        if not pending:proc.stdin.close()
                        while True:
                            for source in list(pending):
                                if not (Path(tmp)/('.request-'+source)).exists():continue
                                from shared_ai import reserve_retry
                                secret,cap,cents=pending.pop(source)
                                try:
                                    reserve_retry(owner.db.transaction(),owner.db.collection('folioLimits').document(source),cents,cap)
                                except Exception:
                                    import folio_monitor
                                    folio_monitor.limit_event(source)
                                    secret=None
                                write_line(secret)
                                if not pending:proc.stdin.close()
                            try:proc.wait(timeout=5)
                            except subprocess.TimeoutExpired:pass
                            raw,busy=con.execute('select data,job from projects where id=?',(i,)).fetchone()
                            current=json.loads(raw)
                            if busy and proc.poll() is not None:raise Stop('Worker stopped unexpectedly.')
                            cancel=owner.checkpoint(i,job,current,not busy)
                            if not busy:return
                            if cancel:
                                with con:con.execute('update projects set cancel=1 where id=?',(i,))
                            if time.monotonic()-start>1800:raise Stop('Job time limit reached.')
                    finally:
                        if proc.poll() is None:proc.terminate()
            finally:con.close()
    except Exception as exc:
        if not isinstance(exc,Stop):
            import folio_monitor
            folio_monitor.report(exc)
        last,active,_=owner.read(i)
        if active==job:
            last.update(status=str(exc) if isinstance(exc,Stop) else 'Worker stopped. Check cloud configuration and quota.',outcome='error')
            owner.checkpoint(i,job,last,True)
