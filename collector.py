# -*- coding: utf-8 -*-
'''매일 아침 뉴스 수집기

RSS -> 정규화 -> 이미지/요약 보강 -> data.json + index.html 생성
'''

import html
import json
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from urllib.parse import quote, urlparse

import feedparser
import requests
from bs4 import BeautifulSoup
from jinja2 import Environment, FileSystemLoader, select_autoescape

from sources import CATEGORIES, TREND_API, TREND_RSS

KST = timezone(timedelta(hours=9))
UA = ('Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 '
      '(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36')
HEADERS = {
  'User-Agent': UA,
  'Accept-Language': 'ko-KR,ko;q=0.9,en;q=0.8',
}
TIMEOUT = 8
MAX_PER_CATEGORY = 18

session = requests.Session()
session.headers.update(HEADERS)


# ---------------------------------------------------------------- 텍스트 정규화

TAG_RE = re.compile(r'<[^>]+>')
WS_RE = re.compile(r'\s+')


def clean_text(raw):
  '''HTML 태그 제거 + 엔티티 복원 + 공백 정리.

  원본 코드가 unescape 를 하지 않아 &#8217; &amp; &quot; 같은 값이
  화면에 그대로 노출되던 문제를 여기서 잡는다.
  '''
  if not raw:
    return ''
  text = TAG_RE.sub(' ', str(raw))
  # 이중 이스케이프(&amp;#39;)까지 풀어준다
  for _ in range(2):
    text = html.unescape(text)
  text = text.replace('\xa0', ' ').replace('​', '')
  return WS_RE.sub(' ', text).strip()


SOURCE_SUFFIX_RE = re.compile(r'\s*[-–—]\s*[^-–—]{2,25}$')


def split_title_source(title, fallback_source):
  '''구글 뉴스 제목 끝의 " - 언론사" 를 분리한다.'''
  m = SOURCE_SUFFIX_RE.search(title)
  if m and len(title) - len(m.group(0)) > 8:
    return title[:m.start()].strip(), m.group(0).lstrip(' -–—').strip()
  return title, fallback_source


def domain_of(url):
  try:
    host = urlparse(url).netloc.lower()
    return host[4:] if host.startswith('www.') else host
  except Exception:
    return ''


# ---------------------------------------------------------------- 링크 / 이미지

GNEWS_SG_RE = re.compile(r'data-n-a-sg="([^"]+)"')
GNEWS_TS_RE = re.compile(r'data-n-a-ts="([^"]+)"')
GNEWS_RESULT_RE = re.compile(r'\\"(https?://(?!news\\.google)[^\\"\\\\]+)\\"')
BATCH_URL = 'https://news.google.com/_/DotsSplashUi/data/batchexecute?rpcids=Fbv4je'


def curl_post(url, body):
  try:
    out = subprocess.run(
      ['curl', '-sSL', '--compressed', '-m', str(TIMEOUT + 4), '-A', 'Mozilla/5.0',
       '-X', 'POST', '--data-raw', body,
       '-H', 'Content-Type: application/x-www-form-urlencoded;charset=UTF-8', url],
      capture_output=True, timeout=TIMEOUT + 8)
    return out.stdout.decode('utf-8', 'replace')
  except Exception:
    return ''


