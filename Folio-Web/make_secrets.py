"""Run locally. Keep the generated file out of your repository."""
import json, os, re, secrets, tomllib
from pathlib import Path

def make_config(url, oauth, service):
    url=url.strip().rstrip('/')
    if not re.fullmatch(r'https://[a-z0-9-]+\.streamlit\.app',url):
        raise ValueError('Enter the full Streamlit site URL without a page name.')
    redirect=url+'/oauth2callback'
    web=oauth['web']
    if redirect not in web.get('redirect_uris',[]):
        raise ValueError('Add '+redirect+' to the Google web client and download its JSON again.')
    if service['type']!='service_account' or service['token_uri']!='https://oauth2.googleapis.com/token':
        raise ValueError('Choose the Google service account key file.')
    if web['project_id']!=service['project_id']:
        raise ValueError('Use the same Google project for both files.')
    auth=dict(redirect_uri=redirect,cookie_secret=secrets.token_urlsafe(48),
              client_id=web['client_id'],client_secret=web['client_secret'],
              server_metadata_url='https://accounts.google.com/.well-known/openid-configuration')
    fields='type project_id client_email private_key_id private_key token_uri'.split()
    lines=['[auth]']+[k+' = '+json.dumps(v) for k,v in auth.items()]
    lines+=['','[firestore_service]']+[k+' = '+json.dumps(service[k]) for k in fields]
    result='\n'.join(lines)+'\n'
    tomllib.loads(result)
    return result

def read_file(prompt):
    return json.loads(Path(input(prompt).strip().strip('"').strip("'")).read_text(encoding='utf-8-sig'))

if __name__=='__main__':
    url=input('Public Streamlit URL including https:// > ')
    config=make_config(url,read_file('Google web OAuth client JSON path > '),
                       read_file('Firestore service account JSON path > '))
    dest=Path.home()/('Folio-private-'+secrets.token_hex(5)+'.toml')
    with os.fdopen(os.open(dest,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600),'w',encoding='utf8') as f:
        f.write(config)
    print('Paste the contents into Streamlit Secrets only. Keep this file private:',dest)