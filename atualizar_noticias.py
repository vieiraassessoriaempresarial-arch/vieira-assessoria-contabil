"""Atualiza manchetes oficiais; preserva o último arquivo em falhas de rede."""
import concurrent.futures
import email.utils
import json
import re
import unicodedata
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta
from pathlib import Path
from urllib.parse import urlparse

SOURCES = [
    ('Receita Federal', 'https://www.gov.br/receitafederal/search_rss?Title=Simples%20Nacional&sort_on=effective&sort_order=reverse'),
    ('Receita Federal', 'https://www.gov.br/receitafederal/search_rss?Title=MEI&sort_on=effective&sort_order=reverse'),
    ('Advocacia-Geral da União', 'https://www.gov.br/agu/search_rss?Title=Reforma%20Tribut%C3%A1ria&sort_on=effective&sort_order=reverse'),
    ('Ministério da Fazenda', 'https://www.gov.br/fazenda/search_rss?Title=Reforma%20Tribut%C3%A1ria&sort_on=effective&sort_order=reverse'),
    ('Receita Federal', 'https://www.gov.br/receitafederal/search_rss?Title=IBS%20CBS&sort_on=effective&sort_order=reverse'),
    ('PGFN', 'https://www.gov.br/pgfn/search_rss?Title=MEI&sort_on=effective&sort_order=reverse'),
]
TARGET = Path(__file__).parent / 'assets/noticias.json'

def fold(value):
    return ''.join(c for c in unicodedata.normalize('NFD', value.lower()) if unicodedata.category(c) != 'Mn')

def relevant(title):
    return bool(re.search(r'\bmei\b|\bsimei\b|microempreendedor|simples nacional|microempresa|pequenos negocios|pequenas empresas|pronampe|procred|dasn|reforma tributaria|\bibs\b|\bcbs\b|imposto seletivo', fold(title)))

def read_source(source):
    name, url = source
    request = urllib.request.Request(url, headers={'User-Agent': 'VieiraNoticias/1.0 (official public RSS reader)'})
    with urllib.request.urlopen(request, timeout=35) as response:
        root = ET.fromstring(response.read(3_000_000))
    items = []
    local = lambda tag: tag.rsplit('}', 1)[-1]
    for item in (node for node in root.iter() if local(node.tag) in ('item', 'entry')):
        fields = {local(child.tag): child for child in item}
        value = lambda key: fields[key].text if key in fields else None
        title = ' '.join((value('title') or '').split())
        link = (value('link') or '').strip()
        if not link and 'link' in fields:
            link = fields['link'].get('href', '')
        parsed = urlparse(link)
        if not relevant(title) or parsed.scheme != 'https' or parsed.hostname != 'www.gov.br':
            continue
        article_path = parsed.path.rstrip('/')
        if not re.search(r'/(?:noticias|notas-conjuntas)/', article_path) or re.search(r'/carrossel/|/view$|\.[a-z0-9]{2,5}$', article_path, re.I):
            continue
        link = parsed._replace(path=article_path, query='', fragment='').geturl()
        raw = value('pubDate') or value('date') or value('published') or value('updated')
        try:
            if raw and re.match(r'^\d{4}/\d{2}/\d{2}', raw):
                stamp, _, zone = raw.partition(' GMT')
                date = datetime.strptime(stamp, '%Y/%m/%d %H:%M:%S').replace(tzinfo=timezone(timedelta(hours=int(zone or '0'))))
            else:
                date = email.utils.parsedate_to_datetime(raw) if raw and not re.match(r'^\d{4}-', raw) else datetime.fromisoformat(raw.replace('Z', '+00:00'))
            if date.tzinfo is None:
                date = date.replace(tzinfo=timezone.utc)
        except (ValueError, TypeError, AttributeError):
            continue
        if date > datetime.now(timezone.utc):
            continue
        items.append({'title': title, 'url': link, 'source': name, 'date': date.date().isoformat()})
    return items

def main():
    previous = json.loads(TARGET.read_text()) if TARGET.exists() else {'items': []}
    collected = []
    successes = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as executor:
        for source, future in zip(SOURCES, [executor.submit(read_source, source) for source in SOURCES]):
            try:
                collected.extend(future.result())
                successes += 1
            except Exception as error:
                print(f'Fonte indisponível: {source[0]} ({type(error).__name__})')
    if not successes or not collected:
        print('Sem novas manchetes válidas; arquivo anterior preservado.')
        return
    unique = {}
    seen_urls = set()
    for item in previous['items'] + collected:
        url = item['url'].rstrip('/')
        if url in seen_urls:
            continue
        seen_urls.add(url)
        unique.setdefault(fold(item['title']), item)
    items = sorted(unique.values(), key=lambda item: item['date'], reverse=True)[:12]
    data = {'checked_at': datetime.now(timezone.utc).isoformat(), 'items': items}
    TARGET.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n')
    print(f'{len(items)} manchetes oficiais salvas.')

if __name__ == '__main__':
    main()
