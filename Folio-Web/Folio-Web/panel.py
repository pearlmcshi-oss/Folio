"""Co-STORM panel selection and grounded discussion turns."""
import re
from difflib import SequenceMatcher
from concurrent.futures import ThreadPoolExecutor,as_completed
from registry import Stop,LOCAL
from search import evidence_hits,content_terms,keywords,location_focus,on_topic,question_terms,passage
from answers import fallback,supported,checked_reply,GUIDANCE,queries_for
from desk import declined
from seminar import QUESTIONS

MAX_PERSONAS=5
DEFAULT_ROLES=[
    ('Practitioner','Explain implementation, constraints and lessons from real-world practice.'),
    ('Academic','Compare study designs, findings and the strength of the evidence.'),
    ('Skeptic','Challenge assumptions, look for counterexamples and identify missing evidence.'),
    ('Economist','Examine costs, incentives, trade-offs and who gains or loses.'),
    ('Historian','Trace changes over time and compare historical precedents.')]

def choices(topic,existing=()):
    pairs=list(existing)+topic_roles(topic)+policy_panel(topic)
    for pattern,name,focus in [
        (r'gunpowder|explosive|black powder','Chemical Explosives Researcher','Explain the scientific context and safety considerations.'),
        (r'gunpowder|firearms|black powder','Firearms & Historical Forensics Historian','Assess historical evidence, provenance and historical interpretations.'),
        (r'wetland|climate|ecolog|flood|environment|forest','Ecologist','Examine ecosystems, biodiversity and environmental impacts.'),
        (r'wetland|water|river|flood|coast','Hydrologist','Assess water flow, storage and flood risks.'),
        (r'war\b|battl|military|defen[cs]e|security','Military historian','Compare strategic decisions, logistics and historical records.'),
        (r'geopolitic|security|diploma|trade|singapore','Foreign policy analyst','Assess alliances, diplomacy and regional relationships.'),
        (r'econom|trade|market|business|inflation','Trade policy analyst','Examine policy choices and the evidence on trade flows.'),
        (r'health|disease|medic|hospital|vaccine','Public health researcher','Compare health outcomes, risks and access to care.'),
        (r'\bai\b|machine learning|artificial intelligence|software|comput','Computer scientist','Explain the technology, benchmarks and technical limitations.'),
        (r'film|actor|actress|cinema|sweeney|celebrity','Film critic','Consider performances, creative choices and critical reception.'),
        (r'education|school|student|teach','Educator','Compare teaching methods and learning outcomes.'),
        (r'energy|solar|electric|battery','Energy engineer','Assess efficiency, infrastructure and practical deployment.'),
        (r'law|legal|rights|privacy','Legal scholar','Distinguish legal precedent from competing policy interpretations.')]:
        if re.search(pattern,topic,re.I):pairs.append((name,focus))
    return list({name:focus for name,focus in pairs+DEFAULT_ROLES}.items())

def policy_panel(topic):
    if not (location_focus(topic) or re.search(r'\b(geopolitics|foreign policy|national security)\b',topic,re.I)):
        return []
    country=location_focus(topic)
    diplomacy=("Explore Singapore’s relations with major powers and its role in ASEAN."
               if country else "Examine diplomatic relationships, alliances and regional stability.")
    return [('Geopolitical Analyst',diplomacy),
            ('Cybersecurity & National Security Specialist','Assess risks to essential services and the measures that protect them.'),
            ('Economist / Trade Expert','Examine how trade, investment and supply chains affect businesses and households.'),
            ('Policy Researcher','Compare policy options, implementation costs and evidence of their effects.')]

_placeholder=re.compile(r'(?i)^(?:(?:short )?summary of )?(?:ai |wikipedia )?(?:editor|expert|writer|persona|interviewer|respondent|specialist|perspective|bot)(?:[\s#_-]*\d+)?$')

