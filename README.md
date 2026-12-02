# LCK Insight

### LCK 선수·팀·챔피언 데이터 분석 및 RAG 기반 AI 서비스

LCK 경기 데이터를 활용해 선수와 팀의 경기 기록 및 챔피언 활용 현황을 분석하고, Riot Games 공식 자료를 기반으로 AI가 분석을 지원하도록 설계한 개인 프로젝트입니다. 피어리스 드래프트 도입 이후의 변화를 중심으로 분석하며, 2024년 데이터를 비교 기준으로 활용했습니다.

> 이 저장소는 프로젝트의 코드·설계·구현 과정을 검토하기 위한 포트폴리오 공개본입니다. 제3자 데이터 재배포 조건을 고려해 원본 데이터, 대용량 가공 데이터, Riot Games 문서 원문 및 벡터 인덱스는 포함하지 않았습니다. 따라서 별도의 데이터와 API 인증정보를 준비하지 않으면 그대로 실행되지 않습니다.

## 주요 기능

- **선수·팀 분석:** 연도·대회·경기 단계·피어리스 적용 여부에 따른 세트 성적, 승률, KDA 및 챔피언 활용 통계
- **챔피언·피어리스 분석:** 챔피언 픽·승률·등장률 및 2024년 기준선 대비 2025~2026년 적용 확인 경기 비교
- **Fearless Champion Insight:** 피어리스 적용 선수 세트의 챔피언 활용 통계와 색인된 공식 챔피언 설명 조회
- **AI 질문·답변:** 선수·팀 통계 계산, 규정·패치 관련 근거 검색, 챔피언 스킬 설명 및 출처 표시
- **자연어 챔피언 탐색:** 역할군·일부 스킬 조건으로 챔피언 검색 후 AI 채팅 연결

## 기술 스택

- **Language:** Python
- **Data Processing:** Pandas
- **Vector DB:** ChromaDB
- **AI / RAG:** LangChain, LangGraph
- **LLM / Embedding:** GMS API, GPT 모델, text-embedding-3-small
- **Web UI:** Streamlit

## 시스템 구성

```text
LCK 경기 데이터 ──> 전처리·통계 산출 ──> 선수/팀/챔피언 분석 UI

Riot 공식 자료·챔피언 정보 ──> 문서 정제·청킹 ──> ChromaDB
                                                   │
사용자 질문 ──> 질문 분석·검색 ──> 근거 기반 답변 생성 ──> Streamlit UI
                         (LangChain / LangGraph)
```

## 저장소 구조

```text
LCK-Insight/
├── app.py
├── ui/                 # Streamlit 화면 및 기능 모듈
├── scripts/            # 데이터 구축, RAG 파이프라인, 검증 스크립트
├── docs/               # 요구사항, RAG 설계, 데이터 출처 문서
├── data/README.md      # 공개본에서 제외한 데이터 안내
├── requirements.txt
└── README.md
```

## 구현 및 검증 요약

- LCK 2024~2026 경기 데이터 수집·전처리 및 선수·팀·챔피언 통계 데이터 구축
- 챔피언 메타데이터 173건 및 공식 자료 기반 RAG 검색 구조 설계
- LangChain·LangGraph 기반 질문 분석, 문서 검색, 근거 기반 답변 생성 파이프라인 구현
- Streamlit 기반 선수·팀 분석, 챔피언·피어리스 비교, AI 채팅 및 조건 검색 화면 구현
- 기존 자동 회귀 검사 15/15 통과, 대표 브라우저 검사 9/9 정상 확인 기록

검증 범위와 미확인 항목은 개발 당시 기록 기준이며, 모든 AI 답변의 의미적 정확성이나 모든 데이터 조합을 전수 검증했다는 의미는 아닙니다.

## 담당 역할

1인 단독 프로젝트로 주제 선정 및 서비스 기획부터 데이터 수집·전처리, RAG 설계·구현, Streamlit UI 개발, 테스트 및 문서화까지 전 과정을 수행했습니다.

## 데이터 출처 및 이용 유의사항

데이터 출처, 라이선스 검토 내용 및 공개 시 주의사항은 [`docs/DATA_SOURCES.md`](docs/DATA_SOURCES.md)를 참고하세요. 원본 통계와 공식 게임 자료의 권리·재배포 조건은 각 제공자의 정책을 따릅니다.

LCK Insight는 Riot Games가 지지하거나 후원하는 공식 서비스가 아닌 비상업적 교육 프로젝트입니다. League of Legends 및 관련 지식재산은 Riot Games의 자산입니다.

## 참고

- 상세 요구사항: [`docs/REQUIREMENTS.md`](docs/REQUIREMENTS.md)
- RAG 설계: [`docs/RAG_DESIGN.md`](docs/RAG_DESIGN.md)
- 데이터 출처: [`docs/DATA_SOURCES.md`](docs/DATA_SOURCES.md)
