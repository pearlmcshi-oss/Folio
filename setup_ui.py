from pathlib import Path
import streamlit as st
from registry import *
import accounts as desk
from shared_ai import PROVIDERS,LITE
S=st.session_state

def credential(name,base=''):
    if name=='Google Scholar':
        st.caption('Use a [SerpApi key](https://serpapi.com/google-scholar-api) for Google Scholar. Queries use your SerpApi quota.')
    if name=='Gemini':
        st.info('Google requires users to be 18+ and prohibits Gemini API use in apps likely to reach minors. Eligible adults can create a personal key in [Google AI Studio](https://aistudio.google.com/apikey). Check [terms](https://ai.google.dev/gemini-api/terms) and [free tier limits](https://ai.google.dev/gemini-api/docs/pricing).')
    elif name=='Groq':
        st.caption('For users 18+ only. Check your [Groq free plan limits](https://console.groq.com/docs/rate-limits), then [create a personal API key](https://console.groq.com/keys). A full article can use many requests.')
    elif name=='You.com':
        st.caption('Optional for eligible adults. [Create a You.com search key](https://you.com/platform) and check [credit expiry and billing](https://you.com/docs/administration/billing). Remove You.com from Ordered sources to skip it.')
    tag=scope(name,base)
    k='cfg_secret'+tag
    def clear_approval():
        S.pop('approve_'+name,None)
        S.pop('cfg_backup_ok_'+name,None)
        for field in list(S):
            if field.startswith('cfg_backups_') and name in S[field]:
                S[field]=[n for n in S[field] if n!=name]
    val=st.text_input(name+' API key',type='password',key=k,on_change=clear_approval)
    return val.strip()

def prioritize_source(service):
    S.cfg_mode='General Web'
    S.cfg_sources=[service]+[s for s in S.cfg_sources if s!=service]

def search_credentials(c):
    st.subheader('Search API keys')
    st.caption('Optional · Entering a key does not start a search. Keys are held for this session on the host. Clear the field to forget a key.')
    services=['You.com','Tavily','Brave']
    active=order(c)
    keys={}
    for service,tab in zip(services,st.tabs(services)):
        with tab:
            if service!='You.com':
                url='https://app.tavily.com' if service=='Tavily' else 'https://api-dashboard.search.brave.com'
                st.caption(f'[Get a {service} key]({url}) · Check pricing before use.')
            value=credential(service)
            if service in active:
                keys[service]=value
                st.caption(f'Search priority {active.index(service)+1} · Remove from Ordered sources to disable.')
            else:st.caption('Inactive · Your key will stay out of research jobs.')
            if active[0]!=service:
                st.button(f'Use {service} first',on_click=prioritize_source,args=(service,),
                    help='Switch to General Web and search this source first. Other selected sources remain available.')
            if c['free'] and service in active:
                st.warning('Keyless search only is on. Turn it off to use this service.')
    return keys
def guide():
    st.subheader('Connect a service')
    st.write('Open the console, sign up and choose a project or workspace. Check API billing and region access. Create a restricted API key and copy it into the matching masked field. Test that component. Chat subscriptions may exclude API access.')
    st.write('API keys stay in this session and are sent to the server to run your requests. Only enter keys if you trust the host.')
    st.caption('Link review attempted 25 Dec 2026. Some consoles require login or were inaccessible. Confirm quota, expiry and model availability before use.')
    for row in Path(__file__).with_name('services.txt').read_text(encoding='utf8').splitlines():
        n,*links=row.split()
        st.markdown('**'+n.replace('_',' ')+'**  '+' · '.join(f'[{label}](https://{url})' for label,url in zip(['Console / keys','Rates','Docs'],links) if url!='-'))
    st.caption('Compatible and custom services use your chosen operator’s console and rates. Retired Microsoft Bing Search has no preset. For a supported replacement use Custom.')
def preset(label):
    name,sources,mode=PRESETS[label]
    S.cfg_chat=name
    S.cfg_sources=sources
    S.cfg_mode=mode
    S.cfg_multi=mode=='Academic'
    S.cfg_free=name in LOCAL
    S.cfg_embed=name if name in LOCAL_SERVERS else 'Local lexical'
    S.cfg_strict=True
    S.cfg_unknown=False
    for k in list(S):
        if k.startswith(('cfg_model','cfg_role','cfg_base','cfg_emodel')):del S[k]

GEMINI_WORKSPACE='Gemini · separate 18+ workspace'

