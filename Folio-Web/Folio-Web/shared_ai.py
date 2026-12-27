"""Hosted-only OpenAI transport and per-account/site reservations."""
from datetime import datetime,timedelta,timezone
import json
import requests
from google.cloud import firestore
from registry import Stop

NAME='Folio AI'
LITE='Folio Lite'
PROVIDERS=(NAME,LITE)
LITE_LIMITS={'research':2,'discussion':5}
LITE_CENTS=5
MODEL='gpt-5.4-nano'
DAY=timezone(timedelta(hours=8))
LIMITS={'research':3,'discussion':15}
EXTRA={'research':1,'discussion':3}

class Exhausted(Stop):
    """Only a confirmed lack of capacity permits another route."""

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
    cents=LITE_CENTS if name==LITE else 10
    if action=='Chat':return 'discussion',1,1
    if action in ('Next','Panel','Ask','Auto','Peer','Refine'):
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
        raise Exhausted('Folio AI has reached its shared allowance. Use a personal key or choose Find sources.')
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
    try:
        reserve(owner.db.transaction(),owner.account.collection('limits').document('lite' if name==LITE else 'shared'),
                owner.db.collection('folioLimits').document('shared'),job,cap*100,daily_limits(name,settings,email))
    except Stop:raise
    except Exception:
        raise Stop('Cannot verify Folio AI allowance. No model request was sent.') from None
    clean[name]=secret
    return clean

def complete(j,messages,limit,test):
    name=j.c['chat']
    cents=plan('Chat' if test else 'Start','',name)[2]
    # Conservative reservations at $0.20/M input and $1.25/M output.
    # Count UTF-8 bytes plus framing as an upper estimate of text tokens.
    if any(not isinstance(m.get('content'),str) for m in messages):
        raise Stop('Folio AI accepts text only.')
    size=len(json.dumps(messages,ensure_ascii=False).encode())+128+32*len(messages)
    # Units are 1/100 of a microdollar.
    charge=size*20+limit*125
    with j.lock:
        total=getattr(j,'shared_charge',0)+charge
        if total>cents*1_000_000:
            j.failure=name+' job allowance reached. Try fewer personas or shorter answers.'
            raise Stop(j.failure)
        j.reserve(name,size+limit,free=True)
        j.shared_charge=total
        j.p['usage'][name]['estimate']+=charge/100_000_000
    try:
        with requests.Session() as session:
            session.trust_env=False
            response=session.post('https://api.openai.com/v1/chat/completions',
                headers={'Authorization':'Bearer '+j.keys[name]},timeout=(10,100),
                allow_redirects=False,json=dict(model=MODEL,messages=messages,store=False,
                    reasoning_effort='none',max_completion_tokens=limit))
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
        raise Unavailable(name+' connection failed.') from None
    except Stop as exc:
        j.failure=str(exc)
        raise
    except Exception:
        j.failure='Folio AI request failed. Please try again later.'
        raise Stop(j.failure) from None
