#!/usr/bin/env python3
"""earn_dates.py - 실적 공시일 목록(코드·날짜·공시명·접수번호). 실적 발표 후 주가 연구용.
DART list.json 을 하루 단위로 조회: 공정공시(I002, 영업(잠정)실적) · 수시공시(I001, 매출액·손익구조 변동) · 정기공시(A). 금액은 fin_q 사용.
사용: python earn_dates.py 20260101 20261224 out.json   환경 DART_API_KEY
"""
import concurrent.futures as cf, datetime, json, os, sys, time, requests

K = os.environ["DART_API_KEY"].strip(); a, b, out = sys.argv[1:4]
KEY = {"I002": ("영업(잠정)실적",), "I001": ("손익구조",), "A": ("분기보고서", "반기보고서", "사업보고서")}


def page(d, ty, n):
    p = dict(crtfc_key=K, bgn_de=d, end_de=d, page_no=n, page_count=100, last_reprt_at="N")
    p["pblntf_ty" if len(ty) == 1 else "pblntf_detail_ty"] = ty
    for k in range(5):
        try:
            j = requests.get("https://opendart.fss.or.kr/api/list.json", params=p, timeout=60).json()
            if j.get("status") in ("000", "013"): return j
            if j.get("status") == "020": sys.exit("DART 일일 한도 초과")
        except Exception as e:
            print("재시도", d, ty, n, type(e).__name__, flush=True)
        time.sleep(2 * (k + 1))
    raise RuntimeError(f"실패 {d} {ty} {n}")


def day(d):
    R = []
    for ty, ks in KEY.items():
        n = 1
        while True:
            j = page(d, ty, n)
            for x in j.get("list") or []:
                if x.get("stock_code") and x.get("corp_cls") in ("Y", "K") and any(w in x["report_nm"] for w in ks):
                    R.append([x["stock_code"], x["rcept_dt"], ty, x["report_nm"].strip(), x["rcept_no"]])
            if n >= int(j.get("total_page") or 1): break
            n += 1
    return R


D0, D1 = (datetime.datetime.strptime(x, "%Y%m%d") for x in (a, b))
days = [(D0 + datetime.timedelta(i)).strftime("%Y%m%d") for i in range((D1 - D0).days + 1) if (D0 + datetime.timedelta(i)).weekday() < 5]
with cf.ThreadPoolExecutor(4) as ex: rows = [r for L in ex.map(day, days) for r in L]
json.dump(dict(cols=["code", "date", "type", "name", "rcept_no"], range=[a, b], rows=rows), open(out, "w"), ensure_ascii=False)
print("완료", len(days), "일", len(rows), "건")