def select_chat_provider(previous):
    S['show_gemini_workspace']=S.cfg_chat==GEMINI_WORKSPACE
    if S.show_gemini_workspace:
        S.cfg_chat=previous

def shared_enabled():
    try:settings=st.secrets.get('folio_ai',{})
    except FileNotFoundError:return False
    return settings.get('enabled') is True and bool(settings.get('openai_api_key'))

def chat_provider():
    options=[n for n in CHAT if n not in PROVIDERS]
    if shared_enabled():options[:0]=PROVIDERS
    elif S.cfg_chat in PROVIDERS:S.cfg_chat=options[0]
    if 'Gemini' not in CHAT:
        options.insert(3,GEMINI_WORKSPACE)
    provider=st.selectbox('Chat provider',options,key='cfg_chat',
        on_change=select_chat_provider,args=(S.cfg_chat,))
    if S.get('show_gemini_workspace') and 'Gemini' not in CHAT:
        st.info(f'[Google’s Gemini API terms](https://ai.google.dev/gemini-api/terms) restrict use on sites likely to be accessed by minors. This site still uses {provider}. Your keys and research stay here.')
        url=st.secrets.get('gemini_workspace',{}).get('url','')
        import re
        if isinstance(url,str) and re.fullmatch(r'https://[a-z0-9-]+[.]streamlit[.]app/?',url):
            st.link_button('Open Gemini workspace · approved adults only',url)
        else:
            st.caption('The site owner has not linked a separate Gemini workspace.')
        if st.button('Dismiss',key='hide_gemini_workspace'):
            S.show_gemini_workspace=False
            st.rerun()
    return provider

