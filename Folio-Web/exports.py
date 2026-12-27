import re,json,io,os
from html import escape
from pathlib import Path
from search import safe
from registry import Stop
FORMATS=['md','docx','pdf','html','txt','bib','ris','json']
_MATH=re.compile(
    r'\\+\[(.*?)\\+\]|\\+\((.*?)\\+\)|\$\$(.*?)\$\$|'
    r'(?<![\\$])\$(?!\s)([^\n$]+?)(?<!\s)\$(?!\d)',re.S)
_SCRIPTS={'_':'₀₁₂₃₄₅₆₇₈₉₊₋','^':'⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻'}
_SYMBOLS={'rightarrow':'→','to':'→','leftarrow':'←','rightleftharpoons':'⇌',
          'leftrightarrow':'↔','times':'×','cdot':'·','pm':'±','approx':'≈','degree':'°'}

def readable(text):
    """Render common model math as plain Unicode without changing stored text."""
    def script(m):
        return (m[2] or m[3]).translate(str.maketrans('0123456789+-',_SCRIPTS[m[1]]))
    def formula(m):
        body=next(g for g in m.groups() if g is not None).strip()
        if not body or (m[4] and not re.search(r'[\\_^=]',body)):
            return m[0]
        body=re.sub(r'\\+_','_',body)
        body=re.sub(r'\\+(?:text|mathrm|mathbf|mathit|operatorname)\s*\{([^{}]*)\}',r'\1',body)
        body=re.sub(r'\\+([a-zA-Z]+)',lambda s:_SYMBOLS.get(s[1],s[0]),body)
        body=re.sub(r'([_^])(?:\{([0-9+-]+)\}|([0-9]+|[+-]))',script,body)
        if '\\' in body:
            return m[0]  # Keep unsupported TeX intact for the editor.
        return '\n'+body+'\n' if m[1] is not None or m[3] is not None else body
    return _MATH.sub(formula,text)

def sections(text):
    parts=re.split(r'(?m)^(#{1,6} [^\n]+)',text)
    return ([('',parts[0])] if parts[0] else [])+list(zip(parts[1::2],parts[2::2]))
def ids(text):return list(dict.fromkeys(re.findall(r'\[(\d+)\]',text)))
def issues(p,text):
    alerts=[]
    for n in ids(text):
        a=p['sources'].get(n)
        if not a or a['excluded'] or not a['text']:alerts.append('Missing or excluded evidence ['+n+']')
        elif a['access']!='Abstract':alerts.append('Check limited excerpt ['+n+']')
    for h,b in sections(text):
        if b.strip() and not ids(b):alerts.append('No citations · '+(h or 'Opening'))
    if '[unverified' in text:alerts.append('Unmapped citations need review')
    if re.search('conflict|contradict|disagree|inconsistent',text,re.I):alerts.append('Possible disagreement · compare sources')
    return alerts
def reader(p,text):
    nav=[]
    blocks=[]
    for i,(h,b) in enumerate(sections(readable(text))):
        if h:
            label=escape(h.lstrip('# '))
            nav.append(f'<a href="#sec{i}">{label}</a>')
            level=min(5,h.count('#')+1)
            blocks.append(f'<h{level} id="sec{i}">{label}</h{level}>')
        def cite(m):
            n=m[1]
            a=p['sources'].get(n)
            if not a or a['excluded']:return f'<strong>[{n} unavailable]</strong>'
            link=f'<a target="_blank" rel="noopener noreferrer" href="{escape(a["url"])}">Original ↗</a>' if safe(a['url']) else ''
            return f'<details><summary>[{n}]</summary><aside><b>{escape(a["title"])}</b><br>{escape(readable(a["text"]))}<br>{link}</aside></details>'
        blocks.append('<div>'+re.sub(r'\[(\d+)\]',cite,escape(b)).replace('\n','<br>')+'</div>')
    toc='<nav><b>Table of contents</b>'+''.join(nav)+'</nav>' if nav else ''
    return """<!doctype html><meta charset=utf-8><style>
    :root{color-scheme:light dark;--ink:#182a31;--link:#08645a;--panel:#eff5f4}
    @media(prefers-color-scheme:dark){:root{--ink:#fff;--link:#8ee8cf;--panel:#203932}}
    body{color:var(--ink);font:16px/1.72 system-ui,sans-serif;margin:auto;max-width:1050px;display:flex;gap:24px;overflow-wrap:anywhere}
    main{flex:1;min-width:0;padding:0 12px 32px}
    h2,h3,h4{line-height:1.25;letter-spacing:-.025em;margin:1em 0 .55em}
    h2{font-size:1.75rem}h3{font-size:1.38rem}main>:first-child{margin-top:0}
    nav,aside{background:var(--panel);border-radius:10px;padding:16px;font-size:14px}
    nav{position:sticky;top:0;width:185px;align-self:flex-start;max-height:85vh;overflow:auto}
    nav a{display:block;margin-top:8px;text-decoration:none}
    a,summary{color:var(--link);cursor:pointer}a:hover,summary{text-decoration:underline}
    details,summary{display:inline}aside{border-left:3px solid var(--link)}
    @media(max-width:700px){body{display:block}nav{position:static;width:auto;max-height:135px;margin-bottom:20px}}
    :focus-visible{outline:3px solid var(--link)}</style>"""+toc+'<main>'+''.join(blocks)+'</main>'
