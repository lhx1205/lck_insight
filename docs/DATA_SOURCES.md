# LCK Insight — 데이터 출처 및 이용 조건

- 작성일: 2026-10-21
- 목적: AI 코어 프로젝트 2회차 NF2007(데이터·문서 출처 및 이용 조건 기록)
- 프로젝트 성격: 교육용, 비상업적 RAG 기반 LCK 분석 및 게임 지식 서비스
- 범위: 2024~2026 LCK 기록과 Riot 챔피언·패치·드래프트 문서

## 1. 출처별 사용 기록

| 데이터 | 확보 자료 및 용도 | 원출처 | 확인된 정책과 제한 | 권장 배포 방침 |
|---|---|---|---|---|
| LCK 경기 기록 | 2024~2026 LCK CSV, 선수·팀·챔피언 통계 계산 | Oracle's Elixir / Tim Sevenhuysen: https://oracleselixir.com/tools/downloads/ (과거 다운로드 안내 https://lol.timsevenhuysen.com/matchdata/) | 무료 제공이며 분석가·해설자·팬을 위한 데이터. 경기 통계의 권리는 Riot Games에 있으며 Riot 정책을 준수해야 함. 일부 콘텐츠는 Leaguepedia의 CC BY-SA 3.0 조건으로 제공된다고 명시됨. *전체 CSV가 통째로 CC BY-SA 3.0이라는 뜻은 아님.* | README에 Oracle's Elixir, Riot, 필요시 Leaguepedia를 기재. 가급적 원본 CSV 공개 저장소 재업로드를 피하고 공식 다운로드 링크·재현 절차를 제공. 제3자 조건 적용 범위는 개별 데이터에 따라 추가 확인 |
| 챔피언 기본 정보 | `data/riot/champion.json`, 173개 챔피언의 이름·역할군·능력치 등 | Riot Data Dragon: https://developer.riotgames.com/docs/lol#data-dragon | Riot LoL 개발자 정책에서 게임별 정적 데이터 사용을 설명하며, Riot 이용약관 및 IP 정책이 적용됨. 무료 다운로드가 재배포·상업 이용의 포괄적 허가는 아님 | 챔피언 정보의 출처·패치 버전(수집 당시 16.21.1) 기록. 공개 앱에는 Riot 비후원 고지 사용 |
| 챔피언 스킬 상세 | `data/riot/champion_details.json`, 173개 챔피언의 스킬·배경 설명 | Riot Data Dragon, 위와 동일 | 정적 게임 데이터라도 Riot 지식재산에 포함됨. 설명 원문·이미지 공개 배포는 별도 정책에 주의 | 교육용 내부 활용. Git 공개 시 필요성이 낮은 대량 원문 데이터의 포함은 피하고 수집 스크립트 제공 고려 |
| 패치 노트 | `data/riot/patch_notes/patch_*.json`, 37건 | Riot Games 패치 노트: https://www.leagueoflegends.com/ko-kr/news/game-updates/ (개별 문서 `url` 필드) | 공식 글은 Riot의 콘텐츠이며, 사이트에서 읽을 수 있다는 것과 전문 복제·재배포를 허락한다는 것은 다름 | RAG 검색용 내부 문서로 보관, 답변에는 관련 정보와 원문 링크·필요 최소 인용만 표시. Git 공개 시 전체 패치 노트 JSON의 재배포를 피함 |
| 피어리스 드래프트 | `data/riot/fearless/fearless_rules.json`, 공식 발표를 토대로 작성한 **요약 2건** | LoL Esports/LCK: https://lolesports.com/ko-KR/news/2025-lck-new-format/ 및 https://lolesports.com/en-PH/news/fearless-draft-takes-over-2025 | 원문·상표·이미지에 Riot 정책 적용. 현재 JSON은 공식 규정집 전문이 아니라 출처 링크를 동반한 프로젝트 작성 요약 | 요약과 링크 중심으로 활용하고, 대회별 적용 시기·예외는 추가 검증 후 확정 |

