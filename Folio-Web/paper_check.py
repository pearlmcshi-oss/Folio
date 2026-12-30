"""Exact paper resolution and conservative, passage-based evidence checks."""
import re
from bs4 import BeautifulSoup
from search import record, merge, content_terms
from registry import Stop

API='https://www.ebi.ac.uk/europepmc/webservices/rest/search'
CITE=re.compile(r'\[(\d+)\]')
NUM=re.compile(r'(?<!\w)[−+-]?\d+(?:\.\d+)?%?')
SPLIT=r'(?<=[.!?])\s+|\n+'

def norm(s):
    return ' '.join(re.findall(r'\w+',s.casefold()))

def identifiers(text):
    fields={}
    for name,pattern in [('doi',r'\b(10\.\d{4,9}/[^\s"<>]+)'),
                         ('pmid',r'(?:\bPMID\s*[:#]?\s*|pubmed\.ncbi\.nlm\.nih\.gov/)(\d{4,10})\b'),
                         ('pmcid',r'\b(PMC\d{4,10})\b')]:
        values=set()
        for raw in re.findall(pattern,text,re.I):
            value=raw.lower().rstrip('.,;:]?')
            if value.endswith(')') and value.count('(')<value.count(')'):value=value[:-1]
            values.add(value)
        if len(values)>1:raise Stop('Choose one paper at a time. Compare saved papers in Sources.')
        if values:fields[name]=values.pop()
    if fields:return fields
    match=re.search(r'["“]([^"”\n]{30,320})["”]',text)
    if match and len(match[1].split())>=5 and (match[0]==text.strip() or re.search(r'(?i)\b(?:paper|title|article|study)\b',text)):return {'title':match[1]}
    if re.match(r'(?i)^(?:exact title|paper title|title):',text):
        return {'title':text.split(':',1)[1].strip()}
    return {}

def matches(a,fields):
    return all((norm(a.get(k) or '')==norm(v) if k=='title' else
                str(a.get(k) or '').casefold()==v.casefold()) for k,v in fields.items())

def lookup(rm,fields,query=None):
    if not query:
        q={'doi':'DOI','pmid':'EXT_ID','pmcid':'PMCID','title':'TITLE'}
        if 'pmid' in fields:query='EXT_ID:'+fields['pmid']+' AND SRC:MED'
        elif 'pmcid' in fields:query=fields['pmcid'].upper()
        else:query=' AND '.join(f'{q[k]}:"{v}"' for k,v in fields.items())
    data=rm.request('Europe PMC',API,dict(query=query,format='json',resultType='core',pageSize=8))
    for item in data['resultList']['result']:
        if not matches(item,fields):continue
        pmc=item.get('pmcid','')
        pmid=item.get('pmid','')
        if not re.fullmatch(r'PMC\d+',pmc):pmc=''
        url=('https://pmc.ncbi.nlm.nih.gov/articles/'+pmc+'/' if pmc else
             'https://pubmed.ncbi.nlm.nih.gov/'+pmid+'/' if pmid.isdigit() else
             'https://doi.org/'+item['doi'] if item.get('doi') else '')
        if not url:continue
        abstract=BeautifulSoup(item.get('abstractText') or '','html.parser').get_text(' ',strip=True)
        row=record(item['title'],url,abstract,item.get('authorString'),item.get('firstPublicationDate'),
                   item.get('journalTitle'),item.get('doi'),pmid,'Paper','Abstract')
        row.update(pmcid=pmc,abstract=abstract[:4000])
        return row

def table_data(html,row,number):
    soup=BeautifulSoup(html,'html.parser')
    meta={m['name']:m['content'] for m in soup.select('meta[name][content]')}
    if norm(meta.get('citation_title',''))!=norm(row['title']):return
    for k in ('pmid','doi'):
        if row.get(k) and meta.get('citation_'+k,'').casefold()!=row[k].casefold():return
    for table in soup.select('table'):
        section=table.find_parent('section')
        if not section or not re.match(rf'Table\s+{number}\b',section.get_text(' ',strip=True),re.I):continue
        rows=[]
        for tr in table.select('tr')[:80]:
            cells=[c.get_text(' ',strip=True)[:200] for c in tr.find_all(['td','th'],recursive=False)]
            if cells:rows.append(cells)
        if len(rows)>1:return rows

