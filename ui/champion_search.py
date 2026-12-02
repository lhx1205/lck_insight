"""05-9: conservative natural-language champion discovery.

Read-only RAG1/RAG2. Explicit role constraints from Riot metadata;
skill predicates require exact supporting text and a model verdict.
A candidate without indexed detail or validated support is UNKNOWN, never MATCH.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

import streamlit as st

ROLES = {
    '마법사': 'Mage', '메이지': 'Mage', 'mage': 'Mage',
    '암살자': 'Assassin', 'assassin': 'Assassin',
    '전사': 'Fighter', 'fighter': 'Fighter',
    '탱커': 'Tank', 'tank': 'Tank',
    '원거리 딜러': 'Marksman', '원딜': 'Marksman', 'marksman': 'Marksman',
    '서포터': 'Support', '지원형': 'Support', 'support': 'Support',
}
SKILLS = {'이동기': ['이동기', '돌진', '도약', '순간이동', '이동 스킬', '질주', '점멸', '순간 이동'],
          '보호막': ['보호막', '실드'],
          '회복': ['회복', '치유'],
          '기절': ['기절', '스턴'],
          '은신': ['은신', '투명'],
          '끌어당김': ['끌어당김', '끌어당기는', '당겨'],
          '군중 제어': ['군중 제어', 'cc기']}


def parse_conditions(question: str) -> dict:
    text = ' '.join(question.strip().split())
    if not text:
        return {'status':'unsupported', 'reason':'검색 조건을 입력해 주세요.'}
    if re.search(r'아닌|제외|빼고|없[는고]|못하|않는|~|보다|이상|이하|이면서.*또는', text):
        return {'status':'unsupported','reason':'부정·수치 비교·복잡한 괄호 논리는 아직 지원하지 않습니다.'}
    lower = text.casefold()
    found_roles = sorted({val for key,val in ROLES.items() if (key in text if re.search(r'[가-힣]', key) else bool(re.search(r'\b'+re.escape(key)+r'\b',lower)))})
    found_skills = [name for name,terms in SKILLS.items() if any(term in lower for term in terms)]
    if not found_roles and not found_skills:
        return {'status':'unsupported','reason':'지원 조건: 역할군(마법사/암살자/전사/탱커/원딜/서포터), 스킬(이동기/보호막/회복/기절/은신/끌어당김/군중 제어)'}
    # Multiple skill conditions + OR requires a full Boolean parser. Fail closed.
    has_or = bool(re.search(r'또는|혹은|\bor\b', lower))
    if has_or and (found_skills or not found_roles or len(found_roles)<2):
        return {'status':'unsupported','reason':'OR는 현재 역할군 두 종류 이상에 대해서만 지원합니다. 스킬 OR는 지원하지 않습니다.'}
    if len(found_roles)>1 and not has_or:
        return {'status':'unsupported','reason':'여러 역할군 조건에는 “또는”을 명시해 주세요.'}
    return {'status':'parsed', 'roles':found_roles,'role_operator':'OR' if has_or else 'AND',
            'skills':found_skills,'skill_operator':'AND', 'original':text}


def role_matches(tags: str, parsed: dict) -> bool:
    roles = parsed['roles']
    if not roles:
        return True
    present = {x.strip().casefold() for x in re.split(r'[,;| ]+', str(tags)) if x.strip()}
    tests = [x.casefold() in present for x in roles]
    return any(tests) if parsed['role_operator']=='OR' else all(tests)


def load_catalog(root: Path) -> list[dict]:
    import chromadb
    chroma = chromadb.PersistentClient(path=str(root/'data/chroma'))
    col = chroma.get_collection('lck_champion_meta')
    data = col.get(include=['metadatas'])
    if col.count()!=173 or len(data['ids'])!=173:
        raise RuntimeError('champion_catalog_unavailable')
    records=[]
    for item_id, md in zip(data['ids'],data['metadatas']):
        md=md or {}
        if item_id != 'champion:'+str(md.get('champion_id','')):
            continue
        records.append({'item_id':item_id,'champion_id':md['champion_id'],
                        'name':md.get('name_ko') or md['champion_id'], 'tags':md.get('tags',''),
                        'version':md.get('data_version','')})
    if len(records)!=173:
        raise RuntimeError('champion_catalog_invalid')
    return records


def load_detail_chunks(root: Path, champion_id: str) -> list[dict]:
    import chromadb
    client=chromadb.PersistentClient(path=str(root/'data/chroma'))
    col=client.get_collection('lck_official_docs')
    result=col.get(where={'$and':[{'document_type':'champion_detail'}, {'champion_id':champion_id}]},
                   include=['documents','metadatas'])
    docs=[]
    for cid,body,md in zip(result['ids'],result['documents'],result['metadatas']):
        md=md or {}
        if body and md.get('champion_id')==champion_id and (md.get('source_url') or md.get('source_file')):
            docs.append({'evidence_id':cid,'text':body,'title':md.get('title') or champion_id,
                         'source_url':md.get('source_url') or '', 'source_file':md.get('source_file') or ''})
    return docs[:5]


def verify_skill(model, champion: dict, skills: list[str], evidence: list[dict]) -> dict:
    """One verdict per champion. Exact quote is necessary, never sufficient semantic guarantee."""
    if not evidence:
        return {'status':'unknown','reason':'indexed_detail_missing','sources':[]}
    request={'champion_id':champion['champion_id'],'skills':skills,
             'evidence':[{'evidence_id':e['evidence_id'],'text':e['text'][:4000]} for e in evidence]}
    system=('너는 Riot 챔피언 스킬 공식 설명 검증자다. JSON만 출력한다. '
            '{"verdicts":[{"skill":"요구된 조건", "verdict":"match|no_match|unknown", '
            '"evidence_id":"근거 ID 또는 빈 문자열", "support_quote":"원문에 그대로 있는 짧은 연속 구절"}]} '
            '조건별 verdict를 하나씩 반환한다. 스킬의 이동 효과는 실제 이동/돌진/도약 등 설명이 필요하다. '
            '대상에게 피해를 주는 것만으로 이동기로 판정하지 않는다. 추측은 unknown. '
            '현재 Data Dragon 버전을 역사적 패치로 소급하지 않는다.')
    response=model.invoke([('system',system),('human',json.dumps(request,ensure_ascii=False))])
    raw=response.content
    if not isinstance(raw,str):
        return {'status':'unknown','reason':'non_text_response','sources':[]}
    raw=re.sub(r'^```(?:json)?\s*|\s*```$', '', raw.strip(), flags=re.I)
    try: payload=json.loads(raw)
    except (ValueError, TypeError):
        return {'status':'unknown','reason':'invalid_json','sources':[]}
    verdicts=payload.get('verdicts',[]) if isinstance(payload,dict) else []
    if not isinstance(verdicts,list) or len(verdicts)!=len(skills):
        return {'status':'unknown','reason':'invalid_schema','sources':[]}
    indexed={e['evidence_id']:e for e in evidence}
    covered=set()
    sources=[]
    for x in verdicts:
        if not isinstance(x,dict) or x.get('skill') not in skills or x['skill'] in covered:
            return {'status':'unknown','reason':'invalid_skill_verdict','sources':[]}
        covered.add(x['skill'])
        if x.get('verdict')=='no_match':
            return {'status':'no_match','reason':'model_rejected','sources':[]}
        if x.get('verdict')!='match':
            return {'status':'unknown','reason':'not_verified','sources':[]}
        eid=x.get('evidence_id')
        quote=x.get('support_quote')
        if not isinstance(eid,str) or eid not in indexed or not isinstance(quote,str) or len(quote.strip())<8:
            return {'status':'unknown','reason':'missing_quote_or_source','sources':[]}
        if ' '.join(quote.split()) not in ' '.join(indexed[eid]['text'].split()):
            return {'status':'unknown','reason':'quote_mismatch','sources':[]}
        if not any(token in quote.casefold() for token in SKILLS[x['skill']]):
            return {'status':'unknown','reason':'quote_does_not_include_skill_signal','sources':[]}
        sources.append({'skill':x['skill'],'evidence_id':eid,'quote':quote,'title':indexed[eid]['title'],
                        'source_url':indexed[eid]['source_url'],'source_file':indexed[eid]['source_file']})
    return {'status':'match','reason':'quote_and_id_verified_pending_semantic_review','sources':sources}


def search_champions(root: Path, parsed: dict, limit: int=10, max_verify: int=30) -> dict:
    catalog=load_catalog(root)
    candidates=[c for c in catalog if role_matches(c['tags'],parsed)]
    results=[]
    unknown=0
    checked=0
    if not parsed['skills']:
        for c in candidates:
            results.append({**c,'status':'match','sources':[]})
        return {'matches':results[:limit],'total_matches':len(results),'candidates':len(candidates),
                'checked':len(candidates),'unknown':0,'truncated':False, 'source_type':'Riot Data Dragon metadata'}
    from dotenv import load_dotenv
    from langchain_openai import ChatOpenAI
    load_dotenv(root/'.env')
    key=os.getenv('GMS_KEY','').strip()
    if not key:
        raise RuntimeError('gms_configuration_missing')
    model=ChatOpenAI(model=os.getenv('GMS_PROMPT3_MODEL','').strip() or 'gpt-6.1-sol',
                    api_key=key,base_url=os.getenv('GMS_BASE_URL','https://gms.ssafy.io/gmsapi/api.openai.com/v1/'),
                    timeout=90,max_retries=1)
    # Restrict results only to checked candidates. If capped, report incomplete coverage.
    for c in candidates[:max_verify]:
        checked+=1
        try:
            verdict=verify_skill(model,c,parsed['skills'],load_detail_chunks(root,c['champion_id']))
        except Exception:
            verdict={'status':'unknown','sources':[]}
        if verdict['status']=='match':
            results.append({**c,'status':'match','sources':verdict['sources']})
        elif verdict['status']=='unknown':
            unknown+=1
    return {'matches':results[:limit],'total_matches':len(results),'candidates':len(candidates),
            'checked':checked,'unknown':unknown,'truncated':len(candidates)>checked,
            'source_type':'Riot indexed champion detail + quote checks'}


def go_to_champion_chat(item_id: str) -> None:
    """Widget callback runs before the next script rerun creates sidebar radio."""
    st.session_state['selected_item_id'] = item_id
    st.session_state['lck_chat_scope'] = '선택 챔피언'
    st.session_state['lck_pending_menu'] = 'AI 질문·답변'


def render(root: Path) -> None:
    st.subheader('자연어 챔피언 조건 탐색')
    st.caption('173개 Riot 챔피언 항목을 기준으로 역할군을 정확히 확인하고, 스킬 조건은 공식 상세 문서와 근거 구절을 검증합니다.')
    question=st.text_input('찾고 싶은 챔피언 조건',placeholder='예: 이동기가 있는 마법사 챔피언을 찾아줘',key='lck_champion_search_input')
    st.caption('지원: 마법사·암살자·전사·탱커·원딜·서포터, 이동기·보호막·회복·기절·은신·끌어당김·군중 제어. 역할군 OR / 스킬 AND.')
    if st.button('조건 검색',type='primary',key='lck_champion_search_button'):
        parsed=parse_conditions(question)
        if parsed['status']!='parsed':
            st.warning(parsed['reason'])
            st.session_state.pop('lck_champion_search_result',None)
        else:
            with st.spinner('역할군 필터 → 공식 스킬 근거 확인 중 (스킬 조건은 GMS 호출)'):
                try:
                    result=search_champions(root,parsed)
                    st.session_state['lck_champion_search_result']={'question':question,'parsed':parsed,'result':result}
                except Exception:
                    st.error('검색 근거 또는 GMS 설정을 확인해 주세요. 기존 데이터는 변경되지 않았습니다.')
                    st.session_state.pop('lck_champion_search_result',None)
    saved=st.session_state.get('lck_champion_search_result')
    if not saved:
        return
    if saved['question']!=question:
        st.info('검색 조건이 변경되었습니다. 조건 검색 버튼을 다시 눌러 주세요.')
        return
    result=saved['result']
    st.write(f"검사 후보 {result['checked']}/{result['candidates']}개 · 확인된 조건 일치 {result['total_matches']}개 · 근거 부족 {result['unknown']}개")
    if result['truncated']:
        st.warning('전체 후보를 검사하지 못한 부분 결과입니다.')
    if saved['parsed']['skills']:
        st.caption('스킬 결과는 원문 구절 및 인용 ID 구조 검사 통과 기준입니다. 의미적 타당성은 추가 검토 대상입니다.')
    matches=result['matches']
    if not matches:
        st.info('현재 검증된 조건 일치 챔피언이 없습니다. 이는 해당 유형의 챔피언이 없다는 확정 판정은 아닙니다.')
        return
    for entry in matches:
        with st.expander(f"{entry['name']} ({entry['champion_id']}) · {entry['tags']}"):
            st.caption(f"Data Dragon 메타 버전: {entry['version']} · 항목: {entry['item_id']}")
            for s in entry['sources']:
                st.write(f"{s['skill']}: “{s['quote']}”")
                if s['source_url']:
                    st.markdown(f"[공식 자료 링크]({s['source_url']})")
                elif s['source_file']:
                    st.caption(f"근거 파일: {s['source_file']}")
            st.button(
                '이 챔피언 선택 후 AI 채팅으로 이동',
                key=f"pick_{entry['champion_id']}",
                on_click=go_to_champion_chat,
                args=(entry['item_id'],),
            )
    if result['total_matches']>len(matches):
        st.caption(f"최초 {len(matches)}개를 표시했습니다. 조건 일치 전체 {result['total_matches']}개 중 일부만 표시됩니다.")
    st.caption('검색 결과 선택은 챔피언별 대화 공간으로 연결됩니다. 챔피언 RAG 상세 질문 처리는 기존 채팅 파이프라인의 지원 범위를 따릅니다.')
