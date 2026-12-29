#!/usr/bin/env python3
"""disc_big.py - '회사가 바뀌는 공시'(다른 회사 인수, 기술이전, 경영권 변경) 과거 전체를 모음. 백테스트용, Actions 에서만 실행(DART_API_KEY 필요).
  python disc_big.py list --from 20240101       제목 목록 → disc/big_list.json.gz [[접수일, 종목코드, 이름, 접수번호, 제목], ...]
  python disc_big.py body --max-calls 6000      목록 중 인수·기술이전·경영권 변경의 원문 앞부분 → disc/big_body.json.gz {접수번호: [줄, ...]}  (이어받기)"""
import argparse, concurrent.futures as cf, datetime, re, time
import dart_bm as D
from disc_bulk import load, save

LF, BF = "disc/big_list.json.gz", "disc/big_body.json.gz"
KEEP = re.compile(r"타법인|기술이전|기술수출|라이선스|라이센스|최대주주|양수도|영업양수|유상증자|투자판단|합병|경영권|주식교환|신규사업|조회공시|현저한시황|풍문")
BODY = re.compile(r"타법인.{0,12}(취득|양수)|기술이전|기술수출|라이선스|라이센스|최대주주변경을수반하는주식양수도계약체결|경영권변경등에관한계약체결|투자판단관련주요경영사항(\(자회사의주요경영사항\))?$")   # 제목에 다른 내용(임상·허가 등)이 적힌 것은 원문을 안 봄


def listing(a):
    """석 달씩 나눠 첫 쪽으로 쪽수를 알아낸 뒤 나머지 쪽을 여러 개 동시에 받음. 석 달마다 저장, 다시 돌리면 저장된 날짜 뒤부터."""
    old = load(LF); out = {x[3]: x for x in old} if old else {}; done = max((x[0] for x in out.values()), default=""); b = datetime.datetime.strptime(a.bgn, "%Y%m%d").date(); end = datetime.date.today(); n = 0; t0 = time.time()
    if done:
        b = datetime.datetime.strptime(done, "%Y%m%d").date()
    def one(q):
        return D.get_json("list.json", bgn_de=q[0], end_de=q[1], pblntf_detail_ty=q[2], page_no=q[3], page_count=100)
    with cf.ThreadPoolExecutor(6) as ex:
        while b <= end:
            e = min(b + datetime.timedelta(days=88), end); f = [b.strftime("%Y%m%d"), e.strftime("%Y%m%d")]; h = list(ex.map(one, [(*f, ty, 1) for ty in ("I001", "B001")])); q = [(*f, ty, p) for ty, j in zip(("I001", "B001"), h) for p in range(2, int(j.get("total_page", 1) or 1) + 1)]; n += 2 + len(q)
            for j in h + list(ex.map(one, q)):
                for x in j.get("list") or []:
                    if x.get("stock_code") and x.get("corp_cls") in ("Y", "K") and KEEP.search(x["report_nm"].replace(" ", "")):
                        out[x["rcept_no"]] = [x["rcept_dt"], x["stock_code"], x["corp_name"], x["rcept_no"], " ".join(x["report_nm"].split())]
            save(LF, sorted(out.values())); print(b, e, "모음", len(out), "호출", n, round((time.time() - t0) / 60, 1), "분", flush=True); b = e + datetime.timedelta(days=1)


def body(a):
    L = load(LF); B = load(BF); t0 = time.time(); todo = [x for x in L if BODY.search(x[4].replace(" ", "")) and not re.search(r"정정|해지|철회", x[4]) and x[3] not in B]; print("원문 볼 것", len(todo), flush=True); todo = todo[:a.max_calls]

    def one(x):
        if time.time() - t0 > a.max_minutes * 60:
            return x[3], None
        try:
            t = D.to_text(D.fetch_doc(x[3])); t = t if isinstance(t, list) else t.split("\n"); return x[3], [l.strip()[:220] for l in t if l.strip()][:70]
        except RuntimeError as e:
            if "020" in str(e):
                raise
            return x[3], ["ERR " + str(e)[:80]]
    with cf.ThreadPoolExecutor(6) as ex:
        for k, (no, t) in enumerate(ex.map(one, todo), 1):
            if t is not None:
                B[no] = t
            if k % 300 == 0:
                save(BF, B); print(k, round((time.time() - t0) / 60, 1), "분", flush=True)
    save(BF, B); print("원문", len(B))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("mode", choices=["list", "body"]); ap.add_argument("--from", dest="bgn", default="20240101"); ap.add_argument("--max-calls", type=int, default=6000); ap.add_argument("--max-minutes", type=float, default=45); a = ap.parse_args(); (listing if a.mode == "list" else body)(a)
