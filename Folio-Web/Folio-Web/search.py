import re, socket, ipaddress, time, threading
from urllib.parse import urlsplit,urlunsplit,parse_qsl,urlencode
from datetime import date
from bs4 import BeautifulSoup
import requests
from registry import order, FREE, ACADEMIC, Stop

network=threading.local()
def safe(url,resolve=False):
    try:
        u=urlsplit(url)
        h=u.hostname
        if not h or u.scheme not in ('https','http') or u.username is not None or re.search(r'[\s\\<>"\x00-\x1f]',url): return False
        if h.rstrip('.').endswith(('.local','localhost','.internal')): return False
        try: ips=[ipaddress.ip_address(h)]
        except ValueError:
            if not resolve: return bool(re.fullmatch(r'[\w.-]+\.[a-zA-Z]{2,}',h))
            ips=[ipaddress.ip_address(x[4][0]) for x in socket.getaddrinfo(h,u.port or 443)]
        return bool(ips) and all(i.is_global and not i.is_multicast for i in ips)
    except (ValueError,OSError,TypeError): return False

def canonical(url):
    if not safe(url): return ''
    u=urlsplit(url)
    params=[(k,v) for k,v in parse_qsl(u.query) if not k.lower().startswith(('utm_','fbclid','gclid'))]
    return urlunsplit((u.scheme,u.netloc.lower(),u.path.rstrip('/'),urlencode(params),''))

def clean(t):
    return ' '.join(BeautifulSoup(str(t or ''),'html.parser').get_text(' ').split())

def record(title,url,text='',authors='',when='',journal='',doi='',pmid='',kind='Web',access='Snippet'):
    doi=re.sub('^https?://(dx[.])?doi.org/','',str(doi or '').strip().lower())
    return dict(title=clean(title),url=canonical(url or ('https://doi.org/'+doi if doi else '')),
        text=clean(text)[:4000],authors=clean(authors),date=str(when or '')[:10],publication=clean(journal),
        doi=doi,pmid=str(pmid or ''),kind=clean(kind),access=access if text else 'Metadata')

def merge(db,r,s):
    for i,a in db.items():
        if any(r[k] and r[k]==a[k] for k in ('doi','pmid','url')) or (
            len(r['title'])>55 and r['title'].casefold()==a['title'].casefold() and
            r['date'][:4]==a['date'][:4] and not any(r[k] and a[k] and r[k]!=a[k] for k in ('doi','pmid'))):
            for k,v in r.items():
                if not a.get(k): a[k]=v
            if r['text'] and (a['access']=='Metadata' or r['access']=='Abstract' and a['access']!='Abstract'
                    or (a['url']==r['url'] and len(a['text'])<35 and len(r['text'])>len(a['text']))):
                a.update(text=r['text'],access=r['access'])
            if s not in a['via']: a['via'].append(s)
            return i
    i=str(len(db)+1)
    db[i]=dict(r,via=[s],excluded=False)
    return i

def field(obj,path):
    for k in path.split('.'):
        if not k: continue
        obj=obj.get(k) if isinstance(obj,dict) else None
    return obj

def catalog_books(q,c,call):
    from registry import catalog_origin
    from urllib.parse import quote,urljoin
    base=catalog_origin(c.get('zlibrary',''))
    if not safe(base):raise Stop('Choose a public catalog host.')
    results=BeautifulSoup(call(base+'/s/'+quote(q,safe=''),html=True),'html.parser')
    books=[]
    seen=set()
    for card in results.select('z-bookcard, .resItemBox'):
        link=card.select_one('a[href^="/book/"]')
        href=card.get('href') or (link and link.get('href'))
        if not href:continue
        url=canonical(urljoin(base+'/',href))
        if not url.startswith(base+'/book/') or url in seen:continue
        if not re.fullmatch(r'/book/\d+/[\w.-]+(?:/[\w.-]+)*',urlsplit(url).path) or '?' in url:continue
        def read(selector):
            node=card.select_one(selector)
            return node.get_text(' ',strip=True) if node else ''
        title=read('[slot="title"], [itemprop="name"], h3 a') or card.get('title')
        if not title:continue
        description=read('[slot="description"], [itemprop="description"]')
        if not description:
            page=BeautifulSoup(call(url,html=True),'html.parser')
            node=page.select_one('#bookDescriptionBox, [itemprop="description"], .book-description')
            if node:description=node.get_text(' ',strip=True)
        books.append(record(title,url,description,read('[slot="author"], [itemprop="author"], .authors'),
                            card.get('year') or read('[itemprop="datePublished"]'),
                            card.get('publisher') or read('[slot="publisher"], [itemprop="publisher"]'),
                            kind='Book',access='Catalog description'))
        seen.add(url)
        if len(books)>=c['k']:break
    return books

def clean_query(q):
    """Remove model formatting while preserving operators and balanced phrases."""
    q=' '.join(q.split()).replace('“','"').replace('”','"')
    q=re.sub(r'^(?:[-*•]\s+|\d+[.)]\s+)?(?:\*{0,2}(?:search\s+)?(?:query|queries|keywords?)\s*#?\d*\s*[:.)-]\s*\*{0,2}\s*)?', '', q, flags=re.I)
    if q.count('"')%2:q=q.replace('"','')
    return q.strip(' *')

