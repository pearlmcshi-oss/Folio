"""Bounded extraction and Europe PMC search for the private source library."""
import hashlib, io, re, socket, subprocess, sys
from pathlib import Path
from datetime import date
from urllib.parse import urlsplit,urljoin
from registry import Stop

def extract(data,ext,whole=False):
    if len(data)>10*1024*1024:raise Stop('Choose a file under 10 MB.')
    if ext not in {'.pdf','.jpeg','.jpg','.webp','.png'}:raise Stop('Unsupported file type.')
    try:
        proc=subprocess.run([sys.executable,str(Path(__file__).resolve()),ext,str(int(whole))],input=data,
            stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=35)
        if whole and proc.returncode:raise Stop('Could not read every page. Try a searchable PDF under 500,000 characters or paste the complete text.')
        return proc.stdout.decode('utf8').strip()
    except subprocess.TimeoutExpired:raise Stop('Extraction timed out. Try a smaller document or paste the text.')

def local_text(data,ext,whole=False):
    from PIL import Image,ImageOps
    def ocr(image):
        import shutil
        if not shutil.which('tesseract'):return ''
        buf=io.BytesIO()
        image.thumbnail((2200,2200))
        image.save(buf,'PNG')
        return subprocess.run(['tesseract','stdin','stdout','-l','eng'],input=buf.getvalue(),
                              stdout=subprocess.PIPE,timeout=12).stdout.decode('utf8','replace')
    if ext=='.pdf':
        import pypdfium2 as pdf
        doc=pdf.PdfDocument(data)
        parts=[]
        for i in range(len(doc) if whole else min(len(doc),35)):
            page=doc[i]
            text=page.get_textpage().get_text_bounded()
            if not text.strip() and (whole or i<3):
                text=ocr(page.render(scale=min(2,2000/max(page.get_size()))).to_pil())
            if whole and not text.strip():raise ValueError('Unreadable page')
            parts.append(text)
            page.close()
            if sum(map(len,parts))>(LIMIT if whole else 16000):break
        return '\n'.join(parts)
    image=Image.open(io.BytesIO(data),formats=['JPEG','PNG','WEBP'])
    if image.width*image.height>20000000:raise ValueError()
    return ocr(ImageOps.exif_transpose(image))

def public_bytes(url,redirects=True):
    # Pin the TLS connection to a validated public address on every hop.
    import urllib3,ipaddress,certifi
    from search import safe
    for _ in range(4):
        u=urlsplit(url)
        if not safe(url) or u.scheme!='https' or u.port not in (443,None):raise Stop('Use a public HTTPS link.')
        host=u.hostname.encode('idna').decode()
        ip=ipaddress.ip_address(socket.getaddrinfo(host,443,type=socket.SOCK_STREAM)[0][4][0])
        if not ip.is_global or ip.is_multicast or ip.is_reserved:raise Stop('Only public addresses are allowed.')
        with urllib3.HTTPSConnectionPool(str(ip),443,server_hostname=host,assert_hostname=host,
             cert_reqs='CERT_REQUIRED',ca_certs=certifi.where(),timeout=8) as pool:
            r=pool.urlopen('GET',(u.path or '/')+('?'+u.query if u.query else ''),
                headers={'Host':host,'Accept-Encoding':'identity'},redirect=False,retries=False,preload_content=False)
            try:
                if r.status in (301,302,303,307,308):
                    if not redirects:raise Stop('Use the final HTTPS catalogue origin.')
                    url=urljoin(url,r.headers['Location'])
                    continue
                if r.status!=200:raise Stop('This site declined the request. Upload a copy or paste a passage.')
                data=r.read(3_000_001,decode_content=False)
                if len(data)>3_000_000:raise Stop('Page too large. Upload the file instead.')
            finally:r.close()
        return data,host,url
    raise Stop('Too many redirects.')

def read_link(url):
    from bs4 import BeautifulSoup
    data,host,url=public_bytes(url)
    if data.startswith(b'%PDF'):return host,extract(data,'.pdf'),url
    soup=BeautifulSoup(data,'html.parser')
    for tag in soup.select('script,style,nav,footer,aside'):tag.decompose()
    return (soup.title.get_text(strip=True) if soup.title else host),(soup.article or soup.main or soup).get_text(' ',strip=True)[:16000],url

REST='https://www.ebi.ac.uk/europepmc/webservices/rest/'
LIMIT=500000

