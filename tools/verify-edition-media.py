#!/usr/bin/env python3
"""Confere se a capa tem imagens estáticas com crédito e nas páginas das matérias.
Uso: python3 tools/verify-edition-media.py index.html
     python3 tools/verify-edition-media.py https://bom-dia-tech.vercel.app/
"""
import re
import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlparse
from urllib.request import Request, urlopen

class DOM(HTMLParser):
    def __init__(self, text):
        super().__init__(convert_charrefs=True)
        self.nodes = []
        self.stack = []
        self.feed(text)
    def handle_starttag(self, tag, attrs):
        node = {'tag':tag, 'attrs':dict(attrs), 'parent':self.stack[-1] if self.stack else None, 'children':[], 'texts':[]}
        self.nodes.append(node)
        if self.stack: self.stack[-1]['children'].append(node)
        if tag not in {'area','base','br','col','embed','hr','img','input','link','meta','param','source','track','wbr'}: self.stack.append(node)
    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if self.stack and self.stack[-1]['tag'] == tag: self.handle_endtag(tag)
    def handle_endtag(self, tag):
        for i in range(len(self.stack)-1,-1,-1):
            if self.stack[i]['tag']==tag:
                del self.stack[i:]
                break
    def handle_data(self, data):
        if self.stack: self.stack[-1]['texts'].append(data)

def css(n, cls): return cls in n['attrs'].get('class','').split()
def desc(n):
    for c in n['children']:
        yield c
        yield from desc(c)
def content(n): return ''.join(n['texts']+[''.join(c['texts']) for c in desc(n)]).strip()
def is_image(data):
    return data.startswith((b'\xff\xd8\xff', b'\x89PNG\r\n\x1a\n', b'GIF87a', b'GIF89a')) or (data.startswith(b'RIFF') and data[8:12]==b'WEBP') or b'<svg' in data[:4096].lower()
def fetch(url):
    return urlopen(Request(url,headers={'User-Agent':'Bom Dia Tech editorial media check'}),timeout=12)
def main():
    target=sys.argv[1] if len(sys.argv)>1 else 'index.html'
    remote=target.startswith('https://')
    if remote:
        with fetch(target) as r: tree=DOM(r.read().decode('utf-8'))
    else: tree=DOM(Path(target).read_text(encoding='utf-8'))
    errors=[]; checked=set()
    def check_src(img, label, streaming):
        a=img['attrs']; src=a.get('src',''); url=urljoin(target if remote else 'https://bom-dia-tech.vercel.app/',src)
        if not a.get('alt','').strip(): errors.append(f'{label}: sem texto alternativo')
        if streaming:
            if urlparse(url).netloc not in {'image.tmdb.org','media.themoviedb.org'}: errors.append(f'{label}: pôster fora do CDN TMDB')
        elif not re.match(r'^/?assets/editorial/[^/]+/[^/?#]+(?:\?v=[\w.-]+)?$',src): errors.append(f'{label}: imagem editorial sem arquivo local por edição')
        if src not in checked:
            checked.add(src)
            try:
                if remote or streaming:
                    with fetch(url) as r:
                        if r.status != 200 or not r.headers.get_content_type().startswith('image/'): raise ValueError(f'{r.status} {r.headers.get_content_type()}')
                        data=r.read(4096)
                else:
                    data=(Path(target).parent/src.lstrip('/').split('?',1)[0]).read_bytes()[:4096]
                if not is_image(data): raise ValueError('bytes não correspondem a imagem')
            except Exception as ex: errors.append(f'{label}: {src}: {ex}')
    def require_photo(node,label,streaming,strict_credit_link=False):
        images=[x for x in desc(node) if x['tag']=='img' and (css(x,'edition-photo') or streaming)]
        credits=[x for x in desc(node) if css(x,'photo-credit') or (streaming and css(x,'stream-credit'))]
        if not images: errors.append(f'{label}: card ou matéria sem imagem, vídeo sozinho não conta')
        else: check_src(images[0],label,streaming)
        if not any(content(x) for x in credits): errors.append(f'{label}: crédito ausente')
        if strict_credit_link and not any(x['tag']=='a' and x['attrs'].get('href','').startswith('https://') for c in credits for x in desc(c)): errors.append(f'{label}: crédito sem link da fonte')
    ids={n['attrs']['id']:n for n in tree.nodes if 'id' in n['attrs']}
    cards=0
    for node in tree.nodes:
        a=node['attrs']
        if node['tag']=='a' and (css(node,'news-card') or css(node,'hero')):
            route=a.get('href','')
            if not route.startswith('#'): continue
            cards+=1
            require_photo(node,route,False)
            article=ids.get(route[1:])
            if article: require_photo(article,route+' matéria',False,True)
            else: errors.append(f'{route}: matéria ausente')
        if node['tag']=='article' and css(node,'stream-card'):
            cards+=1
            route=next((x['attrs']['href'] for x in desc(node) if css(x,'stream-cover')), '')
            require_photo(node,route or 'Streaming',True,True)
            article=ids.get(route.lstrip('#'))
            if article:
                if not any(css(x,'stream-credit') for x in desc(article)): errors.append(f'{route}: matéria sem crédito do pôster')
            else: errors.append(f'{route}: matéria de streaming ausente')
    if not cards: errors.append('nenhum card de matéria encontrado')
    if errors:
        print('\n'.join(errors),file=sys.stderr)
        return 1
    print(f'OK: {cards} cards, {len(checked)} imagens distintas e créditos validados.')
    return 0
if __name__=='__main__':raise SystemExit(main())