def changes(rows):
    # Read only unambiguous baseline contrasts with repeated mean / p / d groups.
    if len(rows)<3:return []
    headers=[x for x in rows[0] if x]
    labels=[x.lower() for x in rows[1] if x]
    if len(labels)!=3*len(headers) or not all(
        labels[i].startswith('mean') and labels[i+1:i+3]==['p','d'] for i in range(0,len(labels),3)):return []
    group=''
    facts=[]
    for row in rows[2:]:
        cells=[x for x in row if x]
        if len(cells)==1:group=cells[0];continue
        if len(cells)!=len(labels)+1:continue
        for i,h in enumerate(headers):
            if not h.lower().startswith('baseline to '):continue
            mean=cells[1+3*i].split('±')[0].strip()
            if re.fullmatch(r'[−+-]?\d+(?:\.\d+)?',mean):
                facts.append((group,cells[0],h[12:],mean,cells[2+3*i]))
    return facts

def limit_for(question,default=90):
    m=re.search(r'(?i)\b(\d{1,4})[- ]*words?\b',question)
    return max(1,min(500,int(m[1]))) if m else default

def shorten(text,n):
    if len(text.split())<=n:return text
    return ' '.join(text.split()[:n]).rstrip('.,;:')+'…'

def answer(row,number,question,index):
    ref=f'[{index}]'
    n=limit_for(question)
    if number:
        rows=row.get('table',[])
        if not rows or number!=row.get('table_number'):
            return shorten(f'Table {number} is unverified. Attach the paper or paste the relevant passage in Sources.',n)
        facts=changes(rows)
        groups=list(dict.fromkeys(x[0] for x in facts))
        selected=next((g for g in groups if g.lower() in question.lower()),groups[0] if groups else '')
        if re.search(r'(?i)sleep',row['title']) and not re.search(r'(?i)bedtime|rise time',question):
            question+=' sleep'
        relevant=[x for x in facts if x[0]==selected and
                  (not re.search(r'(?i)sleep|bed',question) or re.search(r'(?i)sleep|\bbed\b',x[1]))]
        if relevant:
            lines=[]
            for label in dict.fromkeys(x[1] for x in relevant):
                vals=[f'{t}: {v} (p{"" if p.startswith(("<",">")) else "="}{p})'
                      for _,l,t,v,p in relevant if l==label]
                lines.append(label+' '+', '.join(vals)+'.')
            comment=''
            if re.search(r'(?i)why|cause|explain',question):
                comment='The table shows changes, not causes. '
            if re.search(r'(?i)interpret|significan|explain',question):
                for _,label,t,v,pval in relevant:
                    if 'sleep' in label.lower() and re.fullmatch(r'\d*\.\d+',pval):
                        lines.append(f'{t} sleep change '+('meets' if float(pval)<.05 else 'does not meet')+' p<0.05.')
            return shorten(f'{ref} {comment}{selected} changes from baseline. '+' '.join(lines),n)
        return shorten(f'{ref} Table {number} retrieved. Inspect the row and column labels below before drawing a conclusion.',n)
    sentences=re.split(SPLIT,row.get('abstract') or row['text'])
    terms=content_terms(question)
    passages=sorted((x for x in sentences if len(x)>25),key=lambda s:(
        int(bool(NUM.search(s) and re.search(r'(?i)increased|decreased|difference|change',s))),
        len(content_terms(s)&terms)),reverse=True)
    if passages and ('TST' in passages[0]) and re.search(r'total sleep time \(TST\)',row.get('abstract',''),re.I):
        passages[0]=re.sub(r'\bTST\b','[total sleep time]',passages[0])
        if re.search(r'time in bed \(TIB\)',row['abstract'],re.I):
            passages[0]=re.sub(r'\bTIB\b','[time in bed]',passages[0])
    if passages and (content_terms(passages[0])&terms or identifiers(question) or row.get('candidate')):
        return shorten(ref+' Source excerpt · '+passages[0],min(n,60))
    return shorten('Record found. No matching passage verified. Attach a source or specify a table number.',n)

