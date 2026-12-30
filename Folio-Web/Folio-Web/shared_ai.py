"""Hosted-only OpenAI transport and per-account/site reservations."""
from datetime import datetime,timedelta,timezone
import json
import requests
import folio_monitor as monitor
from google.cloud import firestore
from registry import Stop

NAME='Folio AI'
LITE='Folio Lite'
PROVIDERS=(NAME,LITE)
LITE_LIMITS={'research':2,'discussion':5}
LITE_CENTS=5
MODEL='gpt-5.4-mini'
LITE_MODEL='gpt-5.4-nano'
STANDARD_CENTS=40
DAY=timezone(timedelta(hours=8))
LIMITS={'research':3,'discussion':15}
EXTRA={'research':1,'discussion':3}

class Exhausted(Stop):
    """Only a confirmed lack of capacity permits another route."""

class SiteFull(Exhausted):
    """Only the site reservation, never a user limit."""

class Unavailable(Stop):
    """A transient failure, never a permission or safety rejection."""

def daily_limits(name,settings,email):
    if name==LITE:return LITE_LIMITS
    owner=settings.get('owner_email')
    if not isinstance(owner,str) or not owner.strip() or owner.strip().casefold()!=email.strip().casefold():
        return LIMITS
    result={}
    for kind,default in [('research',10),('discussion',40)]:
        value=settings.get('owner_'+kind,default)
        result[kind]=value if type(value)==int and value>=LIMITS[kind] else default
    return result

def lite_config(c):
    return dict(c,depth=1,k=min(c['k'],3),output=min(c['output'],512),
                style=c['style']+' Keep sections concise, at most 100 words each.')

def plan(action,arg,name=NAME):
    if action in ('Search','Embeddings'):return None
    cents=LITE_CENTS if name==LITE else STANDARD_CENTS
    if action=='Chat':return 'discussion',1,1
    if action in ('Next','Panel','Ask','Auto','Peer','Refine','Practice'):
        count=int(arg) if action=='Auto' else 1
        if not 1<=count<=8:raise Stop('Invalid number of turns.')
        return 'discussion',count,cents
    return 'research',1,cents