def keywords(text):
    noise=set('a an the why how what where who which when can does do is are in of to for and from with about on as by at into over has have it its basic properties factors contributing role nature'.split())
    return list(dict.fromkeys(w for w in re.findall(r'[^\W_]+',text.casefold()) if w not in noise))

# Section labels and research boilerplate are never evidence of a topic match.
_GENERIC=set("""case study studies example examples background overview context introduction conclusion
summary research analysis review evidence article report paper findings discussion impact implications
perspective perspectives history information section general key main basic topic questions question
explain compare describe discuss examine explore identify arguments against there anything wrong
this that their they them these those should could would were was will did be being been her his she
him he we our you your us looking looked following""".split())

def content_terms(text):
    return {w[:-1] if len(w)>4 and w.endswith('s') and not w.endswith(('ss','us','is')) else w
            for w in keywords(text) if w not in _GENERIC and len(w)>1}

_FILLER=content_terms('specific significant major important different various current potential'
                      ' related change changes affect influence example reason effect issue challenge'
                      ' particular especially most other some such common aspect development'
                      ' more further detail underlying key help understand provide please'
                      ' most often cited frequently top best known documented categories category'
                      ' requested supplied material alone excerpts according based listed respective or'
                      ' authoring relevant relating including any has been do also used across within involved')

# Keep requests about format, tone and sourcing out of the subject filter.
_REQUEST=content_terms("well sourced mainstream discussed discussing regarding accurately summarize summarise "
    "without making value judgments judgements framing neutral reliable reputable concrete directly specific "
    "statement statements interview interviews reporting sources source coverage say said saying tell told")
def evidence_hits(text,focus):
    hits=content_terms(text)&focus
    # An isolated 'body', 'image' or 'sex' in a plot synopsis is ambiguous.
    for pair in ({'body','image'},{'sex','symbol'}):
        if pair<=focus and not pair<=hits:hits-=pair
    return hits

# Keep the object of a trade distinct from the activity. Generic activity
# words alone would let "illegal wildlife trade" match almost any market.
_MARKET=re.compile(r'\b(?:trade|trading|traffick\w*|smuggl\w*|black market|illegal sale)\b',re.I)
_MARKET_NOISE=content_terms('illegal illicit legal unlawful global international cross border organised organized criminal underground black market trade trading trafficking trafficked smuggling sales sale buying selling worldwide')
_EGG=re.compile(r'\b(?:eggs?|oocytes?|ova)\b',re.I)
_HUMAN=re.compile(r'\b(?:humans?|women|woman|female patients?|girls?|ivf|fertility clinics?|assisted reproduction|in vitro fertilisation|in vitro fertilization)\b',re.I)
_DONATION=re.compile(r'\b(?:eggs?|oocytes?)[ -](?:donors?|donation|selling|retrieval|harvesting|freezing|sharing|provision)\b|\b(?:donor|donated|selling|sell|sold|donate|donating|harvested) (?:their |her )?(?:eggs?|oocytes?)\b',re.I)
_DEAL=re.compile(r'\b(?:traffick\w*|trade|market\w*|commercial\w*|compensat\w*|remunerat\w*|reimburse\w*|paid|pay\w*|coerc\w*|exploit\w*|recruit\w*|illegal\w*|unlawful|illicit|cash|purchase\w*|buy\w*|sell\w*|sold|sale\w*|brokers?|inducements?|incentives?|forced?|abuse|financial|ban\w*|regulat\w*|prohibit\w*)\b',re.I)
_ANIMAL=re.compile(r'\b(?:wildlife|reptiles?|fish|amphibians?|birds?|oology|avian|spiders?|tarantulas?|bovine|porcine|murine|mice|mouse|poultry|chickens?|livestock|cattle|equine|zebrafish|sea turtles?)\b',re.I)

def egg_market(topic):
    return bool(_EGG.search(topic) and _DEAL.search(topic) and (not _ANIMAL.search(topic) or _HUMAN.search(topic)) and
                (_HUMAN.search(topic) or _DONATION.search(topic) or
                 (re.search(r'\boocytes?\b',topic,re.I) and not _ANIMAL.search(topic))))

def market_object(topic):
    if not _MARKET.search(topic) or not re.search(r'\b(?:illegal|illicit|smuggl\w*|traffick\w*|black market)\b',topic,re.I):return set()
    return content_terms(topic)-_MARKET_NOISE-_GENERIC-_FILLER-_REQUEST

def egg_score(title,text):
    # Require reproductive and transaction context close to the same mention.
    # A generic biology article can contain "human" and "egg" pages apart.
    doc=title+'. '+text
    best=0
    for match in _EGG.finditer(doc):
        window=doc[max(0,match.start()-240):match.end()+240]
        if not _DEAL.search(window):continue
        explicit=re.search(r'\bhuman (?:eggs?|oocytes?|ova)\b|\b(?:ivf|fertility clinics?)\b',window,re.I)
        if _ANIMAL.search(title+' '+window) and not explicit:continue
        if title.casefold().strip() in ('egg','eggs','oocyte','human reproduction','ovum'):continue
        if not (_DONATION.search(window) or explicit or
                (_HUMAN.search(window) and re.search(r'\boocytes?\b|egg[ -]trafficking|(?:their|her) eggs|harvest\w*.{0,30}eggs',window,re.I))):continue
        best=max(best,4+3*bool(_EGG.search(title))+2*bool(_DEAL.search(title)))
    return best

