# LCK Insight — RAG 파이프라인 상세 설계서

> **단계:** 02-14 최종 설계 문서화 (2026-10-21)  
> **상태:** 설계 확정안 — **코드 미작성 / 색인 미실행 / 프롬프트 실측 미실행 / 성능 미검증**.  
> PDF 필수 요구사항은 F2001–F2012이며, 02-13 검토에서 발견한 다섯 가지 설계 충돌을 반영한 **수정 최종안**이다.

## 1. 전체 구성 및 역할

```text
[Streamlit]
   ├─ 선수·팀 분석 (주요 서비스)
   │    └─ 선수 ID / 팀 ID / 연도 / 대회 / 피어리스 적용 기준
   │         └─ [CSV 정제·Python 통계 계산] → 표·차트·산출 출처
   │                                           └─ 챔피언 선택
   └─ 챔피언 AI 채팅 · 자연어 챔피언 조건 탐색
        └─ 선택 항목 ID = champion:{Riot champion id}
             ├─ [Prompt 1] 문서 검색어 → [검색어 캐시 / 로컬 212건 후보 팩]
             │                               └─ [Prompt 2] 후보 선별
             │                                     └─ 필수 챔피언 상세 포함
             │                                           └─ [RAG 2 증분 청킹·색인]
             └─ [LangGraph: retrieve → generate]
                       retrieve: RAG 1 필수 항목 + RAG 2 의미 검색,
                                 필요 시 검증된 CSV 통계 구조화 결과
                       generate: Prompt 3, 검색 근거만으로 설명 생성
                            └─ 인용 번호/출처 검증 → 답변·근거 UI
```

### 분리 원칙
- **RAG 1 검색 항목은 챔피언**이다. 선수·팀을 RAG 1 항목으로 재정의하지 않는다.
- **CSV 계산 결과 ≠ Riot 공식 문서 근거**다. 수치와 출처·계산 조건은 별도로 표시하고, 모델이 값을 만들거나 재계산하지 않는다.
- **로컬 원본 문서 212건 ≠ RAG 2에 이미 색인된 212건**. Prompt 2에서 관련성이 선별된 문서만 색인한다.
- **공통 피어리스 규칙 문서**는 챔피언별 상세 문서와 관계 방식이 다르다.

## 2. 데이터 자산·식별자

| 데이터 | 규모 / 기준 | 주 역할 |
|---|---|---|
| `data/riot/champion.json` | 173개, Data Dragon `16.21.1` | F2001 항목 기본 메타데이터 |
| `data/riot/champion_details.json` | 173개, `lore`, `passive`, `skills` | RAG 2 챔피언 상세 공식 설명 문서 후보; RAG 1 검색 텍스트의 스킬 이름·짧은 특징에도 참조 |
| `data/riot/patch_notes/patch_*.json` | 검증된 37건 | RAG 2 패치 문서 후보. 문서별 URL·본문 |
| `data/riot/fearless/fearless_rules.json` | 공식 발표 기반 요약 2건 | RAG 2 글로벌 규칙 문서 후보. **공식 규정 전문으로 오인 금지** |
| LCK 2024–2026 CSV | 기존 검증 18,468행, 165열 | 선수·팀·세트별 실제 통계. 챔피언 156종 출현·매핑 검증 |

### ID 규칙
- 내부 챔피언 항목: `item_id = champion:{champion_id}`, 예: `champion:Azir`.
- Riot 식별자: `champion_id=Azir`, `champion_key=268`(문자열). CSV 챔피언 이름은 검증된 정규화 매핑으로 Riot ID와 연결.
- 선수/팀: CSV의 `playerid`/`teamid`를 우선 식별자, 표시용 이름과 구별.
- 경기: `gameid`는 **세트** 식별, 시리즈 식별·세트 순서는 별도 규칙으로 검증.
- 외부 문서: `document_id`는 원본 문서 단위의 안정적 키. 예: `champion_detail:Azir`, `patch:14.1`, `fearless_lck_2025_intro`.

## 3. F2001 — RAG 1 검색 텍스트 및 메타데이터

### 메타데이터 스키마