def allocate(person,site,day,job,cap,limits=LIMITS,bonus=False):
    kind,count,cents=job
    today=day.isoformat()
    user=dict(person) if person.get('day')==today else {'day':today}
    first=(day-timedelta(days=30)).isoformat()
    ledger={k:v for k,v in site.get('days',{}).items() if first<=k<=today}
    # Allow modest overflow only within half the daily pace, leaving headroom
    # for regular users. Both reads and writes are in the same transaction.
    spare=(bonus and ledger.get(today,0)+cents<=cap//62
           and sum(ledger.values())+cents<=cap-cap//31)
    if user.get(kind,0)+count>limits[kind]+(EXTRA[kind] if spare else 0):
        name,other=(LITE,NAME) if limits==LITE_LIMITS else (NAME,LITE)
        raise Exhausted(f'Daily {name} {kind} limit exceeded. Check {other} in Research settings → Chat provider or wait until midnight Singapore time.')
    if sum(ledger.values())+cents>cap:
        raise SiteFull('Folio AI has reached its shared allowance. Use a personal key or choose Find sources.')
    ledger[today]=ledger.get(today,0)+cents
    user[kind]=user.get(kind,0)+count
    return user,{'days':ledger}

@firestore.transactional
def reserve(transaction,account,site,job,cap,limits=LIMITS):
    person=account.get(transaction=transaction).to_dict() or {}
    total=site.get(transaction=transaction).to_dict() or {}
    user,ledger=allocate(person,total,datetime.now(DAY).date(),job,cap,limits,bonus=limits!=LITE_LIMITS)
    transaction.set(account,user)
    transaction.set(site,ledger)

def backup_settings(settings):
    secret=settings.get('backup_openai_api_key','').strip()
    cap=settings.get('backup_budget_usd',180)
    if not secret:return None
    if not secret.startswith('sk-') or secret==settings.get('openai_api_key','').strip():
        raise Stop('Configure a distinct backup OpenAI project key.')
    if type(cap)!=int or not 1<=cap<=200:
        raise Stop('Set backup_budget_usd to a whole number from 1 to 200.')
    return secret,cap*100

@firestore.transactional
def reserve_retry(transaction,site,cents,cap):
    # The first reservation already counted this user's job. Retain it since
    # earlier requests in this job may have succeeded on the first account.
    total=site.get(transaction=transaction).to_dict() or {}
    _,ledger=allocate({},total,datetime.now(DAY).date(),('research',1,cents),cap)
    transaction.set(site,ledger)

def authorize(owner,c,keys,action,arg,settings,email=''):
    # Never place the secret in the UI configuration, project, or a widget.
    clean={n:v for n,v in keys.items() if n not in PROVIDERS}
    name=c['chat']
    if name not in PROVIDERS:return clean
    job=plan(action,arg,name)
    if not job:return clean
    secret=settings.get('openai_api_key','').strip()
    if not secret.startswith('sk-') or settings.get('enabled') is not True:
        raise Stop('Folio AI is currently disabled.')
    cap=settings.get('budget_usd',40)
    if type(cap)!=int or not 1<=cap<=40:raise Stop('Set budget_usd to a whole number from 1 to 40.')
    backup=backup_settings(settings)
    try:
        account=owner.account.collection('limits').document('lite' if name==LITE else 'shared')
        sites=owner.db.collection('folioLimits')
        limits=daily_limits(name,settings,email)
        try:
            reserve(owner.db.transaction(),account,sites.document('shared'),job,cap*100,limits)
        except SiteFull:
            if not backup:raise
            secret,backup_cap=backup
            reserve(owner.db.transaction(),account,sites.document('backup'),job,backup_cap,limits)
    except Stop:raise
    except Exception:
        monitor.limit_event('verification')
        raise Stop('Cannot verify Folio AI allowance. No model request was sent.') from None
    clean[name]=secret
    return clean

def credit_error(response):
    if response.status_code!=429:return False
    try:
        return response.json()['error']['code'] in ('credit_balance_exhausted','insufficient_quota')
    except (ValueError,KeyError,TypeError):
        return False

def request_backup():
    # The parent checks the second budget before sending a key over stdin.
    import sys
    from pathlib import Path
    Path('.request-backup').touch()
    return json.loads(sys.stdin.readline())

def send(j,name,payload):
    for attempt in range(2):
        with j.lock:key=j.keys[name]
        with requests.Session() as session:
            session.trust_env=False
            response=session.post('https://api.openai.com/v1/chat/completions',
                headers={'Authorization':'Bearer '+key},timeout=(10,100),
                allow_redirects=False,json=payload)
        exhausted=credit_error(response)
        if response.status_code!=200:
            monitor.count(j,'api_errors','openai_errors','credit_errors' if exhausted else
                          'rate_limits' if response.status_code==429 else None)
        if attempt or not exhausted:return response
        with j.lock:
            if j.keys[name]==key:
                if not getattr(j,'backup_available',False):return response
                j.backup_available=False
                replacement=request_backup()
                if not replacement:return response
                j.keys[name]=replacement
                monitor.count(j,'fallbacks')
                j.event('Switched to the second shared Folio budget')

def complete(j,messages,limit,test):
    name=j.c['chat']
    cents=plan('Chat' if test else 'Start','',name)[2]
    # USD per million tokens, in cents. Standard mini and Lite nano.
    # Count UTF-8 bytes plus framing as an upper estimate of text tokens.
    if any(not isinstance(m.get('content'),str) for m in messages):
        raise Stop('Folio AI accepts text only.')
    size=len(json.dumps(messages,ensure_ascii=False).encode())+128+32*len(messages)
    # Units are 1/100 of a microdollar.
    charge=size*20+limit*125 if name==LITE else size*75+limit*450
    with j.lock:
        total=getattr(j,'shared_charge',0)+charge
        if total>cents*1_000_000:
            j.failure=name+' job allowance reached. Try fewer personas or shorter answers.'
            raise Stop(j.failure)
        j.reserve(name,size+limit,free=True)
        j.shared_charge=total
        j.p['usage'][name]['estimate']+=charge/100_000_000
    try:
        response=send(j,name,dict(model=LITE_MODEL if name==LITE else MODEL,
            messages=messages,store=False,reasoning_effort='none',max_completion_tokens=limit))
        if credit_error(response):
            raise Unavailable(name+' shared credits unavailable. Check the site budgets and OpenAI balances.')
        if response.status_code in (429,500,502,503,504):
            raise Unavailable(f'{name} temporarily unavailable (HTTP {response.status_code}).')
        if response.status_code!=200:
            raise Stop({401:'Folio AI key rejected. Ask the owner to check Streamlit Secrets.',
                        403:'Folio AI needs permission to use this model and Chat Completions.',
                        429:'Folio AI rate limit or credit balance reached. Try again later.'}.get(
                            response.status_code,f'Folio AI received HTTP {response.status_code}.'))
        result=response.json()
        reply=result['choices'][0]['message']['content']
        if not reply:raise Stop('Folio AI returned an empty answer.')
        with j.lock:j.p['usage'][name]['reported']+=result.get('usage',{}).get('total_tokens',0)
        return [reply]
    except Unavailable:raise
    except (requests.Timeout,requests.ConnectionError):
        monitor.count(j,'api_errors','openai_errors')
        raise Unavailable(name+' connection failed.') from None
    except Stop as exc:
        j.failure=str(exc)
        raise
    except Exception:
        j.failure='Folio AI request failed. Please try again later.'
        raise Stop(j.failure) from None

# Shared writing is opt-in and uses its own rolling site allowance.
SONNET='claude-sonnet-4-6'
CLAUDE_LABEL='Folio AI · Claude'
CLAUDE_CENTS=100

def claude_settings(settings,action):
    key=settings.get('anthropic_api_key','').strip()
    budget=settings.get('claude_budget_usd',180)
    if not key.startswith('sk-ant-') or type(budget)!=int or not 1<=budget<=200:
        raise Stop('Check the shared Anthropic key and set claude_budget_usd from 1 to 200.')
    return key,budget*100,1 if action=='Chat' else CLAUDE_CENTS

def request_claude():
    import sys
    from pathlib import Path
    Path('.request-claude').touch()
    return json.loads(sys.stdin.readline())

def write_with_claude(j,messages,limit,test):
    if any(m.get('role') not in ('user','assistant','system') or
           not isinstance(m.get('content'),str) for m in messages):
        raise Stop('Shared Claude supports text messages only.')
    turns=[dict(role=m['role'],content=m['content']) for m in messages if m['role']!='system']
    system='\n\n'.join(m['content'] for m in messages if m['role']=='system')
    payload=dict(model=SONNET,max_tokens=limit,messages=turns)
    if system:payload['system']=system
    size=len(json.dumps(payload,ensure_ascii=False).encode())+256+64*len(messages)
    charge=size*300+limit*1500  # $3 input and $15 output per million
    with j.lock:
        if not hasattr(j,'claude_key'):
            j.claude_key=request_claude()
        if not j.claude_key:
            monitor.count(j,'budget_blocks')
            raise Unavailable('Shared Claude budget unavailable.')
        total=getattr(j,'claude_charge',0)+charge
        if total>(1 if test else CLAUDE_CENTS)*1_000_000:
            monitor.count(j,'budget_blocks')
            raise Unavailable('Claude job allowance reached.')
        j.reserve(CLAUDE_LABEL,size+limit,free=True)
        j.claude_charge=total
        j.p['usage'][CLAUDE_LABEL]['estimate']+=charge/100_000_000
    try:
        with requests.Session() as session:
            session.trust_env=False
            response=session.post('https://api.anthropic.com/v1/messages',
                headers={'x-api-key':j.claude_key,'anthropic-version':'2023-06-01'},
                timeout=(10,100),allow_redirects=False,json=payload)
        if response.status_code!=200:
            depleted=response.status_code==402 or (response.status_code==400 and 'credit balance is too low' in response.text.lower())
            monitor.count(j,'api_errors','claude_errors','credit_errors' if depleted else
                          'rate_limits' if response.status_code==429 else None)
        if response.status_code in (402,429,500,502,503,504,529):
            raise Unavailable('Shared Claude temporarily unavailable.')
        if response.status_code in (401,403):
            raise Stop('Check the shared Claude key and Sonnet access in Anthropic Console.')
        if response.status_code==400 and 'credit balance is too low' in response.text.lower():
            raise Unavailable('Shared Claude credits depleted.')
        if response.status_code!=200:
            raise Stop(f'Claude received HTTP {response.status_code}.')
        result=response.json()
        if result.get('stop_reason')=='refusal':
            raise Stop('Claude declined this request.')
        answer='\n'.join(b['text'] for b in result['content'] if b['type']=='text').strip()
        if not answer:raise Stop('Claude returned no text.')
        usage=result.get('usage',{})
        with j.lock:
            j.p['usage'][CLAUDE_LABEL]['reported']+=usage.get('input_tokens',0)+usage.get('output_tokens',0)
        return [answer]
    except (Unavailable,Stop):raise
    except (requests.Timeout,requests.ConnectionError):
        monitor.count(j,'api_errors','claude_errors')
        raise Unavailable('Claude connection failed.') from None
    except Exception:
        raise Stop('Could not read the Claude response.') from None