def papers(query,start,end,minimum,sort='Relevance',source='Europe PMC',key='',origin=''):
    import requests
    from search import record,paper_url,fetch,clean
    if not query.strip() or start>end:raise Stop('Enter a query and check the year range.')
    results=[]
    if source=='Europe PMC':
        q=f'({query}) AND PUB_YEAR:[{start} TO {end}]'
        if minimum:q+=f' AND CITED:[{minimum} TO 99999999]'
        params=dict(query=q,format='json',resultType='core',pageSize=25)
        if sort!='Relevance':params['sort']='CITED desc' if sort=='Most cited' else 'FIRST_PDATE_D desc'
        response=requests.get(REST+'search',params=params,timeout=15)
        response.raise_for_status()
        for a in response.json()['resultList']['result']:
            url=paper_url(a)
            if not url:continue
            item=record(a.get('title'),url,a.get('abstractText'),a.get('authorString'),a.get('firstPublicationDate') or a.get('pubYear'),
                a.get('journalTitle'),a.get('doi'),a.get('pmid'),'Paper','Abstract')
            results.append(dict(item,text=clean(a.get('abstractText')),citations=a.get('citedByCount'),pmcid=a.get('pmcid')))
    else:
        def call(url,params=None,html=False):
            if html:return public_bytes(url,redirects=False)[0].decode('utf8','replace')
            response=requests.get(url,params=params,timeout=15,allow_redirects=False)
            response.raise_for_status()
            return response.json()
        results=fetch(source,query,dict(k=6 if source=='Z-Library' else 25,zlibrary=origin,years=(start,end),
            sort=None if sort=='Relevance' else sort),key,call)
    def keep(a):
        year=a['date'][:4]
        if year.isdigit() and not start<=int(year)<=end:return False
        if not year.isdigit() and (start>1500 or end<date.today().year):return False
        return paper_url(a) and int(a.get('citations') or 0)>=minimum
    results=list({a['url']:a for a in results if keep(a)}.values())
    if sort=='Newest first':results.sort(key=lambda a:a['date'],reverse=True)
    if sort=='Most cited':results.sort(key=lambda a:int(a['citations']) if a.get('citations') is not None else -1,reverse=True)
    return results

def full_text(pmc):
    import requests
    from lxml import etree
    if not re.fullmatch(r'PMC\d+',pmc or ''):raise Stop('No public full text identifier.')
    root='https://pmc-oa-opendata.s3.amazonaws.com/'
    def latest():
        listing=requests.get(root,params={'list-type':'2','prefix':pmc+'.','delimiter':'/'},timeout=10,allow_redirects=False)
        listing.raise_for_status()
        tree=etree.fromstring(listing.content,etree.XMLParser(resolve_entities=False,no_network=True))
        versions=[int(node.text.split('.')[1].rstrip('/')) for node in tree.findall('.//{*}CommonPrefixes/{*}Prefix')
                  if re.fullmatch(pmc+r'\.\d+/',node.text or '')]
        if versions:
            name=f'{pmc}.{max(versions)}'
            return root+name+'/'+name+'.xml'
    try:
        url=latest()
        if url:return article_text(url)
    except (requests.RequestException,etree.XMLSyntaxError,Stop):pass
    return article_text(REST+pmc+'/fullTextXML')

def article_text(url):
    import requests
    from lxml import etree
    with requests.get(url,timeout=12,stream=True,allow_redirects=False) as response:
        if response.status_code!=200:raise Stop('Full text unavailable. Upload an authorised PDF or paste the paper instead.')
        buf=bytearray()
        for chunk in response.iter_content(65536):
            buf.extend(chunk)
            if len(buf)>8000000:raise Stop('Paper too large. Choose a passage instead.')
    article=etree.fromstring(bytes(buf),etree.XMLParser(resolve_entities=False,no_network=True))
    if article.tag!='article' or article.find('body') is None:
        raise Stop('No article body available. Choose an excerpt instead.')
    # Keep the reader-facing front matter, body and end matter, excluding indexing fields.
    front=article.find('front')
    if front is not None:
        for node in front.xpath('./article-meta/title-group | ./article-meta/contrib-group | ./article-meta/abstract'):
            front.addprevious(node)
        article.remove(front)
    for node in article.iter('p','title','article-title','ref','tr','list-item','contrib-group'):
        node.tail='\n'+(node.tail or '')
    body='\n'.join(' '.join(line.split()) for line in ' '.join(article.itertext()).splitlines() if line.strip())
    if len(body)>LIMIT:raise Stop('Full text exceeds 500,000 characters. Choose a passage instead.')
    return body

def save_text(st,desk,item,text,mode,source):
    if not text.strip() or len(text)>LIMIT:
        st.warning('Choose between 1 and 500,000 characters.')
        return
    try:
        desk.save_source(dict(item,library_mode=mode,text=text.strip()),source)
    except Stop as e:
        st.warning(str(e))
        return
    st.success(mode+' saved to your library.')