_DONOR_SEARCH='("egg donation" OR "oocyte donation" OR "egg donors") AND (trafficking OR exploitation OR coercion OR recruitment OR compensation)'
def egg_queries(question):
    detail=[]
    for pattern,word in [(r'recruit','recruitment'),(r'coerc|forc','coercion'),
                         (r'pay|paid|compens','compensation'),(r'law|legal|ban','law'),
                         (r'risk|health','risks')]:
        if re.search(pattern,question,re.I):detail.append(word)
    places=re.findall(r'\b[A-Z][a-z]{2,}\b',question)
    where=next((x for x in places if x.lower() not in _GENERIC and
                x.lower() not in ('what','which','can','how','where','why','when','are','the','human','egg','illegal','who','does','give','list','describe','find','oocyte','trade','trafficking')),'')
    return [' '.join(filter(None,words)) for words in [
        ('human egg trafficking',where,*detail[:1]),
        ('oocyte donation',where,*(detail[:2] or ['compensation','exploitation'])),
        ('egg donor recruitment',where,'payment'),
        ('commercial egg donation',where,'regulation')]]

def question_terms(topic,question):
    if egg_market(topic):
        details=set()
        for group in ('coercion coercive forced force exploitation exploited trafficking abuse',
                      'recruitment recruiting recruited recruit solicitation advertising brokers',
                      'paid payment pay compensation compensated financial money remuneration incentives',
                      'law laws illegal legal unlawful regulation prohibited ban criminal'):
            words=content_terms(group)
            if words & content_terms(question):details.update(words)
        if details:return details
        if re.search(r'\b(?:trade|trafficking|donors?|harvesting|oocytes?|eggs?)\b',question,re.I):
            return content_terms('donors donation oocyte egg eggs recruitment trafficking exploitation')
        if not content_terms(question)-content_terms(topic)-_FILLER-_REQUEST:
            return content_terms('egg eggs oocyte oocytes donation donors trafficking compensation')

    question=re.sub(r'\btrade[- ]offs?\b','tradeoff',question,flags=re.I)
    focus=content_terms(question)-content_terms(topic)-_FILLER
    if not focus:
        words=content_terms(question)-_FILLER
        return words-_REQUEST or words or content_terms(topic)
    focus=focus-_REQUEST or focus
    terms=focus
    for group in ('confidence confident','posing pose posed poses','cost expense price spending', 'cause reason driver', 'economic economy economics',
                  'framework strategy strategies policy doctrine approach plan',
                  'author institution ministry agency department university',
                  'vulnerability vulnerabilities exposure risk threat resilience',
                  'tradeoff compromise tension balance cost benefit',
                  'threat threats terrorism espionage interference cyberattack cybersecurity',
                  'trade export import commerce','security defence defense','port shipping maritime',
                  'film movie cinema','actor actress acting cast starred starring',
                  'retention retain storage store','flood flooding','risk danger threat',
                  'begin began beginning start started outbreak','end ended finish finished',
                  'born birth birthplace','death died','benefit advantage','effect consequence outcome'):
        related=content_terms(group)
        if focus & related:terms=terms|related
    return terms

