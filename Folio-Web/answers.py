"""Question-specific evidence selection for STORM interviews."""
import hashlib
import json
import re
from types import SimpleNamespace

from desk import declined
from search import egg_market,egg_queries,evidence_hits, content_terms, focused_query, keywords, location_focus, on_topic, passage, question_terms


GUIDANCE=(
    'Lead with a concrete finding from a numbered passage. Answer the supported part even if the '
    'question asks for more examples than are available. If a ranking or citation count is missing, '
    'give unranked examples and say what comparison is missing. Do not infer authorship from a '
    "publisher, guess numbers, or treat one example as a general trend. Distinguish a person's own remarks from a reporter's interpretation. "
    "For interviews, attribute remarks to the speaker and outlet when identified. Do not treat a role "
    "or a promotional description as a personal statement. Avoid recapping what each passage lacks. "
    "Separate documented events from allegations and general concerns. Payment or recruitment alone "
    "does not establish coercion, trafficking or illegality. Never output placeholder codes."
)

_RANK=re.compile(r'\b(?:top\s*\d*|most (?:often |frequently )?(?:cited|common|important|significant)|best[- ]known)\b',re.I)


def queries_for(topic,question,subject,previous=()):
    """Use subject terms first, then a complementary search for compound questions."""
    if egg_market(topic):
        used={q.casefold() for q in previous if isinstance(q,str)}
        return sorted(egg_queries(question),key=lambda q:q.casefold() in used)[:2]
    location=location_focus(topic)
    anchor=location or subject
    focus=question_terms(topic,question)
    plain=re.sub(r'\btrade[- ]offs?\b','tradeoff',question,flags=re.I)
    words=[w for w in keywords(plain) if w not in keywords(anchor) and content_terms(w)&focus]
    context=[w for w in keywords(topic) if w in ('security','trade','maritime','defence','defense')]
    if location:words=[w for w in words if w not in ('sg','singapore','singaporean')]
    main=[w for w in words if w not in ('official','scholarly','authors','institutions','or','off','offs')]
    first=main[:4] or words[:3]
    alt=main[4:7] or main[:2]
    if 'framework' in focus:alt=['policy','strategy','ministry']
    elif 'tradeoff' in focus:alt=['risks','resilience','balance']
    elif 'threat' in focus:alt=['risks','assessment','incidents']
    elif 'vulnerability' in focus or 'vulnerabilitie' in focus:alt=['risks','resilience']
    def build(terms):
        return focused_query(topic,' '.join(dict.fromkeys([anchor]+context[:2]+terms)))
    candidates=[build(first),build(alt if alt!=first else [])]
    if re.search(r'\b(?:interviews?|statements?|remarks?|said|told|discussing|quoted)\b',question,re.I):
        phrases=re.findall(r'["“]([^"”]{3,60})["”]',question)
        # Prefer intact search phrases over disjoint words from a long prompt.
        paired=re.findall(r'\b(?:body image|public image|social media|mental health)\b',question.lower())
        subjects=paired+phrases
        if not subjects:subjects=[' '.join(first[:3])]
        candidates=([build(['interview',s]) for s in subjects]
                    +[build(['interview']+first[:2])]
                    +[build([s,'profile']) for s in subjects]+candidates)
    if previous:
        candidates.extend([build(main[-2:]+['analysis']),build(main[:2]+['report'])])
    used={q.casefold() for q in previous if isinstance(q,str)}
    return sorted(dict.fromkeys(candidates),key=lambda q:q.casefold() in used)[:2]


def partial_reply(reply,rows,focus):
    """Keep individually supported points if a response ends with a refusal."""
    if not declined(reply):return reply
    parts=re.split(r'(?<=[.!?])\s+|\n+',reply)
    return ' '.join(part for part in parts if supported(part,rows,focus))


def fallback(rows,focus,question):
    excerpt=extract(rows,focus)
    if not excerpt:return ''
    if _RANK.search(question):
        excerpt+='\nThis passage gives an example without establishing a ranking.'
    return excerpt


def checked_reply(reply,rows,focus,question):
    reply=partial_reply(reply,rows,focus)
    if _RANK.search(question) and _RANK.search(reply):
        # A list of examples is not a ranking. Check the cited passages only.
        cited=' '.join(' '.join(rows[n-1]['snippets']) for n in citations(reply) if 1<=n<=len(rows))
        if not _RANK.search(cited):return ''
    return reply


def saved_preview(topic,turn,hits):
    """Display existing evidence without running a job or changing a saved project."""
    question=turn['user_utterance']
    focus=question_terms(topic,question)
    if location_focus(topic):focus=focus-{'sg','singapore','singaporean'}
    if not focus:return ''
    rows=[dict(snippets=[r['text']]) for _,r in hits]
    text=fallback(rows,focus,question)
    return re.sub(r'\[(\d+)\]',lambda m:f'[{hits[int(m[1])-1][0]}]',text)


def citations(text):
    return {int(n) for n in re.findall(r'\[(\d{1,4})\]',text)}