def advanced(st,desk):
    from urllib.parse import urlencode
    from registry import scope
    S=st.session_state
    with st.expander('Find papers · Advanced search'):
        source=st.selectbox('Search in',['Europe PMC','JSTOR','Google Scholar','Z-Library'])
        key=origin=''
        if source=='Europe PMC':
            st.caption('Life sciences and biomedical research · Search terms and filters go to Europe PMC.')
            fields={'All fields':'','Title':'TITLE','Abstract':'ABSTRACT','Author':'AUTH','Affiliation':'AFF','Journal':'JOURNAL','DOI':'DOI','PMID':'EXT_ID'}
            a,b,c=st.columns([2,3,1])
            field=a.selectbox('Field',list(fields))
            term=b.text_input('Search term')
            op=c.selectbox('Join',['AND','OR','NOT'])
            if st.button('Add term') and term.strip():
                part='"'+term.replace('"','').strip()+'"'
                if fields[field]:part=fields[field]+':'+part
                if field=='PMID':part='('+part+' AND SRC:MED)'
                old=S.get('paper_query','').strip()
                S.paper_query=f'({old}) {op} {part}' if old else part
            query=st.text_area('Query box',key='paper_query',placeholder='TITLE:"wetlands" AND restoration')
        else:
            query=st.text_input('Keywords or paper title',key='catalog_query')
            if source=='JSTOR':
                st.caption('JSTOR records indexed by Crossref under 10.2307. Some records only have metadata. Access depends on the publisher.')
                if query:st.link_button('Search all of JSTOR','https://www.jstor.org/action/doBasicSearch?'+urlencode({'Query':query}))
            elif source=='Google Scholar':
                st.caption('Use a [SerpApi key](https://serpapi.com/google-scholar-api) for results here. Each search uses your quota. Sorting and citation filters apply to up to 20 returned matches.')
                key=st.text_input('SerpApi key',type='password',key='cfg_secret'+scope('Google Scholar')).strip()
                if query:st.link_button('Search Google Scholar without a key','https://scholar.google.com/scholar?'+urlencode({'q':query}))
            else:
                origin=st.text_input('Z-Library public catalog URL',key='cfg_zlibrary')
                st.caption('Only use a trusted HTTPS catalogue. Searches send keywords to that site. Up to six public descriptions, without citation counts, logins or book downloads.')
        a,b,c=st.columns(3)
        start=a.number_input('From year',1500,2100,1500)
        end=b.number_input('Through year',1500,2100,date.today().year)
        minimum=c.number_input('Minimum citations',0,10000000,0) if source!='Z-Library' else 0
        sort=st.selectbox('Sort by',['Relevance','Newest first']+([] if source=='Z-Library' else ['Most cited']))
        criteria=(source,query,start,end,minimum,sort,origin)
        if S.get('paper_criteria')!=criteria:S.pop('paper_hits',None)
        if st.button('Search papers',type='primary'):
            S.pop('paper_hits',None)
            S.pop('open_paper',None)
            S.paper_criteria=criteria
            try:S.paper_hits=papers(query,start,end,minimum,sort,source,key,origin)
            except Stop as e:st.warning(str(e))
            except Exception:st.warning(source+' could not complete this query. Check your search settings or try again later.')
        if S.get('paper_hits')==[]:st.info('No matches. Try a wider year range or fewer terms.')
        for i,a in enumerate(S.get('paper_hits',[])):
            st.divider()
            st.text(a['title'])
            st.text(' · '.join(filter(None,[a['date'],a['authors'],'Cited by '+str(a['citations']) if a.get('citations') is not None else ''])))
            st.text(a['text'][:450] or 'Metadata only')
            left,right=st.columns(2)
            left.link_button('Read paper' if source!='Z-Library' else 'View book',a['url'])
            if a.get('pmid') and str(a['pmid']).isdigit() and 'pubmed.ncbi.nlm.nih.gov' not in a['url']:
                left.link_button('PubMed record',f"https://pubmed.ncbi.nlm.nih.gov/{a['pmid']}/")
            if right.button('Save options',key='options'+str(i)):S.open_paper=i
            if S.get('open_paper')!=i:continue
            uid=hashlib.sha256(a['url'].encode()).hexdigest()
            if st.button('Save bookmark',key='bookmark'+uid):
                desk.save_source(a,source)
                st.success('Bookmarked.')
            if a.get('pmcid') and not a.get('full'):
                st.caption('Loads open-access text by article ID from PMC Open Data or Europe PMC.')
                if st.button('Load full text',key='load'+uid):
                    try:a['full']=full_text(a['pmcid'])
                    except Stop as e:st.warning(str(e))
                    except Exception:st.warning('Full text could not be retrieved. Try uploading a PDF.')
            if not a.get('full'):
                pdf=st.file_uploader('Or add your own PDF of this paper · up to 10 MB',type=['pdf'],key='pdf'+uid)
                if pdf and st.button('Read complete PDF',key='read'+uid):
                    try:a['full']=extract(pdf.getvalue(),'.pdf',True)
                    except Stop as e:st.warning(str(e))
            if a.get('full'):
                st.caption('Check the extracted text before saving. Images and supplementary files are excluded.')
                if st.button('Save entire paper',key='full'+uid):save_text(st,desk,a,a['full'],'Full text',source)
            elif not a.get('pmcid'):
                st.caption('No automatic full text here. Add an authorised PDF or paste the text in the uploader above.')
            excerpt=a['text']
            part=0
            if a.get('full'):
                paragraphs=a['full'].splitlines()
                part=st.selectbox('Choose a passage',range(len(paragraphs)),
                    format_func=lambda i:f'{i+1} · {paragraphs[i][:110]}',key='paragraph'+uid)
                excerpt=paragraphs[part]
            st.caption('Keep the passage you want below or paste one from the original. Your saved text is visible to the site operator.')
            passage=st.text_area('Your excerpt',value=excerpt,height=240,key='passage'+uid+str(bool(a.get('full')))+str(part))
            if st.button('Save excerpt',key='excerpt'+uid):save_text(st,desk,a,passage,'Excerpt',source)