| 필드 | 형식 | 예시 | 필수 여부 |
|---|---|---|---|
| `item_id` | string | `champion:Azir` | Y |
| `item_type` | string | `champion` | Y |
| `champion_id` | string | `Azir` | Y |
| `champion_key` | string | `268` | Y |
| `name_ko` | string | `아지르` | Y |
| `title` | string | `사막의 황제` | Y |
| `tags` | string | `Mage,Marksman` | Y |
| `resource_type` | string | `마나` | 소스 값이 있을 때 |
| `data_version` | string | `16.21.1` | Y |
| `source` | string | `Riot Data Dragon` | Y |
| `source_url` | string | 공식 원본 Data Dragon 경로 | 검증해 저장 |

**B안 확정 — 1챔피언 → 1검색 텍스트:** 한국어 이름, 영문 Riot ID, 칭호, 역할군, 자원, `blurb` 간략 배경, 패시브/Q/W/E/R 이름과 근거 있는 짧은 특징. 스킬 설명은 `champion_details.json`의 확인된 문장만 요약한다. 임의의 LCK 승률·픽 횟수·피어리스 효과를 넣지 않는다. 원문 HTML을 정리하되 의미를 바꾸지 않는다.

RAG 1에는 짧은 검색 텍스트만 색인하고, 자세한 `lore`/스킬 효과는 RAG 2에 둔다. `16.21.1`을 과거 2024~2025 당시 게임 상태로 표현하지 않는다.

## 4. F2002 — RAG 1 컬렉션

| 속성 | 초기 설정 |
|---|---|
| 컬렉션 | `lck_champion_meta` |
| 벡터 모델 | OpenAI `text-embedding-3-small` (기본 1,536차원) |
| Chroma `ids` | `item_id` 고정 |
| Chroma `documents` | F2001 챔피언별 B안 검색 텍스트 |
| Chroma `metadatas` | 3장 메타데이터 스키마 |
| 중복 방지 | 안정적 ID + `upsert` |
| 기대 레코드 수 | **173건** |

동일 입력·모델·설정으로 2회 색인 시 수량은 173으로 유지되어야 한다. 원본 목록과 컬렉션 ID 차이를 확인하여 오래된 레코드를 제거할 수 있어야 한다. 모델·차원을 변경한 경우 호환되지 않는 벡터를 섞지 않고 새 색인 버전을 만든다.

## 5. F2003 — Prompt 1 외부 문서 검색어 추출

### 입력
`item_id`, `champion_id`, `champion_name_ko`, `question`, `context`(연도·대회·선수/팀, 있는 경우).

### 요구 행동
1. LoL/LCK 게임 지식 **검색 전문가** 역할.
2. **선택 챔피언 자체의 공식 상세 설명을 찾을 검색어 반드시 1개 이상** 포함.
3. 질문과 관련한 챔피언 스킬·패치·피어리스 규칙 검색어 추가(권장 총 1~4개).
4. 가짜 패치·수치·공식 규칙을 만들어내지 않음; 2025년 모든 경기에 피어리스 적용을 가정하지 않음.
5. JSON만 출력, 프로그램에서 JSON 스키마·ID·중복 검색어 검증; 모델이 필수 검색어를 누락하면 프로그램이 보완.

### 출력 계약 (예시, 실제 LLM 출력 아님)

```json
{
  "item_id": "champion:Azir",
  "champion_id": "Azir",
  "intent": "mixed",
  "queries": [
    {"query":"아지르 Azir 챔피언 스킬 공식 정보", "type":"item", "required":true},
    {"query":"2025 LCK Cup 피어리스 드래프트 규칙", "type":"fearless_rule", "required":false}
  ]
}
```

`intent`: `knowledge|stats|mixed`. `type`: `item|champion_detail|patch_note|fearless_rule`. **실제 JSON 파싱·검증 테스트는 미실행**.

## 6. F2004 — 후보 검색, Prompt 2 선별, 본문·출처, 캐시

### 수정 최종안 (02-13 반영)