def supported(reply,rows,focus):
    refs=citations(reply)
    if not refs or declined(reply) or not all(1<=n<=len(rows) for n in refs):return False
    cited=' '.join(' '.join(rows[n-1]['snippets']) for n in refs)
    terms=content_terms(re.sub(r'\[\d+\]','',reply))
    overlap=terms & content_terms(cited)
    # Reject topic drift and citations to the wrong passage. This is a
    # lexical check, not verification of every individual claim.
    if not focus:return bool(overlap)
    hits=evidence_hits(cited,focus)
    if hits & overlap:return True
    # A paraphrase can change grammatical form while referring to the same finding.
    return any(hits & forms and terms & forms for forms in
               ({'confident','confidence'},{'posing','pose','posed'}))


def extract(rows,focus):
    choices=[]
    for i,row in enumerate(rows,1):
        for sentence in re.split(r'(?<=[.!?])\s+',row['snippets'][0]):
            hits=evidence_hits(sentence,focus)
            if not hits or not 35<=len(sentence)<=360 or sentence[-1] not in '.!?':continue
            if declined(sentence) or citations(sentence) or sentence.endswith('?'):continue
            choices.append((len(hits),-i,sentence))
    if choices:
        _,index,sentence=max(choices)
        return f'Source excerpt only [{-index}] {sentence}'
    return ''


class Interviews:
    def __init__(self,job,search,model,clean,subject,info):
        self.job=job
        self.search=search
        self.model=model
        self.clean=clean
        self.subject=subject
        self.info=info
        self.seen={}

    def ask(self,question,exclude='',perspective='',previous=()):
        j=self.job
        topic=j.p['topic']
        focus=question_terms(topic,question)
        detail=focus-content_terms(topic)
        if location_focus(topic):
            detail-= {'sg','singapore','singaporean'}
        if detail:focus=detail
        queries=[]
        pool={}
        def rank(row):
            return (len(evidence_hits(row['snippets'][0],focus)),
                    len(focus & content_terms(row['title'])))
        # Use narrow search phrases before broadening. Keep titles out of
        # the evidence check so a promising headline alone is insufficient.
        multiple=bool(_RANK.search(question) or re.search(r'\b(?:and|compare|trade-offs?|categories|examples|interviews)\b',question,re.I))
        for query in queries_for(topic,question,self.subject,previous):
            if not query or query in queries:continue
            queries.append(query)
            for row in self.search(query,exclude_urls=[exclude] if exclude else [],required_terms=focus):
                if not on_topic(topic,row):continue
                text=passage(' '.join(row['snippets']),focus)
                candidate=dict(row,snippets=[text])
                if not on_topic(topic,candidate):continue
                if text.strip() and (row['url'] not in pool or rank(candidate)>rank(pool[row['url']])):
                    pool[row['url']]=candidate
            matches=sum(bool(rank(r)[0]) for r in pool.values())
            if matches>=min(j.c['k'],2 if multiple else 1):break
        rows=sorted(pool.values(),key=rank,reverse=True)[:j.c['k']]
        if focus:rows=[r for r in rows if rank(r)[0]]
        if not rows:
            j.event('No matching passage for this question · skipped AI call')
            return '',queries,[]
        prompt='\n'.join(f"[{i}] {r['title']} — {r['snippets'][0]}" for i,r in enumerate(rows,1))
        key=hashlib.sha256(json.dumps([GUIDANCE,topic,question,sorted((r['url'],r['snippets']) for r in rows),
            j.c['model'],j.c['instructions']],ensure_ascii=False).encode()).hexdigest()
        attempts=j.p.setdefault('interview_misses',[])
        if key in attempts and j.c.get('reuse',True):
            j.event('Same evidence as an unsuccessful attempt · skipped AI call')
            return '',queries,rows
        if (key,perspective) in self.seen and j.c.get('reuse',True):return self.seen[key,perspective]
        angle=f"Specialist perspective: {perspective}\nExplain the finding through this lens without introducing yourself.\n" if perspective else ''
        raw=self.model(f"Topic: {topic}\n{angle}Question: {question}\nEvidence:\n{prompt}\n"
            "Answer the question directly in 2–4 sentences. Start each factual point with its source number, "
            "for example [1]. Use only the excerpts. "+GUIDANCE)[0]
        reply=checked_reply(self.clean(raw,len(rows)),rows,focus,question)
        if not supported(reply,rows,focus):
            # Do not persist unsupported model text as a reusable response.
            cached=j.p.get('_answers',{})
            for entry in list(cached):
                if cached[entry][1]==[raw]:cached.pop(entry)
            reply=fallback(rows,focus,question)
            if not reply:
                attempts.append(key)
                del attempts[:-64]
            j.event('Used a matching source excerpt' if reply else 'No supported reply · skipped duplicate retry')
        self.seen[key,perspective]=(reply,queries,rows)
        return self.seen[key,perspective]

    def forward(self,topic,question,ground_truth_url,perspective=''):
        reply,queries,rows=self.ask(question,ground_truth_url,perspective)
        return SimpleNamespace(queries=queries,searched_results=[self.info(**r) for r in rows],
                               answer=reply or 'No usable sources came back for this question.')
