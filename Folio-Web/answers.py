"""Question-specific evidence selection for STORM interviews."""
import hashlib
import json
import re
from types import SimpleNamespace

from desk import declined
from search import content_terms, focused_query, keywords, on_topic, passage, question_terms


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
    return bool(overlap and (not focus or overlap & focus))


def extract(rows,focus):
    choices=[]
    for i,row in enumerate(rows,1):
        for sentence in re.split(r'(?<=[.!?])\s+',row['snippets'][0]):
            hits=content_terms(sentence)&focus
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

    def ask(self,question,exclude=''):
        j=self.job
        topic=j.p['topic']
        focus=question_terms(topic,question)
        detail=focus-content_terms(topic)
        words=[w for w in keywords(question) if w not in keywords(self.subject) and content_terms(w)&focus]
        queries=[]
        pool={}
        def rank(row):
            return (len(focus & content_terms(row['snippets'][0])),
                    len(focus & content_terms(row['title'])))
        # Use narrow search phrases before broadening. Keep titles out of
        # the evidence check so a promising headline alone is insufficient.
        for terms in (words[:5],words[:2] if len(words)>2 else []):
            query=focused_query(topic,' '.join(dict.fromkeys([self.subject]+terms)))
            if not query or query in queries:continue
            queries.append(query)
            for row in self.search(query,exclude_urls=[exclude] if exclude else [],required_terms=detail):
                if not on_topic(topic,row):continue
                text=passage(' '.join(row['snippets']),focus)
                if text.strip():pool[row['url']]=dict(row,snippets=[text])
            if any(rank(r)[0] for r in pool.values()):break
        rows=sorted(pool.values(),key=rank,reverse=True)[:j.c['k']]
        if detail:rows=[r for r in rows if rank(r)[0]]
        if not rows:
            j.event('No matching passage for this question · skipped AI call')
            return '',queries,[]
        prompt='\n'.join(f"[{i}] {r['title']} — {r['snippets'][0]}" for i,r in enumerate(rows,1))
        key=hashlib.sha256(json.dumps([topic,question,sorted((r['url'],r['snippets']) for r in rows),
            j.c['model'],j.c['instructions']],ensure_ascii=False).encode()).hexdigest()
        attempts=j.p.setdefault('interview_misses',[])
        if key in attempts and j.c.get('reuse',True):
            j.event('Same evidence as an unsuccessful attempt · skipped AI call')
            return '',queries,rows
        if key in self.seen and j.c.get('reuse',True):return self.seen[key]
        raw=self.model(f"Topic: {topic}\nQuestion: {question}\nEvidence:\n{prompt}\n"
            "Answer the question directly in 2–4 sentences. Start each factual point with its source number, "
            "for example [1]. Use only the excerpts. If support is partial, explain the supported part first "
            "and identify the specific missing detail. If nothing answers the question, reply NO_EVIDENCE.")[0]
        reply=self.clean(raw,len(rows))
        if not supported(reply,rows,focus):
            # Do not persist unsupported model text as a reusable response.
            cached=j.p.get('_answers',{})
            for entry in list(cached):
                if cached[entry][1]==[raw]:cached.pop(entry)
            reply=extract(rows,focus)
            if not reply:
                attempts.append(key)
                del attempts[:-64]
            j.event('Used a matching source excerpt' if reply else 'No supported reply · skipped duplicate retry')
        self.seen[key]=(reply,queries,rows)
        return self.seen[key]

    def forward(self,topic,question,ground_truth_url):
        reply,queries,rows=self.ask(question,ground_truth_url)
        return SimpleNamespace(queries=queries,searched_results=[self.info(**r) for r in rows],
                               answer=reply or 'No usable sources came back for this question.')