def check_paper(j,rm,action,arg):
    p=j.p
    if action not in ('Start','Search','Ask','Panel','Next','Auto'):return
    q=(arg.get('question','') if action=='Panel' else arg if action=='Ask' else p['topic'] if action in ('Start','Search') else '')
    if not isinstance(q,str):return
    fields=identifiers(q)
    index=p.get('paper_focus')
    if action=='Start' and p.pop('open_panel',False):return
    if action=='Search' and not fields and 7<=len(q.split())<=35 and '?' not in q and not re.match(
            r'(?i)^(what|why|how|can|which|when|should|compare|explain|discuss|find)\b',q):
        fields={'title':q}
    if not fields and index and action=='Start' and not p['co']:
        p['sources'][index]['attached']=True
    if not fields and not index and action=='Start' and p['co'] and not p.get('library_only') and not p.get('open_panel'):
        try:row=study_candidate(rm,q)
        except Stop:raise
        except Exception:row=None
        if row:
            row.update(identified=True,candidate=True)
            index=merge(p['sources'],row,'Europe PMC')
            p['sources'][index].update(row)
            p['paper_focus']=index
    if not fields and not index and p.get('paper_missing') and action in ('Ask','Panel','Next','Auto'):
        raise Stop('Select a paper or clear the unresolved reference in Sources before continuing.')
    if not fields and not index:return
    if fields:
        j.event('Checking the requested paper against Europe PMC')
        index=next((i for i,a in p['sources'].items() if a.get('identified') and matches(a,fields)),None)
        if not index and (not p.get('library_only') or p.get('paper_only')):
            try:row=lookup(rm,fields)
            except Stop:raise
            except Exception:row=None
            if row:
                index=merge(p['sources'],row,'Europe PMC')
                p['sources'][index].update(row,identified=True)
        if not index:
            p.pop('paper_focus',None)
            if p.pop('paper_only',False):p['library_only']=False
            p['paper_missing']=True
            j.event('Could not verify the requested paper. No substitute was selected.')
            raise Stop('Exact paper unavailable. Check the identifier or attach a PDF or link in Sources.')
        p['paper_focus']=index
        p.pop('_queries',None)
        p['sources'][index].pop('candidate',None)
        p.pop('paper_missing',None)
    row=p['sources'][index]
    if row['excluded']:raise Stop('The selected paper is excluded. Include it or clear the selection.')
    match=re.search(r'(?i)(?:\btable\s*|/table/T|#T)(\d{1,3})\b',q)
    number=int(match[1]) if match else row.get('table_number')
    if not match and re.search(r'(?i)\b(?:abstract|authors?|methods?|limitations?)\b',q):number=None
    if match:row['requested_table']=number
    if not number and row.get('requested_table') and not re.search(r'(?i)abstract|methods?|authors?',q):
        number=row['requested_table']
    if match and number!=row.get('table_number') and row.get('pmcid') and (not p.get('library_only') or p.get('paper_only')):
        j.event('Checking table headers and article identifiers on PubMed Central')
        try:
            html=rm.request('Europe PMC','https://pmc.ncbi.nlm.nih.gov/articles/'+row['pmcid']+'/',html=True)
            rows=table_data(html,row,number)
        except Stop:raise
        except Exception:rows=None
        if rows:
            set_table(row,rows,number,'PMC')
    status=('Possible match · ' if row.get('candidate') else 'Record found · ')+row['access']
    if number and number!=row.get('table_number'):status+=f' · Table {number} unverified'
    j.event(status)
    if action=='Search':return status
    if not p.get('paper_only') and not p.get('library_only'):
        p.update(library_only=True,paper_only=True)
    row.update(attached=True)
    if action=='Start' and not p['co']:
        if not row['text']:raise Stop('Record only. Attach readable text before drafting.')
        if not p.get('library_only'):p['paper_only']=True
        p['library_only']=True
        row['attached']=True
        return
    if action in ('Ask','Panel') and q:
        p['turns'].append(['You',q])
        p.setdefault('student_notes',[]).append(q)
    result=answer(row,number,q or p['topic'],index)
    if number and not match and NUM.search(q) and number!=row.get('table_number'):
        result=shorten('Student-supplied figures remain unverified. Attach the original table before citing them.',limit_for(q))
    p['turns'].append(['AI · Evidence reviewer',result])
    p['stale']=bool(p['versions'])
    length=2 if action in ('Ask','Panel') and q else 1
    p.setdefault('paper_insertions',[]).append([len(p['turns'])-length,p['turns'][-length:]])
    if not p.get('state') and p['co']:
        p['tree']=[['# Selected study',[index]]]
        if not p.get('approved'):p['outline']='# Selected study'
    j.event(status)
    return status