def resolve_link(url):
  '''구글 뉴스 리다이렉트 링크를 실제 언론사 기사 URL 로 변환한다.

  구글 뉴스 RSS 의 link 는 JS 리다이렉트 페이지라 그대로 두면
  og:image / og:description 이 전부 "구글 뉴스 로고 + 안내문구" 로 수집된다.
  기사 페이지의 서명(sg)·타임스탬프(ts) 를 읽어 내부 batchexecute API 로 원문 주소를 얻는다.
  '''
  if 'news.google.com' not in url or '/articles/' not in url:
    return url
  try:
    page = curl_get(url).decode('utf-8', 'replace')
    sg = GNEWS_SG_RE.search(page)
    ts = GNEWS_TS_RE.search(page)
    if not (sg and ts):
      return url
    art_id = url.split('/articles/')[1].split('?')[0]
    inner = [
      'garturlreq',
      [['X', 'X', ['X', 'X'], None, None, 1, 1, 'US:en', None, 1,
        None, None, None, None, None, 0, 1],
       'X', 'X', 1, [1, 1, 1], 1, 1, None, 0, 0, None, 0],
      art_id, int(ts.group(1)), sg.group(1),
    ]
    freq = json.dumps([[['Fbv4je', json.dumps(inner), None, 'generic']]])
    res = curl_post(BATCH_URL, 'f.req=' + quote(freq))
    m = GNEWS_RESULT_RE.search(res)
    if m:
      return m.group(1)
  except Exception:
    pass
  return url


def decoded_text(resp):
  '''응답 인코딩을 정확히 잡아 mojibake 를 방지한다.'''
  if not resp.encoding or resp.encoding.lower() in ('iso-8859-1', 'ascii'):
    resp.encoding = resp.apparent_encoding or 'utf-8'
  return resp.text


META_KEYS = [
  ('property', 'og:image'),
  ('name', 'twitter:image'),
  ('property', 'og:image:url'),
]


def fetch_og(url):
  '''원문 페이지에서 대표 이미지와 요약문을 추출한다.'''
  image, desc = None, ''
  try:
    resp = session.get(url, timeout=TIMEOUT)
    if resp.status_code != 200:
      return None, ''
    soup = BeautifulSoup(decoded_text(resp), 'html.parser')
    for attr, key in META_KEYS:
      tag = soup.find('meta', attrs={attr: key})
      if tag and tag.get('content'):
        image = tag['content'].strip()
        break
    for attr, key in (('property', 'og:description'), ('name', 'description')):
      tag = soup.find('meta', attrs={attr: key})
      if tag and tag.get('content'):
        desc = clean_text(tag['content'])
        break
  except Exception:
    pass
  return image, desc


def image_from_entry(entry):
  '''RSS 엔트리 자체에 실려오는 이미지들을 순서대로 확인.'''
  for key in ('media_content', 'media_thumbnail'):
    media = entry.get(key) or []
    for m in media:
      if m.get('url'):
        return m['url']
  for enc in entry.get('enclosures') or []:
    if enc.get('type', '').startswith('image') or enc.get('url'):
      return enc.get('url')
  blobs = [entry.get('summary', '')]
  blobs += [c.get('value', '') for c in entry.get('content') or []]
  for blob in blobs:
    m = re.search(r'<img[^>]+src=["\']([^"\']+)["\']', blob or '')
    if m:
      return html.unescape(m.group(1))
  return None


# ---------------------------------------------------------------- 수집

def curl_get(url):
  '''requests 가 Cloudflare/Akamai 봇 차단(403/202 빈 응답)에 걸리는 피드용 폴백.

  한국경제·ESPN 등 일부 사이트는 TLS 지문으로 파이썬 클라이언트를 거른다.
  curl 은 정상 응답하므로 동일 요청을 curl 로 한 번 더 시도한다.
  '''
  try:
    out = subprocess.run(
      # 전체 Chrome UA 를 쓰면 Cloudflare 가 TLS 지문 불일치로 차단한다.
      # 짧은 일반 UA 로 요청해야 한국경제/ESPN 피드가 정상 응답한다.
      ['curl', '-sSL', '--compressed', '-m', str(TIMEOUT + 4), '-A', 'Mozilla/5.0', url],
      capture_output=True, timeout=TIMEOUT + 8)
    return out.stdout or b''
  except Exception:
    return b''


def looks_like_feed(body):
  head = (body or b'')[:400].lstrip().lower()
  return head.startswith(b'<?xml') or b'<rss' in head or b'<feed' in head