def source_label(row):
    label=row['title']
    if row.get('library_mode')=='Full text':return label+' · Full text'
    if row.get('library_mode')=='Excerpt':return label+' · '+row['text'][:65]
    return label

def upload(st,desk):
    from search import record,safe
    S=st.session_state
    with st.expander('Add a PDF, photo, link or text'):
        st.caption('Save text to your account. Original files are not saved. The site operator can access saved text. Selected excerpts may reach your AI and embedding providers, and influence web queries.')
        file=st.file_uploader('PDF or photo · up to 10 MB',type=['pdf','png','jpg','jpeg','webp'])
        link=st.text_input('Public HTTPS link')
        whole=st.checkbox('Save entire paper as text',help='Choose this before reading a PDF, or paste the entire paper. Up to 500,000 characters.')
        if whole:
            st.caption('Upload a searchable PDF or paste full text. Figures and layout are excluded. Check the extracted text before saving.')
        else:st.caption('First 35 PDF pages or 16,000 characters. English OCR covers text in photos and the first three scanned pages. For visual details, add your own description.')
        if S.get('last_whole',False)!=whole:
            S.import_body=''
        S.last_whole=whole
        if st.button('Read source'):
            S.import_title=S.import_body=S.import_url=''
            try:
                if whole and (not file or not file.name.lower().endswith('.pdf')):raise Stop('Upload a PDF or paste the full text.')
                if file:
                    name=file.name
                    body=extract(file.getvalue(),Path(name).suffix.lower(),whole)
                    url=''
                elif link:name,body,url=read_link(link.strip())
                else:raise Stop('Choose a file or enter a link.')
                S.import_title,S.import_body,S.import_url=name[:300],body,url
                if not body:st.warning('No readable text. Paste the text or describe the image below.')
            except Stop as e:st.warning(str(e))
            except Exception:st.warning('Could not read this source. Check the file or paste text below.')
        title=st.text_input('Source title',key='import_title',max_chars=300)
        url=st.text_input('Original URL if available',key='import_url')
        author=st.text_input('Authors or organisation',help='Separate multiple authors with semicolons.')
        year=st.text_input('Publication year',max_chars=4)
        body=st.text_area('Review extracted text or paste your own',key='import_body',max_chars=LIMIT if whole else 16000)
        if st.button('Save to source library'):
            if not title.strip() or not body.strip() or (url and not safe(url)) or (year and not re.fullmatch(r'\d{4}',year)):
                st.warning('Check the title, text, optional URL and four-digit year.')
            else:
                row=record(title,url,body,author,year,kind='Personal source',access='Excerpt')
                row['text']=body.strip()
                if not url:row['url']='folio:'+hashlib.sha256((title+body).encode()).hexdigest()
                save_text(st,desk,row,body,'Full text' if whole else 'Excerpt','Added by you')

if __name__=='__main__':
    if sys.platform.startswith('linux'):
        import resource
        resource.setrlimit(resource.RLIMIT_CPU,(20,20))
        resource.setrlimit(resource.RLIMIT_AS,(700*1024**2,700*1024**2))
    whole=sys.argv[2:]==['1']
    text=local_text(sys.stdin.buffer.read(),sys.argv[1],whole)
    if whole and len(text)>LIMIT:sys.exit(2)
    sys.stdout.buffer.write((text if whole else text[:16000]).encode('utf8'))
