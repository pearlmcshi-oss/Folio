"""Shared research, writing and citation tools. Numeric IDs stay in the working draft."""
import re,base64
from pathlib import Path
from registry import Stop

STANDARD='# Introduction and scope\n# Methodology\n# Results\n# Discussion\n# Limitations and implications'
STYLES=['Numbered','APA 7','Chicago 18','Harvard']
MODES=['In-text','Footnotes','Bibliography only']

def intro(st,co):
    if co:
        filename,mime,alt='roundtable.jpg','jpeg','Knights at the Round Table'
    else:
        filename,mime,alt='home.webp','webp','Anatomical study of a fetus in the womb with handwritten notes'
    art=base64.b64encode(Path(__file__).with_name(filename).read_bytes()).decode()
    title='Co-STORM' if co else 'Folio'
    sub='Invite specialists, listen to their discussion or take a turn yourself! 😎' if co else 'Explore a question from several perspectives and build a cited article.'
    st.html(f'<div class="manuscript"><div><small>{"THE ROUND TABLE" if co else "RESEARCH LIBRARY"}</small><h1>{title}</h1><p>{sub}</p></div><img alt="{alt}" src="data:image/{mime};base64,{art}"></div>')
    if co:
        st.caption('[Round Table artwork, public domain](https://commons.wikimedia.org/wiki/File:Apparition_saint_graal.jpg)')

def diagram(st,filename,caption):
    path=Path(__file__).with_name(filename)
    if path.is_file():
        st.image(str(path),caption=caption,width='stretch')
    else:
        st.caption(caption)