def parse_feed(url):
  body = b''
  try:
    resp = session.get(url, timeout=TIMEOUT)
    body = resp.content
  except Exception as e:
    print('  ! feed error %s (%s)' % (url[:60], e))
  if not looks_like_feed(body):
    body = curl_get(url) or body
  return feedparser.parse(body)


def to_kst(entry):
  st = entry.get('published_parsed') or entry.get('updated_parsed')
  if not st:
    return None
  return datetime.fromtimestamp(time.mktime(st), tz=timezone.utc).astimezone(KST)


def collect_source(source_name, url, limit):
  feed = parse_feed(url)
  items = []
  for entry in feed.entries[:limit]:
    title = clean_text(entry.get('title'))
    link = (entry.get('link') or '').strip()
    if not title or not link:
      continue
    src = ''
    if isinstance(entry.get('source'), dict):
      src = clean_text(entry['source'].get('title'))
    title, src = split_title_source(title, src or source_name)
    published = to_kst(entry)
    items.append({
      'title': title,
      'link': link,
      'summary': clean_text(entry.get('summary')),
      'image': image_from_entry(entry),
      'source': src or source_name,
      'feed': source_name,
      'published_iso': published.isoformat() if published else '',
      'published_ts': published.timestamp() if published else 0,
    })
  print('  - %-22s %2d건' % (source_name, len(items)))
  return items


JUNK_SUMMARY = ('Google 뉴스가', 'Google News', 'Comprehensive up-to-date news coverage')


def is_junk_image(url):
  return not url or 'googleusercontent.com' in url or 'news.google.com' in url


def is_junk_summary(text, title):
  if not text:
    return True
  if text.startswith(JUNK_SUMMARY):
    return True
  # 제목만 그대로 반복하는 요약은 의미가 없다
  norm = NORM_RE.sub('', text.lower())
  return norm.startswith(NORM_RE.sub('', title.lower())[:30])


def enrich(item):
  '''이미지나 요약이 부실한 기사만 원문을 열어 보강한다.'''
  item['link'] = resolve_link(item['link'])
  if is_junk_image(item['image']):
    item['image'] = None
  if is_junk_summary(item['summary'], item['title']):
    item['summary'] = ''
  need_image = not item['image']
  need_desc = len(item['summary']) < 40
  if (need_image or need_desc) and 'news.google.com' not in item['link']:
    og_image, og_desc = fetch_og(item['link'])
    if need_image and not is_junk_image(og_image):
      item['image'] = og_image
    if need_desc and not is_junk_summary(og_desc, item['title']):
      item['summary'] = og_desc
  item['domain'] = domain_of(item['link'])
  if len(item['summary']) > 300:
    item['summary'] = item['summary'][:300].rstrip() + '…'
  return item


NORM_RE = re.compile(r'[^0-9a-z가-힣]')


def dedupe(items):
  seen, out = set(), []
  for it in items:
    key = NORM_RE.sub('', it['title'].lower())[:40]
    if not key or key in seen:
      continue
    seen.add(key)
    out.append(it)
  return out


def collect_category(cat):
  print('[%s]' % cat['name'])
  items = []
  with ThreadPoolExecutor(max_workers=5) as pool:
    futures = [pool.submit(collect_source, *s) for s in cat['sources']]
    for f in futures:
      items.extend(f.result())
  items = dedupe(items)
  items.sort(key=lambda x: x['published_ts'], reverse=True)
  items = items[:MAX_PER_CATEGORY]
  with ThreadPoolExecutor(max_workers=8) as pool:
    items = list(pool.map(enrich, items))
  items = [i for i in items if i['title']]
  for idx, it in enumerate(items):
    it['id'] = '%s-%d' % (cat['id'], idx)
    it['category'] = cat['id']
    it['category_name'] = cat['name']
  print('  => %d건 확정\n' % len(items))
  return items


# ---------------------------------------------------------------- 인기 검색어

def naver_search(word):
  return 'https://search.naver.com/search.naver?query=' + requests.utils.quote(word)