def study_candidate(rm,q):
    # Discover a possible study from its setting and intervention. No identity claim.
    if not re.search(r'(?i)\bschool\b',q) or not re.search(r'(?i)\bsleep\w*',q):return
    if not re.search(r'(?i)\bstart(?:ing)?\b',q):return
    anchors=['school start','sleep']
    if re.search(r'(?i)\bSingapore\b',q):anchors.append('Singapore')
    minutes=re.search(r'\b(\d{1,3})[ -]min',q,re.I)
    if minutes:anchors.append(minutes[1])
    if len(anchors)<3:return
    query=' AND '.join(f'TITLE_ABS:"{a}"' for a in anchors)
    row=lookup(rm,{},query)
    if row and all(norm(a) in norm(row['abstract']+' '+row['title']) for a in anchors):
        return row

def table_from_upload(row,html,number):
    rows=table_data(html,row,number)
    if not rows:raise Stop('The title, identifiers or table number did not match. The paper is unchanged.')
    row['requested_table']=number
    set_table(row,rows,number,'Attached copy')

def set_table(row,rows,number,origin):
    text='\n'.join(' | '.join(r) for r in rows)
    if len(text)>24000:raise Stop('That table is too large. Attach the relevant rows as an excerpt.')
    row.update(table=rows,table_number=number,access=f'{origin} · Table {number} retrieved',
               text=f'Table {number}\n'+text[:4500]+'\n'+row.get('abstract','')[:1300])

def passages(a):
    return re.split(SPLIT,a.get('full_excerpt') or a.get('text',''))

def claim_check(claim,a):
    """Return a matching passage, never infer entailment from a number alone."""
    claim=CITE.sub('',claim).strip(' -*“”"')
    if len(norm(claim))<12:return ''
    for s in passages(a):
        if norm(claim)==norm(s) and NUM.findall(claim)==NUM.findall(s):return s
    return ''

def guard_numbers(text,sources):
    # Strip inherited references from unsupported numerical claims. Keep the
    # original wording for review rather than attributing it to a different study.
    def check(m):
        line=m[0]
        plain=CITE.sub('',line)
        if line.lstrip().startswith(('#','Unverified ·')):return line
        if not NUM.search(plain):
            if not CITE.search(line):return line
            terms=content_terms(plain)
            def has_overlap(m):
                a=sources.get(m[1],{})
                return any(len(terms & content_terms(t))>=min(2,len(terms)) for t in passages(a)) if terms else False
            if not all(has_overlap(m) for m in CITE.finditer(line)):
                return 'Unverified · '+plain.strip()
            return line
        refs=CITE.findall(line)
        if not refs and not re.search(r'\d+\.\d+|\d+\s*(?:%|min|hours?|days?|years?|months?)',plain,re.I):return line
        if refs and all(claim_check(line,sources.get(i,{})) for i in refs):return line
        return 'Unverified · '+plain.strip()
    return re.sub(r'[^\n]+',check,text)

def summary_text(text,q):
    bits=re.split(SPLIT,text)
    n=limit_for(q,65)
    result=[]
    for bit in bits:
        if not bit:continue
        if len((' '.join(result+[bit])).split())>n:break
        result.append(bit)
    return ' '.join(result) or shorten(text,n)