def findings(st):
    """Public tour shared by the signed-out welcome screen and Home."""
    st.subheader('Two ways to explore a question')
    a,b=st.columns(2)
    with a:
        st.markdown('**STORM · Write an article**')
        st.write('Follow interviews from different perspectives. Review the outline, check sources and refine the draft paragraph by paragraph.')
        diagram(st,'storm-outline.png','STORM · Follow the numbered steps from topic selection to the revised outline.')
    with b:
        st.markdown('**Co-STORM · Join a round table**')
        st.write('Choose a panel, listen to the discussion or ask a follow-up. Compare claims on the mind map and request a cited report.')
        diagram(st,'costorm-map.jpg','Co-STORM · A question about AlphaFold 3 guides the panel and updates the mind map.')
    st.caption('Use the full-screen control on either diagram for a closer look.')
    with st.expander('Compare the two workflows'):
        st.write('Follow the upper path for an article based on interviews. The lower path shows where you can join the conversation and steer the report.')
        diagram(st,'storm-overview.png','Stanford’s overview of STORM and Co-STORM.')
    with st.expander('How to check a draft from five perspectives'):
        st.write('We recommend the **Standard five** for a first draft. Each role asks a different question about the same evidence.')
        st.write('To customise your Co-STORM roundtable, open **Who sits at the Round Table?** Choose **Topic specialists**, type your own roles under **Personas**, or choose **Automatic** to let Folio pick. You can mix up to five roles. You and the moderator have separate seats.')
        for role,question in [('Practitioner','Would this work in everyday use?'),('Academic','Does the method support the conclusion?'),('Sceptic','Which sources disagree, and why?'),('Economist','Who gains, and what resources does it take?'),('Historian','What changed since earlier attempts?')]:
            st.markdown(f'**{role}** · {question}')
        st.write('Compare conflicting claims on the mind map. Check whether the sources studied different groups, dates or conditions. Build the outline around what the evidence supports, then review the original sources and flag unresolved questions before publishing.')
    st.subheader('Why research from several perspectives?')
    st.write('A practitioner asks how an idea works in practice. A sceptic asks what could go wrong. An economist asks who pays. Together, their questions can reveal gaps before the writing starts.')
    st.write('Ten Wikipedia editors compared articles on 20 topics. Two editors reviewed each pair. They preferred STORM in **26 of 40 comparisons (65%)** and the outline-based retrieval method (oRAG) in **14 (35%)**.')
    st.caption('Share of ratings at or above 4 on a 7-point scale')
    # Shao et al., Table 6. Each pair of columns is ordered oRAG, STORM.
    ratings=[('Organisation',45,70,3.25,4.00,0.005),('Coverage',57.5,67.5,3.58,4.00,0.084),
             ('Interest',57.5,70,3.63,4.03,0.077),('Relevance',62.5,65,3.93,4.15,0.347),
             ('Verifiability',67.5,67.5,3.85,3.80,0.843)]
    def rating_card(metric,baseline,storm,*_):
        rows=''.join(f'<div class="rating-line"><span>{method}</span><b>{rate}%</b></div><div class="rating-track"><i class="{kind}" style="width:{rate}%"></i></div>'
                     for method,rate,kind in [('Outline + retrieval',baseline,'comparison'),('STORM',storm,'storm-bar')])
        return f'<div><b>{metric}</b>{rows}</div>'
    st.html('<div class="study-results">'+''.join(rating_card(*r) for r in ratings[:2])+'</div>')
    st.caption('Only organisation showed a statistically significant difference at the 5% level. Both methods reached the same threshold rate for verifiability.')
    with st.expander('Human evaluation · All five criteria'):
        st.html('<div class="study-results">'+''.join(rating_card(*r) for r in ratings[2:])+'</div>')
        st.markdown('**Average editor scores out of 7**')
        st.markdown('| Criterion | oRAG | STORM | p-value |\n|---|---:|---:|---:|\n' +
                    '\n'.join(f'| {name} | {a:.2f} | {b:.2f} | {p:.3f} |' for name,_,_,a,b,p in ratings))
    st.markdown('[Shao et al. (2024) · Human evaluation, Table 6, p. 7](https://arxiv.org/pdf/2402.14207#page=7)')

    st.markdown('### Where did editors find STORM useful?')
    st.write('The same 10 editors answered a separate survey. All ten saw a use for STORM before writing. Fewer expected it to help the wider Wikipedia community.')
    survey=[('Planning before writing',10),('Editing an article on a new topic',8),('Helping the Wikipedia community',7)]
    lines=[]
    for task,count in survey:
        dots=''.join('<i class="storm-bar"></i>' if i<count else '<i></i>' for i in range(10))
        lines.append(f'<div class="survey-line"><span>{task}</span><div aria-hidden="true">{dots}</div><b>{count}/10</b></div>')
    st.html('<div class="recall-chart"><b>Editors who agreed</b>'+''.join(lines)+'</div>')
    st.caption('Each green mark represents one editor who agreed. Grey includes neutral and negative responses. Seven editors also flagged problems with tone or neutrality. These results describe STORM in this study, not Folio or Co-STORM.')
    st.markdown('[Shao et al. (2024) · Usefulness survey and editor feedback, Figure 3, p. 8](https://arxiv.org/pdf/2402.14207#page=8)')

    st.subheader('What follow-up questions add')
    st.write('The researchers checked how many named entities from reference section headings appeared in each generated outline. Higher recall means the outline covered more of those names.')
    rows=[('Direct generation',34.78),('Retrieval (RAG)',42.38),('Expanded retrieval',43.53),
          ('STORM',45.91),('Without perspectives',42.70),('Without conversation',39.30)]
    def chart(title,rows,maximum,unit):
        bars=[]
        for name,value in rows:
            kind='storm-bar' if name=='STORM' else 'comparison'
            bars.append(f'<div class="recall-row"><span>{name}</span><div><i class="{kind}" style="width:{100*value/maximum}%"></i></div><b>{value:.2f}{unit}</b></div>')
        st.html(f'<div class="recall-chart"><b>{title}</b>'+''.join(bars)+f'<small>Scale from 0{unit} to {maximum}{unit}</small></div>')
    chart('Heading entity recall · GPT-4',rows,50,'%')
    st.markdown('[Shao et al. (2024) · Outline comparison, Table 3, p. 6](https://arxiv.org/pdf/2402.14207#page=6)')
    with st.expander('How many sources did STORM find, and did they support the claims?'):
        st.write('With the same number of questions, the full method collected more distinct references. These counts include sources gathered during research, even if the article never cited them.')
        chart('Average unique references collected',[('STORM',99.83),('Without perspectives',54.36),('Without conversation',39.56)],100,'')
        st.markdown('[Source collection · Table 5, p. 7](https://arxiv.org/pdf/2402.14207#page=7)')
        st.write('An automated evaluator (Mistral 7B-Instruct) judged **84.83% of sentences** supported by citations (recall). It scored citation precision at **85.18%**. These checks estimate support from the cited text. You still need to verify the sources.')
        st.markdown('[Automated citation evaluation · Table 4, p. 7](https://arxiv.org/pdf/2402.14207#page=7)')
    st.caption('Research source · Shao et al., Assisting in Writing Wikipedia-like Articles From Scratch with Large Language Models, NAACL 2024. [Published paper](https://aclanthology.org/2024.naacl-long.347/)')
    with st.container(border=True):
        st.markdown('**One topic, three ways to ask** · 2022 Winter Olympics opening ceremony')
        direct,planner,follow=st.tabs(['Direct question','Event planner','Follow-up'])
        direct.write('When and where did the opening ceremony take place?')
        planner.write('How did organisers get athletes to the ceremony, and how much did transport cost?')
        follow.write('The answer mentions athletes marching in the parade of nations. How did organisers decide which team marched first?')