def setup(help_page=False,summary=None,search_only=False):
    if 'cfg_chat' not in S:
        preset(next(iter(PRESETS)))
        if shared_enabled():S.cfg_chat='Folio AI'
    c={}
    keys={}
    def inp(k,label,value=''):return st.text_input(label,value,key='cfg_'+k)
    with st.expander('Setup · Get started without paid APIs',expanded=help_page or not S.get('configured')):
        st.caption('DuckDuckGo needs no key. If it is blocked, Folio tries other sources.')
        st.caption('Use only your own keys on a trusted server. Google sign-in does not grant API credits. Check age requirements and billing before connecting a provider.')
        cols=st.columns(2)
        for idx,label in enumerate(PRESETS):
            cols[idx%2].button(label,on_click=preset,args=(label,),use_container_width=True)
        if S.get('notice'):st.info(S.pop('notice'))
        c['free']=st.toggle('Keyless search only · block paid services and AI calls',key='cfg_free')
        name=c['chat']=chat_provider()
        if name==PERSONAL:
            st.info('This PC runs Qwen 1.5B locally during research. Web searches still leave the device. The portable model is separate from the app.')
        elif name in LOCAL_SERVERS:
            st.info('Install Ollama and run ollama pull qwen2.5:7b and ollama pull nomic-embed-text, or load chat and embedding models in LM Studio and start its local server. Allow several GB of storage and RAM. Use downloaded models only. Web queries leave this device.')
        else:st.warning('Check pricing and model availability. Allowances and promotional credits depend on your account. Eligibility is unverified.')
        model,base=CHAT[name]
        if not LOCAL_SERVERS:
            st.caption('Model · '+model.partition('/')[2])
            consoles={'Mistral':'console.mistral.ai','OpenRouter':'openrouter.ai/keys','DeepSeek':'platform.deepseek.com/api_keys'}
            if name in consoles:st.caption(f'[Get a {name} API key](https://{consoles[name]})')
        if name in ['Compatible','Manual LiteLLM']:base=inp('base'+name,'HTTPS API base (no secrets)')
        c['base']=base
        if name in LOCAL_SERVERS:
            if st.button('Discover local chat models'):
                import requests
                try:
                    with requests.Session() as session:
                        session.trust_env=False
                        response=session.get(base+'/models',timeout=4,allow_redirects=False)
                        response.raise_for_status()
                        S['found'+name]=['openai/'+a['id'] for a in response.json()['data'] if 'cloud' not in a['id'].lower()]
                except Exception:st.error('Cannot list models. Start the local server and load a model.')
            if S.get('found'+name):
                picked=st.selectbox('Local model list',S['found'+name])
                if st.button('Use selected model'):S['cfg_model'+name]=picked
        c['model']=model
        if name in PROVIDERS:
            keys[name]='server-managed'
            st.info(('Shared GPT-5.4 nano' if name==LITE else 'Shared GPT-5.4 mini')+' · No personal API key needed. Prompts, excerpts and discussion text go to OpenAI. Avoid sensitive information.')
            if name!=LITE and st.secrets.get('folio_ai',{}).get('anthropic_api_key'):
                c['claude_writing']=st.checkbox('Use Claude Sonnet 4.6 for writing and peer review',value=True,key='cfg_claude_writing')
                if c['claude_writing']:
                    st.caption('Anthropic receives writing prompts, drafts and relevant sources. OpenAI handles interviews and can finish writing if Claude is unavailable. Test Chat checks Claude. Each writing job reserves up to $1 of the shared Claude budget.')
            limits=desk.allowance(name)
            st.caption(f"{name} · {limits['research']} research jobs and {limits['discussion']} discussion turns daily. Resets at midnight Singapore time. Tests use one turn. Retries and failed jobs count.")
            if name==LITE:
                st.caption('Short sections · one round per perspective · first two specialists only. Lite has its own daily allowance and shares the site budget.')
            else:
                st.caption('Spare site capacity can add one research job and three discussion turns. Folio Lite has a separate daily allowance.')
                st.button('Switch to Folio Lite',on_click=lambda: S.update(cfg_chat=LITE))
            if st.button('Check my remaining allowance'):
                desk.show_allowance(name)
        elif name not in LOCAL:keys[name]=credential(name,base+(c['model'].split('/')[0] if name=='Manual LiteLLM' else ''))
        c['roles']={}
        emb=c['embed']='Local lexical'
        c['emodel']=''
        st.caption('Other providers require your own API key. Find sources works without an AI key.')
        c['mode']=st.selectbox('Search plan',['General Web','Wikipedia Focus','Academic','Hybrid','Custom Domains'],key='cfg_mode')
        c['public_fallbacks']=c['mode']=='General Web' and st.checkbox('Include public research databases in web search',value=True,key='cfg_public_fallbacks',help='Try keyless OpenAlex, Europe PMC and Crossref when earlier sources fail. These services receive search keywords. Access may be rate limited.')
        c['sources']=st.multiselect('Ordered sources · selecting an authenticated service opts into its calls',WEB+ACADEMIC,key='cfg_sources')
        c['strict']=st.checkbox('Strict academic only (Academic plan)',key='cfg_strict')
        c['multi']=st.checkbox('Search all in order, even after success',key='cfg_multi')
        st.caption(' → '.join(order(c))+' · DuckDuckGo is unofficial and may throttle. Wikipedia is background only.')
        c['wiki']=inp('wiki','Wikipedia language','en')
        c['email']=inp('email','Contact email for search API identification')
        c['auth']='None'
        search_keys=search_credentials(c) if not LOCAL_SERVERS else {}
        keys.update(search_keys)
        for s in order(c):
            if s in search_keys:continue
            if s=='Z-Library':
                c['zlibrary']=inp('zlibrary','Z-Library public catalog URL')
                st.caption('Experimental · use a trusted HTTPS catalog homepage. Queries go to this site. Only public book descriptions can support a draft. No login or file downloads.')
            elif s=='Custom':
                c['endpoint']=inp('endpoint','Public HTTPS JSON endpoint')
                c['param']=inp('q','Query parameter','q')
                c['auth']=st.selectbox('Authentication',['None','Header','Bearer','Query'],key='cfg_auth')
                c['header']=inp('header','Header or parameter','X-API-Key')
                c['fields']=inp('fields','List, title, URL, excerpt, date paths','webPages.value,name,url,snippet,datePublished')
                if c['auth']!='None':keys[s]=credential(s,c['endpoint'])
            elif s=='SearXNG':c['searx']=inp('searx','Public HTTPS SearXNG /search URL')
            elif s not in FREE or s=='PubMed':
                if s=='PubMed':st.caption('Optional NCBI key')
                keys[s]=credential(s)
        st.caption('Chat receives prompts, evidence and conversation. Embedding servers receive queries and excerpts. Search receives queries and the contact email. Trust the endpoint before sending data.')
        if st.button('Use these settings'):
            S.configured=True
            st.rerun()
    with st.expander('Advanced settings · writing, filters and spending'):
        c['instructions']=st.text_area('Research instructions',key='cfg_inst')
        fields=[inp(label,label,default) for label,default in [('Audience','General reader'),('Style','Neutral'),('Language','English'),('Article length','About 1200 words'),('Citation style','Numbered inline [1]')]]
        c['style']=' · '.join(fields)+' · Keep [n] citation IDs.'
        c['review']=S.get('cfg_review',False)
        c['domains']=inp('domains','Allowed domains · comma separated')
        left,right=st.columns(2)
        c['start']=left.text_input('From · YYYY-MM-DD',key='cfg_start')
        c['end']=right.text_input('Through · YYYY-MM-DD',key='cfg_end')
        for i,(key,label,low,high,val) in enumerate([('depth','Rounds per perspective',1,5,1),('limit','Maximum sources',1,30,24),('k','Results per search',1,8,3),('turns','Auto-run ceiling',1,8,3),('calls','Requests per job',1,100,80),('tokens','Token reservation per job',100,5000000,400000),('output','Maximum generated tokens per call',128,2048,512 if name==PERSONAL else 1400),('budget','Estimated USD ceiling',0.,1000.,5.),('rate','USD per million tokens (upper estimate)',0.,500.,0.),('searchrate','USD per paid search request',0.,10.,0.)]):
            c[key]=[left,right][i%2].number_input(label,low,high,val,key='cfg_'+key,**({'format':'%.4f'} if isinstance(val,float) else {}))
        c['unknown']=st.checkbox('Allow unpriced calls outside dollar ceiling',key='cfg_unknown')
        st.caption('Zero rates mean unknown for paid routes. Reservations use input bytes plus output limit. Estimates are separate from provider billing.')
    c['credit_services']=[]
    if not c['free'] and not c['unknown']:
        for service,rate in [('Gemini',c['rate']),('Groq',c['rate']),('You.com',c['searchrate'])]:
            if rate or not keys.get(service):continue
            plan='remaining trial credits' if service=='You.com' else 'free plan'
            if st.checkbox(f'I checked my {service} {plan} and allow unpriced {service} requests outside the dollar cap',
                           key='approve_'+service,help='Folio cannot verify your balance. Paid accounts may incur charges. Keep billing disabled if you want to avoid charges.'):
                c['credit_services'].append(service)
    if not search_only:
        from routing import controls
        controls(st,c,keys)
    model_display='Search only · no AI model needed' if search_only else name+' / '+c['model'].partition('/')[2]
    if name in PROVIDERS and not search_only:model_display=name+(' · up to $0.05 shared per job' if name==LITE else ' · up to $0.40 shared per job')
    (summary if summary is not None else st).caption(f"{model_display}  ·  {' → '.join(order(c))}  ·  {c['calls']} calls  ·  {c['tokens']:,} tokens  ·  "+('Free-only' if c['free'] else f"USD {c['budget']:.2f} estimated cap"))
    try:
        check(c,keys,'Search' if search_only else 'Run')
        if not c['free'] and not c['unknown'] and ((not c['rate'] and not search_only and (name not in LOCAL+list(PROVIDERS)+c['credit_services'] or emb=='OpenAI')) or (not c['searchrate'] and any(s not in FREE+c['credit_services'] for s in order(c)))):
            st.warning('Set estimated prices under Advanced settings before using paid routes, or explicitly allow unpriced calls.')
    except Stop as e:st.warning(str(e))
    with st.expander('Test connections · API calls may be billable',expanded=help_page):
        st.caption('Tests send a short chat request, embed “research”, or search for “wetlands” with configured fallback. Search can make several calls.')
        tests=['Chat','Embeddings','Search']
        if 'You.com' in search_keys:tests.append('You.com')
        for col,a in zip(st.columns(len(tests)),tests):
            if col.button('Test '+a):
                try:
                    config=c
                    test_keys=keys
                    if a=='You.com':
                        a='Search'
                        config=dict(c,test_you_only=True,domains='',start='',end='')
                        test_keys={'You.com':keys['You.com']}
                    elif not LOCAL_SERVERS:
                        allowed=order(c) if a=='Search' else [name] if a=='Chat' else []
                        test_keys={s:keys[s] for s in allowed if s in keys}
                    check(config,test_keys,a)
                    p=desk.new('wetlands')
                    p['test']=True
                    desk.save(p)
                    desk.launch(p,config,test_keys,a)
                    S.test=p['id']
                except Stop as e:st.error(str(e))
        if S.get('test'):test_status(S.test)
    if help_page:guide()
    return c,keys

@st.fragment(run_every=3)
def test_status(i):
    p,j,_=desk.read(i)
    if p:
        st.text(p['status'])
        st.text('\n'.join(p['events'][-12:]))