1. **문서 Manifest 구성**: 기존 212건 원본 문서의 `document_id`, 유형, 제목, 원문 URL/파일 위치, 언어, 패치·연도·대회, 요약/키워드, 본문 해시를 관리. 이는 문서 후보 저장소이고 색인 자체가 아니다.
2. **Prompt 1 검색어로 후보 탐색**: 검색어 캐시 확인 → 로컬 Manifest 우선 검색 → 필요할 때만 공식 사이트 추가 조회. 외부 호출 제한 시 PDF에서 허용한 제공 문서 팩 방식을 사용한다.
3. **Prompt 2**: 질문·검색어·선택 항목·후보의 ID/제목/요약·출처를 입력하여 **후보 ID만** `selected_document_ids`, `rejected_document_ids`, `reasons`로 반환. 후보 외의 URL/문서 생성 금지.
4. **선택 항목 문서 강제 포함**: `champion_detail:{champion_id}`는 Prompt 2의 제외 결과나 길이 제한보다 우선하여 항상 색인 대상. 원본이 손상/누락된 경우 가짜 문서 생성 대신 오류/복구 대상으로 표시.
5. **선별 후 본문·출처 수집**: `content`, 문서 제목, 공식 URL 또는 파일/쪽 출처, 출처 유형과 원문 버전 보존. 피어리스 요약은 `official_source_based_summary` 등으로 **원문과 구별**.
6. **증분 색인**: 이미 같은 문서가 같은 설정·해시로 색인되어 있다면 재색인하지 않되, **Prompt 2에 따른 후보 선별 결과는 실제 색인 대상으로 기록**한다.

### 두 캐시를 구분

| 캐시 | 키/상태 | 목적 |
|---|---|---|
| 검색어 후보 캐시 | 정규화 검색어+출처+범위, `completed_empty|completed_found|failed` | 동일 검색어 외부 재수집 방지 |
| 원본/색인 상태 | `document_id`+본문 해시+색인 버전+항목/범위 | 동일 본문 재다운로드·재임베딩 방지 |

외부 요청 실패는 성공적인 '검색 결과 없음'으로 캐시하지 않는다. 캐시가 재사용되더라도 새 질문에 대한 Prompt 2 선별을 생략할 필요는 없다. 정책상 재확인이 필요할 때는 캐시 무효화·갱신 절차를 별도로 적용한다.

## 7. F2005 — RAG 2 청킹 및 항목/문서 연결

### 컬렉션·청킹

| 속성 | 초기 설정 |
|---|---|
| 컬렉션 | `lck_official_docs` (**RAG 1과 반드시 분리**) |
| 임베딩 | RAG 1과 같은 `text-embedding-3-small` |
| 청크 크기 | `chunk_size=1000` (문자 기준 초기값) |
| 중복 길이 | `chunk_overlap=200` (문자 기준 초기값) |
| 분할 도구 방향 | `RecursiveCharacterTextSplitter`, 문단/문장 경계 우선 |
| 관리 | 코드 고정 아님. 설정으로 수정 가능; 변경 시 색인 버전 갱신·오래된 청크 정리 |

패치 노트는 제목/챔피언별 변경 섹션을 보존한 다음 청킹해 무관한 챔피언 변경 사항을 잘못 연결하지 않는다. 짧은 피어리스 요약은 문맥을 유지하는 범위에서 단일 청크를 허용한다. **212건은 원본 문서 수, 실제 청크 수는 색인 후 측정**.

### 문서 관계 모델 — 다대다·글로벌 범위

```text
[원본 문서 document_id]
      ├── champion_detail:Azir ── item:champion:Azir
      ├── patch:14.1
      │       ├── Azir 관련 섹션 ── item:champion:Azir
      │       └── Ahri 관련 섹션 ── item:champion:Ahri
      └── fearless_lck_2025_intro ── global (대회 규칙)
```

- 문서 본문을 모든 챔피언에 무조건 복제하지 않는다. 패치 노트 중 해당 챔피언과 **실제로 관련된 구역**만 연결한다.
- `scope=item` 청크에는 `item_id`, `champion_id`를 저장. `scope=global`에는 항목 ID를 억지로 넣지 않고, `year/event/stage`와 규칙 출처를 기록.
- 청크 ID의 논리 형태: `item:{encoded_item}:{encoded_doc}:{section}:{index_version}:{chunk_index}` 또는 `global:{encoded_doc}:{section}:{index_version}:{chunk_index}`. 문자 구분이 모호하지 않도록 **안정적 인코딩/해시**를 사용하고 원래 값은 메타데이터 별도 필드에 저장.
- 동일 원문 문서의 `document_id`는 공유하고, 문서-항목 연결표(`item_id`, `document_id`, `section_id`)는 별도 관리. `upsert` 후 구버전 청크를 제거하여 설정 변경으로 인한 중복 누적 방지.

