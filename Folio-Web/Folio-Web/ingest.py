"""Bounded extraction and Europe PMC search for the private source library."""
import hashlib, io, re, socket, subprocess, sys
from pathlib import Path
from urllib.parse import urlsplit,urljoin
from registry import Stop

def extract(data,ext):
    if len(data)>10*1024*1024:raise Stop('Choose a file under 10 MB.')
    if ext not in {'.pdf','.jpeg','.jpg','.webp','.png'}:raise Stop('Unsupported file type.')
    try:
        proc=subprocess.run([sys.executable,str(Path(__file__).resolve()),ext],input=data,
            stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=35)
        return proc.stdout.decode('utf8').strip()[:16000]
    except subprocess.TimeoutExpired:raise Stop('Extraction timed out. Try a smaller document or paste the text.')

def local_text(data,ext):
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
        for i in range(min(len(doc),35)):
            page=doc[i]
            text=page.get_textpage().get_text_bounded()
            if not text.strip() and i<3:
                text=ocr(page.render(scale=min(2,2000/max(page.get_size()))).to_pil())
            parts.append(text)
            page.close()
            if sum(map(len,parts))>16000:break
        return '\n'.join(parts)
    image=Image.open(io.BytesIO(data),formats=['JPEG','PNG','WEBP'])
    if image.width*image.height>20000000:raise ValueError()
    return ocr(ImageOps.exif_transpose(image))

def read_link(url):
    # Pin the TLS connection to a validated public address on every hop.
    import urllib3,ipaddress,certifi
    from search import safe
    from bs4 import BeautifulSoup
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
                    url=urljoin(url,r.headers['Location'])
                    continue
                if r.status!=200:raise Stop('This site declined the request. Upload a copy or paste a passage.')
                data=r.read(3_000_001,decode_content=False)
                if len(data)>3_000_000:raise Stop('Page too large. Upload the file instead.')
            finally:r.close()
        if data.startswith(b'%PDF'):return host,extract(data,'.pdf'),url
        soup=BeautifulSoup(data,'html.parser')
        for tag in soup.select('script,style,nav,footer,aside'):tag.decompose()
        return (soup.title.get_text(strip=True) if soup.title else host),(soup.article or soup.main or soup).get_text(' ',strip=True)[:16000],url
    raise Stop('Too many redirects.')

def papers(query,start,end,minimum):
    import requests
    from search import record
    if not query.strip() or start>end:raise Stop('Enter a query and check the year range.')
    q=f'({query}) AND PUB_YEAR:[{start} TO {end}]'
    if minimum:q+=f' AND CITED:[{minimum} TO 99999999]'
    response=requests.get('https://www.ebi.ac.uk/europepmc/webservices/rest/search',
        params=dict(query=q,format='json',resultType='core',pageSize=25),timeout=15)
    response.raise_for_status()
    results=[]
    for a in response.json()['resultList']['result']:
        count=a.get('citedByCount')
        if minimum and (count is None or int(count)<minimum):continue
        item=record(a.get('title'),f"https://europepmc.org/article/{a['source']}/{a['id']}",
            a.get('abstractText'),a.get('authorString'),a.get('firstPublicationDate') or a.get('pubYear'),
            a.get('journalTitle'),a.get('doi'),a.get('pmid'),'Paper','Abstract')
        results.append(dict(item,citations=count))
    return results

def advanced(st,desk):
    from datetime import date
    S=st.session_state
    with st.expander('Find papers · Advanced search'):
        st.caption('Europe PMC · Life sciences and biomedical research. Only your query and filters go to Europe PMC.')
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
        a,b,c=st.columns(3)
        start=a.number_input('From year',1500,2100,1500)
        end=b.number_input('Through year',1500,2100,date.today().year)
        minimum=c.number_input('Minimum citations',0,10000000,0)
        if st.button('Search papers',type='primary'):
            S.pop('paper_hits',None)
            try:S.paper_hits=papers(query,start,end,minimum)
            except Stop as e:st.warning(str(e))
            except Exception:st.warning('Europe PMC could not complete this query. Check the terms or try again later.')
        if S.get('paper_hits')==[]:st.info('No matches. Try a wider year range or fewer terms.')
        for i,a in enumerate(S.get('paper_hits',[])):
            st.text(a['title'])
            st.text(f"{a['date']} · {a['authors']} · Cited by {a['citations'] if a['citations'] is not None else 'unknown'}")
            st.text(a['text'][:450] or 'Metadata only')
            st.link_button('Read paper',a['url'])
            if st.button('Save paper',key='paper'+str(i)):
                desk.save_source(a,'Europe PMC')
                st.rerun()

def upload(st,desk):
    from search import record,safe
    S=st.session_state
    with st.expander('Add a PDF, photo, link or text'):
        st.caption('Save an excerpt to your account. Original files are not saved. The site operator can access saved text. Selected excerpts may reach your AI and embedding providers, and influence web queries.')
        file=st.file_uploader('PDF or photo · up to 10 MB',type=['pdf','png','jpg','jpeg','webp'])
        link=st.text_input('Public HTTPS link')
        st.caption('First 35 PDF pages or 16,000 characters. English OCR covers text in photos and the first three scanned pages. For visual details, add your own description.')
        if st.button('Read source'):
            S.import_title=S.import_body=S.import_url=''
            try:
                if file:
                    name=file.name
                    body=extract(file.getvalue(),Path(name).suffix.lower())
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
        body=st.text_area('Review extracted text or paste your own',key='import_body',max_chars=16000)
        if st.button('Save to source library'):
            if not title.strip() or not body.strip() or (url and not safe(url)) or (year and not re.fullmatch(r'\d{4}',year)):
                st.warning('Check the title, text, optional URL and four-digit year.')
            else:
                row=record(title,url,body,author,year,kind='Personal source',access='Excerpt')
                row['text']=body.strip()
                if not url:row['url']='folio:'+hashlib.sha256((title+body).encode()).hexdigest()
                if any(a['url']==row['url'] for a in desk.saved_sources()):st.warning('Already saved. Remove the old bookmark first to replace it.')
                else:
                    desk.save_source(row,'Added by you')
                    st.rerun()

if __name__=='__main__':
    if sys.platform.startswith('linux'):
        import resource
        resource.setrlimit(resource.RLIMIT_CPU,(20,20))
        resource.setrlimit(resource.RLIMIT_AS,(700*1024**2,700*1024**2))
    sys.stdout.buffer.write(local_text(sys.stdin.buffer.read(),sys.argv[1])[:16000].encode('utf8'))