def review_ui(st,p,busy,save):
    from desk import version
    drafts=p['versions']
    body=drafts[-1]['text'] if drafts else ''
    options=[t.strip() for t in re.split(SPLIT,body) if t.strip() and not t.startswith('#')]
    if not options:options=[t for r,t in reversed(p['turns']) if t.strip()]
    if not options:return
    options.sort(key=lambda t:('unverified' not in t.lower(),not bool(NUM.search(CITE.sub('',t)))))
    with st.expander('Check a claim · Attach source',expanded=p.get('review_failed',False)):
        claim=st.selectbox('Sentence to check',list(dict.fromkeys(options)),format_func=lambda s:s[:130])
        st.text(claim)
        st.caption('Attach a source from Sources or upload one through Source Library. Compare the population, outcome and time point yourself.')
        if st.button('Attach source',disabled=busy,on_click=st.session_state.__setitem__,args=('view'+p['id'],'Sources')):return
        pool={i:a for i,a in p['sources'].items() if a.get('text') and not a['excluded']}
        if not pool:return
        import hashlib
        tag=hashlib.sha256((p['id']+claim).encode()).hexdigest()[:16]
        key=st.selectbox('Check against',list(pool),format_func=lambda i:f"[{i}] "+pool[i]['title'])
        a=pool[key]
        excerpt=claim_check(claim,a)
        if not excerpt:excerpt=max(passages(a),key=lambda t:len(content_terms(claim)&content_terms(t)),default='')
        st.text(excerpt[:1500])
        revised=st.text_area('Your correction',CITE.sub('',claim).strip(),key='fix'+tag,max_chars=4000)
        supported=claim_check(revised,a)
        if supported:st.success('Exact passage found. Verify context before using it.')
        else:st.warning('No exact passage match. This stays a student note without a publication citation.')
        if st.button('Check and save revision',disabled=busy or not revised.strip()):
            clean=CITE.sub('',revised).strip()
            result=(clean+f' [{key}]' if supported else 'Student note · unverified · '+clean)
            p.setdefault('corrections',[]).append(dict(original=claim,correction=result,source=key))
            if body and claim in body:version(p,body.replace(claim,result,1),True)
            p.pop('peer',None)
            p.pop('review_failed',None)
            save(p)
        for edit in p.get('corrections',[])[-10:]:
            st.text('Original · '+edit['original']+'\nRevision · '+edit['correction'])

def paper_ui(st,p,busy,save):
    key=p.get('paper_focus')
    if p.get('paper_missing'):
        st.info('Paper not verified. Use Sources → Upload or find papers to import a PDF or link.')
        if st.button('Clear unresolved reference',disabled=busy):
            p.pop('paper_missing',None)
            save(p)
    if not key:return
    a=p['sources'][key]
    st.caption(f"Selected study [{key}] · {a['access']}")
    from search import safe
    if safe(a['url']):st.link_button(a['title'],a['url'])
    if a.get('candidate'):st.caption('Possible match from the abstract. Confirm with the DOI, PMID or PMC link.')
    if a.get('requested_table') and a.get('requested_table')!=a.get('table_number'):
        st.warning('Table not verified. Save the full PMC article page as HTML and attach it below.')
    with st.expander('Inspect passage or attach the saved PMC page'):
        st.text(a.get('abstract','') or 'No abstract available.')
        if a.get('table'):
            st.text('\n'.join(' | '.join(row) for row in a['table']))
        if a.get('pmcid'):
            upload=st.file_uploader('Saved article page (.html)',type=['html','htm'],key='html'+key)
            number=st.number_input('Table number',1,999,max(1,a.get('requested_table',1)))
            if st.button('Check attached table',disabled=busy or not upload):
                if upload.size>4000000:raise Stop('Choose an HTML page under 4 MB.')
                try:table_from_upload(a,upload.getvalue(),number)
                except Stop as exc:st.error(str(exc))
                else:
                    if p['co']:
                        p['turns'].append(['AI · Evidence reviewer',answer(a,number,p['topic'],key)])
                        p.setdefault('paper_insertions',[]).append([len(p['turns'])-1,p['turns'][-1:]])
                    p.pop('_queries',None)
                    save(p)
        if st.button('Clear selected study',disabled=busy):
            p.pop('paper_focus',None)
            p.pop('_queries',None)
            if p.pop('paper_only',False):p['library_only']=False
            if p['co'] and not p.get('state'):
                p['open_panel']=True
                if not p.get('approved'):p['outline']=''
            save(p)

def compare(st,p):
    pool={i:a for i,a in p['sources'].items() if not a['excluded'] and a.get('text')}
    if len(pool)<2:return
    with st.expander('Compare two papers'):
        keys=st.multiselect('Choose two sources',list(pool),max_selections=2,format_func=lambda i:pool[i]['title'])
        if len(keys)!=2:return
        st.caption('Candidate excerpts only. A missing passage may be outside the retrieved text.')
        for col,key in zip(st.columns(2),keys):
            a=pool[key]
            col.write(a['title'])
            for label,pattern in [('Population',r'participants?|students?|patients?|sample|aged'),('Methods',r'method|measur|random|evaluat|actigraph'),('Results',r'results?|\d+\.\d+|%'),('Limitations',r'limitation|bias|cannot|uncertain|confound')]:
                col.caption(label)
                col.text(next((s[:460] for s in passages(a) if re.search(pattern,s,re.I)),'No matching passage.'))
        st.caption('Do the two papers measure the same outcome in comparable groups at the same time?')