### RAG 2 청크 메타데이터 최소 필드
`chunk_id`, `document_id`, `document_type`, `scope`, `title`, `source`, `source_url`(해당 시), `source_file`(해당 시), `item_id`/`champion_id`(item 범위), `year`/`event`/`stage`(관련 시), `patch_version`, `data_version`, `published_date`, `chunk_index`, `content_hash`, `index_version`. Chroma 저장 시 스칼라 타입만 사용하고 복수 연결은 별도 매핑.

## 8. F2006 — 근거 검색·병합·Top-k

1. `lck_champion_meta`에서 **선택한 `item_id` 직접 조회**(유사도 순위와 무관하게 필수 포함).
2. 질문 임베딩으로 `lck_official_docs`에서 관련 청크 의미 검색.
3. **검색 범위는 두 계층:** 선택 챔피언 관련 `scope=item` + 질문의 연도·대회/규칙에 맞는 `scope=global`; 글로벌 문서가 챔피언 필터에 의해 누락되지 않도록 함.
4. 후보 필터·중복 제거: 청크 ID, 같은 원본문서/섹션/본문해시를 참조. 다른 출처의 사실상 동일한 텍스트를 무조건 병합해 출처를 잃지 않는다.
5. 최종 근거에는 타입(`item_metadata|external_document`), `evidence_id`, 제목, 원문 출처, 청크 본문을 부여한다.

| 설정 | 초기값 (프로젝트 결정) |
|---|---|
| `RAG_TOP_K` | 5: **선택 챔피언 메타데이터 1개 예약 + 외부 문서 최대 4개** |
| `FETCH_K` | 12: 중복 제거 전 후보 수 |
| `SEARCH_TYPE` | `similarity` |
| 멀티 챔피언 | 비교 선택 항목이 늘 경우 별도 슬롯 계산; 필수 선택 항목 제거 금지 |

검색 결과가 적으면 개수를 억지로 채우지 않는다. Top-k=3/5/8 비교를 검증 계획에 포함한다.

## 9. F2007 — LangGraph 두 노드와 Prompt 3

```text
START → retrieve → generate → END
```

**State 설계:** `question`, `item_id`, `intent`, `filters`, `evidence`, `stats_result`, `answer`, `cited_ids`, `warnings`, `status`.

- **retrieve:** F2006의 필수 RAG 1 메타데이터+RAG 2 문서 근거를 조회. 질문이 `stats`/`mixed`면 CSV 기반 계산 함수를 호출하거나 검증된 결과를 수신. 수치와 문서 콘텐츠는 분리 저장.
- **generate:** Prompt 3은 검색된 공식 문서 근거 **외의 게임 지식**을 추가하지 않음. 선수/팀 숫자는 검증된 Python 결과만 사용. 필요할 경우 통계표·정확한 수치는 UI/계산 계층에서 직접 렌더링.
- **근거 부족:** 확인된 사실만 부분 답변, 나머지는 '확인되지 않음'으로 안내. LLM이 미래 패치·선수 의도·피어리스 인과를 추측하지 않도록 함.

### Prompt 3 설계 요구 문안

> LCK 및 League of Legends의 근거 기반 분석 도우미 역할. 제공된 `evidence`의 게임 지식·규칙·패치 내용과, 출처·필터·산식이 명시된 `stats_result`에만 의존하여 답한다. 검색된 문서와 CSV 계산값의 출처 유형을 구분한다. 제공되지 않은 수치·규칙·효과·URL을 만들어내지 않는다. 주요 주장에 존재하는 근거 ID만 인용한다. 근거가 없으면 확인 불가를 명시한다. 2025–2026년 모든 대회가 동일한 피어리스 규칙을 적용했다고 가정하지 않는다. 2024년 대비 차이만으로 인과관계를 확정하지 않는다. 16.21.1 현재 설명을 역사적 경기 당시 상태로 오인하지 않는다. JSON 외 텍스트를 출력하지 않는다.

**출력 예시(계약):**

```json
{"answer":"아지르는 모래 병사를 사용하는 챔피언입니다. [E1]","cited_ids":["E1"],"status":"answered","warnings":[]}
```

`status`: `answered|partial|insufficient_evidence`.

## 10. F2008 — 인용 검증 및 화면 출처