def rating(topic):
    words=set(re.findall(r'\w+',topic.lower()))
    focus=bool(words & set('how why what which should compare analyse analyze explain assess evaluate discuss investigate explore examine can does did'.split()))
    context=bool(words & set('in for since during between after before from impact versus vs compared across among through with'.split()) or re.search(r'\d{4}',topic))
    if len(words)<5:return 'Needs context · Add a specific question, place or period.'
    if not focus:return 'Promising · Say what you want to compare, explain or evaluate.'
    if len(words)<11 or not context:return 'Focused · Specify a time frame, audience or example to investigate.'
    return 'Great prompt · Folio will use this question and context when generating text.'

def preferences(st,defaults,key):
    cols=st.columns(2)
    style=cols[0].selectbox('Citation style',STYLES,index=STYLES.index(defaults.get('style','Numbered')),key=key+'style')
    mode=cols[1].selectbox('Placement',MODES,index=MODES.index(defaults.get('placement','In-text')),key=key+'placement')
    st.caption('Draft formatting uses available metadata. Check names, dates and journal details before submission. Footnotes appear beneath their paragraph.')
    return dict(style=style,placement=mode)

def attach(p,rows):
    from search import merge,passage,content_terms,on_topic
    if len(rows)>5:raise Stop('Attach up to five sources.')
    for a in rows:
        if not a.get('text'):raise Stop('Choose sources with readable text or an abstract.')
        r={k:a.get(k,'') for k in ['title','url','text','authors','date','publication','doi','pmid','kind']}
        r.update(access='Saved excerpt',attached=True,citations=a.get('citations'))
        if not on_topic(p['topic'],r):
            raise Stop('Check topic match for '+r['title']+'. Add the subject to your prompt or select another source.')
        r['full_excerpt']=r['text']
        r['text']=passage(r['text'],content_terms(p['topic']),2400)
        i=merge(p['sources'],r,'Source Library')
        target=p['sources'][i]
        old=target.get('full_excerpt','')
        text=r['full_excerpt']
        if old and old not in text:text=old if text in old else old+'\n\n'+text
        target.update(attached=True,excluded=False,full_excerpt=text,text=passage(text,content_terms(p['topic']),2400))
    if sum(bool(a.get('attached')) for a in p['sources'].values())>5:raise Stop('This project already has attached sources. Select up to five in total.')
    p.pop('_queries',None)