def export(p,v,fmt):
    text=v['text']
    sources={i:p['sources'][i] for i in ids(text) if i in p['sources'] and not p['sources'][i]['excluded']}
    warnings=issues(p,text)
    refs=['['+i+'] '+' · '.join(filter(None,[a['authors'],a['title'],a['publication'],a['date'],a['doi'],a['url']])) for i,a in sources.items()]
    appendix='\n\n# References\n\n'+'\n\n'.join(refs)
    if p.get('style','Numbered')!='Numbered' or p.get('placement','In-text')!='In-text' or any(a['url'].startswith('folio:') for a in sources.values()):
        from study import formatted
        text,appendix=formatted(p,text)
    if p.get('placement')=='Bibliography only':
        warnings=[re.sub(r'\[(\d+)\]',lambda m:sources.get(m[1],{}).get('title') or 'missing source',w) for w in warnings]
    if warnings:appendix+='\n\n# Review notes\n\n'+'\n'.join(warnings)
    article='# '+p['title']+'\n\n'+text+appendix
    if fmt=='json':return json.dumps(dict(title=p['title'],version=v,sources=sources,review=warnings,log=p['events'],usage=p['usage']),ensure_ascii=False,indent=2).encode()
    if fmt=='html':return reader(p,article).encode()
    article=readable(article)
    if fmt=='txt':return re.sub('(?m)^#+ ','',article).encode()
    if fmt=='md':
        lines=[]
        for line in article.splitlines():
            pieces=re.split(r'(https?://\S+)',line)
            lines.append(''.join('<'+s+'>' if safe(s) else re.sub(r'([\\\x60*_{}<>!|()])',r'\\\1',s) for s in pieces))
        return '\n'.join(lines).encode()
    if fmt in ['bib','ris']:
        lines=[]
        for n,a in sources.items():
            if fmt=='bib':
                fields=dict(title=a['title'],author=a['authors'].replace(', ',' and '),year=a['date'][:4],journal=a['publication'],doi=a['doi'],url=a['url'])
                lines.append('@misc{folio'+n+',\n'+',\n'.join('  '+k+' = {'+re.sub(r'[{}\\]','',s)+'}' for k,s in fields.items() if s)+'\n}')
            else:
                fields=[('TY','GEN'),('ID',n),('TI',a['title']),('PY',a['date']),('JO',a['publication']),('DO',a['doi']),('UR',a['url'])]
                lines.append('\n'.join(k+'  - '+s for k,s in fields if s)+'\n'+''.join('AU  - '+s+'\n' for s in a['authors'].split(', ') if s)+'ER  - ')
        return '\n\n'.join(lines).encode()
    out=io.BytesIO()
    if fmt=='docx':
        from docx import Document
        from docx.oxml import OxmlElement
        from docx.oxml.ns import qn
        from docx.opc.constants import RELATIONSHIP_TYPE as RT
        doc=Document()
        for h,b in sections(article):
            if h:doc.add_heading(h.lstrip('# '),min(h.count('#'),8))
            for line in b.strip().split('\n'):
                par=doc.add_paragraph()
                for token in re.split(r'(https?://\S+|\[\d+\])',line):
                    url=sources.get(token[1:-1],{}).get('url','') if token.startswith('[') else token
                    run=par.add_run(token)
                    if safe(url):
                        link=OxmlElement('w:hyperlink')
                        link.set(qn('r:id'),par.part.relate_to(url,RT.HYPERLINK,is_external=True))
                        run.underline=True
                        link.append(run._r)
                        par._p.append(link)
        doc.save(out)
    elif fmt=='pdf':
        from reportlab.pdfbase.ttfonts import TTFont
        from reportlab.pdfbase import pdfmetrics
        from reportlab.platypus import SimpleDocTemplate,Paragraph
        from reportlab.lib.styles import ParagraphStyle
        font=next((f for f in [os.getenv('FOLIO_FONT',''),'C:/Windows/Fonts/arial.ttf','/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf','/System/Library/Fonts/Supplemental/Arial.ttf'] if Path(f).is_file()),None)
        if not font:raise Stop('Set FOLIO_FONT to a Unicode .ttf file or use Word.')
        pdfmetrics.registerFont(TTFont('Folio',font))
        flow=[]
        for line in article.splitlines():
            line=re.sub(r'(https?://\S+)',r'<link href="\1" color="teal">\1</link>',escape(line))
            flow.append(Paragraph(line.lstrip('# '),ParagraphStyle('Body',fontName='Folio',fontSize=15 if line.startswith('#') else 10,leading=17,spaceAfter=5)))
        SimpleDocTemplate(out).build(flow)
    return out.getvalue()