def specialists(topic,items,maximum=MAX_PERSONAS):
    """Normalize generated roles and infer missing titles from saved interviews."""
    candidates=choices(topic)+[('Evidence Reviewer','Check the sources and identify uncertainties.')]
    preferred=policy_panel(topic)
    if preferred:
        other=topic_roles(topic)
        candidates=preferred+[pair for pair in candidates if pair not in preferred+other]
    used=set()
    result=[]
    for item in items[:maximum]:
        raw=item.get('perspective') or ''
        raw=re.sub(r'^\s*(?:[-•*]|\d+[.)])\s*','',raw.replace('**','')).strip()
        parts=re.split(r'\s*(?::|[–—]|\s-\s)\s*',raw,maxsplit=1)
        title=parts[0].strip(' *#[]')
        title=re.sub(r'(?i)^(?:wikipedia )?(?:editor|expert|persona)\s*#?\d+\s*\((.+)\)$',r'\1',title)
        description=parts[1].strip() if len(parts)>1 else ''
        if _placeholder.fullmatch(title) and ':' in description:
            role,_,detail=description.partition(':')
            if 1<len(role.split())<=7:title,description=role.strip(),detail.strip()
        if title.casefold()=='basic fact writer':
            title,description='Background Researcher','Establish the key facts, definitions and timeline.'
        if not title or len(title)>72 or _placeholder.fullmatch(title) or title.casefold() in used:
            questions=' '.join(t.get('user_utterance','') for t in item.get('dlg_turns',[]))
            terms=content_terms(description+' '+questions)
            options=[(n,d) for n,d in candidates if n.casefold() not in used]
            def score(pair):
                n,d=pair
                fields={'Geopolitical Analyst':'diplomatic diplomacy relations ASEAN alliances geopolitical foreign',
                        'Cybersecurity & National Security Specialist':'cyber cyberattack cybersecurity security defence military',
                        'Economist / Trade Expert':'economic economics economy commerce trade export investment finance ports',
                        'Policy Researcher':'policy legislation regulation implementation'}
                return (len(terms & content_terms(fields.get(n,''))),
                        3*len(terms & content_terms(n))+len(terms & content_terms(d)))
            title,default=max(options,key=score)
            description=description or default
        description=description or dict(candidates).get(title,f'Explore the topic from the perspective of a {title.lower()}.')
        result.append((title,description))
        used.add(title.casefold())
    return result

def brainstorm(topic,model,maximum):
    preset=policy_panel(topic)
    if preset:return preset[:maximum]
    count=min(3,maximum)
    raw=model(f'Topic: {topic}\nChoose {count} different specialists to interview about this topic. '
              'Use short professional titles specific to the subject. Give each specialist a distinct question to explore. '
              'Return one line per specialist in the format Role title: One sentence describing the focus. '
              'No numbering, personal names, generic editors or introductory text.')[0]
    items=[dict(perspective=line) for line in raw.splitlines() if ':' in line and len(line)<400 and line.partition(':')[2].strip()]
    items.extend({} for _ in range(max(0,count-len(items))))
    return specialists(topic,items,count)

def topic_roles(topic):
    t=topic.casefold()
    if re.search(r'\bgender studies\b',t):
        return [(n,QUESTIONS[n]) for n in ('Gender Studies Expert','Feminist Sociologist','Cultural Anthropologist','Social Psychologist','Human Rights Researcher')]
    if re.search(r'\b(?:oocytes?|egg donors?|egg donation|human eggs?|reproductive rights)\b',t):
        return [(n,QUESTIONS[n]) for n in ('Gender Studies Expert','Reproductive Health Researcher','Bioethicist','Human Rights Researcher','Anti-trafficking Specialist')]
    if re.search(r'\b(security|defen[cs]e|naval|geopolitics|military)\b',t) and re.search(r'\b(trade|open|econom\w*|maritime|port|straits?|shipping)\b',t):
        title='Singaporean maritime economist and trade policy analyst' if location_focus(topic) else 'Economist and trade policy analyst'
        return [(title,'Assess trade flows, economic costs and incentives for businesses.'),
                ('Regional security and defense analyst','Examine diplomatic risks, resilience and unintended consequences.')]
    if re.search(r'\b(advertising|advertisements?|celebrity|posing|body image|marketing)\b',t):
        return [('Advertising and media analyst','Examine the commercial message, audience and creative decisions.'),
                ('Media ethicist','Explore consent, representation and the boundaries of criticism.')]
    return []

def roles(topic,experts):
    pairs=topic_roles(topic)
    if not pairs:
        pairs=[(a['role_name'],a['role_description']) for a in experts]
    pairs+=[('Research analyst','Explain the strongest available evidence and its limitations.'),
            ('Critical reviewer','Test the main assumption and present a competing interpretation.')]
    result=[]
    for name,focus in pairs:
        name=name.strip(' *[]')
        if not name or len(name)>90 or name.casefold() in {'moderator','guest','you','ai respondent'}:continue
        if name.casefold() in {n.casefold() for n,_ in result}:continue
        result.append((name,focus.replace(':',' —')[:250]))
        if len(result)==2:break
    return result

def roster(p):
    active=[(a['role_name'],a['role_description']) for a in p.get('state',{}).get('experts',[])]
    return (p.get('panel') or active or roles(p['topic'],[]))[:MAX_PERSONAS]

def parse_roles(text,defaults):
    names=[s.strip() for s in text.splitlines() if s.strip()]
    seen={'guest','moderator','user','you','ai respondent','ai · moderator'}
    if not 1<=len(names)<=MAX_PERSONAS:raise Stop('Choose one to five personas.')
    result=[]
    for name in names:
        if name.casefold() in seen or ':' in name or len(name)>90:
            raise Stop('Use different role titles of up to 90 characters. Moderator and You are reserved. Leave out colons.')
        seen.add(name.casefold())
        result.append((name,dict(defaults).get(name,QUESTIONS.get(name,'Apply your specialty and explain what the other speakers may have missed.')).replace(':',' —')))
    return result

