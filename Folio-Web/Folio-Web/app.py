import re,copy,json
import streamlit as st
import streamlit.components.v1 as components
import accounts as desk
import panel
import seminar
from setup_ui import setup,S
from registry import check,Stop,order
from exports import readable,export,FORMATS,sections,issues,ids
from search import safe,on_topic,subject_score,source_digest

st.set_page_config(page_title='Folio · Research desk',page_icon='◩',layout='wide')
import web_ui,study,ingest
from pathlib import Path
st.html(web_ui.styles())
st.html('<style>'+Path(__file__).with_name('folio.css').read_text(encoding='utf8')+'</style>')
web_ui.back_to_top()
import folio_monitor as monitor
monitor.setup(st)
with monitor.observe('Folio page', Stop):
    desk.authenticate()
    for key in list(S):
        if key.startswith('cfg_'):S[key]=S[key]
    entry=st.query_params.get('studio','home')
    S.setdefault('studio','storm' if entry=='home' else entry)
    S.setdefault('page',st.query_params.get('project','Home' if entry=='home' else 'New Session'))
    def studio_page(mode):
        S.studio=mode
        S.cfg_kind={'storm':'Write an article','costorm':'Explore with experts'}.get(mode,'Write an article')
        S.page='New Session'
        st.query_params.clear()
        if mode:st.query_params.studio=mode
        st.rerun()
    def label(text):
        return re.sub(r'([\\*\[\]_<>!])',r'\\\1',text)
    def go(where):
        S.page=where
        if re.fullmatch('[0-9a-f]{32}',where):
            if 'view' in st.query_params:del st.query_params.view
            st.query_params.project=where
        else:
            st.query_params.clear()
            if where=='Home':st.query_params.studio='home'
            elif S.studio:st.query_params.studio=S.studio
        st.rerun()
    def commit(p):
        desk.save(p)
        st.rerun()
    def downloads(p,v,tag):
        import base64
        with st.expander('Download a private copy'):
            fmt=st.selectbox('File format',FORMATS,key=tag+'format')
            if st.button('Prepare download',key=tag+'prepare'):
                data=base64.b64encode(export(p,v,fmt)).decode()
                components.html(f'<a style="color:#148e80;font:16px sans-serif" download="Folio.{fmt}" href="data:application/octet-stream;base64,{data}">Save {fmt.upper()} file</a>',height=42)
    def choose(t):
        S.cfg_topic=t
        go('New Session')
    def discover():
        st.title('Discover')
        st.caption('Start with a question. Selecting one only fills the topic field.')
        saved=desk.templates()
        for i,t in enumerate(['How do coastal wetlands protect cities from flooding?','What changed the economics of solar power?','How does bilingual reading shape vocabulary?']+saved):
            if st.button(t,key='pick'+str(i),use_container_width=True):choose(t)
        t=st.text_input('Save a private question template')
        if st.button('Save template') and t.strip():
            desk.add_template(t)
            st.rerun()
    def library():
        st.title('My Library')
        if st.button('Saved sources',icon=':material/bookmarks:'):go('Source Library')
        query=st.text_input('Find a project').casefold()
        for p,d,j in items:
            if query not in (p['title']+p['topic']).casefold():continue
            i=p['id']
            with st.container(border=True):
                st.text(p['title']+'  ·  '+d[:10]+'  ·  '+('Roundtable' if p['co'] else 'Article'))
                st.text(p['topic']+'  /  '+p['status'])
                a,b,c=st.columns(3)
                if a.button('Resume',key='open'+i):go(i)
                if b.button('Duplicate',key='copy'+i,disabled=bool(j)):
                    q=copy.deepcopy(p)
                    q.update(id=desk.uid(),title=p['title']+' · copy',created=desk.now())
                    commit(q)
                with c.popover('Manage'):
                    title=st.text_input('Title',p['title'],key='rename'+i)
                    if st.button('Rename',key='save'+i,disabled=bool(j)):
                        p['title']=title or p['topic']
                        commit(p)
                    sure=st.checkbox('Confirm deletion',key='sure'+i)
                    if st.button('Delete',disabled=bool(j) or not sure,key='delete'+i):
                        desk.delete(i)
                        st.rerun()
                if p['versions']:
                    with st.expander('Export latest'):downloads(p,p['versions'][-1],i)
    def prefill(t):
        S.cfg_topic=t

    def gallery():
        st.subheader('My Articles')
        q=st.text_input('Search your library').strip().casefold()
        matches=[(p,date) for p,date,_ in items if q in (p['title']+' '+p['topic']).casefold()]
        if not matches:
            st.info('No matching projects.' if q else 'Choose Create New Article or Co-STORM to begin.')
            return
        size,page=st.columns(2)
        n=size.selectbox('Page size',[24,48,72])
        pages=(len(matches)+n-1)//n
        index=page.number_input(f'Page of {pages}',min_value=1,max_value=pages,step=1)
        for pos,(p,date) in enumerate(matches[(index-1)*n:index*n]):
            if pos%3==0:cols=st.columns(3)
            with cols[pos%3].container(border=True):
                st.caption(('Co-STORM' if p['co'] else 'STORM')+' · '+date[:10])
                st.text(p['title'])
                st.caption(f"{len(p['sources'])} sources · {len(p['versions'])} versions")
                if st.button('Read article' if p['versions'] else 'Resume research',key='gallery'+p['id'],use_container_width=True):
                    S['view'+p['id']]='Article' if p['versions'] else 'Conversation'
                    go(p['id'])

    def persona_picker(topic,key,members=(),busy=False):
        options=panel.choices(topic,members)
        known={name.casefold() for name,_ in options}
        options.extend((name,q) for name,q in seminar.QUESTIONS.items() if name.casefold() not in known)
        names=[n for n,_ in options]
        fields={name:field for field,group in seminar.GROUPS.items() for name in group}
        st.caption(f'Browse {len(seminar.QUESTIONS)} specialists across {len(seminar.GROUPS)} fields. Search by role or field, or type your own.')
        selected=st.multiselect('Personas',names,default=[n for n,_ in members] if members else None,key=key,
            format_func=lambda name:name+' · '+fields[name] if name in fields else name,
            accept_new_options=True,max_selections=panel.MAX_PERSONAS,disabled=busy,
            placeholder='Automatic · select or type a role')
        if key.startswith('practice_roles'):st.caption(f'{len(selected)} of 5 selected · Leave blank to use your current panel.')
        else:st.caption(f'{len(selected)} of 5 selected · You and the moderator do not count. Leave blank for automatic selection.' if not members
                   else f'{len(selected)} of 5 selected · Changes apply to the next round. You and the moderator do not count.')
        for n,d in options:
            if n in selected:st.caption('**'+label(n)+'** · '+label(d))
        return '\n'.join(selected)

    def panel_builder(topic,co):
        with st.expander('Who sits at the Round Table?' if co else 'Choose brainstorming personas',expanded=co,icon=':material/groups:'):
            standard=[n for n,_ in panel.DEFAULT_ROLES]
            suggestions=[n for n,_ in panel.choices(topic) if n not in standard][:5]
            st.caption('Standard panel · '+', '.join(standard))
            a,b,c=st.columns(3)
            if a.button('Standard five'):S.cfg_personas=standard
            if b.button('Topic specialists',disabled=not suggestions):S.cfg_personas=suggestions
            if c.button('Automatic'):S.cfg_personas=[]
            if suggestions:st.caption('Suggested for this topic · '+', '.join(suggestions))
            return persona_picker(topic,'cfg_personas')

    def support():
        st.title('Contact us')
        with st.container(border=True):
            st.write('Tell us if you have any suggestions or ran into any difficulties!')
            st.markdown('[pearl.mc.shi@gmail.com](mailto:pearl.mc.shi@gmail.com?subject=Folio%20support)')
            st.caption('If something went wrong, tell us what you tried and what happened. Please leave out passwords, API keys and private documents.')

    def navigation(active):
        tabs=[('home','Home','home'),('articles','My Articles','library_books'),
              ('storm','Create New Article','search'),('costorm','Co-STORM','forum'),('support','Support','mail')]
        with st.container(key='studio_nav'):
            for col,(mode,title,icon) in zip(st.columns([1,1.3,1.75,1.25,1.05],gap='small'),tabs):
                if col.button(title,key='nav_'+mode,type='primary' if mode==active else 'secondary',
                              icon=f':material/{icon}:',use_container_width=True):
                    if mode=='home':go('Home')
                    if mode=='support':go('Support')
                    studio_page(mode)

    def home():
        navigation('home')
        study.intro(st,False)
        study.findings(st)

    def new_session():
        if S.studio in ('storm','costorm','articles'):
            navigation(S.studio)
            if S.studio=='articles':return gallery()
            co=S.studio=='costorm'
            search_only=False
            if co:study.intro(st,True)
            else:st.title('Create a new article')
            with st.container(key='studio_topic',border=True):
                topic=st.text_area('What topic would you like to explore?' if co else 'What topic would you like to research in depth?',key='cfg_topic',height=105)
                if topic.strip():st.info(study.rating(topic))
                role_text=panel_builder(topic,co)
                options_slot=st.container()
                review=False if co else writing_choice()
                start=st.button('Start Co-STORM' if co else 'Research',type='primary')
                if not co:
                    search_only=st.button('Free source digest · no API keys')
                    st.caption('Get ranked excerpts with links using DuckDuckGo and public sources. This skips all AI and paid services.')
                    start=start or search_only
        else:
            st.html("""<div class="hero">
            <div class="eyebrow">Research desk</div>
            <h1>What topic do you want to research?</h1>
            <p>Turn a question into a cited article or explore it with a panel of AI experts.</p></div>""")
            with st.container(key='composer'):
                topic=st.text_area('Topic',placeholder='Ask a question or describe a topic…',label_visibility='collapsed',key='cfg_topic',height=107)
                modes,submit=st.columns([2.3,1],vertical_alignment='center')
                mode=modes.radio('Mode',['Write an article','Explore with experts','Find sources'],horizontal=True,label_visibility='collapsed',key='cfg_kind')
                co=mode=='Explore with experts'
                search_only=mode=='Find sources'
                if topic.strip():st.caption(study.rating(topic))
                review=writing_choice() if not co and not search_only else False
                start=submit.button('Search sources' if search_only else 'Start Roundtable' if co else 'Generate Outline' if review else 'Generate Article',type='primary',use_container_width=True,icon=':material/arrow_forward:')
            if co:st.caption('Co-STORM · Join a panel of AI experts, add your perspective and generate a collaborative report! 😎')

        with st.container(key='options'):
            status=st.container()
            with st.expander('Research settings',icon=':material/tune:'):
                c,keys=setup(summary=status,search_only=search_only)
        if S.studio not in ('storm','costorm'):
            role_text='' if search_only else panel_builder(topic,co)
            options_slot=st.container()
        preferences={}
        selected=[]
        library_only=False
        if not search_only:
            with options_slot:
                with st.expander('Sources, citations and writing preferences',expanded=bool(S.get('cfg_use_library'))):
                    if st.checkbox('Use sources from my library',key='cfg_use_library'):
                        rows={a['id']:a for a in desk.saved_sources() if a.get('text')}
                        selected=[rows[i] for i in st.multiselect('Attach saved sources',list(rows),format_func=lambda i:ingest.source_label(rows[i]),max_selections=5)]
                        if st.button('Add sources in Source Library'):go('Source Library')
                        library_only=st.checkbox('Use only the selected sources for evidence')
                        st.caption('Selected excerpts go to the chosen AI providers. They can influence search queries when web search is enabled.')
                    preferences=study.preferences(st,{},'cfg_format')
                    preferences['standard']=st.selectbox('Document structure',['Smart headings','Standard headings (IMRaD)'],key='cfg_structure').startswith('Standard')
                    preferences['guided']=st.checkbox('Guide me through each paragraph after drafting',key='cfg_guided')
                if c['chat']=='Folio Lite' and len(role_text.splitlines())>2:
                    st.warning('Lite uses the first two roles. Switch provider to use all five.')
        c['review']=review
        if S.studio=='storm' and search_only:
            role_text=''
            c.update(free=True,mode='General Web',sources=['DuckDuckGo'],multi=False,
                     public_fallbacks=True,email='',domains='',start='',end='',wiki='en')
            keys={}
        if start and not topic.strip():
            st.warning('Enter a topic or choose a question below to begin.')
        elif start:
            try:
                check(c,keys,'Search' if search_only else 'Run')
                p=desk.new(topic.strip(),co)
                if library_only and not selected:raise Stop('Select at least one saved source first.')
                p.update(preferences,library_only=library_only)
                if selected:study.attach(p,selected)
                if role_text:p['panel']=panel.parse_roles(role_text,panel.choices(p['topic']))
                if search_only:p['source_first']=True
                desk.launch(p,c,{s:keys[s] for s in order(c) if s in keys} if search_only else keys,'Search' if search_only else 'Start')
                if not co and not search_only:S['writing_'+p['id']]=(review,0)
                S.configured=True
                go(p['id'])
            except Stop as e:
                st.error(str(e))
                if not search_only:st.caption('Choose Find sources to search without a chat model.')
        web_ui.ideas(prefill)
    def writing_choice():
        review=st.checkbox('Review outline before writing',key='cfg_review')
        if review:
            st.caption('Review the headings after brainstorming. You can still let Folio choose sources and write the article.')
        else:
            st.caption('Automatic writing is on. Folio will research your topic, create the outline and write the article in one run.')
        return review

    def live_state(p):
        return (len(p['sources']),len(p['turns']),len(p.get('interview_archive',[])),
                sum(len(t.get('retry_results',[])) for t in desk.interview_turns(p)))
    @st.fragment(run_every=2)
    def progress(i,displayed):
        p,j,cancel=desk.read(i)
        if not j or live_state(p)!=displayed:st.rerun()
        st.text(p['status'])
        if p.get('local_cpu'):
            st.caption('Qwen is running on this computer. Each answer may take several minutes. You can leave this page and return through My Library.')
        if st.button('Pause',key='pause_'+j,icon=':material/pause:',disabled=bool(cancel)):
            desk.pause(i,j)
            cancel=True
        if cancel:st.caption('Waiting for in-flight calls to finish.')
        st.text('\n'.join(x for x in p['events'][-5:] if ' · Job ' not in x))
        if p.get('action')=='Retry interviews':
            turns=desk.interview_turns(p)
            answered=sum(not desk.unanswered(t) for t in turns)
            st.progress(answered/max(len(turns),1),text=f'{answered} of {len(turns)} questions answered')
    def bookmark_button(p,i,tag):
        a=p['sources'][i]
        if not safe(a['url']):return
        if 'saved_urls' not in S:S.saved_urls={row['url'] for row in desk.saved_sources()}
        saved=a['url'] in S.saved_urls
        if st.button('Saved to library' if saved else 'Save source',icon=':material/bookmark:' if saved else ':material/bookmark_add:',
                     key=f"bookmark-{p['id']}-{tag}-{i}",disabled=saved):
            desk.save_source(a,p['topic'])
            S.setdefault('saved_urls',set()).add(a['url'])
            st.rerun()

    def source_library():
        st.title('Source Library')
        ingest.upload(st,desk)
        ingest.advanced(st,desk)
        st.subheader('Your saved sources')
        rows=desk.saved_sources()
        if rows:
            if st.button('Start with saved sources'):
                S.cfg_use_library=True
                studio_page('costorm' if S.studio=='costorm' else 'storm')
        S.saved_urls={a['url'] for a in rows}
        if not rows:
            st.info('Open Sources in any project and choose Save source. Your bookmarks stay here even if you delete the project.')
            return
        query=st.text_input('Search saved sources',placeholder='Title, topic, author, website or excerpt').strip().casefold()
        with st.expander('Filter saved sources'):
            left,right,last=st.columns(3)
            start=left.number_input('Published from',1500,2100,value=None)
            end=right.number_input('Published through',1500,2100,value=None)
            minimum=last.number_input('Cited at least',0,10000000,0)
            st.caption('Unknown dates and citation counts are omitted when their filter is active.')
        def matches(a):
            year=a['date'][:4]
            if start or end:
                if not year.isdigit() or not (start or 0)<=int(year)<=(end or 2100):return False
            return not minimum or int(a.get('citations') or 0)>=minimum
        hits=[a for a in rows if matches(a) and query in ' '.join(str(v) for k,v in a.items() if k!='id').casefold()]
        st.caption(f'{len(hits)} of {len(rows)} saved · Removing a bookmark leaves project citations intact.')
        for a in hits:
            with st.container(border=True):
                st.subheader(label(a['title'] or a['url']))
                st.caption(' · '.join(str(a[k]) for k in ('authors','publication','date','doi') if a[k]))
                if str(a.get('citations')).isdigit():st.caption('Cited by '+str(a['citations'])+' · count at save time')
                st.text('Saved '+a['saved'][:10]+' · '+a['topic'])
                if a['text']:
                    with st.expander('Saved full text' if a.get('library_mode')=='Full text' else 'Saved excerpt'):
                        st.text(a['text'])
                link,remove=st.columns(2)
                from search import paper_url
                from urllib.parse import urlsplit
                original=a['url']
                if safe(original) and not urlsplit(original).path.strip('/'):original=paper_url(a) or original
                if safe(original):link.link_button('View original ↗',original)
                if remove.button('Remove bookmark',key='unsave'+a['id']):
                    desk.remove_source(a['id'])
                    st.rerun()

    def source(p,i,busy,tag):
        a=p['sources'][i]
        with st.container(border=True):
            st.text('['+i+'] '+a['title']+(' · EXCLUDED' if a['excluded'] else ''))
            st.text(' · '.join(filter(None,[a['authors'],a['date'],a['publication'],a['doi'],a['kind'],a['access'],*a['via']])))
            st.text(readable(a['text'] or '') or 'Metadata only')
            if safe(a['url']):st.link_button('View original ↗',a['url'])
            bookmark_button(p,i,tag)
            if p['versions']:
                for h,b in sections(p['versions'][-1]['text']):
                    if i in ids(b):st.text('Cited in '+h+' · '+readable(b).strip()[:220])
            if st.button('Restore source' if a['excluded'] else 'Exclude source',key=tag+i,disabled=busy):
                a['excluded']=not a['excluded']
                p['stale']=True
                commit(p)
    def source_label(p,n):
        record=p['sources'][n]
        title=(record.get('title') or '').strip() or record.get('url') or 'Untitled source'
        return f'[{n}] {title}' + (' · EXCLUDED' if record['excluded'] else '')

    def outline(p,busy,run,locked):
        st.caption('Edit, reorder or remove lines. Use # for a section and ## for a subsection.')
        old=p['outline']
        val=st.text_area('Section order',old,height=250,key=p['id']+old,disabled=busy)
        notes={}
        if old:
            with st.expander('Give the writer section instructions'):
                st.caption('These directions go to the writer when you draft from this outline. Add factual evidence through Sources.')
                for heading in list(dict.fromkeys(desk.body_headings(val)))[:20]:
                    notes[heading]=st.text_input(label(heading),p.get('notes',{}).get(heading,''),max_chars=500,key='note'+p['id']+heading,disabled=busy)
        def validate():
            p['notes']={h:note for h,note in notes.items() if note.strip()}
            if not re.fullmatch(r'(?m)#[ ]+[^#\n]+(?:\n#{1,6} +[^#\n]+)*',val.strip()):
                raise Stop('Start each line with # and a space. Remove empty lines.')
        if old:
            st.caption('Automatic selection saves these headings, clears manual source preferences and ranks evidence for each section. Excluded sources stay excluded. Drafting may run additional searches.')
            if st.button('Choose sources automatically and write',type='primary',disabled=busy or locked):
                validate()
                p.update(outline=val.strip(),approved=True,links={},stale=bool(p['versions']))
                p.pop('pending',None)
                desk.save(p)
                run('Draft')
        st.subheader('Source preferences (optional)')
        st.caption('Pick sources to prioritise, or leave a section empty for automatic selection. Save your preferences before using Write from saved outline.')
        links={}
        for i,h in enumerate(val.splitlines()):
            if not h.strip():continue
            options=[n for n,a in p['sources'].items() if not a['excluded'] and a['text'] and on_topic(p['topic'],a)
                     and subject_score(p['topic'],a['title'],a['text'],h)]
            default=[n for n in p['links'].get(h,[]) if n in options]
            links[h]=st.multiselect(label(h)+' · related sources',options,default,format_func=lambda n:source_label(p,n),key=f"link{p['id']}{i}{h}")
            if not links[h]:st.caption('Automatic selection' if options else 'No matching sources yet. Folio may search while drafting.')
        if st.button('Save approved outline',disabled=busy):
            validate()
            p.update(outline=val.strip(),approved=True,links=links,stale=bool(p['versions']))
            commit(p)
    # Adapted from Stanford OVAL's frontend/demo_light/demo_util.py and
    # frontend/demo_costorm/storm.py. MIT notice in storm/LICENSE.
    def cited_markdown(p,text):
        from urllib.parse import quote
        text=readable(text).replace('$',r'\$')
        # Only Folio's checked source URLs can become inline citation links.
        def link(match):
            n=match[1]
            a=p['sources'].get(n)
            if a and not a['excluded'] and a['url'].startswith('folio:'):return f'[{n}]'
            if not a or a['excluded'] or not safe(a['url']):return f'[{n} unavailable]'
            url=quote(a['url'],safe=':/?&=%+#;,@~-._')
            return f'[[{n}]]({url})'
        text=re.sub(r'!(?=\[)',r'\\!',text)
        text=re.sub(r'\]\s*(?=\()',r']\\',text)
        return re.sub(r'\[(\d+)\]',link,text)

    def map_branches(p):
        # Enrich the display only. Source titles must never become article headings.
        tree=p.get('tree') or [[h,p['links'].get(h,[])] for h in p['outline'].splitlines() if h.strip('# ')]
        def depth(h):return len(h)-len(h.lstrip('#'))
        branches=[]
        for i,(heading,refs) in enumerate(tree):
            branches.append((heading,refs))
            if i+1<len(tree) and depth(tree[i+1][0])>depth(heading):continue
            shown=0
            for ref in dict.fromkeys(refs):
                item=p['sources'].get(ref)
                if not item or item.get('excluded') or not on_topic(p['topic'],item):continue
                title=' '.join((item.get('title') or item['url']).split())
                if len(title)>84:title=title[:81].rstrip()+'…'
                branches.append(('#'*(depth(heading)+1)+f' [{ref}] '+title,[ref]))
                shown+=1
                if shown==3:break
        return branches

    def mind_map(p,tree):
        key='node'+p['id']
        if S.get(key,0) not in range(len(tree)):S[key]=0
        rows=[dict(depth=len(h)-len(h.lstrip('#')),title=readable(h.lstrip('# ')),
                   count=len(set(refs))) for h,refs in tree]
        folder=Path(__file__).with_name('folio_map')
        if (folder/'index.html').exists():
            render=components.declare_component('folio_map',path=str(folder))
            event=render(topic=p['topic'],rows=rows,selected=S.get(key,0),key='map'+p['id'])
            if event and event!=S.get('last_'+key):
                S['last_'+key]=event
                if event['index'] in range(len(rows)):S[key]=event['index']
        else:st.warning('Upload folio_map/index.html beside the app to enable the interactive map.')
        return st.selectbox('Inspect node',range(len(tree)),format_func=lambda n:tree[n][0],key=key)

    def discussion(p,busy,node='',links=()):
        interviews=desk.interview_turns(p)
        profiles=panel.specialists(p['topic'],p.get('research',[]))
        names=[title for (title,_),item in zip(profiles,p.get('research',[])) for _ in item['dlg_turns']]
        from paper_check import guard_numbers
        def show(indices,filtered=False):
            for index in indices:
                r,t=p['turns'][index]
                if node and not (set(ids(t))&set(links) or node.strip('# ').lower() in t.lower() or '?' in t):continue
                question=r=='You' or r.startswith('AI interviewer')
                with st.chat_message('user' if question else 'assistant'):
                    speaker=r.removeprefix('AI · ')
                    if r=='AI respondent' and index//2<len(names):speaker=names[index//2]
                    elif r.startswith('AI interviewer') and index//2<len(names):
                        speaker='Question' if filtered else 'Question for '+names[index//2]
                    if speaker=='Background discussion moderator':speaker='Moderator'
                    elif speaker=='Background discussion expert':
                        speaker=f'Research summary · {index+1}'
                    st.caption('You · student input, unverified' if r=='You' else label(speaker))
                    if index<len(p.get('opening_questions',[])):
                        st.markdown('**'+label(p['opening_questions'][index])+'**')
                    if r=='AI respondent' and index//2<len(interviews):
                        turn=interviews[index//2]
                        urls={v['url'] for v in turn.get('retry_results') or turn['search_results']}
                        hits=[(n,v) for n,v in p['sources'].items() if v['url'] in urls and not v['excluded'] and v['text'] and on_topic(p['topic'],v)]
                        missing=desk.unanswered(turn) or any(not on_topic(p['topic'],r) for r in turn['search_results'])
                        if missing:
                            if busy and p.get('action')=='Retry interviews':st.text('Retry in progress. The previous response is below.')
                            elif turn.get('retry_reason'):
                                st.text(turn['retry_reason'])
                            elif hits:
                                from answers import saved_preview
                                preview=saved_preview(p['topic'],turn,hits)
                                st.text(preview or 'No passage addresses the question directly. Review the retrieved sources below.')
                            else:st.text('No passage matched this question. Retry to search for the missing details.')
                            with st.expander('Original response and search queries'):
                                st.text(readable(t))
                                st.text('\n'.join(turn.get('retry_queries') or turn.get('search_queries') or []))
                        else:st.markdown(cited_markdown(p,guard_numbers(t,p['sources'])))
                        if hits:
                            with st.expander(f'Retrieved sources ({len(hits)})',expanded=missing):
                                for n,v in hits:
                                    st.text(f"[{n}] {v['title']} · {', '.join(v['via'])}")
                                    st.text(readable(v['text'])[:500])
                                    if safe(v['url']):st.link_button(f'Question {index//2+1} · Open source [{n}]',v['url'])
                                    bookmark_button(p,n,'interview'+str(index))
                    elif question:st.text(readable(t))
                    else:st.markdown(cited_markdown(p,t if r=='AI · Evidence reviewer' else guard_numbers(t,p['sources'])))

        if p['co'] and not node and p.get('state') and p['sources'] and any(not on_topic(p['topic'],a) for a in p['sources'].values()):
            first=p.get('panel_start',next((n for n,(r,_) in enumerate(p['turns']) if r=='You'),len(p['turns'])))
            if first:
                with st.expander('Earlier discussion · includes sources outside the topic filter'):
                    show(range(first))
                show(range(first,len(p['turns'])))
                return
        groups=[]
        offset=0
        if not node and not p['co']:
            for item,(title,description) in zip(p.get('research',[]),profiles):
                end=offset+2*len(item['dlg_turns'])
                if end>offset:
                    groups.append((title,description,range(offset,end)))
                offset=end
        if groups and offset<=len(p['turns']):
            with st.container(key='interviews'):
                tabs=st.tabs([label(title) for title,_,_ in groups])
                for tab,(_,description,indices) in zip(tabs,groups):
                    with tab:
                        from html import escape
                        st.html('<div class="interview-focus">'+escape(description)+'</div>')
                        show(indices,True)
            show(range(offset,len(p['turns'])))
        else:show(range(len(p['turns'])))

    def research_steps(p,busy):
        count=len(desk.interview_turns(p))
        completed=p.get('research')
        phase=f'{count} questions' if completed else 'In progress' if busy else 'No interviews saved'
        with st.expander('Brainstorming · '+phase,icon=':material/forum:'):
            for title,description in panel.specialists(p['topic'],completed or []):
                st.markdown('**'+label(title)+'**')
                st.text(description)
            matched={n:a for n,a in p['sources'].items() if on_topic(p['topic'],a) and not a['excluded']}
            st.caption(f"{len(matched)} sources match the topic")
            for n,a in matched.items():
                name=label(source_label(p,n))
                if safe(a['url']):st.link_button(name,a['url'])
                else:st.text(source_label(p,n))
                bookmark_button(p,n,'brainstorm')
        state='Draft saved' if p['versions'] else 'Outline saved' if p['outline'] else 'Waiting for outline'
        with st.expander('Information synthesis · '+state,icon=':material/article:'):
            if p['outline']:st.text(p['outline'])
            else:st.caption('Section headings will appear here.')
            for i,v in enumerate(p['versions'],1):
                st.caption(f"Version {i} · {v['date']} · {len(ids(v['text']))} cited sources")

    def new_topic(co):
        S.cfg_personas=[]
        S.cfg_kind='Explore with experts' if co else 'Write an article'
        S.cfg_topic=''
        if S.studio:studio_page('costorm' if co else 'storm')
        go('New Session')

    def display_main_article(p,text):
        # Use one page scroll and stable anchors, including repeated section names.
        parts=sections(text)
        toc=reference_panel.expander('Table of contents',expanded=True)
        with st.container(border=True,key='storm_reader'):
            for i,(heading,body) in enumerate(parts):
                if heading:
                    title=heading.lstrip('# ').strip()
                    depth=len(heading)-len(heading.lstrip('#'))
                    anchor=f'section-{i}'
                    toc.markdown('  '*min(depth-1,3)+'- ['+label(title)+'](#'+anchor+')')
                    render=st.header if depth==1 else st.subheader
                    render(label(title),anchor=anchor)
                if body.strip():st.markdown(cited_markdown(p,body.strip()))

    def article(p,busy,run,locked):
        vs=p['versions']
        if not vs:
            st.info('The first draft will appear here.')
            return
        idx=st.selectbox('Version',list(reversed(range(len(vs)))),format_func=lambda n:f"v{n+1} · {vs[n]['date']}",key='v'+p['id']+str(len(vs)))
        v=vs[idx]
        if p['stale'] or v['revision']!=len(p['turns']) or v['outline']!=p['outline']:st.warning('Discussion, sources or outline changed. Review this version.')
        warnings=issues(p,v['text'])
        if warnings:
            with st.expander(f'Review notes · {len(warnings)}'):
                for msg in warnings:st.text('⚠ '+msg)
        st.caption('Check source titles and excerpts in the reference sidebar.')
        if v.get('writer'):st.caption(v['writer'])
        st.subheader('Collaborative report' if p['co'] else 'Final article')
        with st.expander('Citation settings'):
            settings=study.preferences(st,p,'format'+p['id'])
            if st.button('Apply to article and exports',disabled=busy):
                p.update(settings)
                commit(p)
        body,refs_text=study.formatted(p,v['text'])
        display_main_article(p,body)
        if refs_text and (p.get('style','Numbered')!='Numbered' or p.get('placement')=='Bibliography only'):
            st.subheader('References')
            st.text(refs_text.split('# References',1)[1].strip())
        study.revise(st,p,v,idx,busy,run,desk,commit)
        from paper_check import review_ui
        review_ui(st,p,busy,commit)
        study.peer(st,p,busy,run)
        refs=[n for n in ids(v['text']) if n in p['sources'] and not p['sources'][n]['excluded']]
        if refs:
            with st.expander('Evidence by section',icon=':material/fact_check:'):
                st.caption('Check the titles and open the citations in the article to read excerpts. A topic match alone cannot verify a claim.')
                for h,body in sections(v['text']):
                    if not body.strip():continue
                    st.text(h.strip('# ') or 'Opening')
                    linked=ids(body)
                    if not linked:st.caption('No citations in this section')
                    for n in linked:
                        a=p['sources'].get(n)
                        if not a:st.caption(f'[{n}] Unavailable')
                        elif not on_topic(p['topic'],a) or not subject_score(p['topic'],a['title'],a['text'],h):
                            st.text('⚠ Check topic match · '+source_label(p,n))
                        else:st.caption(label(source_label(p,n)))
            with reference_panel.expander('References',expanded=True):
                n=st.selectbox('Select a reference',refs,format_func=lambda n:source_label(p,n))
                a=p['sources'][n]
                st.markdown('**Title**')
                st.text(a['title'])
                if safe(a['url']):
                    st.markdown('**URL**')
                    st.write(a['url'])
                bookmark_button(p,n,'reference')
                st.markdown('**Highlights**')
                st.text(readable(a['text'] or 'Metadata only'))
        if p['turns']:
            with st.expander('Explore the discussion' if p['co'] else 'Explore the brainstorming process'):
                discussion(p,busy)
        downloads(p,v,'export')
        with st.expander('Edit or restore'):
            body=st.text_area('Markdown draft',v['text'],height=310,key=p['id']+str(idx))
            if st.button('Save edited version',disabled=busy):
                desk.version(p,body,True)
                p.pop('pending',None)
                commit(p)
            if st.button('Restore selected version',disabled=busy):
                p['versions'].append(dict(v,date=desk.now(),manual=True))
                p.pop('pending',None)
                commit(p)
        if idx==len(vs)-1:
            parts=sections(v['text'])
            n=st.selectbox('Section to rewrite',range(len(parts)),format_func=lambda i:parts[i][0] or 'Opening')
            if st.button('Regenerate section',disabled=busy or locked):run('Section',n)
    def workspace(p,j):
        busy=bool(j)
        paused=p.get('outcome')=='paused' or p['status'].startswith('Paused ·')
        failed=p.get('outcome')=='error' or p['status'].startswith(('Ollama ·','LM Studio ·','Worker stopped','Interrupted ·','Job limit reached'))
        with st.container(key='studio_nav'):
            library_button,new_button=st.columns(2)
        if library_button.button('My Articles',icon=':material/library_books:'):
            if S.studio:studio_page('articles')
            go('My Library')
        if new_button.button('Create New Article',icon=':material/search:',type='primary',use_container_width=True):new_topic(False)
        st.html('<div class="eyebrow">'+('Co-STORM · Expert discussion' if p['co'] else 'STORM · Article research')+'</div>')
        from html import escape
        st.markdown('<h1>'+escape(p['title'])+'</h1>',unsafe_allow_html=True)
        if busy:progress(p['id'],live_state(p))
        elif failed:
            st.error('Research stopped. '+p['status'])
            if p['status'].startswith(('Ollama ·','LM Studio ·')):
                st.text('Check that the local server is running and the model is installed. Open Research settings to test the connection or select another model.')
        else:st.text(p['status'])
        actions=st.container()
        writing_key='writing_'+p['id']
        if not busy and writing_key in S:
            review,previous=S.pop(writing_key)
            if len(p['versions'])>previous:S['view'+p['id']]='Article'
            elif review and p['outline']:S['view'+p['id']]='Outline'
        if st.query_params.get('view')=='article' and p['versions']:S.setdefault('view'+p['id'],'Article')
        view=st.radio('Workspace',['Conversation','Mind Map','Outline','Article','Sources'],index=4 if p.get('source_first') and not p['turns'] else 0,horizontal=True,key='view'+p['id'],label_visibility='collapsed')
        desk.track_page(view)
        left=st.container()
        with st.expander(f"Log & usage · {len(p['sources'])} sources"):
            st.json(p['usage'])
            st.text('\n'.join(p['events']))
            st.caption('Usage is cumulative. Limits reset per action. Evidence may be incomplete.')
        controls=st.container()
        with controls:
            with st.expander('Research settings'):
                c,keys=setup(search_only=bool(p.get('source_first') and not p['turns']))
        def run(action,arg=''):
            desk.launch(p,c,keys,action,arg)
            if action=='Start' and not p['co']:S[writing_key]=(c['review'],len(p['versions']))
            elif action=='Map report' or (action in ('Draft','Improve') and (not p['co'] or view=='Outline')):
                S[writing_key]=(False,len(p['versions']))
            st.rerun()
        interviews=desk.interview_turns(p)
        gaps=sum(desk.unanswered(t) or any(not on_topic(p['topic'],r) for r in t['search_results']) for t in interviews)
        if gaps and not busy:
            actions.warning(f'{gaps} of {len(interviews)} interviews need better evidence. Retry searches for specific details in each question using your current settings. Answers that already have support stay in place.')
            if actions.button('Retry unanswered questions',icon=':material/refresh:'):run('Retry interviews')
        locked=False
        if p['versions'] and p['versions'][-1]['manual']:locked=not actions.checkbox('Create a new draft after manual edits · previous versions stay saved')
        if p['versions'] and p['outline']:
            missing=[] if p['versions'][-1].get('writer') else desk.missing_sections(p['outline'],p['versions'][-1]['text'])
            if missing:actions.warning('Missing from the latest article · '+', '.join(missing))
            suspect=[n for n in ids(p['versions'][-1]['text']) if n in p['sources'] and not on_topic(p['topic'],p['sources'][n])]
            if suspect:actions.warning('Citations without a clear topic match · '+', '.join(suspect))
            if missing or gaps or suspect or len(desk.body_headings(p['outline']))<3 or 'Source excerpt only ·' in p['versions'][-1]['text']:
                actions.caption('Retry unanswered interviews and research weak sections using your selected services. Earlier versions stay saved.')
                if actions.button('Improve article',type='primary',disabled=busy or locked):run('Improve')
        if p.get('pending') and not p['stale'] and actions.button('Resume polishing',disabled=busy or locked):run('Polish')
        if gaps and gaps==len(interviews) and not p['versions']:
            actions.caption('Retry the questions before drafting so the writer has evidence to use.')
        elif p['outline']:
            if not (p['co'] and p.get('state') and not p.get('paper_focus') and view in ('Conversation','Mind Map')) and actions.button('Generate article from discussion' if p['co'] else 'Write from saved outline',type='primary',disabled=busy or locked):run('Draft')
        elif not busy:
            if not p['co']:
                with actions:c['review']=writing_choice()
            if not p.get('research') and not p.get('state'):
                with actions.expander('Choose discussion personas' if p['co'] else 'Choose brainstorming personas'):
                    initial_roles=persona_picker(p['topic'],'initial'+p['id'],p.get('panel',[]))
            title='Resume research' if paused else 'Retry research' if failed else 'Start Roundtable' if p['co'] else 'Generate Outline' if c['review'] else 'Generate Article'
            if actions.button(title,type='primary'):
                if not p.get('research') and not p.get('state'):
                    p['panel']=panel.parse_roles(initial_roles,panel.choices(p['topic'])) if initial_roles else []
                run('Start')
            if (failed or paused) and not p['sources'] and actions.button('Find sources without AI'):
                desk.launch(p,c,{s:keys[s] for s in order(c) if s in keys},'Search')
                st.rerun()
        with left:
            import paper_check
            if view in ('Conversation','Sources'):paper_check.paper_ui(st,p,busy,commit)
            if view=='Conversation' and not p['co']:research_steps(p,busy)
            if view!='Article' and p['versions']:
                st.button('Show collaborative report' if p['co'] else 'Show final article',on_click=S.__setitem__,args=('view'+p['id'],'Article'))
            if view in ('Conversation','Mind Map'):
                if p.get('paper_focus'):st.caption('Paper check uses the selected study. Clear the selection to return to broad research.')
                elif p['co']:st.caption(label(c['chat'])+' · Continuing the discussion uses your selected model and search services.')
                st.caption('All expert and moderator voices are AI simulations.')
                node=''
                if view=='Mind Map':
                    paper_check.review_ui(st,p,busy,commit)
                    study.peer(st,p,busy,run)
                    tree=map_branches(p)+study.conflicts(p)
                    st.caption('Knowledge base' if p.get('tree') else 'Outline tree')
                    if not tree:st.info('Start a discussion or generate an outline to grow your mind map.')
                    with st.expander('Text tree'):st.text('\n'.join(h for h,l in tree))
                    if tree:
                        n=mind_map(p,tree)
                        node,links=tree[n]
                        practice_panel=panel.roster(p) if p['co'] or p.get('panel') else panel.specialists(p['topic'],p.get('research',[]))
                        practice_panel=practice_panel or panel.roster(p)
                        with st.expander('Change practice experts'):
                            st.caption('Defaults to your current panel. Selections here only affect practice on this map.')
                            practice_roles=persona_picker(p['topic'],'practice_roles'+p['id']+seminar.digest(practice_panel),practice_panel,busy)
                            if practice_roles:
                                try:practice_panel=panel.parse_roles(practice_roles,panel.choices(p['topic'],practice_panel))
                                except Stop as exc:st.warning(str(exc))
                        links=seminar.display(st,p,tree,n,practice_panel,busy,run)
                        if links:
                            with st.expander('Full excerpts and source controls'):
                                for i in links:source(p,i,busy,'map')
                if p['co'] and p.get('state'):
                    members=panel.roster(p)
                    st.caption('Panel  ·  '+label('  ·  '.join(n for n,_ in members))+'  ·  Moderator')
                if p['co'] and p['turns'] and not node:
                    last=max((i for i,(r,t) in enumerate(p['turns']) if r=='You'),default=-1)
                    q=p['turns'][last][1] if last>=0 else p['topic']
                    replies=[paper_check.guard_numbers(t,p['sources']) if r!='AI · Evidence reviewer' else t for r,t in p['turns'][last+1:] if r!='You' and 'moderator' not in r.lower() and t]
                    if replies:
                        st.caption('Short answer')
                        st.markdown(cited_markdown(p,paper_check.summary_text(replies[-1] if p.get('paper_focus') else replies[0],q)))
                    with st.expander('Panel transcript and sources',expanded=not replies):
                        discussion(p,busy)
                else:discussion(p,busy,node,links if node else ())
                if p['co'] and (p.get('paper_focus') or p.get('paper_missing')):
                    with st.form('study_question'+p['id'],clear_on_submit=True):
                        query=st.text_input('Ask about this paper or enter a different DOI, PMID or PMC link')
                        if st.form_submit_button('Check paper',disabled=busy) and query.strip():run('Ask',query.strip())
                elif p['co'] and p.get('state'):
                    if st.button('Start a different topic',disabled=busy):new_topic(True)
                    with st.expander('Choose discussion personas',expanded=True):
                        group=st.checkbox('Ask the whole panel',value=False,key='group'+p['id'])
                        if group:st.caption('Panel specialists can reply in parallel using your selected provider.')
                        else:st.caption('Co-STORM chooses each speaker. Leave the selection empty to let the panel adapt to your questions.')
                        role_text=persona_picker(p['topic'],'roles'+p['id']+str(group),members if group else p.get('panel',[]),busy)
                    with st.form('costorm_contribution'+p['id'],clear_on_submit=True):
                        q=st.text_area('Add your perspective or question (optional)',placeholder='For example, compare the economic risks with the security benefits.')
                        send,more=st.columns(2)
                        ask=send.form_submit_button('Send and continue discussion',type='primary',disabled=busy)
                        advance=more.form_submit_button('Let Co-STORM continue',disabled=busy)
                    with st.expander('Continue for multiple turns'):
                        count=st.number_input('Turns',1,c['turns'],1)
                        auto=st.button('Auto-run',disabled=busy)
                    if ask and not q.strip():
                        st.warning('Enter a question or choose Let Co-STORM continue.')
                    elif ask or advance or auto:
                        prompt=((node.strip('# ')+' · ' if node else '')+q.strip()) if ask else ''
                        p['panel']=panel.parse_roles(role_text,panel.choices(p['topic'],members)) if role_text else []
                        if auto:run('Auto',count)
                        elif group and role_text:run('Panel',dict(question=prompt,roles=role_text))
                        elif ask:run('Ask',prompt)
                        else:run('Next')
                    excluded=any(a['excluded'] or not on_topic(p['topic'],a) for a in p['sources'].values())
                    native=not p.get('standard') and st.checkbox('Write directly from the Co-STORM knowledge map',value=bool(S.studio) and not excluded and not p.get('approved'),disabled=excluded,help='Uses the original Co-STORM report generator. Turn off to use your editable outline. Excluded or off-topic sources require the filtered outline writer.')
                    if p['outline'] and st.button('Generate collaborative report',disabled=busy or locked,type='primary'):
                        run('Map report' if native and not excluded else 'Draft')
                elif p['turns'] and not p['co']:
                    q=st.text_input('Follow-up',key='ask'+str(len(p['turns'])))
                    if st.button('Ask follow-up',disabled=busy or not q.strip()):run('Ask',(node.strip('# ')+' · ' if node else '')+q)
            if view=='Outline':outline(p,busy,run,locked or bool(gaps and gaps==len(interviews) and not p['versions']))
            if view=='Article':article(p,busy,run,locked)
            if view=='Sources':
                paper_check.compare(st,p)
                if p.get('library_only'):st.info('This project uses only the attached library sources for evidence.')
                if not busy:
                    with st.expander('Attach sources from your library'):
                        if st.button('Upload or find papers'):go('Source Library')
                        if st.checkbox('Choose saved excerpts'):
                            rows={a['id']:a for a in desk.saved_sources() if a.get('text')}
                            extra=st.multiselect('Attach saved sources',list(rows),format_func=lambda i:ingest.source_label(rows[i]),max_selections=5)
                            st.caption('Used in future searches and outline-based drafts. Existing Co-STORM reports use their original map until you continue the conversation.')
                            if st.button('Attach to project',disabled=not extra):
                                study.attach(p,[rows[i] for i in extra])
                                p['stale']=True
                                p.pop('pending',None)
                                commit(p)
                if not busy and p['sources']:
                    readable_sources={i:a for i,a in p['sources'].items() if not a['excluded'] and a.get('text')}
                    if readable_sources:
                        pick=st.selectbox('Use one source for follow-ups',list(readable_sources),format_func=lambda i:readable_sources[i]['title'])
                        if st.button('Select this source'):
                            p.update(paper_focus=pick)
                            p.pop('_queries',None)
                            p.pop('paper_missing',None)
                            commit(p)
                    with st.expander('Source digest',expanded=bool(p.get('source_first'))):
                        st.caption('Excerpts ranked by topic relevance. Open the linked sources to check context.')
                        digest=list(source_digest(p['topic'],p['sources']))
                        if not digest:st.caption('No matching excerpts from included sources.')
                        for i,excerpt in digest:
                            item=p['sources'][i]
                            st.link_button(f"[{i}] "+item['title'],item['url'])
                            st.text(excerpt)
                q=st.text_input('Search evidence').casefold()
                other={i for i,a in p['sources'].items() if not on_topic(p['topic'],a)}
                show=other and st.checkbox(f'Show {len(other)} saved sources without a clear topic match')
                for i,a in p['sources'].items():
                    if i in other and not show:continue
                    if q in str(a).casefold():
                        if i in other:st.caption('Outside the topic filter · kept for earlier versions')
                        source(p,i,busy,'src')
    desk.track_page(S.page,S.studio)
    items=[row for row in desk.library() if not row[0].get('test')]
    with st.sidebar:
        web_ui.brand()
        st.text(st.user.get('name') or st.user.email)
        st.caption('Personal library · '+st.user.email)
        if st.button('Sign out',icon=':material/logout:'):
            S.clear()
            st.logout()
        if st.button('Home',icon=':material/home:',type='primary' if S.page=='Home' else 'secondary',use_container_width=True):go('Home')
        for page,icon in [('New Session','add_circle'),('Discover','explore'),('My Library','bookmarks'),('Source Library','bookmark'),('Settings & Help','tune'),('Support','contact_support')]:
            if page=='New Session' and S.studio=='articles':
                if st.button(page,icon=':material/add_circle:',use_container_width=True):studio_page('storm')
                continue
            if st.button(page,icon=':material/'+icon+':',use_container_width=True,type='primary' if S.page==page else 'secondary'):go(page)
        st.divider()
        if st.button('Full research desk' if S.studio else 'STORM & Co-STORM',icon=':material/apps:',use_container_width=True):studio_page('' if S.studio else 'storm')
        reference_panel=st.container()
        st.caption('RECENT SESSIONS')
        if not items:st.html('<div class="folio-note">Your saved research will appear here.</div>')
        for p,d,j in items[:6]:
            if st.button(label(p['title'][:40]),key=p['id'],icon=':material/'+('forum' if p['co'] else 'article')+':',use_container_width=True):go(p['id'])
        st.divider()
        st.html('<div class="folio-note">Saved in your Folio library<br>Built with <a href="https://github.com/stanford-oval/storm" target="_blank" rel="noopener noreferrer">STORM & Co-STORM</a><br>Independent of Stanford.</div>')
    try:
        if S.page=='Home':home()
        elif S.page=='New Session':new_session()
        elif S.page=='Discover':discover()
        elif S.page=='My Library':library()
        elif S.page=='Source Library':source_library()
        elif S.page=='Settings & Help':setup(True)
        elif S.page=='Support':support()
        else:
            p,j,_=desk.read(S.page)
            if not p:go('New Session')
            workspace(p,j)
    except Stop as e:st.error(str(e))
