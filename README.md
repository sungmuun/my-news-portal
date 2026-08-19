# 📰 MORNING BRIEF — 나만의 아침 뉴스 포털

매일 아침 **08:00 KST** 에 6개 카테고리의 뉴스를 자동 수집해서
네이버·MSN 스타일의 정적 포털 사이트로 빌드하고 GitHub Pages 로 배포합니다.
서버 비용 0원.

## 구성

| 파일 | 역할 |
| --- | --- |
| `sources.py` | 카테고리별 RSS 소스 정의 |
| `collector.py` | 수집 → 정규화 → 이미지/요약 보강 → `data.json` + `index.html` 생성 |
| `templates/index.html.j2` | 포털 UI (탭·헤드라인·카드·상세 모달·다크모드) |
| `.github/workflows/daily_update.yml` | 매일 08:00 KST 실행 + Pages 배포 |

## 카테고리

📈 한국 경제 · 🌍 세계 경제 · 🤖 AI·테크 · 🏀 NBA · ⚾ 스포츠(삼성 라이온즈 / MLB 코리안리거 / 손흥민 / 해외파 축구)
\+ 사이드바에 **어제의 인기 검색어 TOP 20**

## 로컬 실행

```bash
python3 -m venv .venv
./.venv/bin/pip install -r requirements.txt
./.venv/bin/python collector.py            # 수집 + 빌드 (약 2~3분)
./.venv/bin/python collector.py --render-only  # 재수집 없이 디자인만 다시 빌드
./.venv/bin/python -m http.server 8899     # http://localhost:8899
```

## 배포

```bash
git init && git add . && git commit -m "뉴스 포털 초기 구성" && git branch -M main
git remote add origin https://github.com/<GitHub-ID>/my-news-portal.git
git push -u origin main
```

푸시 후 저장소 **Settings → Pages → Source 를 `GitHub Actions`** 로 지정하면
워크플로가 매일 아침 사이트를 새로 빌드해 배포합니다.
(`Actions → Daily Morning News → Run workflow` 로 즉시 실행 가능)

## 원본 코드에서 고친 것

1. **워크플로가 아예 실행되지 않던 문제** — `uses: setup-python@v5` → `actions/setup-python@v5`
2. **글씨 깨짐** — RSS 의 HTML 엔티티를 `html.unescape` 로 복원하고, 응답 인코딩을
   `apparent_encoding` 으로 재판별. 워크플로에도 UTF-8 로케일 고정
3. **피드 하나가 통째로 죽어 있던 문제** — 수동 퍼센트 인코딩 오타(`%EC%chan`)를
   `urllib.parse.quote_plus` 로 대체
4. **모든 기사 이미지가 똑같던 문제** — 구글 뉴스 링크는 리다이렉트 페이지라
   og:image 가 전부 "구글 뉴스 로고" 였음. 내부 `batchexecute` API 로 실제 언론사
   URL 을 해석한 뒤 원문에서 이미지·요약을 추출
5. **봇 차단 피드(한국경제·ESPN)** — TLS 지문 때문에 `requests` 는 403/202 를 받음.
   curl 폴백 추가
6. **제목 끝에 붙던 `- 언론사`** — 분리해서 출처 필드로 이동
7. **UI** — 전면 재설계 (카테고리 탭 / 대형 헤드라인 / 카드 그리드 / 클릭 상세 모달 /
   검색 / 다크모드 / 반응형 / 중복 기사 제거)

## 기사 상세 보기

카드를 클릭하면 상세 모달이 열립니다 — 대표 이미지, 출처·발행시각, 요약,
**원문 기사 전체보기** 버튼(실제 언론사 URL), 링크 복사·공유, 같은 카테고리 관련 기사.
기사 본문은 저작권 보호를 위해 원문 사이트로 연결합니다.