def fetch_keywords():
  keywords = []
  try:
    feed = parse_feed(TREND_RSS)
    for entry in feed.entries[:20]:
      title = clean_text(entry.get('title'))
      if not title:
        continue
      traffic = ''
      for k, v in entry.items():
        if 'approx_traffic' in k:
          traffic = clean_text(v)
      link = entry.get('ht_news_item_url') or entry.get('link') or ''
      if 'trends.google' in link or not link:
        link = naver_search(title)
      keywords.append({'keyword': title, 'traffic': traffic, 'link': link})
  except Exception as e:
    print('trend rss error: %s' % e)

  if len(keywords) < 20:
    try:
      resp = session.get(TREND_API, timeout=TIMEOUT)
      data = resp.json()
      rows = data.get('top10') or data.get('data') or []
      for row in rows:
        word = row.get('keyword') or row.get('word')
        if not word:
          continue
        keywords.append({
          'keyword': word,
          'traffic': '',
          'link': naver_search(word),
        })
    except Exception as e:
      print('signal.bz error: %s' % e)

  out, seen = [], set()
  for k in keywords:
    if k['keyword'] in seen:
      continue
    seen.add(k['keyword'])
    k['rank'] = len(out) + 1
    out.append(k)
    if len(out) == 20:
      break
  print('인기 검색어 %d개\n' % len(out))
  return out


# ---------------------------------------------------------------- 렌더링

def render(payload):
  env = Environment(
    loader=FileSystemLoader('templates'),
    autoescape=select_autoescape(['html']),
  )
  tpl = env.get_template('index.html.j2')
  # <script type="application/json"> 안에 안전하게 넣기 위해 < > & 를 유니코드로 치환
  safe_json = (json.dumps(payload, ensure_ascii=False)
               .replace('<', '\\u003c').replace('>', '\\u003e').replace('&', '\\u0026'))
  htmldoc = tpl.render(payload_json=safe_json, updated_label=payload['updated_label'])
  with open('index.html', 'w', encoding='utf-8') as f:
    f.write(htmldoc)


def build():
  now = datetime.now(KST)
  categories, all_items = [], []
  for cat in CATEGORIES:
    items = collect_category(cat)
    categories.append({
      'id': cat['id'], 'name': cat['name'], 'icon': cat['icon'], 'count': len(items),
    })
    all_items.extend(items)

  keywords = fetch_keywords()

  # 헤드라인: 이미지가 있는 최신 기사를 카테고리별로 골고루
  by_cat, headlines = {}, []
  for it in sorted(all_items, key=lambda x: x['published_ts'], reverse=True):
    if not it['image']:
      continue
    if by_cat.get(it['category'], 0) >= 2:
      continue
    by_cat[it['category']] = by_cat.get(it['category'], 0) + 1
    headlines.append(it['id'])
    if len(headlines) == 5:
      break

  payload = {
    'updated_at': now.strftime('%Y-%m-%d %H:%M'),
    'updated_label': now.strftime('%Y년 %m월 %d일 (%a) %H:%M KST'),
    'categories': categories,
    'items': all_items,
    'headline_ids': headlines,
    'keywords': keywords,
  }

  with open('data.json', 'w', encoding='utf-8') as f:
    json.dump(payload, f, ensure_ascii=False, indent=1)

  render(payload)

  print('완료: 기사 %d건 / 검색어 %d개 -> index.html'
        % (len(all_items), len(keywords)))
  if not all_items:
    print('경고: 수집된 기사가 없습니다. 네트워크를 확인하세요.', file=sys.stderr)


if __name__ == '__main__':
  # --render-only : 뉴스를 다시 긁지 않고 data.json 으로 HTML 만 다시 만든다 (디자인 수정용)
  if '--render-only' in sys.argv:
    with open('data.json', encoding='utf-8') as f:
      render(json.load(f))
    print('index.html 재생성 완료 (data.json 재사용)')
  else:
    build()
