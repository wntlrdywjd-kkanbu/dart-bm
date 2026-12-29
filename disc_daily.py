#!/usr/bin/env python3
"""disc_daily.py - 전 종목 단일판매·공급계약 '체결' 공시를 날짜로 모아 최근 것만 보관(매수 후보 보드 탭 ① '실제 주문' 표시용). Actions 에서만 실행(DART_API_KEY 필요).
  python disc_daily.py --days 10      평일 저녁 자동 실행(그날까지 새로 나온 것만 원문을 읽음)
  python disc_daily.py --days 470     처음 한 번 채우기
출력 disc/orders.json.gz {"asof": YYYYMMDD, "o": {code: [[접수일, 상대방, 금액(억), 매출 대비 %, 접수번호], ...최신순]}}  (정정·해지 공시는 빼고, 470일 지난 것은 지움)"""
import argparse, concurrent.futures as cf, datetime, os, re
import dart_bm as D
from disc_bulk import CF, extra, load, save

F = "disc/orders.json.gz"; KEEP = 470


def listing(b, e):   # 회사 지정 없이 조회하면 한 번에 석 달까지
    out, page = [], 1
    while True:
        j = D.get_json("list.json", bgn_de=b, end_de=e, pblntf_detail_ty="I001", page_no=page, page_count=100)
        if j.get("status") != "000":
            if j.get("status") != "013":
                print("list", b, e, page, j.get("status"), j.get("message"))
            return out
        out += [x for x in j["list"] if x.get("stock_code") and re.search(r"단일판매|공급계약", x["report_nm"]) and not re.search(r"정정|해지", x["report_nm"])]
        if page >= int(j.get("total_page", 1) or 1):
            return out
        page += 1


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--days", type=int, default=10); a = ap.parse_args()
    now = (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=9)).date(); fmt = lambda d: d.strftime("%Y%m%d"); st = load(F).get("o", {}); have = {x[4] for v in st.values() for x in v}
    old = {x["no"]: x for v in load(CF).values() for x in v if x["kind"] == "체결" and "err" not in x}   # disc_bulk 가 이미 읽은 원문
    d, w = now - datetime.timedelta(days=a.days), []
    while d <= now:
        e = min(d + datetime.timedelta(days=29), now); w.append((fmt(d), fmt(e))); d = e + datetime.timedelta(days=1)
    with cf.ThreadPoolExecutor(3) as ex:
        L = {x["rcept_no"]: x for y in ex.map(lambda z: listing(*z), w) for x in y}
    todo = [x for no, x in L.items() if no not in have]; print("체결 공시", len(L), "새로 읽을 것", len(todo))

    def one(x):
        no = x["rcept_no"]; r = old.get(no)
        if r is None:
            try:
                t = D.to_text(D.fetch_doc(no)); r = {**extra(t), **(D.parse_contract(t) or {})}
            except RuntimeError as e:
                print(no, str(e)[:80]); return None
        return x["stock_code"], [x["rcept_dt"], (r.get("party") or "")[:40], round((r.get("amt") or 0) / 1e8, 1), r.get("pct") or 0, no]
    with cf.ThreadPoolExecutor(4) as ex:
        for z in ex.map(one, todo):
            if z:
                st.setdefault(z[0], []).append(z[1])
    lim = fmt(now - datetime.timedelta(days=KEEP)); st = {c: sorted((x for x in v if x[0] >= lim), reverse=True) for c, v in sorted(st.items())}; st = {c: v for c, v in st.items() if v}
    save(F, {"asof": fmt(now), "o": st}); print("보관", len(st), "종목", sum(map(len, st.values())), "건, 가장 최근", max(v[0][0] for v in st.values()))


if __name__ == "__main__":
    main()
