"""Service IDs, endpoints and help. Credentials are scoped to service and endpoint."""
import hashlib
import os
from pathlib import Path

LOCAL_SERVERS = ['Ollama','LM Studio']
PERSONAL='Qwen on this PC'
MODEL_DIR=Path(os.environ.get('LOCALAPPDATA',''))/'FolioDesk'/'local-qwen'
MODEL_EXE=MODEL_DIR/'b13710'/'llama-server.exe'
MODEL_FILE=MODEL_DIR/'qwen.gguf'
LOCAL = LOCAL_SERVERS.copy()
CHAT = {
 'Ollama': ('openai/qwen2.5:7b','http://127.0.0.1:11434/v1'),
 'LM Studio': ('openai/loaded-model','http://127.0.0.1:1234/v1'),
 'OpenAI': ('openai/gpt-4.1-mini',''),
 'Claude': ('anthropic/claude-sonnet-4-6',''),
 'Gemini': ('openai/gemini-3.1-flash-lite','https://generativelanguage.googleapis.com/v1beta/openai'),
 'Groq': ('openai/openai/gpt-oss-120b','https://api.groq.com/openai/v1'),
 'OpenRouter': ('openai/openai/gpt-4.1-mini','https://openrouter.ai/api/v1'),
 'DeepSeek': ('openai/deepseek-chat','https://api.deepseek.com'),
 'Mistral': ('openai/mistral-small-latest','https://api.mistral.ai/v1'),
 'xAI': ('openai/grok-4','https://api.x.ai/v1'),
 'Hugging Face': ('openai/Qwen/Qwen2.5-7B-Instruct','https://router.huggingface.co/v1'),
 'Compatible': ('openai/model-id',''),
 'Manual LiteLLM': ('','')
}
ACADEMIC=['JSTOR','Google Scholar','PubMed','Europe PMC','Semantic Scholar','Crossref','OpenAlex']
WEB=['Z-Library','DuckDuckGo','Wikipedia','You.com','Tavily','Brave','Serper','SerpAPI','Exa','SearXNG','Custom']
FREE=['JSTOR','Z-Library','DuckDuckGo','Wikipedia','PubMed','Europe PMC','Crossref','OpenAlex public']
PRESETS={
 'Local · Ollama':('Ollama',['DuckDuckGo'],'General Web'),
 'Local · LM Studio':('LM Studio',['DuckDuckGo'],'General Web'),
 'Cloud allowance · check eligibility':('Groq',['DuckDuckGo'],'General Web'),
 'Academic':('Ollama',['PubMed','Europe PMC'],'Academic'),
 'Professional · OpenAI':('OpenAI',['Tavily'],'General Web'),
 'Professional · Claude':('Claude',['You.com'],'General Web')}
ROLES=['Interview','Questions','Synthesis','Outline','Writing','Polishing','Roundtable']

LOCAL_SERVERS=[]
LOCAL=[]
CHAT={n:CHAT[n] for n in ('Groq','OpenAI','Claude','Mistral','DeepSeek','OpenRouter')}
CHAT['DeepSeek']=('openai/deepseek-flash','https://api.deepseek.com')
CHAT['Folio AI']=('openai/gpt-5.4-mini','https://api.openai.com/v1')
CHAT['Folio Lite']=('openai/gpt-5.4-nano','https://api.openai.com/v1')
WEB=['DuckDuckGo','Wikipedia','You.com','Tavily','Brave','Z-Library']
PRESETS={'Groq · free plan (18+)':('Groq',['DuckDuckGo'],'General Web'),
         'Academic':('Groq',['PubMed','Europe PMC'],'Academic'),
         'OpenAI':('OpenAI',['DuckDuckGo'],'General Web')}

def scope(name,base=''):
    return name+'-'+hashlib.sha256(base.encode()).hexdigest()[:16]

def order(c):
    if c.get('test_you_only'):return ['You.com']
    mode=c['mode']
    chosen=c['sources']
    if mode=='Academic':
        chosen=[s for s in chosen if s in ACADEMIC]+['PubMed','Europe PMC']
        if not c['strict']: chosen+=['Wikipedia']
    elif mode=='Wikipedia Focus': chosen=['Wikipedia']
    else:
        chosen=chosen+(['PubMed','Europe PMC'] if mode=='Hybrid' else [])+['DuckDuckGo']
        if mode=='General Web' and c.get('public_fallbacks',True):
            chosen+=['Europe PMC']
            if 'OpenAlex' not in chosen:chosen+=['OpenAlex public']
            chosen+=['Wikipedia','Crossref']
        else:chosen+=['Wikipedia']
    return list(dict.fromkeys(chosen))

class Stop(Exception): pass

def catalog_origin(url):
    from urllib.parse import urlsplit
    import re
    try:
        u=urlsplit(url.strip())
        if (u.scheme=='https' and re.fullmatch(r'[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}',u.netloc)
                and u.path in ('','/') and not u.query and not u.fragment):
            return 'https://'+u.netloc.lower()
    except ValueError:pass
    raise Stop('Z-Library needs a trusted public HTTPS catalog origin without a path, login or query.')

def check(c,keys,part='Run'):
    if part in ('Chat','Run'):
        from urllib.parse import urlsplit
        if c.get('base') and (urlsplit(c['base']).username or '?' in c['base'] or '#' in c['base']):raise Stop('Keep credentials in the key field only.')
        name=c['chat']
        if not c['model'] or '/' not in c['model']: raise Stop('Chat needs provider/model syntax.')
        if name in LOCAL and any('cloud' in m.lower() for m in [c['model'],*c['roles'].values()]):
            raise Stop('Choose a downloaded local model.')
        if name=='Manual LiteLLM' and any(m and m.split('/')[0]!=c['model'].split('/')[0] for m in c['roles'].values()):
            raise Stop('Manual role models must share the same provider prefix.')
        if name=='Compatible' and not c['base']: raise Stop('Enter the compatible server URL.')
        if name not in LOCAL:
            if c['free']: raise Stop('Turn off keyless search only and add your provider key for AI writing.')
            if not keys.get(name): raise Stop('Add a chat key for '+name)
    if part in ('Search','Run'):
        from datetime import date
        try:
            for field in ['start','end']:
                if c[field]:date.fromisoformat(c[field])
        except ValueError:raise Stop('Use YYYY-MM-DD for dates.')
        if c['start'] and c['end'] and c['start']>c['end']:raise Stop('Start date must be before the end date.')
        if c['mode']=='Custom Domains' and not c['domains'].strip(): raise Stop('Enter at least one domain.')
        for s in order(c):
            if s=='Z-Library':catalog_origin(c.get('zlibrary',''))
            if s in FREE: continue
            if c['free']: raise Stop(s+' blocked by free-only mode.')
            if s not in ('SearXNG','Custom') and not keys.get(s): raise Stop('Add a search key for '+s)
            if s=='Custom' and c['auth']!='None' and not keys.get(s): raise Stop('Add the custom API key.')
    if part in ('Embeddings','Run') and c['embed'] in LOCAL and 'cloud' in c['emodel'].lower():raise Stop('Choose a downloaded embedding model.')
    if part in ('Embeddings','Run') and c['embed']=='OpenAI':
        if c['free'] or not keys.get('Embedding'): raise Stop('OpenAI embeddings need a separate key and paid access.')