- 문장 인용은 내부 `evidence_id`와 연결하고 화면에서 `[근거 1]` 형식으로 표시.
- 프로그램은 답변 본문의 인용 ID, JSON의 `cited_ids`, 실제 `evidence`의 ID가 일치하는지 확인하고 검증된 ID만 노출한다.
- 검색은 되었으나 **실제 답변에 인용되지 않은 문서**는 출처 목록에 표시하지 않는다. 중복 인용 청크는 한 번만 표시.
- 출처: 문서 제목·제공자·원문 URL 또는 원본 파일/쪽. 챔피언 메타 vs 외부 문서 구별. `fearless_rules.json`은 공식 발표 기반 **프로젝트 요약**임을 표시.
- 인용이 0개면 '인용된 근거 문서가 없습니다' 안내. 근거 검증 실패시 주장 자체를 재검토/보류하며 인용 번호만 지워 주장만 남기지 않는다.
- **CSV 통계 출처:** Oracle's Elixir + 대상 선수/팀·연도·대회·필터·세트 수·산식. 공식 문서 인용으로 위장하지 않는다.

## 11. F2009 — Streamlit 및 대화 분리

- 메인 메뉴 **선수·팀 분석** / **챔피언 AI 분석**. 통계 화면에서 챔피언을 선택하면 해당 `item_id`를 RAG 채팅에 전달.
- `st.selectbox`로 챔피언 173개 중 선택. `st.chat_input`, `st.chat_message`, `st.expander`로 질문·답변·인용 표시.
- `st.session_state.chat_histories[item_id]` 형태로 챔피언별 기록 관리. 챔피언 A→B→A 이동 시 A의 대화 및 당시 근거 복원.
- 선수/팀 선택(`selected_player_id`, `selected_team_id`), 기간·대회·피어리스 상태, 챔피언 선택(`selected_item_id`)은 **별도 상태**로 관리.
- 과거 통계 답변마다 당시 필터를 보존하여 현재 선택 조건으로 재계산된 답변처럼 표시하지 않는다.
- Streamlit 세션 범위 내 보존을 기본으로 하며 영구 저장은 필수 범위 아님.

## 12. F2010 — 도메인 특화 기능 `Fearless Champion Insight`

**최소 구현 흐름:** 선수 선택 → 공식 근거로 피어리스 적용이 확인된 경기만 필터 → 선수별 세트 행 집계(픽 횟수·승률·고유 챔피언 수·픽 비중 등) → 챔피언 하나 선택 → RAG 1/2 검색 → **실제로 검색된 공식 설명 문서의 내용을 사용하고 인용한 해설** + 통계표.

| 지표 | 산출 규칙 |
|---|---|
| 픽 횟수 | 필터 적용 후 해당 선수·챔피언의 세트 수 |
| 승률 | 해당 챔피언 승리 세트 ÷ 사용 세트 × 100 |
| 고유 챔피언 | 해당 선수의 `champion` 중복 제거 수 |
| 픽 비중 | 챔피언 픽 세트 ÷ 선수 전체 출전 세트 × 100 |
| 합산 KDA | (총 킬+총 어시스트) ÷ 총 데스 (0이면 별도 표기) |

**F2010 통과 조건:** CSV 표만으로 통과 처리 금지. 챔피언 상세 스킬·규칙 등 RAG에서 **실제 검색한 문서**를 이용한 해설과 정확한 출처 인용이 함께 보여야 한다. 팀별 분석·시리즈 고급 분석은 핵심 기능 안정화 후 확장.

## 13. F2011 — 자연어 조건 기반 챔피언 탐색

1. 조건 입력 → 구조화된 `field/operator/value` 조건 및 AND/OR 논리.
2. RAG 1 의미 검색으로 챔피언 후보 확보. 이름·역할군 등 명시적 조건은 정확한 메타데이터 우선 판정.
3. 스킬 기능 조건은 필요시 RAG 2 공식 상세 문서로 검증. `match|no_match|unknown` 중 **`match`만** 결과 목록에 포함.
4. 기본 후보 수 30·화면 최대 10은 임시 초기 설정. 후보 30개 제한으로 정답 누락 우려가 있으면 범위를 넓히거나 173개 전체 점검.
5. 부정 조건 등 현재 지원하지 않는 논리는 조용히 무시하지 않고 지원 제한 안내.
6. 결과 선택 시 `selected_item_id`를 F2009 챔피언 채팅으로 전달, 해당 항목의 기존 기록 복원.
7. 확장 기능: CSV에서 실제로 선수가 사용한 챔피언 집합을 먼저 추출하고 그 집합 안에서 조건 검증.

## 14. F2012 — 진행 상태 및 예외 처리