def citation(a,style):
    authors=a.get('authors','').strip()
    names=[s.strip() for s in re.split(r';\s*|,\s*(?=[^,]+ [A-Z]{1,4}(?:,|$))',authors) if s.strip()]
    def surname(n):
        if ',' in n:return n.split(',')[0]
        parts=n.split()
        if len(parts)<2:return n
        if re.fullmatch('[A-Z.]{1,5}',parts[-1]):return ' '.join(parts[:-1])
        if re.search(r'University|Department|Agency|Ministry|Organization|Council|Institute|Association|Office',n):return n
        return parts[-1]
    title=a.get('title') or 'Untitled'
    year=(a.get('date') or 'n.d.')[:4]
    short=surname(names[0]) if names else '“'+title[:65]+'”'
    if len(names)>2:short+=' et al.'
    elif len(names)==2:short+=(' & ' if style=='APA 7' else ' and ')+surname(names[1])
    locator='https://doi.org/'+a['doi'] if a.get('doi') else a['url'] if a['url'].startswith('http') else 'Personal source'
    venue=a.get('publication','')
    inline='('+short+(' ' if style=='Chicago 18' else ', ')+year+')'
    def author_credit(n,first):
        # Europe PMC commonly supplies family names followed by initials.
        m=re.fullmatch(r'(.+?)\s+([A-Z]{1,5})',n)
        if m:
            family,initials=m.groups()
            given=' '.join(c+'.' for c in initials)
        elif ',' not in n and surname(n)!=n:
            family=surname(n)
            given=n[:-len(family)].strip()
            if style!='Chicago 18':given=' '.join(w[0].upper()+'.' for w in given.split())
        else:return n
        return family+', '+given if first or style!='Chicago 18' else given+' '+family
    if names and style!='Numbered':
        credits=[author_credit(n,i==0) for i,n in enumerate(names)]
        conjunction=' & ' if style=='APA 7' else ' and '
        authors=credits[0] if len(credits)==1 else ', '.join(credits[:-1])+(',' if style=='APA 7' or len(credits)>2 else '')+conjunction+credits[-1]
    if style=='Chicago 18':
        fields=[authors,year,'“'+title.rstrip('.')+'.”',venue,locator]
    elif style=='Harvard':
        fields=[(authors+' ('+year+')').strip(),'‘'+title+'’',venue,'Available at '+locator if locator.startswith('http') else locator]
    elif style=='APA 7':
        fields=[authors,'('+year+')',title,venue,locator] if authors else [title,'('+year+')',venue,locator]
    else:fields=[authors,title,venue,year,locator]
    entry=''
    for field in filter(None,fields):
        if entry:entry+=' ' if entry.endswith(('.','.”','?','!')) else '. '
        entry+=field
    return inline,entry

def formatted(p,text):
    from exports import ids
    style=p.get('style','Numbered')
    placement=p.get('placement','In-text')
    refs={n:citation(p['sources'][n],style) for n in ids(text) if n in p['sources'] and not p['sources'][n]['excluded']}
    if placement=='Footnotes':
        result=[]
        counter=0
        for part in re.split(r'\n\s*\n',text):
            notes=[]
            def note(m):
                nonlocal counter
                if m[1] not in refs:return m[0]
                counter+=1
                mark=str(counter).translate(str.maketrans('0123456789','⁰¹²³⁴⁵⁶⁷⁸⁹'))
                notes.append(mark+' '+refs[m[1]][1])
                return mark
            result.append(re.sub(r'\[(\d+)\]',note,part))
            result.extend(notes)
        return '\n\n'.join(result),''
    def replace(m):
        if m[1] not in refs:return m[0]
        if placement=='Bibliography only':return ''
        return m[0] if style=='Numbered' else ' '+refs[m[1]][0]
    body=re.sub(r'\[(\d+)\]',replace,text)
    body=re.sub(r' +([.,;:])',r'\1',body)
    bibliography=[('['+n+'] ' if style=='Numbered' and placement=='In-text' else '')+v for n,(_,v) in refs.items()]
    if style!='Numbered' or placement=='Bibliography only':bibliography.sort(key=str.casefold)
    return body,('\n\n# References\n\n'+'\n\n'.join(bibliography)) if bibliography else ''

