#!/usr/bin/env python3
"""disc_bulk.py - 여러 종목의 단일판매·공급계약 공시(상대방·금액·계약명)와 최대주주 지분율을 한꺼번에 수집. Actions 에서만 실행(DART_API_KEY 필요).
입력  disc/codes.txt (종목코드 한 줄에 하나), fin_q/corp_map.json
출력  disc/contracts.json.gz {code: [{no, dt(접수일), nm, kind, party, amt, pct, what, rel, area, same, start, end, date}]}
      disc/holders.json.gz   {code: {"2024-11011": 최대주주·특수관계인 합계 지분율(보통주, %)}}
중간에 멈춰도(시간·호출 한도) 받은 것은 저장하고, 다시 실행하면 이어받는다."""
import argparse, concurrent.futures as cf, datetime, gzip, json, os, re, threading, time
import dart_bm as D
from dart_bm import _cells, _num, norm

OUT = "disc"; CF, HF = f"{OUT}/contracts.json.gz", f"{OUT}/holders.json.gz"
lock, calls = threading.Lock(), [0]


def load(f):
    return json.load(gzip.open(f, "rt", encoding="utf-8")) if os.path.exists(f) else {}


def save(f, o):
    with gzip.open(f + ".tmp", "wt", encoding="utf-8") as h:
        json.dump(o, h, ensure_ascii=False)
    os.replace(f + ".tmp", f)


def tick(n=1):
    with lock:
        calls[0] += n


def extra(lines):   # parse_contract 가 읽지 않는 칸
    o = {}
    for l in lines:
        if not l.startswith("|"):
            continue
        cs = _cells(l)
        if len(cs) < 2:
            continue
        lab, val = norm(" ".join(cs[:-1])), cs[-1].strip()
        if not val or val == "-":
            continue
        for k, pat in (("what", r"체결계약명|계약내용"), ("gu", r"계약구분"), ("rel", r"회사와의관계|회사와의?관계"), ("area", r"판매.?공급지역"), ("same", r"동종계약"), ("biz", r"주요사업"), ("hide", r"유보사유")):
            if k not in o and re.search(pat, lab):
                o[k] = val[:80]
        if re.search(r"계약상대", lab) and "party" not in o:
            o["party"] = val[:60]
    return o


def contracts(cc, bgn, end, have):
    items, page = {}, 1
    while True:
        tick(); j = D.get_json("list.json", corp_code=cc, bgn_de=bgn, end_de=end, pblntf_ty="I", page_no=page, page_count=100)
        if j.get("status") != "000":
            break
        for it in j.get("list", []):
            if re.search(r"단일판매|공급계약", it["report_nm"]):
                items[it["rcept_no"]] = it
        if page >= int(j.get("total_page", 1) or 1):
            break
        page += 1
    out = []
    for no, it in sorted(items.items()):
        if no in have:
            out.append(have[no]); continue
        nm = it["report_nm"].strip(); r = dict(no=no, dt=it["rcept_dt"], nm=nm[:40], kind="해지" if "해지" in nm else "정정" if "정정" in nm else "체결")
        try:
            tick(); lines = D.to_text(D.fetch_doc(no)); lines = lines if isinstance(lines, list) else lines.split("\n")
            r.update({k: v for k, v in (D.parse_contract(lines) or {}).items() if k != "rev"}); r.update({k: v for k, v in extra(lines).items() if k not in r})
        except RuntimeError as e:
            r["err"] = str(e)[:60]
        out.append(r)
    return out


def holder(cc, y, rc):
    tick(); j = D.get_json("hyslrSttus.json", corp_code=cc, bsns_year=str(y), reprt_code=rc)
    if j.get("status") != "000":
        return None
    com = [x for x in j["list"] if "우선" not in (x.get("stock_knd") or "")]
    tot = [_num(x.get("trmend_posesn_stock_qota_rt")) for x in com if norm(x.get("nm")) in ("계", "합계", "총계")]
    tot = [v for v in tot if v is not None]
    if tot:
        return max(tot)
    v = [_num(x.get("trmend_posesn_stock_qota_rt")) for x in com]; v = [x for x in v if x is not None]
    return round(sum(v), 2) if v else None


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--from", dest="bgn", default="20210701"); ap.add_argument("--max-calls", type=int, default=12000); ap.add_argument("--max-minutes", type=float, default=80); ap.add_argument("--workers", type=int, default=4); a = ap.parse_args()
    codes = [x.strip() for x in open(f"{OUT}/codes.txt") if x.strip()]; cm = json.load(open("fin_q/corp_map.json", encoding="utf-8")); C, H = load(CF), load(HF); t0 = time.time(); end = datetime.date.today().strftime("%Y%m%d")
    miss = [c for c in codes if c not in cm]; print("종목", len(codes), "회사코드 없음", miss)
    if miss:
        tick(); full = {x["stock_code"]: x for x in D.load_corps() if x["stock_code"]}; cm.update({c: full[c] for c in miss if c in full})
    this = datetime.date.today().year; reps = [(y, rc) for y in range(2023, this + 1) for rc in ("11011", "11012")]; reps = [(y, rc) for y, rc in reps if not (y == this and rc == "11011")]
    stop = lambda: calls[0] >= a.max_calls or time.time() - t0 > a.max_minutes * 60
    def job(c):
        if stop() or c not in cm:
            return c, None, None
        cc = cm[c]["corp_code"]
        try:
            k = contracts(cc, a.bgn, end, {x["no"]: x for x in C.get(c, []) if "err" not in x}); h = dict(H.get(c, {}))
            for y, rc in reps:
                if f"{y}-{rc}" not in h:
                    v = holder(cc, y, rc)
                    if v is not None:
                        h[f"{y}-{rc}"] = v
            return c, k, h
        except RuntimeError as e:
            print(c, str(e)[:100], flush=True); return c, None, None
    todo = [c for c in codes if c not in C or c not in H] + [c for c in codes if c in C and c in H]; n = 0
    with cf.ThreadPoolExecutor(a.workers) as ex:
        for c, k, h in ex.map(job, todo):
            if k is None:
                continue
            C[c], H[c] = k, h; n += 1
            if n % 40 == 0:
                save(CF, C); save(HF, H); print(n, "종목", calls[0], "호출", round((time.time() - t0) / 60, 1), "분", flush=True)
    save(CF, C); save(HF, H); al = [x for v in C.values() for x in v]
    print(f"끝: {len(C)}/{len(codes)}종목 · 공시 {len(al)} · 금액 있음 {sum('amt' in x for x in al)} · 상대방 있음 {sum('party' in x for x in al)} · 오류 {sum('err' in x for x in al)} · 지분율 있는 종목 {sum(bool(v) for v in H.values())} · 호출 {calls[0]} · {round((time.time() - t0) / 60, 1)}분")


if __name__ == "__main__":
    main()