def clean_reply(text,rows,known_titles=()):
    """Keep a copied excerpt once and never attribute a different speaker's source to it."""
    blocks=[]
    for block in re.split(r'\n\s*\n',text):
        block=block.strip()
        quote=re.match(r'^\[(\d+)\]\s*(.+?)\s+—\s+(.+)',block,re.S)
        if quote and 0<int(quote[1])<=len(rows):
            source=rows[int(quote[1])-1]
            if quote[2]==source['title'] and quote[3].startswith(source['text'][:850]):
                block=f'[{quote[1]}] '+source['text'][:850]
            elif quote[2]!=source['title'] and quote[2] in known_titles:
                continue
        if block and block not in blocks:blocks.append(block)
    return '\n\n'.join(blocks)

def run_panel(j,k,runner,rm,model,checkpoint,evidence,arg):
    p=j.p
    members=parse_roles(arg['roles'],choices(p['topic'],roster(p)))
    question=arg['question'].strip()
    p.setdefault('panel_start',len(p['turns']))
    if question:
        runner.step(user_utterance=question)
    p['panel']=members
    dm=runner.discourse_manager
    dm.experts.clear()
    dm.deserialize_experts([dict(topic=p['topic'],role_name=n,role_description=d) for n,d in members])
    dm.next_turn_moderator_override=False
    checkpoint()
    focus=question or next((t for r,t in reversed(p['turns']) if r in ('You','AI · Moderator')),p['topic'])
    history=p['turns']
    if any(not on_topic(p['topic'],a) for a in p['sources'].values()):
        # Do not carry unrelated legacy warm-up material into a new panel.
        start=p['panel_start']
        history=history[start:]
    context='\n'.join(f"{r}: {re.sub(r'\[\d+\]', '', t)[:450]}" for r,t in history[-5:])
    asked=question_terms(p['topic'],focus)
    queries=queries_for(p['topic'],focus,' '.join(keywords(p['topic'])[:4]))
    query=queries[0]
    if query and len(evidence())<j.c['limit']:
        rm(query,required_terms=asked)
        if len(queries)>1 and len(evidence())<j.c['limit'] and not any(
                evidence_hits(r['text'],asked) for r in evidence().values()):
            rm(queries[1],required_terms=asked)
    pool=list(evidence().values())
    if asked:
        relevant=[r for r in pool if evidence_hits(r.get('full_excerpt') or r['text'],asked)]
        if relevant:
            pool=relevant
        elif question:
            return 'No passage addressed this question. Ask about one detail or attach a relevant passage.'
        else:
            # A moderator can propose a tangent with no sources. Resume the last grounded discussion.
            focus=next((t for r,t in reversed(history) if r=='You'),p['topic'])
            asked=question_terms(p['topic'],focus)
            if not any(evidence_hits(r['text'],asked) for r in pool):
                focus=p['topic']
                asked=content_terms(focus)
            j.event('Moderator follow-up lacked evidence · returning to the previous topic')
    if not pool:raise Stop('No matching sources for the panel. Check search settings before continuing.')
    local=j.c['chat'] in LOCAL
    answers=[]

    def respond(index,prior):
        role,focus_area=members[index]
        angle=content_terms(role+' '+focus_area)
        for fields,terms in [
            ('economist|budget|trade|financ','cost budget funding expense trade price business economy investment'),
            ('security|defen[cs]e','defense defence security risk stability resilience'),
            ('hydrolog|ecolog','water flood flooding retention marsh habitat'),
            ('ethic','ethics consent privacy representation')]:
            if re.search(fields,role,re.I):angle.update(content_terms(terms))
        def rank(a):
            text=a.get('full_excerpt') or a['text']
            return len(evidence_hits(text,asked)),len(angle & content_terms(a['title']+' '+text))
        rows=[dict(r,text=passage(r.get('full_excerpt') or r['text'],asked,850))
              for r in sorted(pool,key=rank,reverse=True)[:j.c['k']]]
        rows=[r for r in rows if on_topic(p['topic'],r)]
        if not rows:return role,'',[]
        if local and rows:rows=rows[:1]
        refs='\n'.join(f"[{i}] {a['title']} — {a['text'][:850]}" for i,a in enumerate(rows,1))
        task=('Give your strongest explanation and an example.' if index==0 else
              'Examine a trade-off, objection or limitation from your specialty.' if index==1 else
              'Explain a distinct consequence for an affected group.' if index==2 else
              'Propose a way to distinguish competing explanations.')
        prompt=(f'You are the {role}. {focus_area} {task}\nTopic: {p["topic"]}\n'
                f'Conversation for context only:\n{context}\n{prior}\nQuestion: {focus}\nSources:\n{refs}\n'
                'Reply to the question in your own voice in 2–4 sentences. Build on or challenge an earlier point when available. '
                'Use only the numbered evidence above for factual claims. Start with the supporting source number such as [1]. '
                'If there is no support, ask a specific clarifying question. No role label or headings.')
        if local:
            prompt=(f'You are the {role}. {focus_area}\nTopic: {p["topic"]}\nQuestion: {focus}\n'
                    f'Earlier points: {prior[:350] or "Opening speaker"}\nEvidence: {refs}\n'
                    f'As the {role}, answer only the part within your expertise. Give one concrete finding and one limitation. '
                    'Write 2 sentences, beginning with [1]. Do not mention the source title or other roles. '
                    'If the evidence cannot answer your part, ask a precise question instead.')
        j.guard()
        reply=model('Roundtable')(prompt+' '+GUIDANCE)[0].strip()
        reply=re.sub(r'\[(\d+)\]',lambda m:m[0] if len(m[1])<5 and 1<=int(m[1])<=len(rows) else '',reply)
        passages=[dict(snippets=[r['text']]) for r in rows]
        reply=checked_reply(reply,passages,asked,focus)
        if declined(reply) or not re.search(r'\[\d+\]',reply) or (
                asked and not supported(reply,passages,asked)):
            excerpt=fallback(passages,asked,focus)
            if excerpt:reply=excerpt
            elif not reply.endswith('?'):reply=''
        return role,clean_reply(reply,rows,{a['title'] for a in pool}),rows

    def publish(result):
        role,reply,rows=result
        refs={int(i) for i in re.findall(r'\[(\d+)\]',reply)}
        normalized=lambda s:re.sub(r'\[\d+\]|\W+','',s.casefold())
        if not reply or declined(reply) or any(normalized(reply)==normalized(v) or (len(reply)>120 and SequenceMatcher(None,reply.split(),v.split(),autojunk=False).ratio()>.85) for _,v in answers):
            j.event(role+' · no distinct contribution')
            return
        if not refs and not reply.endswith('?'):
            j.event(role+' · skipped uncited reply')
            return
        info=[k.Information(url=a['url'],title=a['title'],description=a['kind'],snippets=[a['text'][:850]],
              meta=dict(question=focus,query=query)) for a in rows]
        turn=k.ConversationTurn(role=role,raw_utterance=reply,utterance_type='Potential Answer' if refs else 'Information Request',
            queries=[query],raw_retrieved_info=info,cited_info={i:info[i-1] for i in sorted(refs)},claim_to_make=focus)
        if refs:runner.knowledge_base.update_from_conv_turn(conv_turn=turn,allow_create_new_node=True)
        runner.conversation_history.append(turn)
        answers.append((role,re.sub(r'\[\d+\]','',reply)))
        checkpoint()

    if local:
        for i,(role,_) in enumerate(members):
            j.event(role+' · preparing reply')
            publish(respond(i,'\n'.join(f'{n}: {v}' for n,v in answers)))
    else:
        j.event('Panel responding · '+', '.join(n for n,_ in members))
        with ThreadPoolExecutor(max_workers=len(members)) as executor:
            pending=[executor.submit(respond,i,'') for i in range(len(members))]
            for future in as_completed(pending):publish(future.result())
    if not answers:raise Stop('No specialist returned a distinct cited reply or question. Try a narrower question or another model.')
    j.event('Moderator · comparing perspectives')
    exchange='\n'.join(f'{n}: {v}' for n,v in answers)
    follow=model('Questions')(f'You moderate this discussion about {p["topic"]}.\nQuestion: {focus}\n{exchange}\n'
        'Ask one short follow-up question comparing the speakers’ points or probing an unresolved assumption. '
        'Return only a question, without claims, speaker labels or citations.')[0].strip()
    follow=re.sub(r'\[\d+\]|^Moderator:\s*','',follow,flags=re.I)
    if len(answers)>=2 and len(content_terms(follow)-content_terms(focus))<2:
        follow=f'Where do the priorities of the {answers[0][0]} and the {answers[1][0]} conflict, and what evidence could settle that disagreement?'
    if '?' not in follow or declined(follow):
        follow='What evidence would help resolve the uncertainty raised by '+answers[0][0]+'?'
    runner.conversation_history.append(k.ConversationTurn(role='Moderator',raw_utterance=follow.split('?')[0]+'?',utterance_type='Information Request'))
    checkpoint()
    return f'Panel complete · {len(answers)} of {len(members)} specialists responded · moderator follow-up'