def paragraphs(text):
    return [m for m in re.finditer(r'(?m)^(?!#|\s*$).+(?:\n(?!#|\s*$).+)*',text)]

def conflicts(p):
    from exports import ids
    if p.get('peer_at')!=[len(p['turns']),len(p['versions'])]:return []
    result=[]
    for line in p.get('peer','').splitlines():
        if not line.lstrip(' -*').startswith('CONFLICT'):continue
        parts=[s.strip() for s in line.split('|')]
        if len(parts)!=5:continue
        _,issue,a,b,check=parts
        left,right=ids(a),ids(b)
        if not left or not right or len(set(left+right))<2:continue
        if any(p['sources'].get(n,{}).get('excluded',True) for n in left+right):continue
        result.append(('# Check · '+issue,left+right))
        result.extend([('## '+a,left),('## '+b,right),('## '+check,left+right)])
    return result

def peer(st,p,busy,run):
    with st.expander('Contradiction map · Peer review',expanded=bool(p.get('peer'))):
        st.caption('AI review samples the latest draft, up to ten recent turns and ten sources. It uses your provider allowance and may miss errors.')
        if st.button('Review evidence and disagreements',disabled=busy or not (p['turns'] or p['versions'])):run('Peer')
        if p.get('peer'):
            if p['peer_at']!=[len(p['turns']),len(p['versions'])]:st.warning('This review predates your latest changes.')
            if conflicts(p):st.caption('Open Mind Map to inspect paired claims and their sources.')
            for line in p['peer'].splitlines():
                if line.lstrip(' -*').startswith('CONFLICT') and line.count('|')==4:
                    _,issue,a,b,check=line.split('|')
                    st.text(issue)
                    left,right=st.columns(2)
                    left.info(a)
                    right.warning(b)
                    st.text(check)
                else:st.text(line)
            from exports import ids
            for n in ids(p['peer']):
                a=p['sources'].get(n)
                if a and not a['excluded']:
                    st.text('['+n+'] '+a['title'])
                    st.text(a['text'][:480])

def revise(st,p,v,idx,busy,run,desk,commit):
    parts=paragraphs(v['text'])
    if not parts:return
    key='rev'+p['id']+str(idx)+'_'
    with st.expander('Review each paragraph',expanded=p.get('guided',False)):
        st.caption('Work through the draft in order. Keep the numbered citations while editing. Each saved change creates a version.')
        number=st.number_input('Paragraph',1,len(parts),min(len(parts),p.get('cursor',1)),key=key+'number')
        m=parts[number-1]
        text=st.text_area('Edit or add your perspective',m[0],height=175,key=key+str(number))
        note=st.text_input('Optional direction for the AI',placeholder='Simplify the language or compare the two sources',key=key+'note'+str(number))
        if st.button('Suggest a revision',disabled=busy):
            if not text.strip():raise Stop('Enter a paragraph first.')
            run('Refine',dict(index=idx,number=number,text=text,instruction=note))
        suggestion=p.get('suggestion',{})
        same=suggestion.get('index')==idx and suggestion.get('number')==number and suggestion.get('text')==text
        if same:st.text(suggestion['result'])
        accept=same and st.button('Accept AI revision',disabled=busy)
        if accept or st.button('Save paragraph and continue',disabled=busy):
            replacement=suggestion['result'] if accept else text.strip()
            if not replacement:raise Stop('Enter a paragraph first.')
            desk.version(p,v['text'][:m.start()]+replacement+v['text'][m.end():],True)
            p.pop('pending',None)
            p.pop('suggestion',None)
            p['cursor']=number+1 if number<len(parts) else 1
            p['guided']=number<len(parts)
            commit(p)
