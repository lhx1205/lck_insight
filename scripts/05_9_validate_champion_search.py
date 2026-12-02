#!/usr/bin/env python3
"""05-9 offline contract tests: no GMS calls, Chroma writes or user data changes."""
import ast, importlib.util, json, sys, types
from pathlib import Path
from datetime import datetime,timezone
ROOT=Path(__file__).resolve().parent.parent

def main():
    app=ROOT/'app.py'; ui=ROOT/'ui/champion_search.py'; chat=ROOT/'ui/ai_chat.py'
    checks={}
    checks['files_present']=all(p.is_file() for p in [app,ui,chat])
    checks['syntax']=all(ast.parse(p.read_text(encoding='utf-8')) is not None for p in [app,ui])
    apptext=app.read_text(encoding='utf-8'); uitext=ui.read_text(encoding='utf-8')
    checks['menu_connected']='from ui.champion_search import render' in apptext and '"챔피언 조건 탐색"' in apptext
    checks['selected_chat_handoff']=all(t in uitext for t in ['selected_item_id', 'lck_main_menu', 'chat_histories']) if False else all(t in uitext for t in ['selected_item_id', 'lck_main_menu', 'lck_chat_scope'])
    checks['no_chroma_write']=not any(t in uitext for t in ['col.upsert(', 'col.delete(', 'col.add(', 'collection.upsert(', 'collection.delete(', 'collection.add('])
    checks['no_source_file_write']='write_text(' not in uitext and 'to_csv(' not in uitext
    checks['actual_index_used']='lck_champion_meta' in uitext and 'lck_official_docs' in uitext
    checks['citation_check']='quote_mismatch' in uitext and 'missing_quote_or_source' in uitext
    stub=types.ModuleType('streamlit'); sys.modules['streamlit']=stub
    spec=importlib.util.spec_from_file_location('lck_05_9_test',ui)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    p=module.parse_conditions
    checks['role_parse']=p('마법사 챔피언 찾아줘')['roles']==['Mage']
    checks['role_or']=p('마법사 또는 암살자 챔피언 찾아줘')['role_operator']=='OR'
    checks['skill_parse']=p('이동기가 있는 마법사')['skills']==['이동기']
    checks['unsupported_negative']=p('이동기가 없는 마법사')['status']=='unsupported'
    checks['unsupported_unknown']=p('정글 승률 60% 이상')['status']=='unsupported'
    checks['unsupported_skill_or']=p('이동기 또는 보호막')['status']=='unsupported'
    checks['role_exact']=module.role_matches('Mage,Support',p('마법사')) and not module.role_matches('Fighter',p('마법사'))
    c={'champion_id':'Ahri'}; skills=['이동기']; eid='e1'
    evidence=[{'evidence_id':eid,'text':'이 기술로 적을 향해 돌진하여 피해를 입힙니다.', 'title':'아리', 'source_url':'https://example.org', 'source_file':''}]
    class Model:
        def __init__(self,response):self.response=response
        def invoke(self,_):return types.SimpleNamespace(content=self.response)
    good=json.dumps({'verdicts':[{'skill':'이동기','verdict':'match','evidence_id':eid,'support_quote':'적을 향해 돌진하여 피해를 입힙니다.'}]},ensure_ascii=False)
    forged=json.dumps({'verdicts':[{'skill':'이동기','verdict':'match','evidence_id':eid,'support_quote':'순간이동하여 대상에게 피해를 입힙니다.'}]},ensure_ascii=False)
    irrelevant=json.dumps({'verdicts':[{'skill':'이동기','verdict':'match','evidence_id':eid,'support_quote':'이 기술로 적을 향해'}]},ensure_ascii=False)
    checks['quote_valid']=module.verify_skill(Model(good),c,skills,evidence)['status']=='match'
    checks['quote_forged_excluded']=module.verify_skill(Model(forged),c,skills,evidence)['status']=='unknown'
    checks['quote_semantics_guard']=module.verify_skill(Model(irrelevant),c,skills,evidence)['status']=='unknown'
    checks['missing_evidence_unknown']=module.verify_skill(Model(good),c,skills,[])['status']=='unknown'
    passed=sum(checks.values()); total=len(checks)
    output={'stage':'05-9','status':'offline_pass_ui_and_live_api_pending' if passed==total else 'offline_failed',
            'checked_at_utc':datetime.now(timezone.utc).isoformat(),'passed':passed,'total':total,'checks':checks,
            'not_checked':['Real 173-record Chroma metadata schema','Live GMS skill verdict correctness','Streamlit handoff and chat-history restoration','Semantic entailment of source quotes'],
            'writes':['reports/05_9_champion_search_validation.json']}
    dest=ROOT/'reports/05_9_champion_search_validation.json'; dest.parent.mkdir(exist_ok=True)
    dest.write_text(json.dumps(output,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(f'[05-9] offline_checks: {passed}/{total}')
    print('[05-9] report: reports/05_9_champion_search_validation.json')
    return 0 if passed==total else 1

if __name__=='__main__':raise SystemExit(main())