| 상황/상태 | 처리 계획 |
|---|---|
| 문서 수집 | 후보 검색 → 선별 → 본문 확보 → 청킹/색인 단계와 진행 상태 표시 |
| RAG 답변 | `retrieving → generating → validating → completed/partial/failed` 표시 |
| RAG 1 없음/0건 | 선택 챔피언 RAG 기능 중지·색인 필요 안내 |
| RAG 2 없음/0건 | 외부 근거 부족 안내; 가능한 RAG 1/통계 정보는 보존 |
| API 키 없음·인증/호출 제한 | 환경설정 검사·제한적 재시도·사용자용 안전 안내 |
| 공식 문서 결과 0건 | 확인되지 않은 내용을 추측하지 않음 |
| CSV 파일/스키마 결함 | 통계 생성 중단, '기록 0건'과 '데이터 오류' 구분 |
| 피어리스 적용 `unknown` | 적용 확정 집계에서 제외 및 제외 규모 안내 |
| 인용 무효·LLM JSON 실패 | 재생성/검증 실패 안내. 잘못된 인용·주장 출력 금지 |
| 챔피언 채팅 오류 | 기존 성공한 메시지·인용·당시 분석 조건 보존 |
| 보안 | API 키·시스템 프롬프트 전문·traceback 노출 금지 |

LCK는 건강·금융과 같은 전문가 조언 면책 문구의 의무 대상이 아니다. 대신 데이터 출처·버전·분석 범위 및 Riot 비후원 고지를 고려한다.

## 15. 피어리스 분석의 적용 기준표 (필수 선행 데이터)

아래는 **기준표 스키마만 확정**한 상태로, 실제 대회 전체에 대한 규칙 적용 판정값을 채우지 않았다.

| 필드 | 의미 |
|---|---|
| `year` / `split` / `event_name` / `stage` | CSV 경기와 공식 대회 연결 |
| `effective_from`, `effective_to` | 적용 날짜 또는 경기 시점 |
| `fearless_status` | `applied|not_applied|unknown` |
| `source_document_id` / `source_url` | 적용 판단의 공식 근거 |
| `series_id` / `game_order` | 세트 간 챔피언 사용 제한 분석 시 검증 필수 |

**검증 전 규칙:** 2025–2026년 모든 경기를 자동 적용으로 지정하지 않는다. 시리즈 식별 예외 1건을 해결하기 전에는 시리즈 순서 기반 피어리스 통계를 확정하지 않는다. 2024년은 비교 기준이되 피어리스의 인과적 효과를 단정하지 않는다.

## 16. 비기능·보안·출처 정책 (NF2001–NF2007)

- **NF2001:** CSV 계산, 캐시/문서 수집, 벡터 검색, 답변 생성, 검증의 단계별 지연 시간 측정. 고정 응답시간 SLA는 PDF에 없음.
- **NF2002:** 후보 검색어 캐시 및 별도 색인 상태 캐시로 중복 수집·임베딩 방지.
- **NF2003:** API 키는 환경변수(`.env` 등)에만 보관, 소스코드/제출물 누출 검사.
- **NF2004:** UI에 API 키, 전체 프롬프트, 민감한 에러 스택을 출력하지 않음.
- **NF2005:** `data_prep`, `stats`, `collection`, `indexing`, `retrieval`, `generation`, `ui` 등 책임을 분리 (파일명은 구현 시 결정).
- **NF2006:** 공식 소스별 호출 간격·타임아웃·재시도·식별 정책 준수. 구체값은 해당 출처 정책 확인 후 확정.
- **NF2007:** 기존 [`DATA_SOURCES.md`](DATA_SOURCES.md)의 출처·이용 조건 적용; 교육용 내부 이용과 공개 대량 재배포를 구분하고 Riot 비후원 고지 및 원문 인용 정책 점검.

## 17. PDF 지정 기술 스택 및 설정

**PDF 고정 라이브러리 버전(구현 단계에서 설치·호환성 재검증 필요):** Python 3.10+, `langchain==1.3.14`, `langgraph==1.2.10`, `langsmith==0.10.17`, `langchain-core==1.6.0`, `langchain-openai==1.4.3`, `langchain-community==0.4.2`, `langchain-chroma==1.1.0`, `langchain-text-splitters==1.1.2`, `chromadb==1.5.9`, `openai==2.54.0`, `streamlit==1.62.0`, `requests==2.34.2`, `python-dotenv==1.2.3`, `typing-extensions==4.16.0`.