## 2. 공통 준수 원칙

1. **비상업적 교육 목적:** 이번 제출·시연은 무료 교육 프로젝트로 유지. 유료 서비스/상업적 공개 전에는 적용되는 Riot 정책·제품 등록·권한을 별도 검토.
2. **공식 승인 오인 방지:** 공식 로고나 상표를 공식 서비스인 것처럼 사용하지 않음. 앱 및 README에 비후원 고지 표시.
3. **원본과 분석 결과 구분:** 데이터 제공자의 원본/공식 발언과 프로젝트가 계산하거나 요약한 내용을 명확히 구분.
4. **출처 추적성:** 패치·규칙 문서의 제목·원문 URL·수집일·패치 버전을 기록하고, RAG 응답에서 원문 링크 제공.
5. **재배포 절제:** 원본 CSV, Riot 챔피언 설명 및 패치 노트 전문을 공개 Git에 일괄 업로드하지 않고, 가능한 경우 스크립트·출처 링크·파생 분석 결과를 제출.
6. **정책 변경 점검:** 외부 공개 전에 이용 조건이 바뀌었는지 재확인. 서버 호출 시 합리적 간격·재시도·식별 정보 유지.
7. **제3자 자료:** Oracle's Elixir가 밝힌 Leaguepedia CC BY-SA 3.0 요소가 해당 데이터에 포함되는지 확인하고, 적용 범위에 맞추어 저작자 표시·라이선스 조건을 준수.

## 3. 제품 내 표시할 Riot 비후원 고지

> LCK Insight는 Riot Games가 지지하거나 후원하는 공식 서비스가 아닌 비상업적 교육 프로젝트입니다. League of Legends 및 관련 지식재산은 Riot Games의 자산입니다.

Riot 개발자 문서의 제품 고지 및 공식 지식재산 이용 정책의 요구에 맞게, 공개 서비스에서는 해당 정책의 **정식 고지문**을 확인하여 눈에 띄는 위치에 표기해야 합니다.

## 4. 추후 확인/제출 시 주의

- Oracle's Elixir의 **Leaguepedia CC BY-SA 3.0 적용 범위**가 현재 사용한 CSV의 어느 필드인지 명확히 확인되지 않음. 전체 데이터에 특정 라이선스를 임의 부여하지 않음.
- Riot Data Dragon의 챔피언/스킬 설명, 패치 노트 **전문을 공개 배포할 권리**는 이번 조사만으로 확정되지 않음.
- 현재 `fearless_rules.json`은 공식 발표의 요약 2개. 공식 규정 본문 전체를 수집·검증했다는 표현은 사용하지 않음.
- 과제 제출물에 데이터 원문을 포함해야 한다면, 학교·교육기관의 비공개 제출과 공개 저장소 게시를 구분해 정책을 재확인.

## 5. 확인한 공식 정책·출처 링크

- Oracle's Elixir 다운로드: https://oracleselixir.com/tools/downloads/
- Oracle's Elixir 기존 데이터 페이지: https://lol.timsevenhuysen.com/matchdata/
- Riot LoL 개발자 가이드(Data Dragon 및 제품 고지): https://developer.riotgames.com/docs/lol
- Riot 개발자 일반 정책: https://developer.riotgames.com/policies/general
- Riot 지식재산 이용 정책(한국어): https://www.riotgames.com/ko/legal
- Riot 서비스 약관: https://www.riotgames.com/en/terms-of-service
- Riot API 이용약관: https://support-developer.riotgames.com/hc/en-us/articles/22698917218323-API-Terms-and-Conditions
- Riot 패치 노트: https://www.leagueoflegends.com/ko-kr/news/game-updates/
- LCK 2025 개편 발표: https://lolesports.com/ko-KR/news/2025-lck-new-format/
- 피어리스 적용 확대 발표: https://lolesports.com/en-PH/news/fearless-draft-takes-over-2025
