from pathlib import Path
import ast, json
root = Path(__file__).resolve().parents[1]
app = root / "app.py"
text = app.read_text(encoding="utf-8") if app.exists() else ""
checks = {
    "app_exists": app.exists(),
    "syntax": False,
    "six_menus_preserved": all(s in text for s in ["선수 분석", "팀 분석", "챔피언·피어리스", "챔피언 조건 탐색", "Fearless Champion Insight", "AI 질문·답변"]),
    "navigation_preserved": "lck_pending_menu" in text and "lck_main_menu" in text,
    "metric_card_fix_preserved": "overflow-wrap: anywhere" in text and "min-height: 124px" in text,
    "chat_styles": "/* Stage 05-10F:" in text and '[data-testid="stChatMessage"]' in text,
    "chat_input_styles": '[data-testid="stChatInput"]:focus-within' in text,
    "source_expander_styles": '[data-testid="stExpander"] a' in text,
    "search_form_styles": '[data-testid="stForm"]' in text,
    "mobile_style": "@media (max-width: 700px)" in text,
    "source_disclaimer": "Oracle" in text and "Riot Games" in text,
    "no_data_or_rag_reimplementation": "chromadb.PersistentClient" not in text and "ChatOpenAI(" not in text,
}
try:
    ast.parse(text)
    checks["syntax"] = True
except SyntaxError:
    pass
passed = sum(checks.values())
report = {"stage":"05-10F", "status":"offline_pass_browser_pending" if passed==len(checks) else "offline_failed", "passed":passed, "total":len(checks), "checks":checks, "not_checked":["Actual Streamlit layout", "Chat and search interaction regression", "Mobile browser layout"], "writes":["reports/05_10F_chat_search_validation.json"]}
path=root/'reports/05_10F_chat_search_validation.json'
path.parent.mkdir(exist_ok=True)
path.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
print(f"[05-10F] offline_checks: {passed}/{len(checks)}")
print("[05-10F] report: reports/05_10F_chat_search_validation.json")
raise SystemExit(0 if passed==len(checks) else 1)
