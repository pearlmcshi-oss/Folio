"""Local, self-contained artwork and layout for the Folio web app."""
from base64 import b64encode
from math import sin
from functools import lru_cache
import streamlit as st

QUESTIONS=[
    'How do coastal wetlands protect cities from flooding?',
    'What changed the economics of solar power?',
    'How does bilingual reading shape vocabulary?',
]
LOGO="""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 40 40" width="38" height="38" aria-hidden="true"><rect width="40" height="40" rx="12" fill="#11685c"/><path d="M8 12q6 0 11 5v14q-5-5-11-5zM32 12q-6 0-11 5v14q5-5 11-5z" fill="#f6ffed"/><path d="M17 13Q16 6 25 6Q25 13 17 13" fill="#a9ddab"/></svg>"""
def back_to_top():
    # Static script only. Older local Streamlit releases render HTML inside an iframe.
    import inspect
    script='''<script>
    (() => {
      const doc = window.parent.document;
      const main = doc.querySelector('[data-testid="stMain"], .stMain');
      if (!main || main.querySelector('#folio-top')) return;
      const button = doc.createElement('button');
      button.id = 'folio-top';
      button.type = 'button';
      button.textContent = '↑ Back to top';
      button.style.cssText = 'position:fixed;bottom:24px;right:24px;z-index:99;border:1px solid #d4b276;border-radius:30px;padding:10px 18px;background:#103e37;color:white;box-shadow:0 3px 12px #0003;cursor:pointer;font:600 14px system-ui';
      const update = () => button.style.display = main.scrollTop >= main.clientHeight ? 'block' : 'none';
      button.onclick = () => {
        main.scrollTo({top:0,behavior:window.parent.matchMedia('(prefers-reduced-motion: reduce)').matches?'instant':'smooth'});
        main.focus({preventScroll:true});
      };
      main.appendChild(button);
      main.addEventListener('scroll',update,{passive:true});
      new ResizeObserver(update).observe(main);
      update();
    })();
    </script>'''
    if 'unsafe_allow_javascript' in inspect.signature(st.html).parameters:
        st.html(script,unsafe_allow_javascript=True)
    else:
        import streamlit.components.v1 as components
        components.html(script,height=0)

def brand():
    icon=b64encode(LOGO.encode()).decode()
    st.html('<a href="?studio=home" target="_self" class="folio-brand"><img width="38" height="38" alt="" src="data:image/svg+xml;base64,'+icon+'">Folio</a>')

def landscape(index):
    # Three cut-paper vignettes with hand-drawn foreground details.
    sky,sun,far,mid,near,ink=[
        ('#dcefe9','#fff6cf','#b5d9cb','#86bfaf','#478c81','#245f59'),
        ('#f8ead2','#efb05f','#f0cd9c','#dca26c','#ac6d49','#704533'),
        ('#e9e8f6','#fff6dc','#cfcee9','#a6a5d2','#777bac','#454a79')
    ][index]
    s=f'<rect width="320" height="100" fill="{sky}"/><circle cx="{[227,105,248][index]}" cy="37" r="23" fill="{sun}"/>'
    for x,y in [(18,26),(140,15),(245,44),(67,52)]:
        s+=f'<path d="M{x} {y}h28m-13-4h27" stroke="white" stroke-linecap="round" opacity=".8" stroke-width="2"/>'
    s+=f'<path d="M0 55Q50 22 130 55T247 49Q290 31 320 43V100H0Z" fill="{far}"/>'
    s+=f'<path d="M0 45Q45 48 78 66T180 64Q250 43 320 61V100H0Z" fill="{mid}"/>'
    if index==0:
        s+=f'<path d="M0 67H320V100H0" fill="{sky}"/><path d="M0 59Q198 74 106 79T183 100H0M320 60Q206 70 250 75T172 100H320" fill="{near}"/>'
        for i in range(17):
            x=120+(i*47)%113
            s+=f'<path d="M{x} {69+i*1.8}h{6+i%10}" stroke="{mid}"/>'
        for x in [2,12,27,34,42,52,73,265,282,300,312]:
            y=36+int(19*sin(x))
            s+=f'<path d="M{x} 105q13-25 4-{y}m-4 {y}q-2-25-16-37m16 37q10-17 20-20" stroke="{ink}" fill="none" stroke-width="2"/><rect x="{x+2}" y="{96-y}" width="4" height="12" rx="2" fill="{ink}"/>'
        for x,y in [(83,31),(108,22),(123,38)]:
            s+=f'<path d="M{x} {y}q8-3 13 4q2-8 11-9" stroke="{ink}" stroke-width="1.5" fill="none"/>'
    elif index==1:
        s+=f'<path d="M0 84Q95 62 178 81T320 69V100H0" fill="{near}"/>'
        for x,y,k in [(215,53,.64),(277,54,.65),(35,66,.88),(110,62,1),(203,74,1)]:
            s+=f'<g transform="translate({x} {y}) scale({k})"><path stroke="{ink}" stroke-width="4" d="M23 20v20"/><g transform="skewX(-27)"><rect width="77" height="25" fill="{ink}"/><path d="M0 8h77M0 16h77M16 0v25M32 0v25M48 0v25M64 0v25" stroke="{far}" stroke-width=".9"/></g></g>'
    else:
        for x,y,k in [(85,36,1),(210,29,.85)]:
            s+=f'<g transform="translate({x} {y}) scale({k})"><path d="M0 38Q-21-17 15-24Q24 2 0 38" fill="{near}"/><path d="M0 40Q-6-3-33-10Q-38 26 0 40" fill="{ink}"/></g>'
        s+=f'<path d="M66 51Q120 46 160 69Q208 46 254 51L270 89Q213 84 160 97Q100 84 50 89Z" fill="{ink}"/>'
        for d in [8,4,0]:
            s+=f'<g transform="translate(0 {d})"><path d="M160 61Q120 31 77 39L57 76Q111 69 160 86Q211 69 263 76L243 39Q199 31 160 61Z" fill="#fffcf4" stroke="{near}"/><path stroke="{near}" d="M160 61V86"/></g>'
        for y in [47,53,59,65]:
            s+=f'<path stroke="{mid}" fill="none" d="M85 {y}q29-3 61 13m28 0q26-16 61-13"/>'
    svg='<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 100">'+s+'</svg>'
    return 'url(data:image/svg+xml;base64,'+b64encode(svg.encode()).decode()+')'

@lru_cache
def styles():
    css=''
    for i in range(3):
        css+=f'.st-key-inspire{i} button::before{{background-image:{landscape(i)}}}'
    return '<style>'+css+'</style>'

def ideas(pick):
    with st.container(key='examples'):
        st.html('<div class="ideas-title">Try a question</div>')
        for i,(col,t) in enumerate(zip(st.columns(3),QUESTIONS)):
            col.button(t,key='inspire'+str(i),on_click=pick,args=(t,),use_container_width=True)
