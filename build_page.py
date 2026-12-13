"""결과 페이지 만들기: run.py 결과(data/result.json, data/check.json)를 docs/index.html 에 넣는다.

사용법: python run.py → python run.py --check → python build_page.py
"""
import json

with open("data/result.json", encoding="utf-8") as f:
    result = json.load(f)
with open("data/check.json", encoding="utf-8") as f:
    check = json.load(f)
with open("docs/template.html", encoding="utf-8") as f:
    html = f.read()

# 숫자는 소수 4자리로 줄여 파일 크기를 줄인다
def slim(x):
    if isinstance(x, float):
        return round(x, 4)
    if isinstance(x, list):
        return [slim(v) for v in x]
    if isinstance(x, dict):
        return {k: slim(v) for k, v in x.items()}
    return x

html = html.replace("/*DATA*/null", json.dumps(slim(result), ensure_ascii=False))
html = html.replace("/*CHECK*/null", json.dumps(slim(check), ensure_ascii=False))
with open("docs/index.html", "w", encoding="utf-8") as f:
    f.write(html)
print("docs/index.html 을 만들었습니다.")