def passage(text,terms,limit=900):
    """Keep the original wording and context around the strongest matching sentence."""
    if len(text)<=limit:return text
    spans=list(re.finditer(r'[^.!?\n]+[.!?]*',text))
    if not spans:return text[:limit]
    best=max(spans,key=lambda m:len(content_terms(m[0]) & terms))
    start=max(0,best.start()-max(0,limit-len(best[0]))//3)
    return text[min(start,len(text)-limit):][:limit].strip()

def location_focus(topic):
    # Only expand the abbreviation when the question supplies geopolitical context.
    if re.search(r'\b(?:SG|Singapore)\b',topic,re.I) and re.search(
            r'\b(?:trade|maritime|national security|security|geopolitics|defen[cs]e)\b',topic,re.I):
        return 'Singapore'
    return ''

def subjects(topic):
    names=[]
    for phrase in re.findall(r'\b[A-Z][a-z]+(?: [A-Z][a-z]+)+\b',topic):
        phrase=re.sub(r'^(?:The|Is|Can|Does|Why|How|What|When|Where|Who|Should|Will|Was|Did|Explain|Compare) ','',phrase)
        if len(content_terms(phrase))>=2:names.append(phrase)
    return names

def subject_score(topic,title,text,section=''):
    """Require the subject in title or evidence, never in author or journal metadata."""
    case=re.match(r'(?i)^case study\s*[:–—-]\s*(.+)',section.strip('# '))
    if egg_market(topic):return egg_score(title,text)
    objects=market_object(topic)
    if objects and len(objects)<=4 and not location_focus(topic) and not subjects(topic):
        doc=content_terms(title+' '+text)
        if not objects & doc or not (_MARKET.search(title+' '+text) or _DEAL.search(title+' '+text)):return 0
    location=location_focus(topic)
    if location and not case:
        doc=content_terms(title+' '+text)
        if 'singapore' not in doc and 'singaporean' not in doc:return 0
        relevant={'trade','security','maritime','economic','economy','diplomacy','defence','defense','geopolitical','shipping','port','commerce','foreign','diplomatic','investment','globalisation','globalization','cybersecurity','espionage','terrorism','resilience'}
        if not (doc & relevant):return 0
        return 3+len(doc & relevant)
    names=subjects(case[1]) if case else subjects(topic)
    title_words=content_terms(title or "")
    # Explicit phrases constrain all search engines, including lexical fallbacks.
    phrases=re.findall(r'"([^"\n]{3,90})"',topic)
    if len(phrases)==1 and len(content_terms(phrases[0]))>=2:
        words=content_terms(phrases[0])
        if not words<=content_terms(title+' '+text):return 0
    if names:
        def score(name):
            pattern=r'\b'+r'\W+'.join(map(re.escape,name.split()))+r'\b'
            if re.search(pattern,title,re.I):return 6
            if re.search(pattern,text,re.I):return 3
            # Allow a middle name or inflection, but not two disconnected mentions.
            parts=content_terms(name)
            if parts<=title_words and len(title_words)<=len(parts)+1:return 4
            return 0
        return max(map(score,names))
    terms=content_terms(case[1] if case else topic)
    if not terms:return 1
    hits=terms & (title_words | content_terms(text))
    # Short noun phrases have no spare keywords. Keep both parts together
    # in the heading or a local passage, e.g. "electric vehicles".
    anchors=terms-_FILLER-_REQUEST
    if len(anchors)==2 and len(terms)==2 and not case and not _MARKET.search(topic) and not re.search(r'\b(?:and|or|versus|vs)\b',topic,re.I):
        if not anchors<=hits:return 0
        if not anchors & title_words:
            if not any(anchors<=content_terms(text[i:i+300]) for i in range(0,len(text),180)):return 0
    # A single generic word in a long title is not a meaningful match.
    if len(terms)>=3 and len(hits)==1 and hits<=(_MARKET_NOISE|_FILLER|_REQUEST):return 0
    if len(terms)>=3 and len(hits)<2 and (len(title.split())<=2 or not hits & content_terms(text)):return 0
    if not hits or ((case or len(terms)>=3) and len(hits)<min(2,len(terms)) and not hits & title_words):return 0
    return len(hits)+2*len(terms & title_words)

def on_topic(topic,a):
    if a.get('identified') and not a.get('excluded'):return True
    return bool(subject_score(topic,a.get('title') or '',a.get('text') or ' '.join(a.get('snippets') or [])))

def focused_query(topic,query):
    location=location_focus(topic)
    if location:
        words=[w for w in keywords(query) if w not in _GENERIC and w not in ('sg','singapore')]
        return ' '.join([location]+words[:6])
    names=subjects(topic)
    if len(names)!=1:return query
    subject=names[0]
    extra=[w for w in keywords(query) if w not in keywords(subject) and w not in _GENERIC]
    return ' '.join([subject]+extra[:6])

def wiki_terms(topic,q):
    if egg_market(topic):return ['egg','donation']
    words=keywords(q)
    if location_focus(topic) and 'singapore' in words:
        return ['singapore']+[w for w in words if w in ('trade','security','economy','maritime','shipping')][:1]
    # Never introduce topic words that weren't already in this search.
    for phrase in re.findall(r'\b[A-Z][a-z]+(?: [A-Z][a-z]+)+\b',topic):
        name=keywords(phrase)
        if len(name)>=2 and set(name)<=set(words):return name[:4]
    common=[w for w in keywords(topic) if w in words]
    if not common and len(words)<3:return []
    return (common or words[:2])[:4]

def paper_url(a):
    """Prefer stable identifiers, even for older bookmarks with a publisher root URL."""
    pmc=str(a.get('pmcid') or '').upper()
    if re.fullmatch(r'PMC\d+',pmc):return 'https://pmc.ncbi.nlm.nih.gov/articles/'+pmc+'/'
    doi=re.sub(r'^https?://(dx\.)?doi\.org/','',str(a.get('doi') or '').strip(),flags=re.I)
    if re.fullmatch(r'10\.\d{4,9}/\S+',doi) and safe('https://doi.org/'+doi):
        from urllib.parse import quote
        return 'https://doi.org/'+quote(doi,safe='/;:()')
    pmid=str(a.get('pmid') or '')
    if pmid.isdigit():return 'https://pubmed.ncbi.nlm.nih.gov/'+pmid+'/'
    src,ident=str(a.get('source') or ''),str(a.get('id') or '')
    if re.fullmatch('[A-Z]+',src) and re.fullmatch(r'[\w.-]+',ident):
        return f'https://europepmc.org/article/{src}/{ident}'
    url=a.get('url','')
    if safe(url) and (urlsplit(url).path.strip('/') or urlsplit(url).query):return url
    return ''

def catalogue(s,q,c,key,call):
    n=c['k']
    rows=[]
    start,end=c.get('years',(1500,date.today().year))
    sort=c.get('sort')
    if s=='JSTOR':
        params=dict(query=q,rows=n,filter=f'from-pub-date:{start},until-pub-date:{end}')
        if sort:params.update(sort='published' if sort=='Newest first' else 'is-referenced-by-count',order='desc')
        data=call('https://api.crossref.org/prefixes/10.2307/works',params)
        for a in data['message']['items']:
            doi=a.get('DOI','')
            if not re.fullmatch(r'10\.2307/[\w.-]+',doi):continue
            when='-'.join(str(v).zfill(2) for v in (field(a,'published.date-parts') or [[]])[0])
            row=record((a.get('title') or [''])[0],'https://www.jstor.org/stable/'+doi.split('/')[1],
                a.get('abstract'),', '.join(x.get('family','') for x in a.get('author',[])),when,
                (a.get('container-title') or [''])[0],doi,kind='Paper',access='Abstract')
            rows.append(dict(row,citations=a.get('is-referenced-by-count')))
    else:
        if not key:raise Stop('Enter a SerpApi key or use the Google Scholar link.')
        params=dict(engine='google_scholar',q=q,num=min(n,20),api_key=key,as_ylo=start,as_yhi=end)
        data=call('https://serpapi.com/search.json',params)
        if data.get('error'):raise Stop('Scholar search failed. Check your SerpApi key and quota.')
        for a in data.get('organic_results',[]):
            if not safe(a.get('link','')):continue
            info=a.get('publication_info') or {}
            year=re.search(r'\b(?:1[5-9]|20)\d{2}\b',info.get('summary',''))
            row=record(a.get('title'),a['link'],a.get('snippet'),', '.join(x.get('name','') for x in info.get('authors',[])),
                       year[0] if year else '',kind='Paper')
            rows.append(dict(row,citations=field(a,'inline_links.cited_by.total')))
    return rows

def fetch(s,q,c,key,call):
    if s in ('JSTOR','Google Scholar'):return catalogue(s,q,c,key,call)
    n=c['k']
    if s=='Z-Library':return catalog_books(q,c,call)
    if s=='DuckDuckGo':
        from ddgs.engines.duckduckgo import Duckduckgo
        # Select exactly this backend and keep its requests under the shared redirect and size policy.
        engine=Duckduckgo(timeout=12)
        engine.request=lambda method,url,data:call(url,data,form=True)
        rows=engine.search(q) or []
        return [record(a.title,a.href,a.body) for a in rows[:n]]
    if s=='Wikipedia':
        lang=c['wiki']
        if not re.fullmatch('[a-z-]{2,12}',lang): raise Stop('Use a Wikipedia language code such as en.')
        data=call(f'https://{lang}.wikipedia.org/w/api.php',dict(action='query',generator='search',gsrsearch=q,gsrlimit=n,
            prop='extracts|info',inprop='url',exintro=1,explaintext=1,exlimit=n,format='json',formatversion=2))
        if data.get('error'):raise ValueError('MediaWiki rejected query')
        pages=sorted(data.get('query',{}).get('pages',[]),key=lambda a:a.get('index',999))
        return [record(a['title'],a['canonicalurl'],a.get('extract'),kind='Background',access='Intro extract') for a in pages]
    if s=='PubMed':
        if c.get('donor_search') and q.startswith('human egg trafficking'):q=_DONOR_SEARCH
        root='https://eutils.ncbi.nlm.nih.gov/entrez/eutils/'
        opts=dict(db='pubmed',tool='FolioDesk',email=c['email'])
        if key: opts['api_key']=key
        ids=call(root+'esearch.fcgi',dict(opts,term=q,retmode='json',retmax=n))['esearchresult']['idlist']
        if not ids:return []
        time.sleep(.36)
        xml=BeautifulSoup(call(root+'efetch.fcgi',dict(opts,id=','.join(ids),retmode='xml'),xml=True),'xml')
        rows=[]
        for a in xml.find_all('PubmedArticle'):
            val=lambda tag: a.find(tag).get_text(' ',strip=True) if a.find(tag) else ''
            pm=val('PMID')
            doi=a.find('ArticleId',IdType='doi')
            rows.append(record(val('ArticleTitle'),'https://pubmed.ncbi.nlm.nih.gov/'+pm+'/',val('Abstract'),
                ', '.join(x.get_text(' ',strip=True) for x in a.find_all('Author')),val('Year'),val('Title'),
                doi.text if doi else '',pm,', '.join(x.text for x in a.find_all('PublicationType')),'Abstract'))
        return rows
    if s=='Europe PMC':
        fallback=c['mode']=='General Web' and s not in c['sources']
        terms=keywords(q)
        if c.get('donor_search') and q.startswith('human egg trafficking'):
            q=_DONOR_SEARCH
            fallback=False
            n=min(n*4,60)
        query=' '.join(terms[:7]) if fallback and terms else q
        data=call('https://www.ebi.ac.uk/europepmc/webservices/rest/search',dict(query=query,format='json',resultType='core',pageSize=n*3 if fallback else n))
        rows=[record(a.get('title'),paper_url(a),a.get('abstractText'),a.get('authorString'),
            a.get('firstPublicationDate'),a.get('journalTitle'),a.get('doi'),a.get('pmid'),', '.join(field(a,'pubTypeList.pubType') or ['Paper']),'Abstract') for a in data['resultList']['result']]
        for row,item in zip(rows,data['resultList']['result']):row['citations']=item.get('citedByCount')
        return relevant_abstracts(rows,q,n) if fallback else rows
    if s=='Semantic Scholar':
        data=call('https://api.semanticscholar.org/graph/v1/paper/search',dict(query=q,limit=n,fields='title,url,abstract,authors,year,venue,publicationTypes,externalIds'),{'x-api-key':key})
        return [record(a['title'],a['url'],a.get('abstract'),', '.join(x['name'] for x in a['authors']),a.get('year'),a.get('venue'),
            field(a,'externalIds.DOI'),field(a,'externalIds.PubMed'),', '.join(a.get('publicationTypes') or ['Paper']),'Abstract') for a in data['data']]
    if s=='Crossref':
        data=call('https://api.crossref.org/works',dict(query=q,rows=n,mailto=c['email']))
        return [record((a.get('title') or [''])[0],a.get('URL'),a.get('abstract'),', '.join(x.get('family','') for x in a.get('author',[])),
            '-'.join(str(x).zfill(2) for x in (field(a,'published.date-parts') or [[]])[0]),(a.get('container-title') or [''])[0],a.get('DOI'),kind=a['type'],access='Abstract') for a in data['message']['items']]
    if s in ('OpenAlex','OpenAlex public'):
        params=dict(search=q,per_page=n)
        if s=='OpenAlex public':
            params.update(per_page=min(20,n*3),filter='has_abstract:true')
        else:params['api_key']=key
        data=call('https://api.openalex.org/works',params)
        rows=[]
        for a in data['results']:
            abstract=' '.join(w for i,w in sorted((i,w) for w,l in (a.get('abstract_inverted_index') or {}).items() for i in l))
            rows.append(record(a['id'] and a['title'],a.get('doi') or a['id'],abstract,', '.join(x['author']['display_name'] for x in a['authorships']),
                a.get('publication_date'),field(a,'primary_location.source.display_name'),a.get('doi'),(field(a,'ids.pmid') or '').split('/')[-1],a['type'],'Abstract'))
        for row,item in zip(rows,data['results']):row['citations']=item.get('cited_by_count')
        return relevant_abstracts(rows,q,n) if s=='OpenAlex public' else rows[:n]
    if s=='Custom':
        path,title,url,body,when=c['fields'].split(',')
        params={c['param']:q}
        headers={}
        if c['auth']=='Query': params[c['header']]=key
        elif c['auth']=='Bearer': headers['Authorization']='Bearer '+key
        elif c['auth']=='Header': headers[c['header']]=key
        rows=field(call(c['endpoint'],params,headers),path)
        return [record(*(field(a,k) for k in (title,url,body)),when=field(a,when) if when else '') for a in rows[:n]]
    specs={
      'You.com':('https://ydc-index.io/v1/search',dict(query=q,count=n),{'X-API-Key':key},'results.web',False),
      'Brave':('https://api.search.brave.com/res/v1/web/search',dict(q=q,count=n),{'X-Subscription-Token':key},'web.results',False),
      'Tavily':('https://api.tavily.com/search',dict(query=q,max_results=n),{'Authorization':'Bearer '+key},'results',True),
      'Serper':('https://google.serper.dev/search',dict(q=q,num=n),{'X-API-KEY':key},'organic',True),
      'SerpAPI':('https://serpapi.com/search.json',dict(q=q,num=n,api_key=key),'','organic_results',False),
      'Exa':('https://api.exa.ai/search',dict(query=q,numResults=n,contents={'text':{'maxCharacters':1500}}),{'x-api-key':key},'results',True),
      'SearXNG':(c.get('searx',''),dict(q=q,format='json'),{},'results',False)}
    url,params,headers,path,post=specs[s]
    rows=field(call(url,params,headers or {},post=post),path)
    return [record(a.get('title'),a.get('url') or a.get('link'),' '.join(a.get('snippets') or []) or a.get('description') or a.get('snippet') or a.get('content') or a.get('text'),
        a.get('author'),a.get('publishedDate') or a.get('page_age') or a.get('date')) for a in rows[:n]]

def source_digest(topic,sources):
    """Select one relevant excerpt per source without any external model calls."""
    terms=content_terms(topic)
    ranked=[]
    for i,row in sources.items():
        if row.get('excluded') or not safe(row['url']) or not on_topic(topic,row):continue
        sentences=re.split(r'(?<=[.!?])\s+',row['text'].strip())
        def score(sentence):
            return len(terms & content_terms(sentence)),min(len(sentence),160)
        best=max(sentences,key=score)
        if best:ranked.append((score(best),i,best))
    seen=set()
    for _,i,sentence in sorted(ranked,key=lambda x:x[0],reverse=True):
        key=sentence.casefold()[:180]
        if key in seen:continue
        seen.add(key)
        yield i,sentence if len(sentence)<=320 else sentence[:317].rsplit(' ',1)[0]+'…'
        if len(seen)==5:return

def relevant_abstracts(rows,q,n):
    words=content_terms(q)
    def matches(r):
        return len(words & content_terms(r['title']+' '+r['text']))
    ranked=[r for r in rows if words and r['text'] and r['url'] and on_topic(q,r)
            and matches(r)>=min(len(words),max(2,(len(words)+1)//2))]
    return sorted(ranked,key=lambda r:(matches(r),len(words & content_terms(r['title']))),reverse=True)[:n]

class DuckChallenge(Exception):
    """A search response asked for human verification."""

def duck_challenge(body):
    lower=body.lower()
    return any(marker in lower for marker in ('anomaly.js','challenge-form','bots use duckduckgo','select all squares','captcha-delivery','anomaly-modal'))

import folio_monitor as monitor

class Search:
    def __init__(self,job):
        self.j=job
        self.lock=threading.RLock()
        self.invalid=set()
        self.wiki_cache={}
        self.wiki_articles={}
        self.at_capacity=False

    def wikipedia(self,q):
        j=self.j
        def lookup(term):
            if term not in self.wiki_cache:
                self.wiki_cache[term]=fetch('Wikipedia',term,j.c,'',lambda *a,**kw:self.request('Wikipedia',*a,**kw))
            return self.wiki_cache[term]
        rows=lookup(q)
        terms=wiki_terms(j.p['topic'],q)
        shorter=' '.join(terms)
        if not shorter or shorter==q.casefold():return rows
        def score(row):
            title=keywords(row['title'])
            return (title==terms, len(set(terms)&set(title)),len(set(keywords(q))&set(keywords(row['text']))))
        if not any(r['text'] and (score(r)[0] or (score(r)[1]==len(terms) and score(r)[2]>=min(3,len(keywords(q))))) for r in rows):
            j.event('Wikipedia · retrying with fewer keywords · '+shorter)
            rows=lookup(shorter)+rows
        unique={r['url']:r for r in rows}
        ranked=sorted(unique.values(),key=score,reverse=True)
        if len(terms)>=2 and any(score(a)[0] and a['text'] for a in ranked):
            return [a for a in ranked if score(a)[0] or set(terms)<=set(keywords(a['title']+' '+a['text']))]
        return ranked

    def wiki_passage(self,row,required):
        """Look past the introduction for an exact subject match, once per page per job."""
        lang=self.j.c.get('wiki','en')
        url=row['url']
        if (not re.fullmatch('[a-z-]{2,12}',lang) or urlsplit(url).hostname!=lang+'.wikipedia.org'
                or subject_score(self.j.p['topic'],row['title'],'')==0):return row
        if url not in self.wiki_articles:
            self.j.event('Wikipedia · checking the article beyond its introduction')
            self.wiki_articles[url]=''
            data=self.request('Wikipedia',f'https://{lang}.wikipedia.org/w/api.php',
                dict(action='query',titles=row['title'],prop='extracts',explaintext=1,format='json',formatversion=2))
            pages=data.get('query',{}).get('pages',[])
            if pages:self.wiki_articles[url]=pages[0].get('extract','')
        text=passage(self.wiki_articles[url],required,1400)
        if not evidence_hits(text,required):return row
        return dict(row,text=text,access='Article passage')

    def request(self,*a,**kw):
        network.retrieving=True
        try:return self._request(*a,**kw)
        finally:network.retrieving=False

    def _request(self,s,url,params=None,headers=None,post=False,xml=False,form=False,html=False):
        j=self.j
        if s=='Z-Library':
            from ingest import public_bytes
            j.reserve(s,0,True)
            return public_bytes(url,redirects=False)[0].decode('utf8','replace')
        if (not safe(url,True) or not url.startswith('https://')): raise ValueError()
        for attempt in range(2):
            j.reserve(s,0,s in FREE)
            with requests.Session() as session:
                session.trust_env=False
                with session.request('POST' if post or form else 'GET',url,params=None if post or form else params,json=params if post else None,data=params if form else None,
                    headers={'User-Agent':f"FolioDesk/1.0 ({j.c['email'] or 'local research client'})",**(headers or {})},
                    timeout=15,allow_redirects=False,stream=True) as r:
                    if r.status_code in [401,403]:
                        self.invalid.add(s)
                        raise PermissionError()
                    if r.status_code in (429,500,502,503,504) and not attempt:
                        delay=r.headers.get('Retry-After','1')
                        if delay.isdigit() and int(delay)<=8:
                            time.sleep(max(1,int(delay)))
                            continue
                    if r.status_code!=200 and not (s=='DuckDuckGo' and r.status_code==202):
                        raise requests.HTTPError(response=r)
                    buf=bytearray()
                    for chunk in r.iter_content(65536):
                        buf.extend(chunk)
                        if len(buf)>4000000:raise ValueError()
                    if html:return buf.decode('utf8','replace')
                    if form:
                        html=buf.decode('utf8','replace')
                        if s=='DuckDuckGo' and duck_challenge(html):
                            raise DuckChallenge(r.status_code)
                        if r.status_code!=200:
                            raise requests.HTTPError(response=r)
                        return html
                    if xml:return bytes(buf)
                    import json
                    return json.loads(buf)

    def __call__(self,query_or_queries,exclude_urls=(),**kwargs):
        from routing import search_cached
        return search_cached(self,query_or_queries,exclude_urls,kwargs,self._lookup)

    def _lookup(self,query_or_queries,exclude_urls=(),**kwargs):
        with self.lock:
            j=self.j
            c=j.c
            db=j.p['sources']
            found={}
            active={i for i,a in db.items() if (not j.p.get('paper_focus') or j.p['paper_focus']==i) and not a['excluded'] and on_topic(j.p['topic'],a)}
            raw=[query_or_queries] if isinstance(query_or_queries,str) else query_or_queries
            raw=list(raw)
            topic=j.p['topic']
            donor=egg_market(topic) and not j.p.get('paper_focus')
            if donor:
                # Keep STORM's follow-up detail while repairing searches that lost the subject.
                raw=[q if egg_market(q) and not _ANIMAL.search(q) else
                     'human egg trafficking '+('' if _ANIMAL.search(q) else q) for q in raw]
                c=dict(c,donor_search=True)
            terms=content_terms(' '.join(str(x) for x in raw)) | content_terms(j.p['topic'])
            for i,a in db.items():
                if not a.get('attached') or i not in active or a['url'] in (exclude_urls or ()):continue
                text=passage(a.get('full_excerpt') or a['text'],terms,1500)
                if kwargs.get('required_terms') and not evidence_hits(text,kwargs['required_terms']):continue
                found[i]=dict(url=a['url'],title=a['title'],description=a['kind'],snippets=[text])
            if j.p.get('library_only'):return list(found.values())
            providers=order(c)
            if donor and 'Europe PMC' in providers and 'Wikipedia' in providers and providers.index('Europe PMC')>providers.index('Wikipedia'):
                # Give the specialised index a chance before an encyclopedia
                # introduction can end a single-provider search.
                providers=[s for s in providers if s!='Europe PMC']
                pos=providers.index('Wikipedia')
                providers.insert(pos,'Europe PMC')
            for q in dict.fromkeys(clean_query(x) for x in raw):
                if not q:continue
                if not donor and c['mode']=='General Web' and j.p.get('action')!='Search':
                    q=focused_query(j.p['topic'],q)
                j.event('Search · '+q)
                for s in providers:
                    if s in self.invalid:continue
                    before=len(found)
                    try:
                        rows=self.wikipedia(q) if s=='Wikipedia' else fetch(s,q,c,j.keys.get(s,''),lambda *a,**kw:self.request(s,*a,**kw))
                        if s=='Z-Library' and not rows:
                            j.event('Z-Library · no public book cards found. Check the catalog URL or availability.')
                        topic=j.p['topic']
                        ranked=[(subject_score(topic,r['title'],r['text']),r) for r in rows]
                        required=kwargs.get('required_terms')
                        focus=required or question_terms(topic,q)
                        ranked.sort(key=lambda pair:(bool(pair[0] and pair[1]['text']),
                            bool(donor and re.search(r'\b(?:traffick\w*|illegal|coerc\w*|forced|illicit|unlawful)\b',pair[1]['text'],re.I)),
                            len(focus & content_terms(pair[1]['title']+' '+pair[1]['text'])),pair[0]),reverse=True)
                        rejected=sum(not score for score,r in ranked)
                        if rejected:monitor.count(j,'off_topic',amount=rejected)
                        if rejected:j.event(f'{s} · skipped {rejected} results without a topic match')
                        checked_article=False
                        for score,r in ranked:
                            if len(found)-before>=c['k']:break
                            if not score:continue
                            if not r['url'] or r['url'] in (exclude_urls or []):continue
                            host=urlsplit(r['url']).hostname
                            domains=c['domains'].lower().replace(',',' ').split()
                            if domains and not any(host==d or host.endswith('.'+d) for d in domains):continue
                            if (c['start'] or c['end']) and (not re.fullmatch(r'\d{4}(-\d\d(-\d\d)?)?',r['date']) or
                                r['date']<c['start'] or (c['end'] and r['date']>c['end'])):continue
                            if required and not evidence_hits(r['text'],required):
                                if s!='Wikipedia' or checked_article:continue
                                checked_article=True
                                r=self.wiki_passage(r,required)
                                if not evidence_hits(r['text'],required):continue
                            if len(active)>=c['limit'] and not any(a['url']==r['url'] for a in db.values()):
                                self.at_capacity=True
                                continue
                            if donor and not egg_score(r['title'],r['text']):continue
                            i=merge(db,r,s)
                            a=db[i]
                            if a['excluded'] or not a['text'] or a['url'] in (exclude_urls or []):continue
                            if not on_topic(topic,a):
                                monitor.count(j,'off_topic')
                                continue
                            text=a['text']
                            if required and len(evidence_hits(r['text'],required))>len(evidence_hits(text,required)):
                                text=r['text']
                                if not a.get('attached') and text not in a['text']:
                                    a['text']=(text+'\n'+a['text'])[:6000]
                                    a['access']=r['access']
                            if required and not evidence_hits(text,required):continue
                            active.add(i)
                            found[i]=dict(url=a['url'],title=a['title'],description=a['kind'],snippets=[text])
                        j.event(f'{s} · {len(found)-before} new usable sources')
                        if len(found)>before and not c['multi']:break
                    except Stop: raise
                    except DuckChallenge as exc:
                        monitor.count(j,'search_errors')
                        self.invalid.add(s)
                        j.event(f'DuckDuckGo · HTTP {exc.args[0]} human verification requested. Skipping it for this job and trying the next source.')
                    except PermissionError:
                        monitor.count(j,'search_errors')
                        j.event(s+' · blocked or invalid key, skipping')
                    except requests.HTTPError as e:
                        monitor.count(j,'search_errors')
                        code=e.response.status_code
                        if code==429 or (s=='DuckDuckGo' and code==202):self.invalid.add(s)
                        j.event(f'{s} · HTTP {code}, switching if possible')
                    except Exception as e:
                        monitor.count(j,'search_errors')
                        j.event(s+' · unavailable or unexpected response ('+type(e).__name__+'), trying next')
            return list(found.values())

    def get_usage_and_reset(self):return {}