**심화 F2013 선택 시:** `fastapi==0.141.1`, `uvicorn[standard]==0.52.4`, `pydantic==2.13.5`.

| 프로젝트 설정(초기 제안) | 값 | 비고 |
|---|---|---|
| `EMBEDDING_MODEL` | `text-embedding-3-small` | PDF 필수 모델은 아님 |
| `RAG1_COLLECTION` | `lck_champion_meta` | 173개 고정 항목 |
| `RAG2_COLLECTION` | `lck_official_docs` | 선별 문서 청크 |
| `CHUNK_SIZE` / `CHUNK_OVERLAP` | 1000 / 200 | 코드가 아닌 설정에서 변경 |
| `RAG_TOP_K` / `FETCH_K` | 5 / 12 | Top-k 변경 검증 대상 |
| `SEARCH_TYPE` | `similarity` | F2014 MMR은 심화 선택 시 별도 |
| `DOC_CACHE` | 정규화 검색어 기반 | 외부 호출·색인 재활용 |

## 18. 검증 시나리오와 인수 조건

1. **RAG 1 적재:** 173개 메타데이터↔173개 청크 일치, 재색인 후 변화 없음, 아지르 색인 텍스트 확인.
2. **문서 파이프라인:** 질문 1개에 대해 Prompt1 검색어, Prompt2 채택/제외, 필수 아지르 문서 색인 여부, 수집 URL·본문 확인.
3. **다대다/글로벌 청크:** 같은 패치 문서에 연결된 두 챔피언 청크 충돌 없음, 글로벌 피어리스 문서가 챔피언 필터로 누락되지 않음.
4. **청킹 설정 변경:** 1000/200 → 다른 설정으로 재색인 후 실제 분할 내용·경계·청크 수 검토, 이전 버전 중복 누적 없음.
5. **검색:** Top-k 3/5/8 비교, 선택 항목 메타 항상 포함, RAG 2 의미검색·중복 제거.
6. **답변:** 그래프 `retrieve/generate` 2노드 확인, 문서 밖 사실 질문에 추측하지 않음, 허위 CSV 숫자 없음.
7. **인용:** 본문 ID ↔ 실제 근거 목록 정확히 일치, 미사용 문서 숨김, 인용 0개 안내.
8. **UI:** 아지르→아리→아지르 전환 시 기록 분리·복원, 분석 조건 보존.
9. **F2010:** 정확한 CSV 통계와 **검색된 RAG 문서 근거·인용을 실제 포함**한 특화 기능 시연.
10. **F2011:** Mage+이동기 등 복합 조건에서 불일치 챔피언 제거, 선택 후 대화 연계.
11. **F2012:** DB 없음, API 키 없음, 검색 결과 없음, CSV 오류에서 안전하게 안내.
12. **NF:** 시간·캐시·비밀정보·모듈·외부 API 예절·출처/이용 조건 점검.

각 항목의 테스트 결과·캡처·셀프/상호 점검은 **구현 후** 추가한다. 문서 생성 자체를 실행 검증 결과로 간주하지 않는다.

## 19. 구현 전 미해결 사항 및 다음 단계

| 항목 | 현 상태 | 03단계 작업 |
|---|---|---|
| 2025~2026 대회·스테이지 피어리스 적용 범위 | **미확정** | 공식 발표 원문 대조·규칙표 작성 |
| 시리즈 식별 예외 1건 | **미해결** | `gameid`·세트 순서·시리즈 그룹 검증 |
| 패치 37건의 기간별 커버리지 | **전체 범위 미확인** | 실제 저장 파일/패치 기간 확인 |
| 챔피언 상세 원문 URL | **문서 ID/버전과 연결 검증 필요** | 출처 URL 구성 및 검증 |
| 색인·Prompt1~3·LangGraph | **미실행** | 코드 작성 및 테스트 |
| Python 패키지 버전 호환성 | **미검증** | 새 가상환경 설치·실행 확인 |

## 20. 참고

- [`REQUIREMENTS.md`](REQUIREMENTS.md): F2001–F2012, NF2001–NF2007 요구사항별 대응 및 검증 기준.
- [`DATA_SOURCES.md`](DATA_SOURCES.md): 이미 작성된 데이터 출처/사용 조건 문서. **수정하지 않음**.
- SSAFY AI 코어 프로젝트 2회차 요구사항 PDF: 원문 규정 및 검증·제출 조건의 기준.
