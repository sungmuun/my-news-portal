# -*- coding: utf-8 -*-
'''카테고리별 뉴스 수집 소스 정의

gn(query) : 구글 뉴스 검색 피드 (한국어). 한글 쿼리는 urlencode 로 안전하게 처리한다.
            (원본 코드는 수동 퍼센트 인코딩 오타로 피드 하나가 통째로 죽어 있었다)
'''

from urllib.parse import quote_plus


def gn(query):
  return 'https://news.google.com/rss/search?q=' + quote_plus(query) + '&hl=ko&gl=KR&ceid=KR:ko'


# id, 이름, 아이콘, (소스명, URL, 가져올 개수) 목록
CATEGORIES = [
  {
    'id': 'korea_economy',
    'name': '한국 경제',
    'icon': '📈',
    'sources': [
      ('매일경제', 'https://www.mk.co.kr/rss/30000001/', 8),
      ('한국경제', 'https://www.hankyung.com/feed/economy', 8),
      ('연합뉴스 경제', 'https://www.yna.co.kr/rss/economy.xml', 8),
      ('SBS Biz', 'https://news.sbs.co.kr/news/ReplayRssFeed.do?prodId=&plink=RSSREADER', 6),
      ('구글뉴스 비즈니스', 'https://news.google.com/rss/headlines/section/topic/BUSINESS?hl=ko&gl=KR&ceid=KR:ko', 8),
    ],
  },
  {
    'id': 'global_economy',
    'name': '세계 경제',
    'icon': '🌍',
    'sources': [
      ('CNBC', 'https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=10000664', 8),
      ('BBC Business', 'https://feeds.bbci.co.uk/news/business/rss.xml', 8),
      ('Yahoo Finance', 'https://finance.yahoo.com/news/rssindex', 6),
      ('한국경제 국제', 'https://www.hankyung.com/feed/international', 6),
      ('구글뉴스 세계경제', gn('세계경제 OR 미국증시 OR 연준 OR 환율'), 8),
    ],
  },
  {
    'id': 'ai_news',
    'name': 'AI · 테크',
    'icon': '🤖',
    'sources': [
      ('TechCrunch AI', 'https://techcrunch.com/category/artificial-intelligence/feed/', 8),
      ('The Verge AI', 'https://www.theverge.com/rss/ai-artificial-intelligence/index.xml', 8),
      ('MIT Tech Review', 'https://www.technologyreview.com/topic/artificial-intelligence/feed', 6),
      ('VentureBeat AI', 'https://venturebeat.com/category/ai/feed/', 6),
      ('구글뉴스 AI', gn('인공지능 OR AI반도체 OR 챗GPT OR LLM'), 8),
    ],
  },
  {
    'id': 'nba',
    'name': 'NBA',
    'icon': '🏀',
    'sources': [
      ('ESPN NBA', 'https://www.espn.com/espn/rss/nba/news', 10),
      ('CBS Sports NBA', 'https://www.cbssports.com/rss/headlines/nba/', 8),
      ('Yahoo NBA', 'https://sports.yahoo.com/nba/rss.xml', 8),
      ('구글뉴스 NBA', gn('NBA 경기결과 OR NBA 트레이드 OR NBA 부상'), 8),
    ],
  },
  {
    'id': 'sports',
    'name': '스포츠',
    'icon': '⚾',
    'sources': [
      ('삼성 라이온즈', gn('"삼성 라이온즈"'), 6),
      ('MLB 코리안리거', gn('이정후 OR 김하성 OR 김혜성 OR 고우석 OR "MLB 한국 선수"'), 6),
      ('손흥민', gn('손흥민 OR "Son Heung-min"'), 6),
      ('해외파 축구', gn('이강인 OR 김민재 OR 황희찬 OR 양민혁 OR "해외파 축구"'), 6),
      ('연합뉴스 스포츠', 'https://www.yna.co.kr/rss/sports.xml', 6),
    ],
  },
]

# 전날 인기 검색어
TREND_RSS = 'https://trends.google.com/trending/rss?geo=KR'
TREND_API = 'https://api.signal.bz/news/realtime'
