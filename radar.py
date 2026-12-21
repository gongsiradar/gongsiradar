# -*- coding: utf-8 -*-
"""
스톡시: 시가총액 1억 달러 미만 나스닥 기업의 공시와 현금·워런트·공매도 지표를 한 페이지로 만들어요.

내 컴퓨터에서 미리보기 (윈도우 PowerShell, 이 파일이 있는 폴더에서):
  $env:SEC_UA="Stocksi 내이메일@gmail.com"
  py radar.py                 → site\\index.html 이 생겨요
인터넷 사이트로 매일 자동 갱신하는 방법은 README.md 를 보세요.

출처: SEC EDGAR(공시·재무), FINRA(공매도 거래량), Nasdaq(상장 목록·시가총액)
"""
import argparse
import gzip
import html as htmllib
import json
import os
import re
import sys
import threading
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

# ───────── 설정 ─────────
MAX_CAP = 100_000_000      # 시가총액 기준 (달러)
DAYS = 7                   # 공시를 모을 기간 (일)
SHORT_DAYS = 5             # 공매도 비율을 평균할 거래일 수
SKIP_SPAC = True           # 이름에 Acquisition 이 들어간 스팩은 빼요
MAX_ITEM_LOOKUPS = 400     # 공시 세부 정보를 확인할 최대 기업 수
MAX_DOCS = 250             # 본문을 읽고 요약할 최대 공시 수 (최신 순)
PRICE_DAYS = 20            # 변동성을 계산할 거래일 수
VOL_HI = 10                # 오늘 등락률이 ±이 % 이상이면 강조
SITE = "스톡시"            # 사이트 공식 이름
PUBLIC = os.environ.get("PUBLIC", "no") == "yes"
# ───── 수익·통계 연결 (GitHub 저장소 변수에 넣으면 켜져요. 비어 있으면 아무것도 안 붙어요) ─────
ADSENSE = os.environ.get("ADSENSE", "").strip()          # 애드센스 게시자 ID, 예: ca-pub-1234567890123456
GOATCOUNTER = os.environ.get("GOATCOUNTER", "").strip()  # 방문자 세기(GoatCounter) 코드, 예: stocksi
GSV = os.environ.get("GSV", "").strip()                  # 구글 서치 콘솔 확인 코드 (content="..." 안의 값)
NSV = os.environ.get("NSV", "").strip()
GSV_FILE = os.environ.get("GSV_FILE", "").strip()        # 구글 서치 콘솔 HTML 파일 확인 (예: google95c7cb9538ea05ba.html)                  # 네이버 서치어드바이저 확인 코드


def head_extra():
    """모든 페이지 <head>에 넣는 것: 검색 사이트 확인 태그, 광고, 방문자 세기"""
    h = "" if PUBLIC else '<meta name="robots" content="noindex,nofollow">'
    if GSV:
        h += f'<meta name="google-site-verification" content="{GSV}">'
    if NSV:
        h += f'<meta name="naver-site-verification" content="{NSV}">'
    if ADSENSE:
        h += (f'<script async src="https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client={ADSENSE}" '
              'crossorigin="anonymous"></script>')
    if GOATCOUNTER:
        h += f'<script data-goatcounter="https://{GOATCOUNTER}.goatcounter.com/count" async src="https://gc.zgo.at/count.js"></script>'
    return h  # yes면 구글·네이버 검색에 노출 (베타 동안은 숨김)
PRO_PRICE = "월 4,900원"   # Pro 안내에 보여줄 가격 (예정)
PRO_YEAR = "49,000원 (두 달 무료)"  # 1년 결제 가격 (예정)
PRO_URL = os.environ.get("PRO_URL", "")               # 결제·신청 페이지 주소. 비워 두면 Pro 버튼이 "준비 중"으로 보여요
# 사이트를 닫아도 오는 알림(웹 푸시). 알림 보내기는 GitHub Secrets의 ONESIGNAL_KEY가 있어야 돼요
PUSH_APP = os.environ.get("ONESIGNAL_APP_ID", "").strip() or "dcf4c2a6-12af-4180-bdf0-a4faabd9c442"  # 공개돼도 되는 앱 ID (사이트에 원래 보여요)
PUSH_KEY = os.environ.get("ONESIGNAL_KEY", "").strip()
PUSH_WATCH = 5             # 관심 종목 최대 개수 (OneSignal 무료 요금제는 사람마다 이름표 6개까지라 5개 + 설정 1개)
PUSH_MIN = 2               # 관심 종목 알림: 호재·악재 강도 ±2(호재·악재) 이상
PUSH_ALL = 2               # '주요 호재·악재 모아 받기' 알림: ±2 이상 (약한 호재·악재 ±1은 빼요)
# 관심 종목 알림을 보낼 공시 종류. 공시에 붙은 이름표가 하나라도 여기 있고 강도가 PUSH_MIN 이상이면 보내요.
# 주식병합, 구조조정·감원, 자산 손상, 내부통제 취약, 임원 사임은 일부러 뺐어요.
PUSH_NEG = {
    "상폐·파산 위험": ["파산 절차", "파산", "상장폐지 절차", "상장폐지", "상장폐지 신청", "상장요건 미달 통지",
                  "SEC 등록 취소", "SEC 보고 중단", "연간보고서 지연", "분기보고서 지연"],
    "증자·희석": ["증자·주식 매각", "전환증권 발행", "발행 가능 주식 수 확대", "미등록 주식 발행", "주식 발행 (미등록)",
              "증자 (공모·ATM)", "증자 (공모가 확정)", "주주 매도 설명서", "증자 등록 신청", "증자 등록 수정",
              "선반 등록 (증자 한도)", "선반 등록 수정", "사모 자금조달 신고", "증권 설명서"],
    "재무·사업 위험": ["계속기업 불확실성", "채무 불이행", "채무 조기상환 사유", "재무제표 재작성", "재무제표 신뢰 불가",
                  "임상 실패", "계약 해지", "FDA 거절(CRL)"],
}
PUSH_POS = {
    "임상 성공·FDA": ["임상 성공", "FDA 승인·지정", "임상 승인(IND)", "임상 시작"],
    "수주·계약·제휴": ["수주·계약 획득", "제휴·라이선스", "인수합병 계약"],
    "자사주 매입": ["자사주 매입"],
    "위험 해소": ["상장요건 회복", "상장 유지 기한 연장", "증자 철회"],
}
FX = {"USD": 1.0, "CNY": 7.1, "HKD": 7.8}  # 달러 환산용 대략 환율 (1달러 = ?)
# 화면에서 빨갛게 강조할 기준 (투자 판단 기준이 아니에요)
LOW_RUNWAY, HIGH_WARRANT, HIGH_SHORT = 6, 20, 50
# 공매도 몰림 신호 점수 기준 (근거를 함께 보여줘요. 예측이나 확률이 아니에요)
SIG = {"si_hi": 20, "si_mid": 10, "si_jump": 30, "si_up": 10, "dtc": 5, "sv_hi": 60, "sv_rise": 10}
DILUTE_FORMS = {"424B5", "424B4", "S-1", "S-1/A", "F-1", "F-1/A", "S-3", "S-3/A", "F-3", "F-3/A", "S-3ASR", "D"}
# ────────────────────────

SCREENER = "https://api.nasdaq.com/api/screener/stocks?tableonly=true&download=true&exchange=NASDAQ"
NASDAQ_LIST = "https://www.nasdaqtrader.com/dynamic/SymDir/nasdaqlisted.txt"
FINRA = "https://cdn.finra.org/equity/regsho/daily/CNMSshvol{:%Y%m%d}.txt"
FINRA_SI = "https://cdn.finra.org/equity/otcmarket/biweekly/shrt{:%Y%m%d}.csv"
HIST = "https://api.nasdaq.com/api/quote/{}/historical?assetclass=stocks&fromdate={}&todate={}&limit=40"
TRADES = "https://api.nasdaq.com/api/quote/{}/realtime-trades?&limit=1000&fromTime={}"
BUCKETS = [f"{h:02d}:{m:02d}" for h in range(9, 16) for m in (0, 30) if (h, m) >= (9, 30)]  # 09:30 ~ 15:30
TR_DIAG = {}  # 체결 응답 진단 (첫 응답 일부를 로그에 남겨요)
ACC_TOP = 200        # 매집 신호를 확인할 종목 수 (오늘 많이 움직인 순)
ACC_MIN = 10_000     # 이 주수 이상이면서
ACC_ROUND = 1_000    # 이 단위로 딱 떨어지는 체결을 '큰 정수 체결'로 봐요
PROFILE = "https://api.nasdaq.com/api/company/{}/company-profile"
PROXY_FORMS = {"DEF 14A", "PRE 14A", "DEFM14A", "PREM14A", "DEF 14C", "PRE 14C"}
DOC_FORMS = {"8-K", "8-K/A", "6-K", "6-K/A", "424B5", "424B4"} | PROXY_FORMS
KST = timezone(timedelta(hours=9))

FIN_STATUS = {"D": "상장요건 미달", "E": "보고서 지연", "Q": "파산", "G": "요건 미달·파산",
              "H": "요건 미달·보고서 지연", "J": "보고서 지연·파산", "K": "요건 미달·지연·파산"}
SKIP_FORMS = {"3", "4", "5", "3/A", "4/A", "5/A", "144", "144/A", "13F-HR", "13F-HR/A",
              "SC 13G", "SC 13G/A", "SCHEDULE 13G", "SCHEDULE 13G/A", "CORRESP", "UPLOAD",
              "LETTER", "N-PX", "X-17A-5", "CERT", "CERTNAS", "CERTNYS"}
# 단계: 3=확정·발생, 2=예고·우려, 1=참고, 0=해소
FORM_RULES = {
    "424B5": (3, "증자 (공모·ATM)"), "424B4": (3, "증자 (공모가 확정)"),
    "424B3": (1, "증권 설명서"), "424B7": (2, "주주 매도 설명서"),
    "S-1": (2, "증자 등록 신청"), "S-1/A": (2, "증자 등록 수정"),
    "F-1": (2, "증자 등록 신청"), "F-1/A": (2, "증자 등록 수정"),
    "S-3": (2, "선반 등록 (증자 한도)"), "S-3/A": (2, "선반 등록 수정"),
    "F-3": (2, "선반 등록 (증자 한도)"), "F-3/A": (2, "선반 등록 수정"),
    "S-3ASR": (2, "선반 등록 (증자 한도)"),
    "EFFECT": (1, "등록 효력 발생"), "S-8": (1, "직원 주식 보상 등록"),
    "D": (2, "사모 자금조달 신고"), "D/A": (1, "사모 신고 수정"),
    "NT 10-K": (2, "연간보고서 지연"), "NT 10-Q": (2, "분기보고서 지연"), "NT 20-F": (2, "연간보고서 지연"),
    "25-NSE": (3, "상장폐지"), "25": (3, "상장폐지 신청"),
    "15-12G": (3, "SEC 등록 취소"), "15-12B": (3, "SEC 등록 취소"), "15-15D": (3, "SEC 보고 중단"),
    "RW": (0, "등록 철회"),
    "SC 13D": (1, "5% 이상 지분 (경영 참여)"), "SC 13D/A": (1, "5% 이상 지분 변동"),
    "SCHEDULE 13D": (1, "5% 이상 지분 (경영 참여)"), "SCHEDULE 13D/A": (1, "5% 이상 지분 변동"),
}
ITEM_RULES = {
    "1.03": (3, "파산"), "3.01": (3, "상장요건 미달 통지"), "4.02": (3, "재무제표 신뢰 불가"),
    "3.02": (3, "주식 발행 (미등록)"), "2.04": (2, "채무 조기상환 사유"), "4.01": (2, "감사인 교체"),
    "5.01": (2, "경영권 변경"), "3.03": (2, "주주 권리 변경"),
    "1.01": (1, "중요 계약"), "2.01": (1, "자산 인수·처분"), "2.02": (1, "실적 발표"),
    "2.03": (1, "채무 발생"), "5.02": (1, "임원 변경"), "5.03": (1, "정관 변경"), "5.07": (1, "주총 결과"),
}
FORM_KO = {
    "8-K": "수시보고", "8-K/A": "수시보고 정정", "10-Q": "분기보고서", "10-K": "연간보고서",
    "10-K/A": "연간보고서 정정", "10-Q/A": "분기보고서 정정", "6-K": "해외기업 수시보고",
    "20-F": "해외기업 연간보고서", "DEF 14A": "주총 위임장", "PRE 14A": "주총 위임장 예비",
    "DEFA14A": "주총 추가 자료",
}
EASY = {
    "증자 (공모·ATM)": "새 주식을 팔아 돈을 모으는 서류예요. ATM이면 시장에서 조금씩 팔 수 있어 주식 수가 늘어나요.",
    "증자 (공모가 확정)": "공모 가격과 수량이 확정됐어요. 주식 수가 늘어나요.",
    "주주 매도 설명서": "기존 주주가 보유 주식을 팔 수 있게 등록한 서류예요. 시장에 풀리는 물량이 늘 수 있어요.",
    "증자 등록 신청": "주식을 새로 발행하려고 SEC에 등록을 신청했어요. 효력이 생기면 증자가 가능해요.",
    "증자 등록 수정": "증자 등록 서류를 고쳤어요. 공모 조건이 바뀌었을 수 있어요.",
    "선반 등록 (증자 한도)": "앞으로 일정 금액까지 주식을 팔 수 있게 미리 등록했어요. ATM 증자의 사전 단계예요.",
    "선반 등록 수정": "증자 한도 등록 서류를 고쳤어요.",
    "사모 자금조달 신고": "일부 투자자에게 비공개로 주식이나 채권을 팔았다는 신고예요. 희석으로 이어질 수 있어요.",
    "연간보고서 지연": "연간보고서를 기한 안에 못 낸다고 알렸어요. 계속 늦으면 상장 요건 문제로 이어질 수 있어요.",
    "분기보고서 지연": "분기보고서를 기한 안에 못 낸다고 알렸어요. 계속 늦으면 상장 요건 문제로 이어질 수 있어요.",
    "상장폐지": "거래소에서 상장폐지가 진행돼요. 보통 장외시장(OTC)으로 옮겨가요.",
    "상장폐지 신청": "거래소 상장을 폐지하겠다는 신청이에요. 사유는 원문에서 확인하세요.",
    "SEC 등록 취소": "SEC 공시 의무를 끝내겠다는 신고예요. 앞으로 공시를 보기 어려워질 수 있어요.",
    "SEC 보고 중단": "SEC 보고를 중단하겠다는 신고예요.",
    "상장요건 미달 통지": "거래소로부터 상장 요건(예: 주가 $1 이상) 미달 통지를 받았어요. 기간 안에 회복하지 못하면 상장폐지나 주식병합으로 이어질 수 있어요.",
    "파산": "파산 절차가 시작됐어요. 기존 주주에게 매우 중대한 사건이에요.",
    "재무제표 신뢰 불가": "과거 재무제표를 믿을 수 없어 다시 작성해야 한다고 밝혔어요.",
    "주식 발행 (미등록)": "SEC 등록 없이 특정 투자자에게 주식이나 전환증권을 발행했어요. 희석으로 이어질 수 있어요.",
    "채무 조기상환 사유": "빚을 앞당겨 갚아야 하는 사유가 생겼어요.",
    "감사인 교체": "회계감사 법인이 바뀌었어요. 교체 사유를 원문에서 확인하세요.",
    "경영권 변경": "회사의 지배권이 바뀌었어요.",
    "주주 권리 변경": "주주의 권리가 바뀌었어요. 주식병합(역분할)일 때도 이 항목으로 나와요.",
}
EASY_SOLVED = "앞서 낸 등록이나 신청을 철회했다는 공시예요."
EASY_INFO = "참고할 만한 공시예요. 자세한 내용은 원문을 확인하세요."


# ───────── 네트워크 ─────────
def ua():
    v = os.environ.get("SEC_UA", "").strip()
    if "@" not in v:
        print("SEC 규칙상 이름과 이메일을 밝혀야 해요. 먼저 실행하세요:")
        print('  $env:SEC_UA="Stocksi 내이메일@gmail.com"')
        sys.exit(1)
    return v


_sec_lock = threading.Lock()
_sec_next = [0.0]


def _sec_wait():
    """여러 요청을 동시에 보내도 SEC에는 초당 8회를 넘지 않게 순서대로 출발시켜요."""
    with _sec_lock:
        now = time.time()
        start = max(now, _sec_next[0])
        _sec_next[0] = start + 0.125
    if start > now:
        time.sleep(start - now)


def fetch(url, sec=True, timeout=40):
    """sec=True 면 SEC 규칙대로 이름·이메일을 밝히고 초당 10회 아래로 요청해요."""
    if sec:
        _sec_wait()
    h = {"Accept-Encoding": "gzip"}
    h["User-Agent"] = ua() if sec else "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"
    if not sec:
        h["Accept"] = "application/json, text/plain, */*"
        if "nasdaq.com" in url:  # 나스닥 API는 브라우저에서 온 요청처럼 보여야 체결 목록 등을 채워 줘요
            h["User-Agent"] = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                               "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
            h["Origin"] = "https://www.nasdaq.com"
            h["Referer"] = "https://www.nasdaq.com/"
            h["Accept-Language"] = "en-US,en;q=0.9"
    with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=timeout) as r:
        data = r.read()
        if r.headers.get("Content-Encoding") == "gzip":
            data = gzip.decompress(data)
    return data.decode("utf-8", "replace")


def fetch_bytes(url, timeout=60):
    _sec_wait()
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": ua()}), timeout=timeout) as r:
        return r.read()


def et_now():
    """미국 동부 시간 (서머타임 반영, 휴장일은 따로 따지지 않아요)"""
    u = datetime.now(timezone.utc)

    def nth_sunday(month, n):
        d = datetime(u.year, month, 1, tzinfo=timezone.utc)
        return d + timedelta(days=(6 - d.weekday()) % 7, weeks=n - 1)
    start, end = nth_sunday(3, 2).replace(hour=7), nth_sunday(11, 1).replace(hour=6)
    return (u + timedelta(hours=-4 if start <= u < end else -5)).replace(tzinfo=None)


def etk():
    """한국 시간 - 미국 동부 시간 (겨울 14시간, 서머타임 13시간)"""
    return round((datetime.now(KST).replace(tzinfo=None) - et_now()).total_seconds() / 3600)


def kst_hm(hm):
    """미국 동부 'HH:MM' → 한국 시간 'HH:MM'"""
    h, m = hm.split(":")[:2]
    return f"{(int(h) + etk()) % 24:02d}:{m}"


def market_open():
    t = et_now()
    return t.weekday() < 5 and (9, 30) <= (t.hour, t.minute) < (16, 0)


QUOTES = {}  # 나스닥 종목 목록에서 받은 현재가·오늘 등락률 {티커: (가격, %)}
VOLS = {}    # 같은 목록의 거래량 {티커: 주식 수} (장중이면 지금까지, 장이 끝나면 마지막 거래일)


def quarters(n=7):
    """현재 분기부터 거꾸로 n개 분기의 '분기말 시점' 이름 (예: CY2026Q3I)"""
    t = datetime.now()
    y, q = t.year, (t.month - 1) // 3 + 1
    out = []
    for _ in range(n):
        out.append(f"CY{y}Q{q}I")
        q -= 1
        if q == 0:
            y, q = y - 1, 4
    return out


# ───────── 기업 목록 (시총 필터) ─────────
# 보통주가 아닌 증권 (워런트·권리·유닛·우선주·채권·ETF)은 빼요. 워런트 가격을 회사 주가로 잘못 보여주지 않게요.
NOT_COMMON = re.compile(r"\b(warrants?|rights?|units?|preferred|notes?|debentures?|depositary units?|subordinated|"
                        r"contingent value|trust units?|perpetual|series [a-z] cumulative)\b", re.I)


def nasdaq_listed():
    """나스닥 공식 상장 목록 중 보통주(ADS 포함)만: {티커: 재무 상태 코드}"""
    out = {}
    for line in fetch(NASDAQ_LIST, sec=False).splitlines()[1:]:
        p = line.split("|")
        if len(p) < 7 or line.startswith("File Creation") or p[3] == "Y" or p[6].strip() == "Y":
            continue  # 시험 종목·ETF 제외
        name = p[1]
        if NOT_COMMON.search(name) and not re.search(r"common|ordinary|class [a-z] shares", name, re.I):
            continue
        out[p[0].strip()] = p[4].strip()
    return out


EARN = "https://api.nasdaq.com/api/calendar/earnings?date={}"


def earnings(firms, days=14):
    """nasdaq.com 실적 발표 캘린더에서 앞으로 days일 동안 스톡시 종목의 실적 발표 예정일을 받아요."""
    by = {f["k"]: f for f in firms.values()}
    out, today = [], datetime.now(KST).date()
    for k in range(days):
        d = today + timedelta(days=k)
        if d.weekday() >= 5:
            continue
        try:
            rows = ((json.loads(fetch(EARN.format(d), sec=False, timeout=20)).get("data") or {}).get("rows")) or []
        except Exception:
            continue
        for r in rows:
            sym = str(r.get("symbol", "")).upper()
            if sym in by:
                tm = str(r.get("time", ""))
                out.append({"k": sym, "t": "earn", "d": str(d),
                            "x": "장 시작 전" if "pre" in tm else "장 마감 후" if "after" in tm else ""})
    print(f"    실적 발표 예정 {len(out)}건 (앞으로 {days}일)")
    return out


HALTS = "https://www.nasdaqtrader.com/rss.aspx?feed=tradehalts"
HALT_KO = {"T1": "뉴스 발표 대기", "T2": "뉴스 발표", "T3": "뉴스 공개·재개 대기", "T5": "단일 종목 거래 일시정지",
           "T6": "비정상적 시장 움직임", "T7": "호가 문제", "T8": "ETF 관련", "T12": "나스닥 추가 정보 요청",
           "H4": "상장 요건 미준수", "H9": "공시 미제출", "H10": "SEC 거래 정지", "H11": "규제 관련 우려",
           "O1": "운영상 정지", "IPO1": "IPO 미개시", "M1": "기업 활동", "M2": "호가 불가",
           "LUDP": "변동성 일시정지 (LULD)", "LUDS": "변동성 일시정지 (LULD)", "MWC1": "시장 전체 서킷브레이커",
           "MWC2": "시장 전체 서킷브레이커", "MWC3": "시장 전체 서킷브레이커", "MWC0": "시장 전체 서킷브레이커"}
HALT_BIG = {"T1", "T12", "H4", "H9", "H10", "H11", "T6"}  # 알림을 보낼 만한 정지 (변동성 일시정지는 너무 잦아서 빼요)


def trade_halts(tickers):
    """나스닥 트레이더의 거래 정지 목록(최근 며칠)에서 스톡시 종목만 골라요. 시각은 한국 시간으로."""
    try:
        x = fetch(HALTS, sec=False, timeout=20)
    except Exception as e:
        print("    ※ 거래 정지 목록을 받지 못했어요:", e)
        return None
    out = []
    for it in re.findall(r"<item>(.*?)</item>", x, re.S):
        g = lambda tag: htmllib.unescape((re.search(rf"<ndaq:{tag}>(.*?)</ndaq:{tag}>", it, re.S) or [None, ""])[1]).strip()
        sym = g("IssueSymbol").upper()
        if sym not in tickers:
            continue
        code = g("ReasonCode")
        d, t = g("HaltDate"), g("HaltTime")
        rd, rt = g("ResumptionDate"), g("ResumptionTradeTime")
        try:
            et = datetime.strptime(f"{d} {t[:8]}", "%m/%d/%Y %H:%M:%S")
            k = et + timedelta(hours=etk())
            hk = k.strftime("%Y-%m-%d %H:%M")
        except Exception:
            hk = f"{d} {t}"
        res = ""
        if rt:
            try:
                res = (datetime.strptime(f"{rd} {rt[:8]}", "%m/%d/%Y %H:%M:%S") + timedelta(hours=etk())).strftime("%H:%M")
            except Exception:
                res = rt
        out.append({"k": sym, "at": hk, "c": code, "r": HALT_KO.get(code, code), "res": res})
    out.sort(key=lambda h: h["at"], reverse=True)
    print(f"    거래 정지 목록: 스톡시 종목 {len(out)}건 (정지 중 {sum(1 for h in out if not h['res'])}건)")
    return out


FTD = "https://www.sec.gov/files/data/fails-deliver-data/cnsfails{}.zip"


def fails_to_deliver(tickers, h):
    """SEC 결제 불이행(FTD) 자료(반달마다 발표)에서 스톡시 종목의 결제 불이행 주식 수를 모아요.
    새 파일이 나왔을 때만 내려받아요 (h['ftd'] = {file, data})."""
    import io
    import zipfile
    today = datetime.now(KST).date()
    names = []
    y, m = today.year, today.month
    for _ in range(3):
        names += [f"{y}{m:02d}b", f"{y}{m:02d}a"]
        y, m = (y, m - 1) if m > 1 else (y - 1, 12)
    old = h.get("ftd") or {}
    for nm in names:
        if old.get("file") == nm:
            return old.get("data", {}), nm
        try:
            raw = fetch_bytes(FTD.format(nm))
        except Exception:
            continue
        try:
            z = zipfile.ZipFile(io.BytesIO(raw))
            txt = z.read(z.namelist()[0]).decode("latin-1")
        except Exception:
            continue
        data = {}
        for ln in txt.splitlines()[1:]:
            p = ln.split("|")
            if len(p) < 6 or p[2].strip().upper() not in tickers:
                continue
            try:
                q, px = int(p[3]), float(p[5] or 0)
            except ValueError:
                continue
            e = data.setdefault(p[2].strip().upper(), {"tot": 0, "max": 0, "days": 0, "last": "", "val": 0})
            e["tot"] += q
            e["max"] = max(e["max"], q)
            e["days"] += 1
            e["val"] = round(e["val"] + q * px)
            d = p[0].strip()
            iso = f"{d[:4]}-{d[4:6]}-{d[6:8]}"
            e["last"] = max(e["last"], iso)
        h["ftd"] = {"file": nm, "data": data}
        print(f"    결제 불이행(FTD) {nm}: 스톡시 종목 {len(data)}곳")
        return data, nm
    print("    ※ 결제 불이행(FTD) 자료를 받지 못했어요")
    return old.get("data", {}), old.get("file", "")


SHO = "https://www.nasdaqtrader.com/dynamic/symdir/regsho/nasdaqth{}.txt"


def reg_sho(tickers, h):
    """Reg SHO 결제 불이행 누적 종목(threshold list): 5거래일 연속 결제 불이행이 일정 규모를 넘은 종목.
    며칠째 올라 있는지 기록해요 (h['sho'] = {티커: {s: 처음 날, n: 일수, last: 마지막 날}})."""
    sho = h.setdefault("sho", {})
    today = et_now().date()  # 미국 날짜 기준 (한국 아침엔 아직 미국 전날이에요)
    for back in range(0, 8):
        d = today - timedelta(days=back)
        if d.weekday() >= 5:
            continue
        try:
            x = fetch(SHO.format(d.strftime("%Y%m%d")), sec=False, timeout=15)
        except Exception:
            continue
        syms = {ln.split("|")[0].strip().upper() for ln in x.splitlines()[1:] if "|" in ln and not ln.startswith("File Creation")}
        syms.discard("")
        if len(syms) < 5:  # 아직 안 만들어진 날짜는 빈 파일이나 안내문이 와요
            continue
        ds = str(d)
        if h.get("sho_day") != ds:
            for k in list(sho):
                if k not in syms:
                    del sho[k]  # 목록에서 빠지면 기록도 지워요
            for k in syms & tickers:
                e = sho.setdefault(k, {"s": ds, "n": 0, "last": ""})
                if e["last"] != ds:
                    e["n"] += 1
                    e["last"] = ds
            h["sho_day"] = ds
        print(f"    Reg SHO 지정 목록 {ds}: 전체 {len(syms)}곳 · 스톡시 종목 {len(syms & tickers)}곳")
        return sho
    print("    ※ Reg SHO 지정 목록을 받지 못했어요")
    return sho


WATCH = "https://api.nasdaq.com/api/quote/watchlist?{}"
INFO = "https://api.nasdaq.com/api/quote/{}/info?assetclass=stocks"
LIVE_DIAG = {}


def _num(x):
    return _pf(re.sub(r"[^\d.\-]", "", str(x or ""))) if x not in (None, "", "N/A") else None


def _find_quotes(obj, out):
    """응답 안 어디에 있든 {symbol, lastSalePrice, percentageChange} 묶음을 찾아요"""
    if isinstance(obj, dict):
        sym = obj.get("symbol")
        last = obj.get("lastSalePrice") or obj.get("lastsale") or obj.get("lastTrade")
        pct = obj.get("percentageChange") or obj.get("pctchange") or obj.get("percentChange")
        if sym and last is not None and pct is not None:
            out[str(sym).upper()] = (_num(last), _num(pct), _num(obj.get("volume") or obj.get("shareVolume")))
        for v in obj.values():
            _find_quotes(v, out)
    elif isinstance(obj, list):
        for v in obj:
            _find_quotes(v, out)


def live_quotes(tickers):
    """장중 실시간에 가까운 시세. 나스닥 종목 목록(screener)은 하루 늦게 바뀌는 경우가 있어서
    여러 종목을 한 번에 묻는 watchlist로 받고, 안 되면 종목별 info로 받아요. {티커: (가격, %, 거래량)}"""
    from concurrent.futures import ThreadPoolExecutor
    tickers = sorted(tickers)
    chunks = [tickers[i:i + 25] for i in range(0, len(tickers), 25)]

    def batch(ch):
        q = "&".join(f"symbol={urllib.parse.quote(t.lower() + '|stocks')}" for t in ch)
        try:
            raw = fetch(WATCH.format(q), sec=False, timeout=PRICE_TIMEOUT + 5)
            out = {}
            _find_quotes(json.loads(raw), out)
            if not out:
                LIVE_DIAG.setdefault("watch_empty", raw[:300])
            return out
        except Exception as e:
            LIVE_DIAG.setdefault("watch_error", str(e)[:200])
            return {}

    res = {}
    with ThreadPoolExecutor(max_workers=PRICE_WORKERS) as pool:
        first = batch(chunks[0]) if chunks and not NASDAQ_DOWN else {}
        res.update(first)
        if first:
            for r in pool.map(batch, chunks[1:]):
                res.update(r)

    def one(t):
        try:
            raw = fetch(INFO.format(t), sec=False, timeout=PRICE_TIMEOUT)
            out = {}
            pd = (json.loads(raw).get("data") or {}).get("primaryData") or {}
            _find_quotes(dict(pd, symbol=t), out)
            if not out:
                LIVE_DIAG.setdefault("info_empty", raw[:300])
            return out
        except Exception as e:
            LIVE_DIAG.setdefault("info_error", str(e)[:200])
            return {}
    miss = [] if NASDAQ_DOWN or not first else [t for t in tickers if t not in res]
    if len(miss) > len(tickers) // 2:  # watchlist가 안 되면 종목별로 (전날 거래대금 상위부터 일부만)
        miss = miss[:500]
    with ThreadPoolExecutor(max_workers=PRICE_WORKERS) as pool:
        for r in pool.map(one, miss):
            res.update(r)
    res = {k: v for k, v in res.items() if v[0] and v[1] is not None}

    def yq(t):  # 나스닥에서 못 받은 종목은 야후 시세로 채워요
        try:
            m = json.loads(fetch(f"https://query1.finance.yahoo.com/v8/finance/chart/{t}?interval=1d&range=1d",
                                 sec=False, timeout=PRICE_TIMEOUT))["chart"]["result"][0]["meta"]
            px_, pc = m.get("regularMarketPrice"), m.get("chartPreviousClose") or m.get("previousClose")
            if px_ and pc:
                return {t: (float(px_), (px_ / pc - 1) * 100, m.get("regularMarketVolume"))}
        except Exception as e:
            LIVE_DIAG.setdefault("yahoo_error", str(e)[:150])
        return {}
    miss = [t for t in tickers if t not in res]
    if miss:
        before = len(res)
        with ThreadPoolExecutor(max_workers=PRICE_WORKERS) as pool:
            for r in pool.map(yq, miss):
                res.update(r)
        print(f"    나스닥에 없던 {len(miss)}곳 중 {len(res) - before}곳은 야후 시세로 채웠어요")
    print(f"    실시간 시세 {len(res)}/{len(tickers)}곳" + (f" · 진단 {LIVE_DIAG}" if len(res) < len(tickers) // 2 else ""))
    return res


def use_live(firms, live, cal=None):
    """실시간 시세를 QUOTES에 넣어요. 우리가 가진 전날 종가로 계산한 등락률과 100%p 넘게 어긋나면
    크기가 작은 쪽을 써요."""
    if len(live) < len(firms) // 3:
        return
    QUOTES.clear()
    odd = []
    byk = {f["k"]: f for f in firms.values()}
    et = et_now().strftime("%Y-%m-%d")
    rs = {}  # 오늘 시행하는 주식병합: 우리 전날 종가를 병합 비율만큼 맞춰요
    for c in cal or []:
        if c.get("t") == "rs" and c.get("d") == et:
            try:
                a_, b_ = (float(x) for x in str(c.get("x") or "").split(":"))
                if a_ > b_ > 0:
                    rs[c["k"]] = a_ / b_
            except ValueError:
                pass
    for k, (px_, pct, vol) in live.items():
        f = byk.get(k) or {}
        prev = f.get("px")
        pxd = f.get("pxd") or ""
        pxd = f"{pxd[6:10]}-{pxd[0:2]}-{pxd[3:5]}" if len(pxd) == 10 and pxd[2] == "/" else pxd
        if prev and k in rs and pxd < et:
            prev *= rs[k]
        if prev and px_ and abs(pct - (px_ / prev - 1) * 100) > 100:
            # 어긋나면 크기가 작은 쪽을 믿어요: 병합 당일엔 우리 전날 종가가 병합 전 가격이라 우리 계산이 부풀고(BLNK),
            # 시세 쪽 전날 종가가 안 맞으면 그쪽이 부풀어요(CNEY). 진짜 급등은 두 값이 같아서 여기 안 걸려요.
            own = (px_ / prev - 1) * 100
            if abs(own) < abs(pct):
                odd.append(f"{k} {pct:+.0f}%→{own:+.0f}%")
                pct = own
        QUOTES[k] = (px_, pct)
        if vol:
            VOLS[k] = int(vol)
    if odd:
        print("    ※ 등락률이 전날 종가와 크게 어긋나 우리 계산으로 바꾼 종목: " + ", ".join(odd[:10]))


def screener():
    d = json.loads(fetch(SCREENER, sec=False))
    out = {}
    for row in (d.get("data") or {}).get("rows") or []:
        try:
            cap = float(str(row.get("marketCap") or "0").replace(",", "").replace("$", ""))
        except ValueError:
            cap = 0
        sym = str(row.get("symbol", "")).strip().upper()
        out[sym] = cap
        last, pct = _pf(row.get("lastsale")), _pf(str(row.get("pctchange") or "").replace("%", ""))
        if last:
            QUOTES[sym] = (last, pct)
        v = _pf(str(row.get("volume") or "").replace(",", ""))
        if v:
            VOLS[sym] = int(v)
    if len(out) < 500:
        raise RuntimeError("목록이 너무 짧아요")
    return out


def frame(tax, tag, unit, period):
    try:
        url = f"https://data.sec.gov/api/xbrl/frames/{tax}/{tag}/{unit}/{period}.json"
        return json.loads(fetch(url)).get("data", [])
    except Exception:
        return []  # 아직 없는 기간은 건너뛰어요


def latest(specs, periods, ciks):
    """여러 기간 중 가장 최근 값 {cik: (값, 기준일, 단위)}"""
    out = {}
    for tax, tag, unit in specs:
        for per in periods:
            for p in frame(tax, tag, unit, per):
                c = str(p.get("cik"))
                if c in ciks and (c not in out or p["end"] > out[c][1]):
                    out[c] = (p["val"], p["end"], unit)
    return out


def yahoo_caps(names, listed, floats):
    """{티커: 시가총액}. 유통시총이 기준의 5배를 넘는 큰 회사는 빼고 계산해요. 너무 적게 받으면 None."""
    from concurrent.futures import ThreadPoolExecutor
    shares = latest([("dei", "EntityCommonStockSharesOutstanding", "shares")], quarters(7), set(names))
    todo = {}
    for c, (name, tickers) in names.items():
        cand = [t for t in tickers if listed is None or t in listed]
        if cand and c in shares and not (c in floats and floats[c][0] > MAX_CAP * 5):
            todo[cand[0]] = shares[c][0]

    def last(t):
        try:
            m = json.loads(fetch(f"https://query1.finance.yahoo.com/v8/finance/chart/{t}?interval=1d&range=5d",
                                 sec=False, timeout=PRICE_TIMEOUT))["chart"]["result"][0]["meta"]
            return t, float(m.get("regularMarketPrice") or 0)
        except Exception:
            return t, 0
    out = {}
    with ThreadPoolExecutor(max_workers=PRICE_WORKERS) as pool:
        for t, px in pool.map(last, list(todo)):
            if px > 0:
                out[t] = round(px * todo[t])
                QUOTES.setdefault(t, (px, None))
    return out if len(out) >= len(todo) // 2 and len(out) > 300 else None


def universe():
    print("1/7 기업 목록과 시가총액을 받는 중...")
    tk = json.loads(fetch("https://www.sec.gov/files/company_tickers_exchange.json"))
    names = {}
    for row in tk["data"]:
        r = dict(zip(tk["fields"], row))
        if r.get("exchange") == "Nasdaq":
            c = str(r["cik"])
            names.setdefault(c, (r["name"], []))[1].append(str(r["ticker"]).upper())
    try:
        listed = nasdaq_listed()
        print(f"    나스닥 공식 상장 목록 {len(listed):,}개와 대조")
    except Exception:
        listed = None
        print("    ※ 나스닥 공식 상장 목록을 받지 못해 SEC 거래소 정보만 썼어요")
    try:
        if NASDAQ_DOWN:
            raise RuntimeError("나스닥 API 응답 없음")
        caps = screener()
        print(f"    오늘 시가총액 {len(caps):,}개")
        h = load_hist()
        h["caps"] = {"d": datetime.now(KST).strftime("%Y-%m-%d"), "c": {k: round(v) for k, v in caps.items() if v}}
        save_hist(h)
    except Exception:
        old = load_hist().get("caps") or {}
        if old.get("c") and old.get("d", "") >= (datetime.now(KST) - timedelta(days=21)).strftime("%Y-%m-%d"):
            caps = old["c"]
            print(f"    ※ 오늘 시가총액을 받지 못해 {old['d']} 목록({len(caps):,}개)을 썼어요")
        else:
            caps = None
    floats = latest([("dei", "EntityPublicFloat", "USD")], quarters(8), set(names))
    if caps is None:  # 시가총액 목록이 없으면: SEC 주식 수 × 야후 가격으로 직접 계산해요
        caps = yahoo_caps(names, listed, floats)
        if caps is not None:
            print(f"    ※ 나스닥 시가총액 대신 'SEC 주식 수 × 야후 가격'으로 {len(caps):,}곳 계산했어요")
            h = load_hist()
            h["caps"] = {"d": datetime.now(KST).strftime("%Y-%m-%d"), "c": caps}
            save_hist(h)
        else:
            print("    ※ 오늘 시가총액을 받지 못해 유통시총(public float)으로 대신했어요 (해외 기업은 빠져요)")
    today = datetime.now(KST).strftime("%Y-%m-%d")
    firms = {}
    for c, (name, tickers) in names.items():
        cand = [t for t in tickers if listed is None or t in listed]
        if not cand or (SKIP_SPAC and re.search(r"acquisition", name, re.I)):
            continue
        ticker, cap, cd, src = cand[0], None, "", ""
        if caps is not None:
            hit = [t for t in cand if caps.get(t, 0) > 0]
            if hit:
                ticker, cap, cd, src = hit[0], caps[hit[0]], today, "cap"
        if cap is None and c in floats:
            cap, cd, src = floats[c][0], floats[c][1], "float"
        if not cap or cap <= 0 or cap >= MAX_CAP:
            q = QUOTES.get(ticker)
            if cap and cap >= MAX_CAP and q and q[1] is not None and q[1] >= 30:
                print(f"    시총이 기준을 넘어 빠짐: {ticker} {q[1]:+.0f}% · 시총 ${cap / 1e6:.0f}M")
            continue
        firms[c] = {"cik": c, "k": ticker, "n": name, "cap": cap, "cd": cd, "src": src,
                    "s": FIN_STATUS.get(listed.get(ticker, "") if listed else "", "")}
    return firms


# ───────── 재무 지표 (현금·주식수·워런트) ─────────
def fundamentals(firms):
    print("2/7 현금·주식 수·워런트·실적 재무 데이터를 받는 중...")
    ciks, q = set(firms), quarters(7)
    y = datetime.now().year
    cash = latest([("us-gaap", "CashAndCashEquivalentsAtCarryingValue", "USD")] +
                  [("ifrs-full", "CashAndCashEquivalents", u) for u in FX], q, ciks)
    more = latest([("us-gaap", "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents", "USD")],
                  q, ciks - set(cash))
    cash.update(more)
    shares = latest([("dei", "EntityCommonStockSharesOutstanding", "shares")], q, ciks)
    war = latest([("us-gaap", "ClassOfWarrantOrRightOutstanding", "shares")], q, ciks)
    wpx = latest([("us-gaap", "ClassOfWarrantOrRightExercisePriceOfWarrantsOrRights1", "USD-per-shares")], q, ciks)
    ocf = latest([("us-gaap", "NetCashProvidedByUsedInOperatingActivities", "USD")] +
                 [("ifrs-full", "CashFlowsFromUsedInOperatingActivities", u) for u in FX],
                 [f"CY{y - 1}", f"CY{y - 2}"], ciks)
    yrs = [f"CY{y - 1}", f"CY{y - 2}"]
    ni = latest([("us-gaap", "NetIncomeLoss", "USD")] + [("ifrs-full", "ProfitLoss", u) for u in FX], yrs, ciks)
    rev = latest([("us-gaap", "Revenues", "USD"), ("us-gaap", "RevenueFromContractWithCustomerExcludingAssessedTax", "USD")] +
                 [("ifrs-full", "Revenue", u) for u in FX], yrs, ciks)
    eq = latest([("us-gaap", "StockholdersEquity", "USD")] + [("ifrs-full", "Equity", u) for u in FX], q[:5], ciks)
    usd = lambda t: t[0] / FX.get(t[2], 1)
    for c, f in firms.items():
        cap = f["cap"]
        if c in ni:
            f["ni"], f["nid"] = usd(ni[c]), ni[c][1]
            if f["ni"] > 0:
                f["per"] = cap / f["ni"]
            else:
                f["perx"] = "적자"
        if c in rev and rev[c][0] > 0:
            f["rev"], f["revd"] = usd(rev[c]), rev[c][1]
            f["psr"] = cap / f["rev"]
        if c in eq:
            f["eq"], f["eqd"] = usd(eq[c]), eq[c][1]
            if f["eq"] > 0:
                f["pbr"] = cap / f["eq"]
                if f.get("ni") is not None:
                    f["roe"] = f["ni"] / f["eq"] * 100
            else:
                f["pbrx"] = "자본잠식"
        if c in cash:
            v, end, unit = cash[c]
            f["cash"], f["cashd"] = v / FX.get(unit, 1), end
            f["cashp"] = f["cash"] / f["cap"] * 100
            if unit != "USD":
                f["fx"] = unit
        if c in ocf:
            o = ocf[c][0] / FX.get(ocf[c][2], 1)
            f["ocf"], f["ocfd"] = o, ocf[c][1]
            if "cash" in f:
                f["run"] = -1 if o >= 0 else f["cash"] / (-o / 12)  # -1 = 영업현금흐름 흑자
        if c in shares:
            f["sh"], f["shd"] = shares[c][0], shares[c][1]
        if c in war:
            f["war"], f["ward"] = war[c][0], war[c][1]
            if f.get("sh"):
                f["warp"] = war[c][0] / f["sh"] * 100
        if c in wpx:
            f["wpx"] = wpx[c][0]


# ───────── 공매도 거래 비율 (FINRA) ─────────
def short_volume(firms):
    print("4/7 FINRA 공매도 거래량을 받는 중...")
    want = {f["k"]: f for f in firms.values()}
    per_day, days = [], []  # 최근 거래일부터 [ {티커: (공매도, 전체)} ]
    d = datetime.now()
    for _ in range(25):
        if len(days) >= SHORT_DAYS * 2:  # 최근 5일과 그 전 5일을 비교해요
            break
        if d.weekday() < 5:
            try:
                text = fetch(FINRA.format(d), sec=False)
                day = {}
                for line in text.splitlines()[1:]:
                    p = line.split("|")
                    if len(p) >= 5 and p[1] in want:
                        day[p[1]] = (float(p[2] or 0), float(p[4] or 0))
                per_day.append(day)
                days.append(d.strftime("%Y-%m-%d"))
            except Exception:
                pass  # 휴장일이거나 아직 안 올라온 날
        d -= timedelta(days=1)

    def ratio(chunk, k):
        sv = sum(x[k][0] for x in chunk if k in x)
        tv = sum(x[k][1] for x in chunk if k in x)
        return (sv / tv * 100, tv / len(chunk)) if tv > 0 else (None, None)

    recent, prior = per_day[:SHORT_DAYS], per_day[SHORT_DAYS:]
    for k, f in want.items():
        if recent:
            r, tv = ratio(recent, k)
            if r is not None:
                f["sr"], f["tv"] = r, tv
        if prior:
            r, _ = ratio(prior, k)
            if r is not None:
                f["srp"] = r
    return days[:SHORT_DAYS]


def _pf(v):
    try:
        return float(str(v).replace("$", "").replace(",", "").strip())
    except ValueError:
        return None


PRICE_WORKERS = 8   # 주가를 동시에 받을 개수
PRICE_TIMEOUT = 12  # 응답을 기다릴 최대 초


SPLIT_RATIOS = (2, 3, 4, 5, 6, 8, 10, 12, 15, 20, 25, 30, 35, 40, 50, 60, 70, 75, 80, 100, 120, 150, 200, 250, 300)


def adjust_split(pts):
    """가격 기록에 주식병합(역분할)으로 하루 만에 가격이 딱 떨어지는 배수로 뛴 날이 있으면,
    그 전 날들의 가격 × 배수, 거래량 ÷ 배수로 병합 후 기준에 맞춰요. pts는 최신 날짜부터. (조정된 pts, 배수 또는 None)"""
    for i in range(len(pts) - 1):
        new, old = pts[i][1], pts[i + 1][1]
        if old <= 0 or new / old < 3.5:
            continue
        x = new / old
        r = min(SPLIT_RATIOS, key=lambda k: abs(x - k) / k)
        if abs(x - r) / r > (0.03 if r < 10 else 0.08):  # 작은 배수는 진짜 급등과 헷갈리지 않게 더 엄격하게
            continue
        adj = pts[:i + 1] + [(d, c * r, h * r, lo * r, v / r) for d, c, h, lo, v in pts[i + 1:]]
        return adj, r
    return pts, None


NASDAQ_DOWN = False  # 나스닥 API가 막히면(시간 초과) True로 바꾸고 야후로 받아요


def check_nasdaq():
    """나스닥 API가 응답하는지 한 번만 확인해요. 12/17부터 GitHub 서버에서 시간 초과가 나서,
    안 되면 처음부터 야후로 받아 기다리는 시간을 없애요."""
    global NASDAQ_DOWN
    for _ in range(2):
        try:
            fetch("https://api.nasdaq.com/api/quote/AAPL/info?assetclass=stocks", sec=False, timeout=8)
            NASDAQ_DOWN = False
            return
        except Exception as e:
            err = str(e)[:80]
    NASDAQ_DOWN = True
    print(f"    ※ 나스닥 API가 응답하지 않아요({err}). 가격은 야후에서 받아요")


def yahoo_daily(ticker, rng="3mo"):
    """야후 일봉: ([(MM/DD/YYYY, 종가, 고가, 저가, 거래량)] 최신 날짜부터, [(병합 시행일, 배수)]). 가격은 병합이 반영돼 있어요."""
    d = json.loads(fetch(f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}?interval=1d&range={rng}&events=split",
                         sec=False, timeout=PRICE_TIMEOUT + 5))
    r = d["chart"]["result"][0]
    off = int(r["meta"].get("gmtoffset") or -18000)
    q = r["indicators"]["quote"][0]
    pts = []
    for t, c, h, l, v in zip(r.get("timestamp") or [], q.get("close") or [], q.get("high") or [], q.get("low") or [], q.get("volume") or []):
        if c:
            pts.append((datetime.fromtimestamp(t + off, tz=timezone.utc).strftime("%m/%d/%Y"), float(c), float(h or c), float(l or c), int(v or 0)))
    spl = []
    for x in ((r.get("events") or {}).get("splits") or {}).values():
        num, den = x.get("numerator") or 0, x.get("denominator") or 0
        if num and den and den > num:  # 병합(역분할)만
            spl.append((datetime.fromtimestamp(x["date"] + off, tz=timezone.utc).strftime("%Y-%m-%d"), round(den / num)))
    return pts[::-1], spl


def one_price(ticker, start, end, skip_date=None):
    """한 종목의 최근 주가로 변동성을 계산해요. 실패하면 None. skip_date(장중인 오늘)는 빼요."""
    pts = []
    if not NASDAQ_DOWN:
        try:
            d = json.loads(fetch(HIST.format(ticker, f"{start:%Y-%m-%d}", f"{end:%Y-%m-%d}"),
                                 sec=False, timeout=PRICE_TIMEOUT))
            for r in ((d.get("data") or {}).get("tradesTable") or {}).get("rows") or []:
                c = _pf(r.get("close"))
                if c:
                    pts.append((r.get("date", ""), c, _pf(r.get("high")) or c, _pf(r.get("low")) or c,
                                _pf(str(r.get("volume") or "").replace(",", "")) or 0))
        except Exception:
            pts = []
    if not pts:  # 나스닥이 안 되면 야후 일봉으로
        try:
            pts = yahoo_daily(ticker, "3mo")[0]
        except Exception:
            return None
    if skip_date:
        pts = [x for x in pts if x[0] != skip_date]
    pts = pts[:PRICE_DAYS + 1]  # 최신 날짜부터 와요
    if len(pts) < 6:
        return None
    pts, rsr = adjust_split(pts)
    closes = [p[1] for p in pts][::-1]
    rets = [b / a - 1 for a, b in zip(closes, closes[1:]) if a > 0]
    if len(rets) < 3:
        return None
    m = sum(rets) / len(rets)
    sd = (sum((x - m) ** 2 for x in rets) / (len(rets) - 1)) ** 0.5
    d0, d1 = pts[0], pts[1]  # 마지막 완성된 거래일과 그 전날
    return {"vol": sd * 100, "chg": (closes[-1] / closes[0] - 1) * 100, "px": closes[-1], "pxd": d0[0],
            "hi": max(p[2] for p in pts), "lo": min(p[3] for p in pts), "vd": len(rets),
            "dchg": (d0[1] / d1[1] - 1) * 100, "drng": (d0[2] - d0[3]) / d1[1] * 100, "dd": d0[0],
            "dv": int(d0[4]), "av": int(sum(p[4] for p in pts[1:]) / max(1, len(pts) - 1)), "rsr": rsr,
            "sp": [float(f"{c:.4g}") for c in closes], "spd": [pts[-1][0], d0[0]]}


BELOW = {}  # 1년치 주가로 센 '$1 미만 연속 거래일' {티커: 일수}
HIST_Y = "https://api.nasdaq.com/api/quote/{}/historical?assetclass=stocks&fromdate={}&todate={}&limit=300"
PD_UP, PD_DAYS_UP = 1.5, 3       # 3거래일 안에 +50% 이상 급등
PD_DOWN, PD_DAYS_DOWN = 0.5, 10  # 그 뒤 10거래일 안에 고점 대비 -50% 이상 급락
PD_MAX = 250                     # 한 번에 새로 받을 1년치 주가 종목 수 (1주일마다 새로)


def adjust_all(pts, found=None):
    """1년치에는 주식병합이 여러 번 있을 수 있어서 반복해서 맞춰요. pts는 최신 날짜부터.
    found 목록을 주면 찾은 병합의 (병합 후 첫 거래일, 배수)를 담아요."""
    out, i, n = list(pts), 0, 0
    while i < len(out) - 1 and n < 6:
        new, old = out[i][1], out[i + 1][1]
        if old > 0 and new / old >= 3.5:
            x = new / old
            r = min(SPLIT_RATIOS, key=lambda k: abs(x - k) / k)
            if abs(x - r) / r <= (0.03 if r < 10 else 0.08):
                out = out[:i + 1] + [(d, c * r, h * r, lo * r, v / r) for d, c, h, lo, v in out[i + 1:]]
                n += 1
                if found is not None:
                    found.append((out[i][0], r))
        i += 1
    return out


def pump_dumps(ticker):
    """1년치 주가에서 '급등 후 급락' 구간을 찾아요. [{s: 시작일, p: 고점일, up%, pk: 고점가, t: 바닥일, dn%}]"""
    end = datetime.now(KST).date()
    pts, ysplits = [], None
    if not NASDAQ_DOWN:
        try:
            d = json.loads(fetch(HIST_Y.format(ticker, end - timedelta(days=370), end), sec=False, timeout=PRICE_TIMEOUT + 8))
            for r in ((d.get("data") or {}).get("tradesTable") or {}).get("rows") or []:
                c = _pf(r.get("close"))
                if c:
                    pts.append((r.get("date", ""), c, _pf(r.get("high")) or c, _pf(r.get("low")) or c, 0))
        except Exception:
            pts = []
    if not pts:  # 나스닥이 안 되면 야후 1년 일봉 (병합은 이미 반영돼 있고, 병합 기록은 따로 와요)
        try:
            pts, ysplits = yahoo_daily(ticker, "1y")
        except Exception:
            return None
    if len(pts) < 30:
        return None
    splits = []
    pts = adjust_all(pts, splits)[::-1]  # 오래된 날짜부터
    if ysplits:
        splits += [(d, r) for d, r in ysplits]
    iso = lambda s: f"{s[6:10]}-{s[0:2]}-{s[3:5]}" if len(s) == 10 and s[2] == "/" else s
    info = {}
    for key, lim in (("b1", 1.0), ("b01", 0.1)):  # 지금까지 $1 미만(·$0.10 이하)으로 끝난 날이 연속 며칠인지, 언제부터인지
        n = 0
        for x in reversed(pts):
            if (x[1] < lim) if key == "b1" else (x[1] <= lim):
                n += 1
            else:
                break
        if n:
            info[key], info[key + "s"] = n, iso(pts[-n][0])
    if splits:
        info["rsy"] = [{"d": iso(d), "r": r} for d, r in splits]
    hi = max(range(len(pts)), key=lambda k: pts[k][1])
    lo = min(range(len(pts)), key=lambda k: pts[k][1])
    info["w52"] = {"h": float(f"{pts[hi][1]:.4g}"), "hd": iso(pts[hi][0]), "l": float(f"{pts[lo][1]:.4g}"), "ld": iso(pts[lo][0])}
    BELOW[ticker] = info
    eps, i = [], PD_DAYS_UP
    while i < len(pts):
        base_j = min(range(i - PD_DAYS_UP, i), key=lambda j: pts[j][1])
        if pts[i][1] / pts[base_j][1] >= PD_UP:
            p = max(range(i, min(i + 3, len(pts))), key=lambda k: pts[k][1])
            win = range(p + 1, min(p + 1 + PD_DAYS_DOWN, len(pts)))
            if win:
                t = min(win, key=lambda k: pts[k][1])
                if pts[t][1] / pts[p][1] <= PD_DOWN:
                    eps.append({"s": iso(pts[base_j][0]), "p": iso(pts[p][0]), "up": round((pts[p][1] / pts[base_j][1] - 1) * 100),
                                "pk": float(f"{pts[p][1]:.4g}"), "t": iso(pts[t][0]), "dn": round((pts[t][1] / pts[p][1] - 1) * 100)})
                    i = t + 1
                    continue
            i = p + 1
            continue
        i += 1
    return eps


def _back_days(last, n):
    """last(거래일)에서 거래일 n-1일 전 날짜 (주말만 빼고 셈, 휴장일은 무시)"""
    d = last
    k = n - 1
    while k > 0:
        d -= timedelta(days=1)
        if d.weekday() < 5:
            k -= 1
    return d


def below_streak(f, c, key="b1", lim=1.0):
    """$1 미만(또는 $0.10 이하) 연속 거래일과 시작일: 최근 21일 종가로 세고,
    21일 내내 그 아래면 1년치 기록(주 1회)으로 이어 붙여요. (일수, 'YYYY-MM-DD')"""
    sp = f.get("sp") or []
    below = (lambda x: x < lim) if key == "b1" else (lambda x: x <= lim)
    n = 0
    for x in reversed(sp):
        if below(x):
            n += 1
        else:
            break
    if not n:
        return 0, ""
    try:
        sd = (f.get("spd") or ["", ""])[1]
        last = datetime.strptime(sd, "%m/%d/%Y").date() if "/" in sd else datetime.strptime(sd, "%Y-%m-%d").date()
    except Exception:
        last = datetime.now(KST).date()
    start = str(_back_days(last, n))
    if n == len(sp) and c.get(key) and c.get(key + "s"):
        try:
            gap = (last - datetime.strptime(c["day"], "%Y-%m-%d").date()).days * 5 // 7
        except Exception:
            gap = 0
        if c[key] + gap > n:
            n, start = c[key] + max(gap, 0), c[key + "s"]
    return n, start


SPLITS = "https://api.nasdaq.com/api/calendar/splits?date={}"


def split_calendar(h):
    """nasdaq.com 주식 분할 캘린더로 1년치 주식병합(역분할) 기록을 모아요. 처음엔 하루씩 거슬러 채우고(한 번에 120일),
    그다음엔 새 날짜만 받아요. {티커: [{d: 시행일, r: 배수}]}"""
    spl = h.setdefault("spl", {})
    done = set(h.setdefault("spl_days", []))
    today = datetime.now(KST).date()
    want = [today + timedelta(days=k) for k in range(30, -366, -1)]
    todo = [d for d in want if d.weekday() < 5 and (str(d) not in done or d >= today - timedelta(days=3))][:120]
    got = 0
    for d in todo:
        try:
            j = json.loads(fetch(SPLITS.format(d), sec=False, timeout=15))
        except Exception:
            continue
        rows = ((j.get("data") or {}).get("rows")) or []
        for r in rows:
            sym = str(r.get("symbol", "")).upper()
            m = re.match(r"\s*([\d.]+)\s*[:\-/]\s*([\d.]+)", str(r.get("ratio", "")))
            ex = str(r.get("executionDate") or r.get("payableDate") or "")
            mm = re.match(r"(\d{2})/(\d{2})/(\d{4})", ex)
            if not (sym and m and mm):
                continue
            a, b = float(m.group(1)), float(m.group(2))
            if a >= b:  # 1:20처럼 앞이 작아야 주식병합(역분할)
                continue
            iso = f"{mm.group(3)}-{mm.group(1)}-{mm.group(2)}"
            lst = spl.setdefault(sym, [])
            if not any(x["d"] == iso for x in lst):
                lst.append({"d": iso, "r": round(b / a)})
                got += 1
        done.add(str(d))
    cut = str(today - timedelta(days=400))
    h["spl_days"] = sorted(x for x in done if x >= cut)
    for k in list(spl):
        spl[k] = [x for x in spl[k] if x["d"] >= cut]
        if not spl[k]:
            del spl[k]
    print(f"    주식 분할 캘린더 {len(todo)}일 확인 · 새 주식병합 {got}건 · 기록 {sum(len(v) for v in spl.values())}건")
    return spl


EFTS = ("https://efts.sec.gov/LATEST/search-index?q=%22reverse%20stock%20split%22%20%22split-adjusted%20basis%22&forms=8-K,6-K"
        "&dateRange=custom&startdt={}&enddt={}&from={}")


def efts_splits(h, cik2k):
    """SEC 전문 검색으로 '병합 후 기준으로 거래 시작(split-adjusted basis)' 공시를 찾아 1년치 주식병합 날짜를 보강해요.
    달마다 한 번 받고 기록해 둬요 (h['spl2'] = {티커: [날짜]}, h['efts_m'] = 받은 달)."""
    spl2 = h.setdefault("spl2", {})
    done = set(h.setdefault("efts_m", []))
    today = datetime.now(KST).date()
    months = []
    y, m = today.year, today.month
    for _ in range(13):
        months.append((y, m))
        y, m = (y, m - 1) if m > 1 else (y - 1, 12)
    got = 0
    for i, (y, m) in enumerate(months):
        key = f"{y}-{m:02d}"
        if key in done and i > 1:  # 이번 달·지난달은 매번 다시 봐요
            continue
        start = f"{key}-01"
        end = str(_month_end(y, m))
        ok = True
        for frm in range(0, 1000, 100):
            try:
                j = json.loads(fetch(EFTS.format(start, end, frm), timeout=30))
            except Exception:
                ok = False
                break
            hits = (j.get("hits") or {}).get("hits") or []
            for hit in hits:
                src = hit.get("_source") or {}
                fd = src.get("file_date") or ""
                for c in src.get("ciks") or []:
                    k = cik2k.get(str(int(c)))
                    if k and fd and fd not in spl2.get(k, []):
                        spl2.setdefault(k, []).append(fd)
                        got += 1
            if len(hits) < 100:
                break
        if ok:
            done.add(key)
    cut = str(today - timedelta(days=400))
    h["efts_m"] = sorted(x for x in done if x >= cut[:7])
    for k in list(spl2):
        spl2[k] = sorted(d for d in spl2[k] if d >= cut)
        if not spl2[k]:
            del spl2[k]
    print(f"    SEC 전문 검색 주식병합 공시: 새 {got}건 · 기록 {sum(len(v) for v in spl2.values())}건")
    return spl2


def pump_history(firms):
    """1주일에 한 번씩 1년치 주가로 '급등 후 급락' 이력을 새로 찾아 저장하고, 회사에 붙여요."""
    from concurrent.futures import ThreadPoolExecutor
    h = load_hist()
    pd = h.setdefault("pd", {})
    today = datetime.now(KST).date()
    old = lambda k: ((today - datetime.strptime(pd.get(k, {}).get("day", "2000-01-01"), "%Y-%m-%d").date()).days >= 7
                     or (pd[k].get("b1") and "b1s" not in pd[k]))  # 예전 기록(시작일 없음)은 다시 받아요
    todo = [f["k"] for f in firms.values() if old(f["k"])][:PD_MAX]
    with ThreadPoolExecutor(max_workers=PRICE_WORKERS) as pool:
        for k, eps in zip(todo, pool.map(pump_dumps, todo)):
            if eps is not None:
                pd[k] = dict({"day": str(today), "ep": eps}, **BELOW.get(k, {}))
    spl = split_calendar(h)
    try:
        spl2 = efts_splits(h, {f["cik"]: f["k"] for f in firms.values()})
    except Exception as e:
        print("    ※ SEC 전문 검색 오류:", e)
        spl2 = h.get("spl2", {})
    save_hist(h)
    cnt = 0
    for f in firms.values():
        c = pd.get(f["k"]) or {}
        for key, lim in (("b1", 1.0), ("b01", 0.1)):
            n, start = below_streak(f, c, key, lim)
            for k2 in (key, key + "s"):
                f.pop(k2, None)
            if n:
                f[key], f[key + "s"] = n, start
        f.pop("w52", None)
        if c.get("w52"):
            f["w52"] = c["w52"]
        f.pop("rsy", None)
        rs = {x["d"]: x for x in (c.get("rsy") or [])}  # 가격 기록에서 찾은 병합 + nasdaq 분할 캘린더
        near = lambda d0, days: any(abs((datetime.strptime(d0, "%Y-%m-%d") - datetime.strptime(d, "%Y-%m-%d")).days) <= days for d in rs)
        for x in spl.get(f["k"], []):
            if x["d"] <= str(today) and not near(x["d"], 5):
                rs[x["d"]] = x
        for d in spl2.get(f["k"], []):  # 공시 날짜 기준 (시행일은 보통 며칠 뒤), 배수는 몰라요
            if not near(d, 25):
                rs[d] = {"d": d, "r": None}
        if rs:
            f["rsy"] = sorted(rs.values(), key=lambda x: x["d"])
        eps = c.get("ep")
        for k in ("pde", "pdn", "pdo"):
            f.pop(k, None)
        if not eps:
            continue
        offd = f.get("offd") or []
        for e in eps:  # 고점 5일 전 ~ 10일 뒤 사이 증자 서류
            lo = str(datetime.strptime(e["p"], "%Y-%m-%d").date() - timedelta(days=5))
            hi = str(datetime.strptime(e["p"], "%Y-%m-%d").date() + timedelta(days=10))
            hit = [x for x in offd if lo <= x <= hi]
            if hit:
                e["off"] = hit[0]
        f["pde"], f["pdn"], f["pdo"] = eps[-5:], len(eps), sum(1 for e in eps if e.get("off"))
        cnt += 1
    print(f"    1년치 주가 새로 받음 {len(todo)}곳 · 급등 후 급락 이력 있는 종목 {cnt}곳 · 최근 1년 주식병합 {sum(1 for f in firms.values() if f.get('rsy'))}곳")


def set_volume(f, is_open):
    """거래량(tv)·거래대금(tvl)·평소 대비 배수(rv). 장중이면 지금까지 쌓인 양이에요."""
    v = VOLS.get(f["k"]) or f.get("dv")
    if v and f.get("tpx"):
        f["tv"], f["tvl"] = v, v * f["tpx"]
        # 최근 주식병합이 있으면 과거 거래량과 단위가 달라 '평소의 몇 배'를 빼요
        q = QUOTES.get(f["k"])
        split = q and f.get("px") and not 0.55 <= q[0] / f["px"] <= 1.8  # 가격 기록과 현재가 단위가 다르면
        f["rv"] = round(v / f["av"], 1) if f.get("av") and not split else None
    else:
        for k in ("tv", "tvl", "rv"):
            f.pop(k, None)


def prices(firms, folder):
    """nasdaq.com 과거 주가로 최근 20거래일 변동성을 계산해요. 동시에 여러 개 받고, 오늘 받은 건 저장해 둬요."""
    from concurrent.futures import ThreadPoolExecutor
    path = os.path.join(folder, "price_cache.json")
    today = datetime.now(KST).strftime("%Y-%m-%d")
    try:
        with open(path, encoding="utf-8") as fh:
            cache = json.load(fh)
        if cache.get("day") != today or cache.get("open") or market_open():
            cache = {}  # 장중에는 매번 새로 받아요
    except Exception:
        cache = {}
    got = cache.get("p", {})
    todo = [f["k"] for f in firms.values() if f["k"] not in got]
    print(f"3/7 최근 주가를 받는 중 (새로 받을 곳 {len(todo):,}곳, 오늘 저장된 곳 {len(got):,}곳)...")
    end = datetime.now()
    start = end - timedelta(days=45)
    is_open = market_open()
    skip = et_now().strftime("%m/%d/%Y") if is_open else None
    ok = 0
    with ThreadPoolExecutor(max_workers=PRICE_WORKERS) as pool:
        probe = todo[:15]  # 처음 15개가 모두 실패하면 접속이 막힌 것으로 보고 건너뛰어요
        for k, r in zip(probe, pool.map(lambda t: one_price(t, start, end, skip), probe)):
            if r:
                got[k], ok = r, ok + 1
        if probe and ok == 0:
            print("    ※ 주가를 받지 못했어요. nasdaq.com 접속이 막혔을 수 있어요 (변동성 없이 계속해요)")
        else:
            rest = todo[15:]
            for n, (k, r) in enumerate(zip(rest, pool.map(lambda t: one_price(t, start, end, skip), rest)), 1):
                if r:
                    got[k], ok = r, ok + 1
                if n % 50 == 0:
                    print(f"    {n + len(probe):,}/{len(todo):,}")
    et = et_now()
    for f in firms.values():
        if f["k"] in got:
            f.update(got[f["k"]])
        q = QUOTES.get(f["k"])
        if is_open and q and q[1] is not None:  # 장중: 그 시각 가격과 등락률
            f.update(tpx=q[0], tchg=q[1], tlab=f"장중 · 한국 시간 {datetime.now(KST):%H:%M} 기준")
        elif "dchg" in f:  # 장 마감 후·주말: 마지막 거래일 본장 종가
            f.update(tpx=f["px"], tchg=f["dchg"], tlab=f"{f['dd'][:5].replace('/', '.')} 본장 종가")
        elif q and q[1] is not None:
            f.update(tpx=q[0], tchg=q[1], tlab="최근 종가")
        if "tchg" in f:
            f["tabs"] = abs(f["tchg"])
        set_volume(f, is_open)
    try:
        with open(path, "w", encoding="utf-8") as fh:
            json.dump({"day": today, "open": is_open, "p": got}, fh)
    except Exception:
        pass
    print(f"    주가 {sum(1 for f in firms.values() if 'vol' in f):,}곳 확인")


def one_trades(ticker, start="09:30"):
    """nasdaq.com 체결 목록 중 start부터 30분 칸 [(시각, 가격, 주수)] 시간순. 나스닥 거래소 체결만 들어 있어요.
    받기에 실패하면 None, 체결이 없으면 빈 목록."""
    try:
        raw = fetch(TRADES.format(ticker, start), sec=False, timeout=PRICE_TIMEOUT)
        d = json.loads(raw)
    except Exception as e:
        TR_DIAG.setdefault("error", f"{ticker} {start}: {e}")
        return None
    rows = (d.get("data") or {}).get("rows") or []
    if not rows:
        TR_DIAG.setdefault("empty", f"{ticker} {start}: {raw[:300]}")
    end = f"{int(start[:2]) + (1 if start[3:] == '30' else 0):02d}:{'00' if start[3:] == '30' else '30'}"
    out = []
    for r in rows:
        t = str(r.get("nlsTime", "")).strip()
        p, v = _pf(str(r.get("nlsPrice", "")).replace(" ", "")), _pf(r.get("nlsShareVolume"))
        if p and v and start <= t[:5] < end:
            out.append((t, p, int(v)))
    if rows and not out:
        TR_DIAG.setdefault("filtered", f"{ticker} {start}: 받은 {len(rows)}건이 모두 칸 밖, 예: {rows[0]}")
    out.sort(key=lambda x: x[0])
    return out


def accumulation(trades):
    """매집 신호 두 가지:
    ① 1만 주 이상이면서 천 주 단위로 딱 떨어지는 큰 체결이 반복되고 대부분 올라가는(또는 같은) 가격에 체결됨
    ② 1만 주 이상 체결이 똑같은 수량(예: 13,245주)으로 2번 이상 반복됨 (단위 상관없이)"""
    from collections import Counter
    big, prev, last_tick, allbig = [], None, 0, []
    for t, p, v in trades:
        if prev is not None and p != prev:
            last_tick = 1 if p > prev else -1
        prev = p
        if v >= ACC_MIN:
            allbig.append((t, p, v, last_tick))
            if v % ACC_ROUND == 0:
                big.append((t, p, v, last_tick))
    same = Counter(b[2] for b in allbig)
    ssize, srep = same.most_common(1)[0] if same else (0, 0)
    if srep >= 2:  # 같은 수량 반복 체결도 신호에 넣어요
        big = sorted(set(big) | {b for b in allbig if same[b[2]] >= 2}, key=lambda b: b[0])
    if not big:
        return None
    up = sum(1 for b in big if b[3] >= 0) / len(big)
    size, rep = Counter(b[2] for b in big).most_common(1)[0]
    lvl = 0
    if len(big) >= 3 and up >= 2 / 3:
        lvl = 3 if (len(big) >= 6 or rep >= 3) else 2
    elif len(big) >= 2:
        lvl = 1
    if srep >= 2:  # 1만 주 이상 같은 수량 2번 → 매집 신호, 3번 이상 → 강한 매집 신호
        lvl = max(lvl, 3 if srep >= 3 else 2)
    return {"lvl": lvl, "n": len(big), "sum": sum(b[2] for b in big), "up": round(up * 100),
            "rep": [size, rep], "same": [ssize, srep] if srep >= 2 else None,
            "ex": [[b[0], b[1], b[2]] for b in big[-6:]], "all": len(trades)}


BARS = "https://query1.finance.yahoo.com/v8/finance/chart/{}?interval=1m&range=1d"
ACCV_X = 8          # 1분 거래량이 그날 보통(중앙값)의 이 배수 이상이고
ACCV_MIN = 10_000   # 이 주수 이상이면서
ACCV_FLAT = 0.01    # 그 1분 동안 가격이 이 비율(1%) 이하로만 움직이면 '조용한 거래량 급증'으로 봐요


def minute_bars(ticker):
    """오늘 1분봉 [(미국 동부 HH:MM, 시가, 종가, 거래량)]. 실패하면 None."""
    try:
        d = json.loads(fetch(BARS.format(ticker), sec=False, timeout=PRICE_TIMEOUT))
        r = d["chart"]["result"][0]
        off = int(r["meta"].get("gmtoffset") or -18000)
        q = r["indicators"]["quote"][0]
        out = []
        for t, o, c, v in zip(r.get("timestamp") or [], q.get("open") or [], q.get("close") or [], q.get("volume") or []):
            if o and c and v is not None:
                hm = datetime.fromtimestamp(t + off, tz=timezone.utc).strftime("%H:%M")
                if "09:30" <= hm < "16:00":
                    out.append((hm, float(o), float(c), int(v)))
        return out
    except Exception as e:
        TR_DIAG.setdefault("bars_error", f"{ticker}: {str(e)[:150]}")
        return None


def acc_bars(bars, start):
    """1분봉으로 보는 매집 신호(체결 목록을 못 받을 때). 그 30분 칸에서
    가격은 거의 그대로인데 1분 거래량이 그날 보통의 8배·1만 주 이상으로 튄 분이
    3번 이상(그중 3분의 2 이상이 오르거나 같은 가격으로 끝남)이면 매집 신호, 5번 이상이면 강한 매집 신호."""
    vols = sorted(b[3] for b in bars if b[3] > 0)
    if len(vols) < 10:
        return None
    base = vols[len(vols) // 2]
    end = (datetime.strptime(start, "%H:%M") + timedelta(minutes=30)).strftime("%H:%M")
    win = [b for b in bars if start <= b[0] < end]
    hits = [b for b in win if b[0] >= "09:33"  # 장 시작 직후 3분은 원래 거래가 몰려서 빼요
            and b[3] >= max(ACCV_X * base, ACCV_MIN) and abs(b[2] / b[1] - 1) <= ACCV_FLAT]
    if not hits:
        return {"lvl": 0, "n": 0, "sum": 0, "up": 0, "rep": [0, 0], "ex": [], "all": sum(b[3] for b in win), "kind": "v", "base": base}
    up = sum(1 for b in hits if b[2] >= b[1]) / len(hits)
    lvl = 1
    if len(hits) >= 3 and up >= 2 / 3:
        lvl = 3 if len(hits) >= 5 else 2
    return {"lvl": lvl, "n": len(hits), "sum": sum(b[3] for b in hits), "up": round(up * 100), "rep": [0, 0],
            "ex": [[b[0], round(b[2], 4), b[3]] for b in hits[-6:]], "all": sum(b[3] for b in win), "kind": "v", "base": base}


def session_day():
    """지금 기준으로 가장 최근(또는 진행 중인) 미국 거래일 날짜"""
    t = et_now()
    d = t.date()
    if t.weekday() >= 5 or (t.hour, t.minute) < (9, 30):
        d -= timedelta(days=1)
    while d.weekday() >= 5:
        d -= timedelta(days=1)
    return d.isoformat()


def done_buckets():
    """끝난 30분 칸 목록. 장중이면 지금까지 끝난 칸, 아니면 하루 전체."""
    if not market_open():
        return list(BUCKETS)
    t = et_now()
    now = f"{t.hour:02d}:{t.minute:02d}"
    return [b for b in BUCKETS if (datetime.strptime(b, "%H:%M") + timedelta(minutes=30)).strftime("%H:%M") <= now]


def acc_scan(firms, buckets):
    """오늘 많이 움직인 종목의 30분 칸별 체결을 보고 매집 가능성 신호를 계산해요."""
    from concurrent.futures import ThreadPoolExecutor
    if not buckets:
        print("    아직 끝난 30분 칸이 없어요")
        return
    day = session_day()
    for f in firms.values():  # 지난 거래일 매집 기록은 지워요 (오늘 확인 대상에서 빠진 종목에 남아 있던 것)
        if f.get("accd") and f["accd"] != day:
            for x in ("accd", "accw", "al", "alday", "acc"):
                f.pop(x, None)
    pick = sorted([f for f in firms.values() if f.get("tabs") is not None], key=lambda f: -f["tabs"])[:ACC_TOP]
    jobs = [(f, b) for f in pick for b in buckets]
    print(f"    큰 정수 체결(매집 신호) 확인 중 ({len(pick)}곳 × 30분 칸 {len(buckets)}개, {day})...")
    with ThreadPoolExecutor(max_workers=PRICE_WORKERS) as pool:
        probe = jobs[:15]
        res = list(pool.map(lambda j: one_trades(j[0]["k"], j[1]), probe))
        if probe and not any(res):
            print("    ※ 체결 목록이 비었거나 받지 못했어요 (휴장일이거나 형식이 다를 수 있어요). 매집 신호 없이 계속해요")
            for k, v in TR_DIAG.items():
                print(f"      진단 {k}: {v}")
            tk = probe[0][0]["k"]
            st = probe[0][1]
            for u in (f"https://api.nasdaq.com/api/quote/{tk}/realtime-trades?&limit=100",
                      f"https://api.nasdaq.com/api/quote/{tk}/realtime-trades?&limit=100&fromTime={st.lstrip('0')}",
                      f"https://api.nasdaq.com/api/quote/{tk}/realtime-trades?limit=100&fromTime={st}&assetclass=stocks",
                      f"https://api.nasdaq.com/api/quote/AAPL/realtime-trades?&limit=100&fromTime={st}",
                      f"https://api.nasdaq.com/api/quote/AAPL/realtime-trades?&limit=100",
                      f"https://api.nasdaq.com/api/quote/{tk}/chart?assetclass=stocks",
                      f"https://query1.finance.yahoo.com/v8/finance/chart/{tk}?interval=1m&range=1d"):
                try:  # 어떤 형식이면 체결이 오는지 알아보는 진단 (원인 찾으면 지울 거예요)
                    if "/chart" in u:  # 대안: 분 단위 차트(거래량이 오는지)
                        raw = fetch(u, sec=False, timeout=PRICE_TIMEOUT)
                        print(f"      진단 대안 {u.split('//')[1][:60]} → {len(raw)}자 · volume 있음={'volume' in raw} · {raw[:220]}")
                        continue
                    j = json.loads(fetch(u, sec=False, timeout=PRICE_TIMEOUT)).get("data") or {}
                    rows = j.get("rows") or []
                    print(f"      진단 {u.split('/quote/')[1][:70]} → {j.get('totalRecords')}건 {str(rows[:1])[:160]}"
                          f" filters={str(j.get('filters') or j.get('topTable', {}).get('filters') or '')[:200]}")
                except Exception as e:
                    print(f"      진단 실패 {u.split('//')[1][:60]}: {e}")
            print("    → 대신 1분봉 거래량으로 매집 신호를 확인해요")
            bars = dict(zip([f["k"] for f in pick], pool.map(lambda f: minute_bars(f["k"]), pick)))
            jobs = [(f, b) for f in pick for b in done_buckets()]  # 1분봉은 하루치가 한 번에 오니까 오늘 모든 칸을 다시 봐요
            res = [None if bars.get(f["k"]) is None else ("v", acc_bars(bars[f["k"]], b)) for f, b in jobs]
        else:
            res += list(pool.map(lambda j: one_trades(j[0]["k"], j[1]), jobs[15:]))
    got = 0
    for (f, b), tr in zip(jobs, res):
        if tr is None:
            continue
        got += 1
        if f.get("accd") != day:
            f["accd"], f["accw"] = day, []
        f["accw"] = [w for w in f["accw"] if w["w"] != b]
        if isinstance(tr, tuple):  # 1분봉 방식
            a = tr[1] or {"lvl": 0, "n": 0, "sum": 0, "up": 0, "rep": [0, 0], "ex": [], "all": 0, "kind": "v"}
        else:
            a = accumulation(tr) or {"lvl": 0, "n": 0, "sum": 0, "up": 0, "rep": [0, 0], "ex": [], "all": len(tr)}
        a["w"] = b
        f["accw"].append(a)
    live = market_open()
    for f in pick:
        ws = sorted(f.get("accw") or [], key=lambda w: w["w"])
        if live:  # 장중에는 아직 오지 않은 칸 기록을 지워요
            ws = [w for w in ws if w["w"] <= buckets[-1]]
        if not ws:
            continue
        f["accw"] = ws
        last = ws[-1]
        f["al"] = last["lvl"]                                  # 가장 최근 30분 칸
        f["alday"] = sum(1 for w in ws if w["lvl"] >= 2)       # 오늘 매집 신호가 있었던 칸 수
        sig = [w for w in ws if w["lvl"] >= 2]
        f["acc"] = (sig[-1] if sig else max(ws, key=lambda w: w["n"])) if any(w["n"] for w in ws) else None
        if not f["acc"]:
            f.pop("acc")
    print(f"    체결 {got}/{len(jobs)}칸 확인 · 최근 30분 매집 신호 {sum(1 for f in pick if (f.get('al') or 0) >= 2)}곳 · "
          f"오늘 한 번이라도 신호 {sum(1 for f in pick if f.get('alday'))}곳")
    if TR_DIAG:
        for k, v in TR_DIAG.items():
            print(f"      진단 {k}: {v}")


def one_profile(ticker):
    """nasdaq.com 회사 소개에서 홈페이지 주소를 찾아요. 실패하면 None, 없으면 빈 글자."""
    try:
        d = json.loads(fetch(PROFILE.format(ticker), sec=False, timeout=PRICE_TIMEOUT))
    except Exception as e:
        TR_DIAG.setdefault("profile_error", f"{ticker}: {e}")
        return None
    data = d.get("data") or {}
    url = data.get("CompanyUrl") or data.get("companyUrl") or {}
    url = url.get("value") if isinstance(url, dict) else url
    if not url:
        TR_DIAG.setdefault("profile_empty", f"{ticker}: {json.dumps(d, ensure_ascii=False)[:300]}")
        return ""
    return re.sub(r"^https?://", "", str(url).strip(), flags=re.I).split("/")[0].lower()


def profiles(firms):
    """홈페이지 주소가 없는 기업은 nasdaq.com 회사 소개에서 가져와요 (회사 마크용)."""
    from concurrent.futures import ThreadPoolExecutor
    todo = [f for f in firms.values() if not f.get("web")]
    if not todo:
        return
    print(f"    회사 홈페이지 찾는 중 ({len(todo):,}곳)...")
    with ThreadPoolExecutor(max_workers=PRICE_WORKERS) as pool:
        probe = todo[:15]
        res = list(pool.map(lambda f: one_profile(f["k"]), probe))
        if not any(r is not None for r in res):
            print("    ※ 회사 소개를 받지 못했어요 (글자 마크로 대신해요)", TR_DIAG.get("profile_error", ""))
            return
        res += list(pool.map(lambda f: one_profile(f["k"]), todo[15:]))
    for f, w in zip(todo, res):
        if w:
            f["web"] = w
    print(f"    회사 홈페이지 {sum(1 for f in todo if f.get('web')):,}곳 찾음", TR_DIAG.get("profile_empty", "")[:200])


def parse_si(text, want):
    """FINRA 공매도 잔고 파일에서 {티커: 잔고 주식 수}"""
    lines = [x for x in text.splitlines() if x.strip()]
    if not lines:
        return {}
    sep = "|" if lines[0].count("|") > lines[0].count(",") else ","
    head = [h.strip().strip('"').lower() for h in lines[0].split(sep)]
    si = next((i for i, h in enumerate(head) if "symbol" in h), None)
    ci = next((i for i, h in enumerate(head) if "current" in h and "short" in h), None)
    if si is None or ci is None:
        return {}
    out = {}
    for ln in lines[1:]:
        row = ln.split(sep)
        try:
            k = row[si].strip().strip('"').upper()
            if k in want:
                out[k] = float(row[ci].replace(",", "").strip('"'))
        except (IndexError, ValueError):
            continue
    return out


def si_history(firms, date):
    """공매도 잔고 추이: 반달마다 나오는 FINRA 파일을 기록해 두고(처음엔 10번 거슬러 채워요) 회사에 붙여요.
    h['si'] = {티커: [[기준일, 발행주식 대비 %], ...]}"""
    if not date:
        return
    h = load_hist()
    hist = h.setdefault("si", {})
    done = set(h.setdefault("si_files", []))
    want = {f["k"]: f for f in firms.values()}
    todo = [date] if date not in done else []
    if len(done) < 6:  # 처음엔 지난 파일들을 거슬러 찾아요
        d = datetime.strptime(date, "%Y-%m-%d")
        while d > datetime.strptime(date, "%Y-%m-%d") - timedelta(days=170):
            d -= timedelta(days=1)
            if d.weekday() >= 5 or d.strftime("%Y-%m-%d") in done:
                continue
            if d.day in (12, 13, 14, 15, 16, 26, 27, 28, 29, 30, 31):  # 기준일은 보통 15일 전후·말일 전후
                todo.append(d.strftime("%Y-%m-%d"))
    got = 0
    for ds in todo:
        if ds in done:
            continue
        try:
            text = fetch(FINRA_SI.format(datetime.strptime(ds, "%Y-%m-%d")), sec=False, timeout=20)
        except Exception:
            continue
        vals = parse_si(text, want)
        if not vals:
            continue
        for k, cur in vals.items():
            sh = want[k].get("sh")
            if sh:
                lst = hist.setdefault(k, [])
                if not any(x[0] == ds for x in lst):
                    lst.append([ds, round(cur / sh * 100, 2)])
        done.add(ds)
        got += 1
    for k in hist:
        hist[k] = sorted(hist[k])[-12:]
    h["si_files"] = sorted(done)[-24:]
    save_hist(h)
    for f in firms.values():
        if len(hist.get(f["k"], [])) >= 2:
            f["sih"] = hist[f["k"]]
    print(f"    공매도 잔고 추이: 파일 {got}개 새로 받음 · 기록된 기준일 {len(done)}개")


def short_interest(firms):
    """FINRA 공식 공매도 잔고 (한 달에 두 번, 기준일로부터 약 7영업일 뒤 공개)"""
    print("    FINRA 공매도 잔고를 찾는 중...")
    want = {f["k"]: f for f in firms.values()}
    d, text, date = datetime.now(), None, None
    for _ in range(50):  # 가장 최근 파일을 날짜를 거슬러 가며 찾아요
        if d.weekday() < 5:
            try:
                text, date = fetch(FINRA_SI.format(d), sec=False), d.strftime("%Y-%m-%d")
                break
            except Exception:
                pass
        d -= timedelta(days=1)
    if not text:
        print("    ※ 공매도 잔고 파일을 찾지 못했어요")
        return None
    lines = [x for x in text.splitlines() if x.strip()]
    sep = "|" if lines[0].count("|") > lines[0].count(",") else ","
    head = [h.strip().strip('"').lower() for h in lines[0].split(sep)]

    def col(*words):
        for i, h in enumerate(head):
            if all(w in h for w in words):
                return i
        return None
    ci = {"sym": col("symbol"), "cur": col("current", "short"), "prev": col("previous", "short"),
          "dtc": col("days", "cover"), "date": col("settlement")}
    if ci["sym"] is None or ci["cur"] is None:
        print("    ※ 공매도 잔고 파일 형식을 읽지 못했어요. 첫 줄:", lines[0][:200])
        return None

    def num(row, k):
        i = ci[k]
        try:
            return float(row[i].replace(",", "").strip('"')) if i is not None and row[i].strip('"') else None
        except (ValueError, IndexError):
            return None
    hit = 0
    for line in lines[1:]:
        row = line.split(sep)
        if len(row) <= ci["sym"]:
            continue
        f = want.get(row[ci["sym"]].strip().strip('"').upper())
        if not f:
            continue
        cur, prev, dtc = num(row, "cur"), num(row, "prev"), num(row, "dtc")
        if cur is None:
            continue
        hit += 1
        f["si"], f["sid"] = cur, (row[ci["date"]].strip('"') if ci["date"] is not None else date)
        if f.get("sh"):
            f["sipct"] = cur / f["sh"] * 100
        if prev:
            f["sip"], f["sich"] = prev, (cur - prev) / prev * 100
        if dtc is not None:
            f["dtc"] = dtc
    print(f"    공매도 잔고 {hit:,}곳 확인 ({date} 파일)")
    if hit == 0:
        print("    ※ 대상 기업이 파일에 하나도 없어요. 이 파일에 거래소 상장 종목이 빠져 있을 수 있어요")
    return date


def short_signal(f):
    """공매도 몰림 신호: 근거마다 점수를 더해요. (점수, 단계 0~3, 근거 목록)"""
    pts, why = 0, []
    p = f.get("sipct")
    if p is not None and p >= SIG["si_mid"]:
        n = 2 if p >= SIG["si_hi"] else 1
        pts += n
        why.append(f"공매도 잔고가 발행주식의 {p:.0f}%")
    c = f.get("sich")
    if c is not None and c >= SIG["si_up"]:
        pts += 2 if c >= SIG["si_jump"] else 1
        why.append(f"잔고가 직전 집계보다 {c:.0f}% 늘었어요")
    if f.get("dtc") is not None and f["dtc"] >= SIG["dtc"]:
        pts += 1
        why.append(f"다 갚는 데 약 {f['dtc']:.1f}일 걸려요")
    sr, srp = f.get("sr"), f.get("srp")
    if sr is not None and sr >= SIG["sv_hi"]:
        pts += 1
        why.append(f"최근 {SHORT_DAYS}일 공매도 거래 비율 {sr:.0f}%")
    if sr is not None and srp is not None and sr - srp >= SIG["sv_rise"]:
        pts += 1
        why.append(f"공매도 거래 비율이 그 전 {SHORT_DAYS}일보다 {sr - srp:.0f}%p 올랐어요")
    if f.get("dil"):
        pts += 1
        why.append(f"최근 {DAYS}일 안에 증자 관련 공시가 있어요")
    if f.get("sho"):
        pts += 2 if f["sho"]["n"] >= 13 else 1
        why.append(f"Reg SHO 결제 불이행 지정 {f['sho']['n']}일째")
    x = f.get("ftd")
    if x and f.get("sh") and x["max"] / f["sh"] >= 0.005:
        pts += 1
        why.append(f"결제 불이행(FTD) 하루 최대 발행주식의 {x['max'] / f['sh'] * 100:.1f}%")
    lvl = 3 if pts >= 5 else 2 if pts >= 3 else 1 if pts >= 1 else 0
    return pts, lvl, why


# ───────── 공시 ─────────
def daily_filings(days):
    print(f"5/7 최근 {days}일 SEC 공시 목록을 받는 중...")
    out, t = [], datetime.now()
    for k in range(days):
        d = t - timedelta(days=k)
        if d.weekday() >= 5:
            continue
        url = f"https://www.sec.gov/Archives/edgar/daily-index/{d.year}/QTR{(d.month - 1) // 3 + 1}/master.{d:%Y%m%d}.idx"
        try:
            text = fetch(url)
        except Exception:
            continue
        for line in text.splitlines():
            p = line.split("|")
            if len(p) == 5 and p[0].isdigit():
                out.append({"cik": p[0], "form": p[2].strip(), "date": p[3].strip(), "file": p[4].strip()})
    return out


def acc_of(file):
    return os.path.basename(file).replace(".txt", "")


SEC_WORKERS = 6  # SEC 요청을 겹쳐 받을 개수 (속도 제한은 fetch 안에서 따로 지켜요)


def _meta_one(cik):
    out, info = {}, {}
    try:
        d = json.loads(fetch(f"https://data.sec.gov/submissions/CIK{int(cik):010d}.json", timeout=20))
        web = (d.get("website") or d.get("investorWebsite") or "").strip()
        if web:
            info["web"] = re.sub(r"^https?://", "", web, flags=re.I).split("/")[0].lower()
        if d.get("sicDescription"):
            info["ind"] = d["sicDescription"]
        rec = d.get("filings", {}).get("recent", {})
        info.update(offer_history(rec.get("form") or [], rec.get("filingDate") or []))
        info.update(next_report(rec.get("form") or [], rec.get("reportDate") or [], d.get("fiscalYearEnd") or ""))
        info.update(insiders(rec.get("form") or [], rec.get("filingDate") or []))
        accs = rec.get("accessionNumber", [])
        its = rec.get("items") or [""] * len(accs)
        docs = rec.get("primaryDocument") or [""] * len(accs)
        for acc, it, doc in zip(accs, its, docs):
            out[acc] = (it or "", doc or "")
        for fm, acc, doc, fd in zip(rec.get("form") or [], accs, docs, rec.get("filingDate") or []):
            if fm in ("10-Q", "10-K", "20-F") and doc:  # 가장 최근 정기보고서 (바이오 일정 찾기용)
                info["prd"] = [acc, doc, fd, fm]
                break
        lim = str(datetime.now(KST).date() - timedelta(days=30))
        f4 = [[acc, doc, fd] for fm, acc, doc, fd in zip(rec.get("form") or [], accs, docs, rec.get("filingDate") or [])
              if fm == "4" and doc and fd >= lim]
        if f4:
            info["f4"] = f4[:40]  # 내부자 거래 신고 원문 (매수·매도 방향 확인용)
    except Exception:
        pass
    return out, info


SHELF_FORMS = {"S-3", "S-3ASR", "F-3", "F-3ASR"}          # 선반 등록: 3년 동안 필요할 때마다 증자 가능
ATM_FORMS = {"424B5"}                                       # 선반 등록 아래에서 실제로 파는 설명서 (ATM·공모). 424B3은 주주 매도용이 많아 뺐어요
REG_FORMS = {"S-1", "F-1", "S-1/A", "F-1/A"}                # 새 증자 등록 신청
OFFER_FORMS = ATM_FORMS | {"S-1", "F-1", "424B1", "424B4"}  # 회사가 직접 파는 서류만 (정정 서류는 안 세요)


def offer_history(forms, dates):
    """SEC 공시 목록(최근 1년~1000건)에서 증자 '수단'과 '습관'을 뽑아요."""
    today = datetime.now(KST).date()
    def ago(d):
        try:
            return (today - datetime.strptime(d, "%Y-%m-%d").date()).days
        except Exception:
            return 99999
    out, n12 = {}, 0
    for fm, d in zip(forms, dates):  # 최신 공시부터 와요
        a = ago(d)
        if fm in SHELF_FORMS and a <= 3 * 365 and "shf" not in out:
            out["shf"] = d
        if fm in ATM_FORMS and a <= 180 and "atm" not in out:
            out["atm"] = d
        if fm in REG_FORMS and a <= 180 and "s1" not in out:
            out["s1"] = d
        if fm in OFFER_FORMS and a <= 365:
            n12 += 1
        if (fm in OFFER_FORMS or fm in ("S-1/A", "F-1/A", "424B3")) and a <= 400:
            out.setdefault("offd", []).append(d)  # 급등 후 급락 이력과 맞춰 볼 증자 서류 날짜
    if n12:
        out["o12"] = n12
    if "offd" in out:
        out["offd"] = sorted(set(out["offd"]))[-40:]
    return out


def _month_end(y, m):
    nxt = datetime(y + (m == 12), m % 12 + 1, 1)
    return (nxt - timedelta(days=1)).date()


def insiders(forms, dates):
    """내부자·대주주 신고: 144(내부자 매도 예정 신고)·4(내부자 거래) 최근 30일, 13D·13G(5% 이상 지분) 최근 90일"""
    today = datetime.now(KST).date()
    n = {"144": 0, "4": 0, "13d": 0, "13g": 0}
    last144 = ""
    for fm, d in zip(forms, dates):
        try:
            a = (today - datetime.strptime(d, "%Y-%m-%d").date()).days
        except Exception:
            continue
        if a > 90:
            break  # 최신 공시부터 와요
        f0 = fm.replace("/A", "")
        if f0 == "144" and a <= 30:
            n["144"] += 1
            last144 = last144 or d
        elif f0 == "4" and a <= 30:
            n["4"] += 1
        elif f0 in ("SC 13D", "SCHEDULE 13D"):
            n["13d"] += 1
        elif f0 in ("SC 13G", "SCHEDULE 13G"):
            n["13g"] += 1
    out = {k: v for k, v in n.items() if v}
    if last144:
        out["l144"] = last144
    return {"ins": out} if out else {}


def _x(tag, s):
    m = re.search(rf"<{tag}>\s*(?:<value>)?\s*([^<]*?)\s*(?:</value>)?\s*</{tag}>", s, re.S)
    return m.group(1).strip() if m else ""


def form4(cik, acc, doc):
    """Form 4 XML에서 장내 매수(P)·매도(S)만 뽑아요. {b: 매수 주식, bv: 매수 금액, s: 매도 주식, sv: 매도 금액, who}"""
    xml = doc.split("/")[-1]
    try:
        x = fetch(f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace('-', '')}/{xml}", timeout=25)
    except Exception:
        return None
    if "<ownershipDocument" not in x:
        return None
    who = _x("rptOwnerName", x)
    role = ("대표·임원" if _x("isOfficer", x) in ("1", "true") else "") or ("이사" if _x("isDirector", x) in ("1", "true") else "") \
        or ("10% 대주주" if _x("isTenPercentOwner", x) in ("1", "true") else "")
    out = {"b": 0, "bv": 0.0, "s": 0, "sv": 0.0, "who": who, "role": role}
    for t in re.findall(r"<nonDerivativeTransaction>(.*?)</nonDerivativeTransaction>", x, re.S):
        code = _x("transactionCode", t)
        try:
            sh = float(_x("transactionShares", t) or 0)
            px = float(_x("transactionPricePerShare", t) or 0)
        except ValueError:
            continue
        if code == "P":
            out["b"] += sh
            out["bv"] += sh * px
        elif code == "S":
            out["s"] += sh
            out["sv"] += sh * px
    return out


def insider_trades(firms):
    """최근 30일 Form 4에서 내부자 장내 매수·매도를 모아 회사에 붙여요. 이미 읽은 신고는 기록(h['f4'])에서 꺼내요."""
    from concurrent.futures import ThreadPoolExecutor
    h = load_hist()
    cache = h.setdefault("f4", {})
    todo = [(f["cik"], a, d) for f in firms.values() for a, d, _ in (f.get("f4") or []) if a not in cache][:800]
    with ThreadPoolExecutor(max_workers=SEC_WORKERS) as pool:
        for (c, a, d), r in zip(todo, pool.map(lambda x: form4(*x), todo)):
            if r is not None:
                cache[a] = r
    keep = {a for f in firms.values() for a, _, _ in (f.get("f4") or [])}
    h["f4"] = {a: v for a, v in cache.items() if a in keep}
    save_hist(h)
    n = 0
    for f in firms.values():
        rs = [h["f4"][a] for a, _, _ in (f.get("f4") or []) if a in h["f4"]]
        f.pop("itr", None)
        b, bv, s_, sv = sum(r["b"] for r in rs), sum(r["bv"] for r in rs), sum(r["s"] for r in rs), sum(r["sv"] for r in rs)
        if b or s_:
            f["itr"] = {"b": round(b), "bv": round(bv), "s": round(s_), "sv": round(sv),
                        "nb": len({r["who"] for r in rs if r["b"]}), "ns": len({r["who"] for r in rs if r["s"]}),
                        "top": sorted(({"who": r["who"], "role": r["role"], "b": round(r["b"]), "s": round(r["s"])} for r in rs if r["b"] or r["s"]),
                                      key=lambda r: -(r["b"] + r["s"]))[:3]}
            n += 1
        f.pop("f4", None)
    print(f"    내부자 거래 신고 새로 읽음 {len(todo)}건 · 장내 매수·매도가 있는 종목 {n}곳")


def next_report(forms, rdates, fye):
    """마지막 정기보고서의 기간 끝 날짜로 다음 보고서와 마감일을 추정해요 (소형 회사 기준:
    분기보고서 45일, 연간보고서 90일, 해외기업 20-F 4개월)."""
    last = {}
    for fm, rd in zip(forms, rdates):
        base = fm.replace("/A", "")
        if base in ("10-Q", "10-K", "20-F") and rd and rd > last.get(base, ""):
            last[base] = rd
    try:
        if "20-F" in last and not ("10-Q" in last or "10-K" in last):
            p = datetime.strptime(last["20-F"], "%Y-%m-%d")
            end = _month_end(p.year + 1, p.month)
            due = _month_end(*((end.year + (end.month + 4 > 12), (end.month + 4 - 1) % 12 + 1)))
            return {"nxr": {"f": "20-F", "p": str(end), "d": str(due)}}
        lp = max((v for k, v in last.items() if k in ("10-Q", "10-K")), default="")
        if not lp:
            return {}
        p = datetime.strptime(lp, "%Y-%m-%d")
        m = p.month + 3
        end = _month_end(p.year + (m > 12), (m - 1) % 12 + 1)
        annual = fye and len(fye) == 4 and end.month == int(fye[:2])
        due = end + timedelta(days=90 if annual else 45)
        return {"nxr": {"f": "10-K" if annual else "10-Q", "p": str(end), "d": str(due)}}
    except Exception:
        return {}


def dilution(f):
    """증자 경보: '돈이 필요한가(현금) + 팔 수단이 있나(등록·서류) + 대기 물량(워런트)'을 점수로. (점수 0~100, 단계 0~3, 근거)
    주가 급등은 점수에 넣지 않고 화면·알림에서 따로 보여줘요."""
    pts, why = 0, []
    def add(n, t):
        nonlocal pts
        pts += n
        why.append(t)
    run, cash, cp = f.get("run"), f.get("cash"), f.get("cashp")
    if run is not None and run >= 0:
        if run < 3:
            add(35, f"현금이 지금 쓰는 속도로 약 {max(run, 0.5):.0f}개월치")
        elif run < 6:
            add(30, f"현금이 지금 쓰는 속도로 약 {run:.0f}개월치")
        elif run < 12:
            add(15, f"현금이 지금 쓰는 속도로 약 {run:.0f}개월치")
    elif run is None and cash is not None and cash < 3e6:
        add(20, f"보유 현금이 {cash / 1e6:.1f}백만 달러뿐이에요")
    if cp is not None and cp < 10 and (run is None or 0 <= run < 12):
        add(5, f"현금이 시가총액의 {cp:.0f}%")
    if f.get("shf"):
        add(10, f"선반 등록(언제든 증자할 수 있는 한도)이 살아 있어요 ({f['shf'][:7].replace('-', '.')} 등록)")
    if f.get("s1"):
        add(15, f"최근 6개월 안에 새 증자 등록(S-1/F-1)을 냈어요 ({f['s1'][:7].replace('-', '.')})")
    if f.get("atm"):
        add(10, f"최근 6개월 안에 실제로 주식을 판 설명서(424B5)가 있어요 ({f['atm'][:7].replace('-', '.')})")
    if f.get("o12", 0) >= 3:
        add(10, f"최근 1년 증자 관련 서류 {f['o12']}건 (자주 증자한 회사)")
    if f.get("warp") is not None and f["warp"] >= HIGH_WARRANT:
        above = f.get("wpx") and f.get("tpx") and f["tpx"] >= float(f["wpx"])
        add(15 if above else 10, f"워런트가 발행주식의 {f['warp']:.0f}%" + (" · 주가가 행사가보다 높아요" if above else ""))
    if f.get("dil"):
        add(10, f"최근 {DAYS}일 안에 증자 관련 공시가 있어요")
    pts = min(pts, 100)
    return pts, (3 if pts >= 75 else 2 if pts >= 55 else 1 if pts >= 35 else 0), why


def filing_meta(firms, rows):
    """모든 대상 기업의 SEC 등록 정보: 공시별 8-K 항목·본문 문서 이름, 회사 홈페이지·업종"""
    from concurrent.futures import ThreadPoolExecutor
    ciks = sorted(firms)
    print(f"6/7 기업 등록 정보와 공시 세부 정보를 확인하는 중 ({len(ciks):,}곳)...")
    meta = {}
    with ThreadPoolExecutor(max_workers=SEC_WORKERS) as pool:
        for n, (c, (part, info)) in enumerate(zip(ciks, pool.map(_meta_one, ciks)), 1):
            meta.update(part)
            firms[c].update(info)
            if n % 200 == 0:
                print(f"    {n:,}/{len(ciks):,}")
    return meta


def clean(page):
    page = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", page)
    page = htmllib.unescape(re.sub(r"<[^>]+>", " ", page))
    return re.sub(r"\s+", " ", page).strip()


def filing_text(cik, acc, primary, prospectus):
    """공시 본문 + 보도자료(EX-99)를 글자만 뽑아요. 증자 설명서는 앞부분(표지)만 읽어요."""
    base = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace('-', '')}/"
    names = [primary] if primary else []
    if not prospectus:
        try:
            idx = json.loads(fetch(base + "index.json", timeout=20))
            items = idx.get("directory", {}).get("item", [])
            if not names:  # 방금 올라온 공시는 본문 이름을 모를 수 있어서 첫 본문 문서를 골라요
                main = [it.get("name", "") for it in items if it.get("name", "").lower().endswith((".htm", ".html"))
                        and not re.search(r"(?i)ex-?\d|index|^r\d+\.htm", it.get("name", ""))]
                names += main[:1]
            for it in items:
                n = it.get("name", "")
                if re.search(r"ex-?99", n, re.I) and n.lower().endswith((".htm", ".html", ".txt")) and n not in names:
                    names.append(n)
        except Exception:
            pass
    parts = []
    for n in names[:3]:
        try:
            t = clean(fetch(base + n, timeout=20))[:25000 if prospectus else 60000]
        except Exception:
            continue
        if not prospectus:  # 문서마다 끝의 면책 문구(일반적인 위험 단어 모음)를 잘라내요
            cut = re.search(r"(?i)forward[- ]looking statements|safe harbor|cautionary (note|statement)", t)
            if cut and cut.start() > 30:
                t = t[:cut.start()]
        parts.append(t)
    return " \n ".join(parts)


def read_filings(filings, meta):
    todo = sorted([f for f in filings if f["form"] in DOC_FORMS], key=lambda r: r["date"], reverse=True)[:MAX_DOCS]
    print(f"7/7 공시 본문 {len(todo)}건을 읽고 요약하는 중...")
    from concurrent.futures import ThreadPoolExecutor

    def one(f):
        acc = acc_of(f["file"])
        try:
            return acc, filing_text(f["cik"], acc, meta.get(acc, ("", ""))[1], f["form"].startswith("424B"))
        except Exception:
            return acc, ""
    texts = {}
    with ThreadPoolExecutor(max_workers=SEC_WORKERS) as pool:
        for n, (acc, text) in enumerate(pool.map(one, todo), 1):
            texts[acc] = text
            if n % 25 == 0:
                print(f"    {n}/{len(todo)}")
    return texts


# 본문에서 찾을 신호: (패턴, 점수, 한국어 이름표). 음수는 기존 주주에게 보통 부정적, 양수는 긍정적인 내용이에요.
SIGNALS = [
    (r"chapter 11|bankruptcy petition|voluntary petition", -3, "파산 절차"),
    (r"reverse (stock |share )?split|share consolidation", -2, "주식병합(역분할)"),
    (r"registered direct offering|underwritten (public )?offering|best[- ]efforts (public )?offering|"
     r"public offering of|private placement|at[- ]the[- ]market(?![- ](?:open|close|opening))|securities purchase agreement", -2, "증자·주식 매각"),
    (r"minimum bid price|deficiency (letter|notice)|not in compliance with (nasdaq )?listing rule|"
     r"notification (letter )?from the listing qualifications", -2, "상장요건 미달 통지"),
    (r"(received|receipt of|issued) (a |the )?(staff )?delisting determination|determined to delist|"
     r"panel (has )?denied|denied the company'?s? request", -4, "상장폐지 절차"),
    (r"panel (has )?granted|granted (the company )?(an |a )?(exception|extension)|"
     r"grant(ed)? the company'?s? request for (an |a )?(exception|extension)|"
     r"additional (180|one hundred eighty)[- ](calendar[- ])?day", 1, "상장 유지 기한 연장"),
    (r"did not (meet|achieve) (its |the )?primary (efficacy )?endpoint|failed to (meet|achieve) (its |the )?primary", -3, "임상 실패"),
    (r"(met|achieved) (its |the )?primary (efficacy )?endpoint|statistically significant (improvement|reduction)", 3, "임상 성공"),
    (r"reduction in (force|workforce)|workforce reduction|restructuring plan|lay ?offs?\b", -1, "구조조정·감원"),
    (r"impairment (charge|loss)|material impairment", -1, "자산 손상"),
    (r"increase (in )?(the )?(number of )?authorized (shares|ordinary shares|common stock)", -1, "발행 가능 주식 수 확대"),
    (r"unregistered sales? of equity|issued .{0,60}shares .{0,60}(upon|in connection with) (the )?(conversion|exercise|settlement)", -1, "미등록 주식 발행"),
    (r"substantial doubt|going concern", -2, "계속기업 불확실성"),
    (r"event of default|forbearance agreement", -2, "채무 불이행"),
    (r"non-reliance|restate(ment)? of (its |our |the )?(previously issued )?financial", -2, "재무제표 재작성"),
    (r"convertible (promissory )?(note|debenture)s?|convertible preferred", -1, "전환증권 발행"),
    (r"material weakness", -1, "내부통제 취약"),
    (r"(notified|informed) .{0,60}resign|tendered (his|her) resignation", -1, "임원 사임"),
    (r"terminat(ed|ion of) .{0,40}(agreement|merger)", -1, "계약 해지"),
    (r"regained compliance|now in compliance with|has regained", 2, "상장요건 회복"),
    (r"fda (approval|approved|clearance|cleared)|510\(k\) clearance|breakthrough (therapy|device) designation", 3, "FDA 승인·지정"),
    (r"complete response letter|\bcrl\b", -3, "FDA 거절(CRL)"),
    (r"clearance of (its |an |the )?investigational new drug|\bind\b (application )?(was |has been )?(cleared|accepted)|fda (has )?cleared (its |the )?ind", 1, "임상 승인(IND)"),
    (r"(awarded|wins|won|secured|received) .{0,50}(contract|purchase order|order worth)", 2, "수주·계약 획득"),
    (r"share (re)?purchase program|stock buyback|share buyback", 2, "자사주 매입"),
    (r"record (quarterly |annual )?revenue|revenue (increased|grew|rose) \d", 1, "매출 증가"),
    (r"returned to profitability|first profitable|net income of \$", 1, "흑자"),
    (r"strategic partnership|collaboration agreement|license agreement|licensing agreement", 1, "제휴·라이선스"),
    (r"withdraw(al|n)? of (the |its )?registration statement|terminated the offering", 1, "증자 철회"),
    (r"merger agreement|definitive agreement to (acquire|merge|be acquired)|business combination agreement", 0, "인수합병 계약"),
]
SIGNALS = [(re.compile(p), s, lab) for p, s, lab in SIGNALS]


def _won_usd(num, unit):
    v = float(num.replace(",", ""))
    return v * (1e9 if unit and unit.startswith("b") else 1e6 if unit and unit.startswith("m") else 1)


def _short_usd(v):
    return f"${v / 1e6:.0f}M" if v >= 1e7 else f"${v / 1e6:.1f}M" if v >= 1e6 else f"${v / 1e3:.0f}K"


MONTHS = {m: i for i, m in enumerate(["january", "february", "march", "april", "may", "june", "july", "august",
                                       "september", "october", "november", "december"], 1)}
# 이름표별 기본 문장 (요약에 쓰여요)
SENT = {
    "FDA 거절(CRL)": "FDA가 승인 대신 보완을 요구하는 서한(CRL)을 보냈어요. 승인이 늦어지거나 어려워질 수 있어요.",
    "임상 승인(IND)": "FDA로부터 임상시험 계획(IND) 승인을 받았어요.",
    "파산 절차": "파산 절차를 시작했다는 내용이에요. 기존 주주에게 매우 중대한 일이에요.",
    "상장폐지 절차": "나스닥으로부터 상장폐지 결정을 통보받았어요. 심리를 요청하지 않으면 거래가 정지될 수 있어요.",
    "계속기업 불확실성": "회사가 계속 사업을 이어갈 수 있을지 불확실하다는 내용이 들어 있어요.",
    "채무 불이행": "빚 상환과 관련해 채무 불이행(디폴트)이나 상환 유예 내용이 있어요.",
    "재무제표 재작성": "과거 재무제표를 다시 작성해야 한다고 밝혔어요.",
    "전환증권 발행": "주식으로 바꿀 수 있는 전환사채나 전환우선주 내용이 있어요. 전환되면 주식 수가 늘어요.",
    "내부통제 취약": "회계 내부통제에 중요한 약점이 있다고 밝혔어요.",
    "임원 사임": "임원이나 이사가 사임했어요.",
    "계약 해지": "기존 계약을 해지했다는 내용이 있어요.",
    "상장요건 회복": "나스닥 상장요건을 다시 충족했다고 밝혔어요.",
    "FDA 승인·지정": "FDA 승인이나 지정을 받았다는 내용이에요.",
    "수주·계약 획득": "새 계약이나 주문을 따냈다고 밝혔어요.",
    "자사주 매입": "자사주를 사들이겠다는 계획을 밝혔어요.",
    "매출 증가": "매출이 늘었다고 밝혔어요.",
    "흑자": "흑자를 냈다고 밝혔어요.",
    "제휴·라이선스": "다른 회사와 제휴나 라이선스 계약을 맺었어요.",
    "증자 철회": "증자 등록이나 공모를 철회했어요. 당장 주식이 늘어날 걱정은 줄었어요.",
    "인수합병 계약": "인수합병 관련 계약을 맺었어요. 조건은 원문에서 확인하세요.",
    "상장 유지 기한 연장": "상장요건을 회복할 기한을 더 받았다고 밝혔어요.",
    "임상 실패": "임상시험이 주요 목표를 달성하지 못했다고 밝혔어요.",
    "임상 성공": "임상시험이 주요 목표를 달성했다고 밝혔어요.",
    "구조조정·감원": "구조조정이나 인력 감축을 한다고 밝혔어요.",
    "자산 손상": "자산 가치를 낮춰 손실로 처리한다고 밝혔어요.",
    "발행 가능 주식 수 확대": "회사가 발행할 수 있는 주식 수를 늘렸어요. 앞으로 증자 여력이 커져요.",
    "미등록 주식 발행": "등록하지 않은 주식을 발행했어요. 전환·행사로 주식 수가 늘었을 수 있어요.",
}
# 핵심을 못 찾았을 때 8-K 항목 번호로 붙이는 기본 문장
ITEM_SENT = {
    "3.01": "나스닥 상장 요건과 관련된 통지나 상장 변경을 공시했어요. 어떤 요건인지는 원문에서 확인하세요.",
    "1.03": "파산 또는 법정관리 절차를 공시했어요.", "4.01": "회계감사 법인이 바뀌었다고 공시했어요.",
    "4.02": "과거 재무제표를 믿을 수 없다고 공시했어요.", "5.01": "회사 지배권이 바뀌었다고 공시했어요.",
    "2.04": "빚을 앞당겨 갚아야 하는 사유가 생겼다고 공시했어요.",
    "1.01": "중요한 계약을 맺었다고 공시했어요.", "1.02": "중요한 계약을 끝냈다고 공시했어요.",
    "2.01": "자산 인수나 처분을 마쳤다고 공시했어요.", "2.02": "실적을 발표했어요.",
    "2.03": "새로운 차입·채무가 생겼다고 공시했어요.", "2.05": "사업 정리나 구조조정 비용을 공시했어요.",
    "2.06": "자산 손상(손실 처리)을 공시했어요.", "3.02": "등록하지 않은 주식이나 증권을 발행했어요. 희석 가능성이 있어요.",
    "3.03": "주주 권리에 영향을 주는 변경을 공시했어요.", "5.02": "임원이나 이사 변동을 공시했어요.",
    "5.03": "정관이나 회계연도를 바꿨다고 공시했어요.", "5.07": "주주총회 결과를 공시했어요.",
    "7.01": "투자자 설명 자료나 보도자료를 공개했어요.", "8.01": "기타 중요 사항을 공시했어요.",
}


def _amount_v(t, pattern):
    m = re.search(pattern, t)
    return _won_usd(m.group(1), m.group(2)) if m else None


def _amount(t, pattern):
    v = _amount_v(t, pattern)
    return _short_usd(v) if v else None


def analyze(form, level, text, items=""):
    """공시 요약: (점수, 신호 pos/neg/mix/neu, 한국어 요약 문장, 이름표들, 새 워런트 수)"""
    t = text.lower()
    if form in PROXY_FORMS:
        return proxy(t)
    cut = re.search(r"forward[- ]looking statements|safe harbor|cautionary (note|statement)", t)
    if cut and cut.start() > 150:
        t = t[:cut.start()]
    prospectus = form.startswith("424B")
    score = {3: -2, 2: -1, 0: 1}.get(level, 0)
    tags = []
    if not prospectus:  # 증자 설명서는 위험 요소 설명이 길어서 단어 점수는 안 매겨요
        for rx, s, lab in SIGNALS:
            if rx.search(t):
                tags.append((s, lab))
        if any(lab == "상장요건 회복" for _, lab in tags):
            tags = [x for x in tags if x[1] != "상장요건 미달 통지"]
        if any(lab == "임상 승인(IND)" for _, lab in tags) and not re.search(r"fda approv|approved by the fda|510\(k\)|breakthrough", t):
            tags = [x for x in tags if x[1] != "FDA 승인·지정"]  # IND 승인은 판매 승인이 아니에요
        score += sum(s for s, _ in tags)
    num = r"(\d[\d,]*(?:\.\d+)?)"  # 문장 끝 마침표는 숫자에 넣지 않아요
    money = r"\$\s?" + num + r"\s*(million|billion)?"
    proceeds_v = _amount_v(t, r"(?:gross|aggregate) (?:cash )?proceeds[^$]{0,80}" + money)
    atm_v = _amount_v(t, r"aggregate (?:offering|sales) price of up to " + money)
    proceeds = _short_usd(proceeds_v) if proceeds_v else None
    atm_max = _short_usd(atm_v) if atm_v else None
    contract_v = _amount_v(t, money + r"\s+(?:contract|purchase order|order)")
    buyback_v = _amount_v(t, r"repurchase (?:up to )?" + money)
    m = re.search(r"(?:public offering|offering|purchase) price (?:of|is|was) \$\s?" + num +
                  r" per (?:share|ordinary share|unit|class a)", t)
    price = f"${float(m.group(1).replace(',', '')):.2f}" if m else None
    m = re.search(r"(?:offering|offer|sell|issue|purchase of) (?:up to |an aggregate of )?([\d,]{6,}) "
                  r"(?:shares|ordinary shares|class a)", t)
    shares = int(m.group(1).replace(",", "")) if m else 0
    nw = 0
    for m in re.finditer(r"warrants? to purchase (?:up to )?(?:an aggregate of )?([\d,]{4,}) (?:shares|ordinary shares|class a)", t):
        nw = max(nw, int(m.group(1).replace(",", "")))
    m = re.search(r"exercise price of \$\s?" + num, t)
    wpx = f"${float(m.group(1).replace(',', '')):.2f}" if m else None
    m = re.search(r"\b(?:1|one)[- ]for[- ](\d{1,3}|[a-z]+(?:[- ][a-z]+)?) reverse", t)
    split = m.group(1) if m else None
    rs = re.search(r"reverse (stock |share )?split|share consolidation", t)
    maybe_split = bool(rs and not split and re.search(
        r"(may|might|could|consider|if necessary|including|such as|whether to)[^.]{0,80}$", t[max(0, rs.start() - 120):rs.start()]))
    if maybe_split:  # "필요하면 주식병합을 할 수 있다" 같은 조건부 문장은 약하게 봐요
        tags = [x for x in tags if x[1] != "주식병합(역분할)"] + [(-1, "주식병합 가능성 언급")]
        score += 1
    if split and not any(lab == "주식병합(역분할)" for _, lab in tags):
        tags.append((-2, "주식병합(역분할)"))
        score -= 0 if prospectus else 2
    mon = "(" + "|".join(MONTHS) + r") (\d{1,2}), (\d{4})"
    m = (re.search(r"split[- ]adjusted basis[^.]{0,80}?" + mon, t) or
         re.search(r"effective (?:as of |on |at [^,]{0,30}on )?" + mon, t))
    eff = f"{MONTHS[m.group(1)]}월 {int(m.group(2))}일" if m else None
    evs = []  # 일정 캘린더용: 주식병합 시행일, FDA 심사 예정일(PDUFA), 임상 결과·시작
    if split and m:
        evs.append({"t": "rs", "d": f"{m.group(3)}-{MONTHS[m.group(1)]:02d}-{int(m.group(2)):02d}", "x": f"{split}:1"})
    if not prospectus:
        fut = catalysts(t)
        evs += fut
        if any(e["t"] == "pdufa" for e in fut):
            tags.append((0, "FDA 심사 일정"))
        if any(e["t"] in ("cat", "catq") for e in fut):
            tags.append((0, "결과 발표 예정"))
        ph = r"phase\s*(1b|1a|2a|2b|1/2|2/3|i/ii|ii/iii|iii|ii|i|1|2|3)\b"
        res = re.search(ph + r"[^.]{0,80}(topline|top-line|results|data readout|readout|data)", t)
        res2 = None if res else re.search(r"(?:topline|top-line|results|data) (?:from|of) (?:its |the |our )?(?:[a-z-]+ )?" + ph, t)
        go = re.search(r"(?:first patient (?:has been |was )?(?:dosed|enrolled)|dosed (?:the )?first patient|initiat(?:ed|es|ion of)|commence[sd]?)[^.]{0,80}" + ph, t)
        PH = {"i": "1", "ii": "2", "iii": "3", "i/ii": "1/2", "ii/iii": "2/3"}
        if (res or res2) and not any(e["t"] in ("cat", "catq") for e in fut):  # 앞으로 발표할 예정이면 '발표했다'로 보지 않아요
            g = (res or res2).group(1)
            evs.append({"t": "ph", "x": f"임상 {PH.get(g, g)}상 결과"})
            tags.append((0, "임상 결과 발표"))
        elif go:
            evs.append({"t": "phs", "x": f"임상 {PH.get(go.group(1), go.group(1))}상 시작"})
            tags.append((1, "임상 시작"))
            score += 1
    tags.sort(key=lambda x: x[0])
    labels = list(dict.fromkeys(lab for _, lab in tags))
    if "임상 결과 발표" in labels and any(x in labels for x in ("임상 성공", "임상 실패")):
        labels.remove("임상 결과 발표")  # 성공·실패가 분명하면 그쪽 이름표만

    # ── 문장 만들기 (중요한 것부터 최대 3문장)
    out = []
    offering = prospectus or "증자·주식 매각" in labels
    if offering:
        kind = ("ATM(시장에서 조금씩 파는) 방식으로 " if re.search(r"at[- ]the[- ]market(?![- ](?:open|close|opening))", t) else
                "등록 직접공모로 " if "registered direct" in t else
                "사모로 " if "private placement" in t else
                "공모로 " if re.search(r"underwritten|public offering", t) else "")
        if atm_max and kind.startswith("ATM"):
            out.append(f"ATM(시장에서 조금씩 파는) 방식으로 최대 {atm_max}어치 새 주식을 팔 수 있게 했어요.")
        elif price or proceeds or shares:
            bits = []
            if price:
                bits.append(f"주당 {price}에")
            if shares:
                bits.append(f"{shares:,}주를 팔아")
            else:
                bits.append("새 주식을 팔아")
            out.append(f"{kind}{' '.join(bits)} " + (f"약 {proceeds} 규모 자금을 모아요." if proceeds else "자금을 모아요."))
        elif not prospectus:  # 설명서인데 숫자를 못 찾으면 아래 쉬운 설명만 보여줘요
            out.append(f"{kind}새 주식을 팔아 돈을 모으는 내용이에요.")
    if nw:
        out.append(f"{'행사가 ' + wpx + ' ' if wpx else ''}워런트 {nw:,}주도 함께 나와서, 나중에 주식 수가 더 늘어날 수 있어요.")
    if "상장요건 미달 통지" in labels:
        kind = ("주가 $1 이상" if "bid price" in t else
                "자기자본" if re.search(r"(stock|share)holders['’]? equity|equity requirement", t) else
                "상장주식 시가총액" if "market value of listed securities" in t else
                "유통주식 시가" if "market value of publicly held shares" in t else
                "보고서 제때 제출" if re.search(r"timely file|periodic (report|filing)|form 10-[kq]|annual report", t) else "상장")
        m = re.search(r"(\d{2,3}) calendar days", t)
        out.append(f"나스닥으로부터 {kind} 요건 미달 통지를 받았어요." + (f" {m.group(1)}일 안에 회복해야 해요." if m else ""))
    if split:
        out.append(f"주식 {split}주를 1주로 합치는 주식병합을 해요" + (f" ({eff}부터)." if eff else "."))
    elif "주식병합(역분할)" in labels:
        out.append("주식병합(역분할) 계획이 언급됐어요.")
    elif "주식병합 가능성 언급" in labels:
        out.append("요건을 회복하지 못하면 주식병합(역분할)을 할 수 있다고 밝혔어요.")
    for e in evs:
        if e["t"] == "pdufa":
            y, mo, dd = e["d"].split("-")
            out.append(f"FDA 심사 결과 예정일(PDUFA)이 {int(mo)}월 {int(dd)}일이에요.")
        elif e["t"] == "cat":
            y, mo, dd = e["d"].split("-")
            out.append(f"{int(mo)}월 {int(dd)}일에 {'학회에서 ' if '학회' in e['x'] else ''}결과·데이터를 발표할 예정이에요.")
        elif e["t"] == "catq":
            out.append(e["x"].split(" 결과")[0] + "에 결과 발표를 예상한다고 밝혔어요.")
        elif e["t"] in ("ph", "phs"):
            out.append(e["x"] + ("를 발표했어요." if e["t"] == "ph" else "을 알렸어요."))
    for lab in sorted(labels, key=lambda x: -abs(next(s for s, l in tags if l == x))):
        if lab in ("증자·주식 매각", "주식병합(역분할)", "주식병합 가능성 언급", "상장요건 미달 통지") or lab not in SENT:
            continue
        line = SENT[lab]
        if lab == "수주·계약 획득":
            amt = _amount(t, money + r"\s+(?:contract|purchase order|order)")
            if amt:
                line = f"약 {amt} 규모의 새 계약이나 주문을 따냈다고 밝혔어요."
        if lab == "자사주 매입":
            amt = _amount(t, r"repurchase (?:up to )?" + money)
            if amt:
                line = f"최대 {amt}어치 자사주를 사들이겠다고 밝혔어요."
        out.append(line)
    out = out[:3]
    if not out and items:
        out = [ITEM_SENT[x.strip()] for x in items.split(",") if x.strip() in ITEM_SENT][:2]
    if not out and text and not prospectus:
        out = ["눈에 띄는 핵심 내용을 찾지 못했어요. 원문을 확인하세요."]
    neg = any(s < 0 for s, _ in tags) or score < 0
    pos = any(s > 0 for s, _ in tags)
    sent = "neg" if score <= -2 else "pos" if score >= 2 else "mix" if (neg and pos) else "neu"
    extra = {"proceeds": proceeds_v or atm_v, "shares": shares,
             "contract": contract_v if "수주·계약 획득" in labels else None,
             "buyback": buyback_v if "자사주 매입" in labels else None, "split": split, "ev": evs,
             "op": float(price[1:]) if offering and price else None}
    return score, sent, " ".join(out), labels, nw, extra


PROPOSALS = [
    (r"reverse (stock |share )?split|share consolidation", "주식병합", -1),
    (r"increase (in )?(the )?(number of )?authorized (shares|ordinary shares|common stock)", "발행 가능 주식 수 확대", -1),
    (r"nasdaq (listing )?rule 5635|issuance of (shares|common stock) (upon|in excess|in connection)", "대량 신주 발행 승인", -1),
    (r"(equity|stock|omnibus) incentive plan", "주식 보상 계획", 0),
    (r"merger|business combination", "합병", 0),
    (r"election of (directors|the director)", "이사 선임", 0),
]


QWORD = {"first": 1, "1st": 1, "second": 2, "2nd": 2, "third": 3, "3rd": 3, "fourth": 4, "4th": 4}


def _q_end(y, q):
    return str(_month_end(y, q * 3))


def catalysts(t, src=""):
    """앞으로의 바이오 일정: PDUFA 날짜, '○월 ○일에 결과 발표 예정', 학회 발표 예정, '2027년 1분기 결과 예상'."""
    mon = "(" + "|".join(MONTHS) + r") (\d{1,2}),? (\d{4})"
    day = lambda m, o=0: f"{m.group(3 + o)}-{MONTHS[m.group(1 + o)]:02d}-{int(m.group(2 + o)):02d}"
    evs, seen = [], set()
    def add(e):
        k = (e["t"], e["d"])
        if k not in seen:
            seen.add(k)
            evs.append(dict(e, src=src) if src else e)
    for m in re.finditer(r"pdufa[^.]{0,120}?" + mon, t):
        add({"t": "pdufa", "d": day(m)})
    what = r"(topline|top-line|interim|final|preliminary|clinical)?\s*(data|results|readout)"
    for m in re.finditer(r"(?:will|to|plans to|expects to|intends to) (?:report|announce|release|present|share|host)[^.]{0,120}?"
                         + what + r"[^.]{0,120}?\bon " + mon, t):
        add({"t": "cat", "d": day(m, 2), "x": "결과·데이터 발표 예정"})
    for m in re.finditer(r"(?:will (?:deliver an? |give an? )?(?:oral |poster )?present(?:ation)?|presentation)[^.]{0,80}?(?:data|results|poster)"
                         r"[^.]{0,120}?\bon " + mon, t):
        add({"t": "cat", "d": day(m), "x": "학회 데이터 발표 예정"})
    for m in re.finditer(what + r"[^.]{0,100}?(?:expected|anticipated|expects|anticipates|planned|on track)[^.]{0,60}?"
                         r"(?:in|during|by) (?:the )?(first|1st|second|2nd|third|3rd|fourth|4th) (quarter|half) (?:of )?(\d{4})", t):
        q = QWORD[m.group(3)]
        q = q if m.group(4) == "quarter" else q * 2
        y = int(m.group(5))
        label = f"{y}년 {QWORD[m.group(3)]}분기" if m.group(4) == "quarter" else f"{y}년 {'상' if QWORD[m.group(3)] == 1 else '하'}반기"
        add({"t": "catq", "d": _q_end(y, q), "x": f"{label} 결과 발표 예상"})
    return evs


BIO_IND = re.compile(r"pharmaceutical|biological|medicinal|in vitro|diagnostic|surgical|medical|biotech", re.I)


def periodic_catalysts(firms, cache):
    """제약·바이오·의료기기 회사의 최신 10-Q·10-K·20-F에서 앞으로의 FDA·임상 일정을 찾아요.
    보고서가 바뀐 회사만 새로 읽어요 (cache: {cik: {acc, ev}})."""
    from concurrent.futures import ThreadPoolExecutor
    todo = [f for f in firms.values() if f.get("prd") and BIO_IND.search(f.get("ind") or "")
            and cache.get(f["cik"], {}).get("acc") != f["prd"][0]][:PERIODIC_MAX]

    def one(f):
        acc, doc, fd, fm = f["prd"]
        try:
            raw = fetch(f"https://www.sec.gov/Archives/edgar/data/{int(f['cik'])}/{acc.replace('-', '')}/{doc}", timeout=40)
            t = clean(raw[:6_000_000]).lower()
            return f["cik"], {"acc": acc, "ev": catalysts(t, f"{fm} {fd[2:7].replace('-', '.')}")}
        except Exception:
            return f["cik"], None
    with ThreadPoolExecutor(max_workers=SEC_WORKERS) as pool:
        for c, r in pool.map(one, todo):
            if r:
                cache[c] = r
    print(f"    바이오 정기보고서 새로 읽음 {len(todo)}곳 (저장된 곳 {len(cache)}곳)")


CTG = ("https://clinicaltrials.gov/api/v2/studies?query.spons={}&pageSize=50&format=json"
       "&filter.overallStatus=RECRUITING,ACTIVE_NOT_RECRUITING,NOT_YET_RECRUITING,ENROLLING_BY_INVITATION")
NAME_TAIL = re.compile(r"\b(inc|corp|corporation|co|company|ltd|limited|plc|holdings?|group|n\.?v|s\.?a|ag|se|llc|l\.?p)\b\.?", re.I)


def ctg_trials(firms, cache):
    """ClinicalTrials.gov(미국 정부 임상시험 등록)에서 회사가 주관하는 진행 중 임상의 '주요 결과 수집 종료 예정일'을 받아요.
    1주일에 한 번씩 새로 받아요 (cache: {cik: {day, ev}})."""
    today = datetime.now(KST).date()
    todo = [f for f in firms.values() if BIO_IND.search(f.get("ind") or "")
            and (today - datetime.strptime(cache.get(f["cik"], {}).get("day", "2000-01-01"), "%Y-%m-%d").date()).days >= 7][:CTG_MAX]
    n = 0
    for f in todo:
        core = NAME_TAIL.sub("", f["n"]).replace(",", " ").strip()
        core = re.sub(r"\s+", " ", core)
        if len(core) < 3:
            continue
        try:
            time.sleep(0.4)
            d = json.loads(fetch(CTG.format(urllib.parse.quote(core)), sec=False, timeout=25))
        except Exception:
            continue
        ev = []
        key = " ".join(core.lower().split(" ")[:2])  # 앞 두 단어가 주관사 이름에 들어 있어야 해요
        for st in d.get("studies") or []:
            ps = st.get("protocolSection") or {}
            lead = (((ps.get("sponsorCollaboratorsModule") or {}).get("leadSponsor") or {}).get("name") or "").lower()
            if key not in lead:  # 회사가 주관하는 임상만
                continue
            pcd = ((ps.get("statusModule") or {}).get("primaryCompletionDateStruct") or {}).get("date") or ""
            if len(pcd) == 7:
                pcd = str(_month_end(int(pcd[:4]), int(pcd[5:7])))
            if not pcd or pcd < str(today) or pcd > str(today + timedelta(days=550)):
                continue
            phases = (ps.get("designModule") or {}).get("phases") or []
            ph = "/".join(p.replace("PHASE", "").replace("EARLY_", "초기 ") for p in phases if p != "NA") or ""
            title = ((ps.get("identificationModule") or {}).get("briefTitle") or "")[:60]
            nct = (ps.get("identificationModule") or {}).get("nctId") or ""
            ev.append({"t": "ctg", "d": pcd, "x": f"임상{' ' + ph + '상' if ph else ''} 결과 수집 종료 예정", "ti": title, "nct": nct})
        ev.sort(key=lambda e: e["d"])
        cache[f["cik"]] = {"day": str(today), "ev": ev[:4]}
        n += 1
    print(f"    ClinicalTrials.gov 새로 확인 {n}곳 (저장된 곳 {len(cache)}곳)")


def proxy(t):
    """주총 위임장: 주총 날짜와 주요 안건만 뽑아요. 위임장은 위험 문구가 많아서 단어 점수는 매기지 않아요."""
    mon = "(" + "|".join(MONTHS) + r") (\d{1,2}), (\d{4})"
    m = re.search(r"(annual|special|extraordinary) (general )?meeting of (the )?(stockholders|shareholders|members)"
                  r"[^.]{0,200}?(?:held|convene|take place)[^.]{0,80}?" + mon, t[:40000])
    kind = {"annual": "정기", "special": "임시", "extraordinary": "임시"}.get(m.group(1), "") if m else ""
    head = t[:30000]
    props = [(lab, s) for rx, lab, s in PROPOSALS if re.search(rx, head)]
    labels = [lab + " 안건" for lab, s in props if s < 0]
    score = sum(s for _, s in props)
    evs, out = [], []
    if m:
        d = f"{m.group(7)}-{MONTHS[m.group(5)]:02d}-{int(m.group(6)):02d}"
        evs.append({"t": "mtg", "d": d, "x": f"{kind} 주총" + (f" · {', '.join(l for l, _ in props[:3])}" if props else "")})
        out.append(f"{MONTHS[m.group(5)]}월 {int(m.group(6))}일 {kind} 주주총회" +
                   (f"에서 {', '.join(l for l, _ in props[:4])} 안건을 표결해요." if props else "를 열어요."))
    elif props:
        out.append(f"주주총회 안건: {', '.join(l for l, _ in props[:4])}.")
    if any(l == "주식병합" for l, _ in props):
        out.append("주식병합 안건은 통과되면 주식병합으로 이어질 수 있어요.")
    if any(l == "발행 가능 주식 수 확대" for l, _ in props):
        out.append("발행 가능 주식 수를 늘리면 나중에 증자할 여유가 커져요.")
    sent = "neg" if score <= -2 else "neu"
    return score, sent, " ".join(out[:3]), labels, 0, {"ev": evs, "split": None}


def magnitude(firm, extra, nw):
    """공시 규모를 회사 크기와 비교해 강도 점수를 더하거나 빼요. (점수, 근거 목록)"""
    pts, why = 0, []
    cap, sh = firm.get("cap"), firm.get("sh")
    v = extra.get("proceeds")
    if v and cap:
        r = v / cap * 100
        n = 3 if r >= 50 else 2 if r >= 20 else 1 if r >= 5 else 0
        if n:
            pts -= n
            why.append(f"조달 금액이 시총의 {r:.0f}%")
    new = (extra.get("shares") or 0) + (nw or 0)
    if new and sh:
        r = new / sh * 100
        n = 2 if r >= 50 else 1 if r >= 20 else 0
        if n:
            pts -= n
            why.append(f"주식 수 최대 +{r:.0f}%")
    for key, word in (("contract", "계약"), ("buyback", "자사주 매입")):
        v = extra.get(key)
        if v and cap:
            r = v / cap * 100
            n = 3 if r >= 50 else 2 if r >= 20 else 1 if r >= 5 else 0
            if n:
                pts += n
                why.append(f"{word} 금액이 시총의 {r:.0f}%")
    sp = extra.get("split")
    if sp and sp.isdigit() and int(sp) >= 20:
        pts -= 1
        why.append(f"1대 {sp}의 큰 주식병합")
    return pts, why


def strength(total):
    """합계 점수를 -3(강한 악재) ~ +3(강한 호재) 단계로 바꿔요."""
    if total <= -6:
        return -3
    if total <= -3:
        return -2
    if total <= -1:
        return -1
    if total >= 6:
        return 3
    if total >= 3:
        return 2
    if total >= 1:
        return 1
    return 0


def classify(form, items):
    if form in FORM_RULES:
        return FORM_RULES[form]
    if form.startswith("8-K") and items:
        best = (-1, "")
        for it in [x.strip() for x in items.split(",")]:
            if it in ITEM_RULES and ITEM_RULES[it][0] > best[0]:
                best = ITEM_RULES[it]
        return best
    return (-1, "")


def iso_day(d):
    """'20261204'이나 '2026-12-04'를 '2026-12-04'로"""
    d = str(d).replace("-", "")
    return f"{d[:4]}-{d[4:6]}-{d[6:8]}" if len(d) == 8 and d.isdigit() else str(d)


def add_item(firms, f, meta, texts):
    """공시 1건을 분석해 행(row)을 만들고, 그 회사의 합계(공시 수·악재·호재·최악·최고 등)를 더해요. 대상이 아니면 None"""
    firm = firms.get(f["cik"])
    if not firm or f["form"] in SKIP_FORMS:
        return None
    acc = acc_of(f["file"])
    it = meta.get(acc, ("", ""))[0]
    l, w = classify(f["form"], it)
    title = f["form"] + (f" · {FORM_KO[f['form']]}" if f["form"] in FORM_KO else "")
    if it:
        title += " · Item " + it.replace(",", ", ")
    sent, sm, labels, nw, p, pw = "", "", [], 0, None, []
    evs = []
    if acc in texts:
        sc, sent, sm, labels, nw, extra = analyze(f["form"], l, texts[acc], it)
        evs = [dict(e, d=e.get("d") or iso_day(f["date"])) for e in extra.get("ev", [])]
        if not w and labels:  # 6-K처럼 서류 이름만으론 모르는 공시는 본문에서 찾은 이름표를 붙여요
            w, l = labels[0], (2 if sc < 0 else 1)
        mag, pw = magnitude(firm, extra, nw)
        p = strength(sc + mag)
        if sent == "mix" and abs(p) <= 1:
            p = 0
        sent = "mix" if sent == "mix" and p == 0 else "neg" if p < 0 else "pos" if p > 0 else "neu"
    elif w:  # 본문을 안 읽은 공시는 서류 종류만으로 강도를 정해요
        p = {3: -2, 2: -1, 0: 1}.get(l, 0)
        sent = "neg" if p < 0 else "pos" if p > 0 else ""
    easy = EASY_SOLVED if l == 0 else EASY_INFO if l == 1 else EASY.get(w, "")
    d = f["date"].replace("-", "")
    row = ({"cik": f["cik"], "k": firm["k"], "c": firm["n"], "t": title, "d": d, "a": acc,
                 "w": w, "l": l, "e": easy if w else "", "s": sent, "sm": sm, "p": p, "pw": pw, "lb": labels,
                 "u": f"https://www.sec.gov/Archives/edgar/data/{f['cik']}/{acc.replace('-', '')}/{acc}-index.htm"})
    if evs:
        row["ev"] = evs
    if acc in texts and extra.get("op"):
        row["op"] = extra["op"]  # 공모·사모 가격 (주당)
    if l > firm.get("lv", -1):
        firm["lv"], firm["lw"] = l, w
    firm["nf"] = firm.get("nf", 0) + 1
    if sent == "neg":
        firm["neg"] = firm.get("neg", 0) + 1
    if sent == "pos":
        firm["pos"] = firm.get("pos", 0) + 1
    if sm and sent and (d, acc) > (firm.get("lsd", ""), firm.get("lsa", "")):
        firm["ls"], firm["lss"], firm["lsd"], firm["lsa"] = sm, sent, d, acc
    if p is not None:
        firm["sg"] = firm.get("sg", 0) + p
        firm["worst"] = min(firm.get("worst", 0), p)
        firm["best"] = max(firm.get("best", 0), p)
    if nw > firm.get("nw", 0):
        firm["nw"], firm["nwd"] = nw, d
    if f["form"] in DILUTE_FORMS or "3.02" in it or "증자·주식 매각" in labels:
        firm["dil"] = True
    if "주식병합(역분할)" in labels:
        firm["rs"] = True
    return row


def build(firms, filings, meta, texts, short_days, si_date=None):
    rows = [r for r in (add_item(firms, f, meta, texts) for f in filings) if r]
    for firm in firms.values():
        firm.pop("lsa", None)
    for firm in firms.values():
        firm["ps"], firm["pl"], firm["pr"] = short_signal(firm)
        firm["dz"], firm["dl"], firm["dr"] = dilution(firm)
    rows.sort(key=lambda r: (r["d"], r["a"]), reverse=True)
    return {"updated": datetime.now(KST).strftime("%Y.%m.%d %H:%M"), "days": DAYS,
            "short_days": short_days, "si_date": si_date, "etk": etk(), "max": MAX_CAP, "open": market_open(), "site": SITE, "pro": {"price": PRO_PRICE, "url": PRO_URL, "year": PRO_YEAR},
            "th": {"war": HIGH_WARRANT, "short": SIG["sv_hi"], "si": SIG["si_hi"], "vol": VOL_HI},
            "firms": sorted(firms.values(), key=lambda f: f["k"]), "items": rows}


def report_acc(data):
    F = data["firms"]
    acc = sorted([f for f in F if f.get("accw")], key=lambda f: (-(f.get("alday") or 0), -(f.get("al") or 0)))
    print(f"매집 신호: 확인한 종목 {len(acc)} · 최근 30분 신호 {sum(1 for f in acc if (f.get('al') or 0) >= 2)} · "
          f"오늘 한 번이라도 신호 {sum(1 for f in acc if f.get('alday'))}")
    for f in acc[:6]:
        ws = " ".join(f"{w['w']}:{w['lvl']}({w['n']})" for w in f["accw"])
        print(f"   {f['k']:<6} 오늘 신호 {f.get('alday', 0)}칸 | {ws}")


def report(data):
    """실행 기록 끝에 점검 요약을 남겨요. 규칙을 고칠 때 이걸 보고 판단해요."""
    from collections import Counter
    F, I = data["firms"], data["items"]
    cov = lambda k: sum(1 for f in F if f.get(k) is not None)
    print("── 점검 요약 ──")
    print(f"기업 {len(F):,} · 현금 {cov('cash')} · 워런트 {cov('warp')} · 공매도 잔고 {cov('sipct')} · "
          f"거래 비율 {cov('sr')} · 오늘 변동 {cov('tchg')} · 거래량 {cov('tv')} · 평소 대비 {cov('rv')} · 몰림 신호 높음 {sum(1 for f in F if f.get('pl') == 3)}")
    print(f"가치 지표: PER {cov('per')}(적자 {cov('perx')}) · PBR {cov('pbr')}(자본잠식 {cov('pbrx')}) · PSR {cov('psr')} · "
          f"ROE {cov('roe')} · 홈페이지 {cov('web')} · 업종 {cov('ind')} · 한국어 이름 {cov('ko')}")
    miss = [f["k"] for f in F if not f.get("ko")]
    if miss:
        print(f"한국어 이름 없는 종목 {len(miss)}: {' '.join(miss[:60])}{' …' if len(miss) > 60 else ''}")
    read = [i for i in I if i.get("sm")]
    miss = [i for i in read if i["sm"].startswith("눈에 띄는")]
    c = Counter(i["p"] for i in I if i.get("p") is not None)
    print(f"공시 {len(I)} · 요약 {len(read)} · 핵심 못 찾음 {len(miss)} · 강도 " +
          ", ".join(f"{k:+d}:{v}" for k, v in sorted(c.items())))
    report_acc(data)
    up = sorted([f for f in F if f.get("tchg") is not None], key=lambda f: -f["tchg"])
    print("상승률 상위: " + " · ".join(f"{f['k']} {f['tchg']:+.0f}% (시총 ${f['cap'] / 1e6:.0f}M, {f.get('tlab', '')})" for f in up[:6]))
    print("하락률 상위: " + " · ".join(f"{f['k']} {f['tchg']:+.0f}%" for f in up[::-1][:6]))
    d = Counter(f.get("dl", 0) for f in F)
    print(f"증자 경보: 낮음 {d[0]} · 보통 {d[1]} · 높음 {d[2]} · 매우 높음 {d[3]} · 선반 등록 {cov('shf')} · S-1 {cov('s1')} · 424B {cov('atm')} · 현금 개월수 {cov('run')}")
    h = Counter(min(f.get("dz", 0) // 10 * 10, 90) for f in F)
    print("   점수 분포: " + " · ".join(f"{k}~:{h[k]}" for k in range(0, 100, 10)))
    for f in sorted(F, key=lambda f: -f.get("dz", 0))[:6]:
        print(f"   {f.get('dz', 0):>3} {f['k']:<6} {' / '.join(f.get('dr') or [])[:200]}")
    show = sorted(read, key=lambda i: i.get("p") or 0)
    for title, rows in (("악재 쪽", show[:10]), ("호재 쪽", show[::-1][:8]), ("핵심 못 찾음", miss[:8])):
        print(f"  [{title}]")
        for i in rows:
            print(f"   {i.get('p') if i.get('p') is not None else '-':>2} {i['k']:<6} {i['t'][:34]:<34} | {i['sm'][:160]}")


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    p = argparse.ArgumentParser()
    p.add_argument("--out", default="site", help="결과를 저장할 폴더")
    p.add_argument("--quick", action="store_true", help="장중 30분 갱신 (가격·매집 신호만)")
    p.add_argument("--names", action="store_true", help="대상 기업 티커와 영어 이름만 출력 (한국어 이름 만들기용)")
    a = p.parse_args()
    ua()
    check_nasdaq()
    if a.names:
        firms = universe()
        ko = load_ko()
        rows = sorted(firms.values(), key=lambda f: f["k"])
        print(f"NAMES {len(rows)} (한국어 이름 없음 {sum(1 for f in rows if f['k'] not in ko)})")
        for f in rows:
            print(f"NAME\t{f['k']}\t{f['n']}\t{'O' if f['k'] in ko else '-'}")
        return
    if a.quick and quick(a.out):
        return
    try:
        firms = universe()
        print(f"    조건에 맞는 기업 {len(firms):,}곳")
        add_ko(firms)
        fundamentals(firms)
        prices(firms, os.path.dirname(os.path.abspath(__file__)))
        carry_acc(firms, a.out)
        if market_open():  # 장이 끝나면 nasdaq.com이 그날 체결 기록을 지워서, 장중에만 새로 확인해요
            acc_scan(firms, done_buckets())
        sdays = short_volume(firms)
        si_date = short_interest(firms)
        try:
            si_history(firms, si_date)
        except Exception as e:
            print("    ※ 공매도 잔고 추이 오류:", e)
        filings = [f for f in daily_filings(DAYS) if f["cik"] in firms]
        meta = filing_meta(firms, filings)
        profiles(firms)
        texts = read_filings(filings, meta)
        try:
            earn = earnings(firms)
        except Exception as e:
            print("    ※ 실적 발표 일정을 받지 못했어요:", e)
            earn = []
        bio = bio_schedule(firms)
        try:
            pump_history(firms)
        except Exception as e:
            print("    ※ 급등 후 급락 이력 오류:", e)
        try:
            insider_trades(firms)
        except Exception as e:
            print("    ※ 내부자 거래 오류:", e)
        tick = {f["k"] for f in firms.values()}
        try:
            h = load_hist()
            sho = reg_sho(tick, h)
            ftd, ftdf = fails_to_deliver(tick, h)
            save_hist(h)
            for f in firms.values():
                if f["k"] in ftd:
                    f["ftd"] = dict(ftd[f["k"]], per=f"{ftdf[:4]}.{ftdf[4:6]} {'전반' if ftdf.endswith('a') else '후반'}")
            for f in firms.values():
                if f["k"] in sho:
                    f["sho"] = {"s": sho[f["k"]]["s"], "n": sho[f["k"]]["n"]}
        except Exception as e:
            print("    ※ Reg SHO 오류:", e)
        halts = trade_halts(tick) or []
    except Exception as e:
        print("오류가 났어요:", e)
        sys.exit(1)
    data = build(firms, filings, meta, texts, sdays, si_date)
    data["earn"] = earn
    data["bio"] = bio
    data["halts"] = halts
    base = load_base(a.out) or {}
    if base.get("fast"):
        data["fast"] = base["fast"]  # 30분 공시 확인이 어디까지 봤는지 이어받아요
    if base.get("brief"):
        data["brief"] = base["brief"]  # 아침 브리핑은 다음 아침까지 그대로 보여요
    try:
        track(data, "full")
    except Exception as e:
        import traceback
        print("    ※ 성적표 오류:", e, traceback.format_exc()[-600:].replace("\n", " | "))
    if PUSH_APP and PUSH_KEY:
        push_events(data, base, "filings")
        push_changes(data, base)
    path = write_site(data, a.out)
    print(f"완료: 기업 {len(firms):,}곳, 공시 {len(data['items']):,}건")
    report(data)
    print("열기:", path)


def site_url():
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    if "/" in repo:
        owner, name = repo.split("/", 1)
        return f"https://{owner.lower()}.github.io/{name}/"
    return ""


def push_send(title, body, filters, url):
    """OneSignal로 알림 1건을 보내요. 받을 사람이 없으면 OneSignal이 그냥 0명이라고 알려줘요."""
    if not (PUSH_APP and PUSH_KEY) or not filters:
        return 0
    auth = ("Key " if PUSH_KEY.startswith("os_v2") else "Basic ") + PUSH_KEY
    msg = {"app_id": PUSH_APP, "target_channel": "push", "filters": filters,
           "headings": {"en": title}, "contents": {"en": body}, "url": url}
    req = urllib.request.Request("https://api.onesignal.com/notifications", data=json.dumps(msg).encode(),
                                 headers={"Content-Type": "application/json; charset=utf-8", "Authorization": auth})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            res = json.loads(r.read().decode() or "{}")
    except Exception as e:
        print("    ※ 알림 보내기 실패:", getattr(e, "code", ""), e)
        return 0
    return 1 if res.get("id") else 0


def _or(conds):
    out = []
    for c in conds:
        if out:
            out.append({"operator": "OR"})
        out.append(c)
    return out


def watchers(k):
    """관심 종목에 k를 넣은 사람 (이름표 w1~w5 중 하나가 k)"""
    return _or([{"field": "tag", "key": f"w{i}", "relation": "=", "value": k} for i in range(1, PUSH_WATCH + 1)])


def opt(flag):
    """설정 이름표 o 에 flag(s=강한 공시, a=매집, b=아침 브리핑, p=Pro 출시 알림)가 들어 있는 사람. 값은 글자를 정렬한 조합(예: 'abs')"""
    from itertools import combinations
    vals = ["".join(c) for n in (1, 2, 3, 4) for c in combinations("abps", n)]
    return _or([{"field": "tag", "key": "o", "relation": "=", "value": v} for v in vals if flag in v])


def push_kind(i):
    """이 공시가 관심 종목 알림 대상이면 종류 이름(예: '증자·희석'), 아니면 None"""
    p = i.get("p")
    if p is None or abs(p) < PUSH_MIN:
        return None
    labs = set(i.get("lb") or []) | {i.get("w") or ""}
    for name, ls in (PUSH_NEG if p < 0 else PUSH_POS).items():
        if labs & set(ls):
            return name
    return None


def push_events(data, base, kind):
    """새로 생긴 일(강한 공시, 매집 신호)만 골라 알림을 보내고, 보낸 기록을 data['pushed']에 남겨요."""
    if not (PUSH_APP and PUSH_KEY):
        return
    old = (base or {}).get("pushed")
    sent = set(old or [])
    url = site_url()
    n = 0
    if kind == "filings":
        new = [i for i in data["items"] if i["a"] not in sent and (push_kind(i) or (i.get("p") is not None and abs(i["p"]) >= PUSH_ALL))]
        if old is None:  # 알림을 처음 켠 날은 이미 지난 공시로 알림 폭탄이 가지 않게 기록만 해요
            new = []
        PL = {-3: "악재", -2: "악재", -1: "악재", 1: "호재", 2: "호재", 3: "호재"}  # 무료 알림은 호재·악재만 (강도 7단계는 Pro)
        names = {f["k"]: f.get("ko") or f["n"] for f in data["firms"]}
        for i in new:
            if not push_kind(i):
                continue
            line = i["sm"] or i.get("e") or i["t"]
            n += push_send(f"{i['k']} {names.get(i['k'], '')} · {PL[i['p']]} ({push_kind(i)})", line[:150], watchers(i["k"]), f"{url}#s-{i['k']}")
        big = [i for i in new if abs(i["p"]) >= PUSH_ALL]
        if big:
            body = " · ".join(f"{i['k']} {PL[i['p']]}" for i in big[:8]) + (f" 외 {len(big) - 8}건" if len(big) > 8 else "")
            n += push_send(f"오늘 주요 호재·악재 공시 {len(big)}건", body, opt("s"), f"{url}#news")
        sent |= {i["a"] for i in data["items"]}
        keep = {i["a"] for i in data["items"]}
        sent = {x for x in sent if x in keep or x.startswith("acc:")}
    else:
        day = session_day()
        hits = [f for f in data["firms"] if f.get("al", 0) >= 2 and f.get("accd") == day and f.get("acc")]
        new = [f for f in hits if f"acc:{day}:{f['acc']['w']}:{f['k']}" not in sent]
        AL = {2: "매집 신호", 3: "강한 매집 신호"}
        for f in new:
            a = f["acc"]
            n += push_send(f"{f['k']} {f.get('ko') or f['n']} · {AL[f['al']]}",
                           (f"한국 시간 {kst_hm(a['w'])}부터 30분 동안 가격은 그대로인데 1분 거래량이 평소의 8배 넘게 터진 분 {a['n']}번"
                            if a.get("kind") == "v" else f"한국 시간 {kst_hm(a['w'])}부터 30분 동안 1만 주 이상 큰 체결 {a['n']}건")
                           + (f" · {a['same'][0]:,}주가 {a['same'][1]}번 반복" if a.get("same") else "") + " (참고용 베타 신호)",
                           watchers(f["k"]), f"{url}#s-{f['k']}")
        if new:
            body = " · ".join(f"{f['k']} {AL[f['al']]}" for f in new[:8]) + (f" 외 {len(new) - 8}곳" if len(new) > 8 else "")
            n += push_send(f"지난 30분 매집 신호 {len(new)}곳", body, opt("a"), f"{url}#home")
        sent |= {f"acc:{day}:{f['acc']['w']}:{f['k']}" for f in new}
        for f in data["firms"]:  # 관심 종목이 급등 중인데 증자 경보가 높으면 (하루 1번)
            key = f"acc:{day}:dz:{f['k']}"
            if f.get("dl", 0) >= 2 and (f.get("tchg") or 0) >= 30 and key not in sent:
                n += push_send(f"{f['k']} {f.get('ko') or f['n']} · 급등 중, 유상증자 위험 높음",
                               f"오늘 {f['tchg']:+.0f}% · " + " · ".join(f["dr"][:2]), watchers(f["k"]), f"{url}#s-{f['k']}")
                sent.add(key)
        sent = {x for x in sent if not x.startswith("acc:") or x.startswith(f"acc:{day}:")}
    data["pushed"] = sorted(sent)
    print(f"    알림 {n}건 보냄 (새 일 {len(new)}건)")


# ───────── 신호 성적표 ─────────
HIST_DAYS = 120                                   # 이보다 오래된 기록은 지워요
PERIODIC_MAX = 150                                # 한 번에 새로 읽을 바이오 정기보고서 수
CTG_MAX = 200                                     # 한 번에 새로 확인할 ClinicalTrials.gov 회사 수
CHECKS = (("d1", 1), ("w1", 7), ("m1", 30))       # 신호가 뜬 뒤 1일·1주·1달 뒤 주가 변화


def hist_path():
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "hist", "history.json")


def save_hist(h):
    try:
        os.makedirs(os.path.dirname(hist_path()), exist_ok=True)
        with open(hist_path(), "w", encoding="utf-8") as fh:
            json.dump(h, fh, ensure_ascii=False, separators=(",", ":"))
    except Exception as e:
        print("    ※ 기록을 저장하지 못했어요:", e)


def bio_schedule(firms):
    """바이오 일정(정기보고서 속 PDUFA·결과 예정, ClinicalTrials.gov 종료 예정)을 모아 data['bio']로"""
    h = load_hist()
    per, ctg = h.setdefault("per", {}), h.setdefault("ctg", {})
    try:
        periodic_catalysts(firms, per)
    except Exception as e:
        print("    ※ 바이오 정기보고서 확인 오류:", e)
    try:
        ctg_trials(firms, ctg)
    except Exception as e:
        print("    ※ ClinicalTrials.gov 확인 오류:", e)
    save_hist(h)
    out = []
    for src in (per, ctg):
        for c, v in src.items():
            if c in firms:
                out += [dict(e, k=firms[c]["k"]) for e in v.get("ev", [])]
    return out


_HIST = None


def load_hist():
    """한 번 실행 동안에는 같은 기록 묶음을 모두가 함께 써요. 예전에는 함수마다 따로 읽고 따로 저장해서,
    늦게 저장한 쪽이 성적표에 새로 적은 신호를 옛날 내용으로 덮어썼어요."""
    global _HIST
    if _HIST is None:
        try:
            with open(hist_path(), encoding="utf-8") as fh:
                _HIST = json.load(fh)
        except Exception:
            _HIST = {"since": datetime.now(KST).strftime("%Y-%m-%d"), "ev": {}}
    return _HIST


def _ret(px0, px1):
    """주가 변화 %. 주식병합처럼 딱 떨어지는 배수로 바뀐 건 빼요."""
    if not px0 or not px1:
        return None
    x = px1 / px0
    for y in (x, 1 / x):
        if y >= 3.5 and min(abs(y - k) / k for k in SPLIT_RATIOS) < 0.08:
            return None
    return round((x - 1) * 100, 1)


def track(data, mode):
    """신호(악재·호재 공시, 유상증자 위험 높음, 매집 신호)가 뜬 날의 주가를 적어 두고,
    1일·1주·1달 뒤 주가와 비교해요. 결과는 hist/history.json(data 브랜치)에 쌓이고, 요약은 data['score']로 사이트에 나가요."""
    h = load_hist()
    ev = h.setdefault("ev", {})
    now = datetime.now(KST)
    today, ts = now.strftime("%Y-%m-%d"), now.isoformat(timespec="minutes")
    F = {f["k"]: f for f in data["firms"]}

    def price(k):
        f = F.get(k)
        if f and f.get("tpx"):
            return f["tpx"]
        q = QUOTES.get(k)  # 시총이 커져 목록에서 빠진 종목도 나스닥 목록 가격으로 계속 따라가요
        return q[0] if q else None

    for i in data["items"]:  # 30분 갱신에서 새로 들어온 공시도 바로 기록해요
            p = i.get("p")
            if p is not None and abs(p) >= 2 and f"f:{i['a']}" not in ev and price(i["k"]):
                ev[f"f:{i['a']}"] = {"k": i["k"], "t": "neg" if p < 0 else "pos", "ts": ts, "d": today,
                                    "px": price(i["k"]), "lab": i.get("w") or ""}
    if mode == "full":
        recent_dz = {e["k"] for e in ev.values() if e["t"] == "dz" and e["d"] >= (now - timedelta(days=45)).strftime("%Y-%m-%d")}
        for f in data["firms"]:
            if f.get("dl", 0) >= 2 and f["k"] not in recent_dz and f.get("tpx"):
                ev[f"dz:{f['k']}:{today}"] = {"k": f["k"], "t": "dz", "ts": ts, "d": today, "px": f["tpx"]}
        recent = lambda t, days: {e["k"] for e in ev.values() if e["t"] == t and e["d"] >= (now - timedelta(days=days)).strftime("%Y-%m-%d")}
        rib, rsho = recent("ib", 30), recent("sho", 30)
        for f in data["firms"]:
            if not f.get("tpx"):
                continue
            if (f.get("itr") or {}).get("b") and f["k"] not in rib:  # 내부자 장내 매수가 새로 보이면
                ev[f"ib:{f['k']}:{today}"] = {"k": f["k"], "t": "ib", "ts": ts, "d": today, "px": f["tpx"], "lab": usd_s(f["itr"]["bv"])}
            if (f.get("sho") or {}).get("n") == 1 and f["k"] not in rsho:  # Reg SHO 목록에 새로 올라오면
                ev[f"sho:{f['k']}:{today}"] = {"k": f["k"], "t": "sho", "ts": ts, "d": today, "px": f["tpx"]}
    day = session_day()
    print(f"    성적표 진단: 공시 {len(data['items'])}건 중 강도 2 이상 {sum(1 for i in data['items'] if abs(i.get('p') or 0) >= 2)}건, "
          f"가격 있는 것 {sum(1 for i in data['items'] if abs(i.get('p') or 0) >= 2 and price(i['k']))}건 · 종목 {len(F)}곳 중 가격 {sum(1 for f in F.values() if f.get('tpx'))}곳 · "
          f"매집 al≥2 {sum(1 for f in data['firms'] if f.get('al', 0) >= 2)}곳, 그중 오늘({day}) {sum(1 for f in data['firms'] if f.get('al', 0) >= 2 and f.get('accd') == day)}곳")
    for f in data["firms"]:
        if f.get("al", 0) >= 2 and f.get("accd") == day and f.get("tpx") and f"acc:{day}:{f['k']}" not in ev:
            ev[f"acc:{day}:{f['k']}"] = {"k": f["k"], "t": "acc", "ts": ts, "d": today, "px": f["tpx"],
                                        "lab": kst_hm(f["acc"]["w"]) if f.get("acc") else ""}
    # 1일·1주·1달 뒤 주가 (전체 갱신 = 본장 종가 기준으로만 채워요)
    if mode == "full":
        dil_labs = set(PUSH_NEG["증자·희석"])
        for e in ev.values():
            age = (now - datetime.fromisoformat(e["ts"])).total_seconds() / 86400
            for key, days in CHECKS:
                if key not in e and age >= days - 0.3:
                    r = _ret(e["px"], price(e["k"]))
                    if r is not None:
                        e[key] = r
            if e["t"] == "dz" and "off" not in e:  # 정말 증자 서류가 나왔는지
                f = F.get(e["k"], {})
                d0 = e["d"]
                hit = [x for x in (f.get("atm"), f.get("s1")) if x and x >= d0]
                hit += [f"{i['d'][:4]}-{i['d'][4:6]}-{i['d'][6:]}" for i in data["items"]
                        if i["k"] == e["k"] and (set(i.get("lb") or []) | {i.get("w") or ""}) & dil_labs
                        and f"{i['d'][:4]}-{i['d'][4:6]}-{i['d'][6:]}" >= d0]
                if hit:
                    e["off"] = min(hit)
    cut = (now - timedelta(days=HIST_DAYS)).strftime("%Y-%m-%d")
    h["ev"] = {k: e for k, e in ev.items() if e["d"] >= cut}
    cal = h.setdefault("cal", {})  # 일정: 주식병합 시행일·FDA 심사 예정일·임상 발표 (공시 7일이 지나도 남겨요)
    for i in data["items"]:
        for e in i.get("ev") or []:
            cal[f"{i['a']}:{e['t']}"] = {"k": i["k"], "t": e["t"], "d": iso_day(e["d"]), "x": e.get("x", ""), "fd": i["d"], "a": i["a"]}
    for e in cal.values():  # 예전에 날짜를 '20261204' 꼴로 저장한 기록도 고쳐요
        e["d"] = iso_day(e["d"])
    old = (now - timedelta(days=30)).strftime("%Y-%m-%d")
    h["cal"] = {k: e for k, e in cal.items() if e["d"] >= old}
    ops = h.setdefault("op", {})  # 최근 공모·사모가 (공시 7일이 지나도 180일 동안 남겨요)
    for i in data["items"]:
        if i.get("op") and i.get("d") and (i["k"] not in ops or (ops[i["k"]].get("d") or "") <= i["d"]):
            ops[i["k"]] = {"p": i["op"], "d": i["d"], "a": i["a"]}
    far = (now - timedelta(days=180)).strftime("%Y%m%d")
    h["op"] = {k: o for k, o in ops.items() if (o.get("d") or "") >= far}
    for k, o in h["op"].items():
        if k in F:
            F[k]["op"], F[k]["opd"] = o["p"], o["d"]
    # 주간 리포트 재료: 이번 주(월~일, 한국 시간) 주요 공시·급등락·증자 위험을 쌓아 둬요
    y, w, _ = now.isocalendar()
    wk = f"{y}-W{w:02d}"
    rep = h.setdefault("wr", {}).setdefault(wk, {"it": {}, "mv": {}})
    for i in data["items"]:
        if abs(i.get("p") or 0) >= 2:
            rep["it"][i["a"]] = {"k": i["k"], "d": i["d"], "p": i["p"], "w": i.get("w") or "", "sm": (i.get("sm") or i.get("e") or "")[:180]}
    for f in data["firms"]:
        c = f.get("tchg") if f.get("tchg") is not None else f.get("dchg")
        if c is not None and abs(c) >= 30:
            prev_mv = rep["mv"].get(f["k"])  # (이름이 'old'면 아래 일정 계산의 old 날짜를 덮어써서 성적표가 멈췄어요)
            if not prev_mv or abs(c) > abs(prev_mv["c"]):
                rep["mv"][f["k"]] = {"c": round(c, 1), "d": today, "n": f.get("n") or ""}
    rep["dl"] = sorted(f["k"] for f in data["firms"] if f.get("dl", 0) >= 2)
    ht = rep.setdefault("ht", {})
    for x in data.get("halts") or []:
        ht[f"{x['k']}|{x['at']}"] = {"k": x["k"], "at": x["at"], "r": x.get("r") or ""}
    h["wr"] = {k: v for k, v in sorted(h["wr"].items())[-26:]}  # 반년치만
    data["_wr"] = h["wr"]
    extra = list(data.get("earn") or []) + list(data.get("bio") or [])  # 실적 발표·바이오 일정 (전체 갱신 때 새로 받아요)
    for k, lst in (h.get("spl") or {}).items():  # nasdaq 분할 캘린더의 다가오는 주식병합
        if k in F:
            extra += [{"k": k, "t": "rs", "d": x["d"], "x": f"{x['r']}:1", "src": "nasdaq 분할 캘린더"} for x in lst if x["d"] >= today]
    soon = (now + timedelta(days=60)).strftime("%Y-%m-%d")
    for f in data["firms"]:  # 정기보고서 마감일 (추정)
        r = f.get("nxr")
        if r and old <= r["d"] <= soon:
            extra.append({"k": f["k"], "t": "due", "d": r["d"], "x": f"{r['f']} 마감 (기간 {r['p'][2:7].replace('-', '.')})"})
    uniq = {}
    for e in list(h["cal"].values()) + extra:
        uniq.setdefault((e["k"], e["t"], e["d"]), e)
    data["cal"] = sorted(uniq.values(), key=lambda e: e["d"])
    rep["rs"] = sorted({c["k"]: {"k": c["k"], "d": c["d"], "x": c.get("x") or ""} for c in data["cal"]
                        if c.get("t") == "rs" and c["d"] >= today}.values(), key=lambda c: c["d"])[:30]
    from collections import Counter
    up = Counter(e["t"] for e in data["cal"] if e["d"] >= today)
    print("    다가오는 일정: " + ", ".join(f"{k} {v}" for k, v in sorted(up.items())))
    save_hist(h)
    data["score"] = score_summary(h)
    s = data["score"]
    print(f"    성적표: 기록 {len(h['ev'])}건 (" + ", ".join(f"{k} {v['n']}" for k, v in s["by"].items()) + ")")


def usd_s(v):
    return f"${v / 1e6:.1f}M" if v >= 1e6 else f"${v / 1e3:.0f}K" if v >= 1e3 else f"${v:.0f}"


def score_summary(h):
    by = {}
    for t in ("neg", "pos", "dz", "acc", "ib", "sho"):
        es = [e for e in h["ev"].values() if e["t"] == t]
        row = {"n": len(es)}
        for key, _ in CHECKS:
            vs = sorted(e[key] for e in es if key in e)
            if vs:
                row[key] = {"n": len(vs), "avg": round(sum(vs) / len(vs), 1), "med": vs[len(vs) // 2],
                            "down": round(sum(1 for v in vs if v < 0) / len(vs) * 100)}
        if t == "dz":
            old = [e for e in es if (datetime.now(KST) - datetime.fromisoformat(e["ts"])).days >= 30]
            row["off"] = sum(1 for e in es if "off" in e)
            row["old"], row["old_off"] = len(old), sum(1 for e in old if "off" in e)
        by[t] = row
    recent = sorted(h["ev"].values(), key=lambda e: e["ts"], reverse=True)[:60]
    return {"since": h.get("since"), "by": by,
            "recent": [{k: e[k] for k in ("k", "t", "d", "px", "lab", "d1", "w1", "m1", "off") if k in e} for e in recent]}


def push_changes(data, base):
    """하루 1번 전체 갱신 때, 관심 종목에 새로 생긴 일: 내부자 장내 매수·매도, Reg SHO 새 지정"""
    if not (PUSH_APP and PUSH_KEY) or not base:
        return
    old = {f["k"]: f for f in base.get("firms") or []}
    has_itr = any(f.get("itr") for f in old.values())  # 처음 켠 날은 이미 있던 걸로 알림 폭탄이 가지 않게
    has_sho = any(f.get("sho") for f in old.values())
    sent = set(data.get("pushed") or [])
    day = str(datetime.now(KST).date())
    url, n = site_url(), 0
    for f in data["firms"]:
        o = old.get(f["k"], {})
        name = f.get("ko") or f["n"]
        it, io = f.get("itr") or {}, o.get("itr") or {}
        if has_itr and it.get("bv", 0) > io.get("bv", 0) + 1000 and f"ib:{f['k']}:{day}" not in sent:
            who = ", ".join(r["who"] for r in it.get("top", []) if r["b"])[:60]
            n += push_send(f"{f['k']} {name} · 내부자 장내 매수", f"최근 30일 {usd_s(it['bv'])} 매수 ({who})", watchers(f["k"]), f"{url}#s-{f['k']}")
            sent.add(f"ib:{f['k']}:{day}")
        if has_itr and it.get("sv", 0) > io.get("sv", 0) + 1000 and f"is:{f['k']}:{day}" not in sent:
            n += push_send(f"{f['k']} {name} · 내부자 장내 매도", f"최근 30일 {usd_s(it['sv'])} 매도", watchers(f["k"]), f"{url}#s-{f['k']}")
            sent.add(f"is:{f['k']}:{day}")
        if has_sho and f.get("sho") and not o.get("sho") and f"sho:{f['k']}:{day}" not in sent:
            n += push_send(f"{f['k']} {name} · Reg SHO 지정", "결제 불이행이 5거래일 넘게 쌓여 Reg SHO 지정 목록에 올랐어요", watchers(f["k"]), f"{url}#s-{f['k']}")
            sent.add(f"sho:{f['k']}:{day}")
    data["pushed"] = sorted(sent)
    print(f"    새 변화 알림 {n}건")


def push_halts(data):
    """관심 종목이 뉴스 대기·SEC 정지 같은 큰 사유로 거래 정지되면 알려요 (변동성 일시정지는 빼요)."""
    if not (PUSH_APP and PUSH_KEY):
        return
    sent = set(data.get("pushed") or [])
    names = {f["k"]: f.get("ko") or f["n"] for f in data["firms"]}
    n = 0
    for hl in data.get("halts") or []:
        key = f"acc:{session_day()}:halt:{hl['k']}:{hl['at']}"
        if hl["c"] in HALT_BIG and key not in sent and hl["at"][:10] >= str(datetime.now(KST).date() - timedelta(days=1)):
            n += push_send(f"{hl['k']} {names.get(hl['k'], '')} · 거래 정지", f"{hl['at'][11:]} (한국 시간) · 사유: {hl['r']}",
                           watchers(hl["k"]), f"{site_url()}#s-{hl['k']}")
            sent.add(key)
    data["pushed"] = sorted(sent)
    if n:
        print(f"    거래 정지 알림 {n}건")


def carry_acc(firms, out):
    """올라가 있는 사이트에서 같은 거래일에 쌓인 30분 매집 기록을 이어받아요."""
    base = load_base(out)
    if not base:
        return
    day, n = session_day(), 0
    old = {f["cik"]: f for f in base.get("firms", [])}
    for c, f in firms.items():
        o = old.get(c)
        if o and o.get("accd") == day and o.get("accw"):
            for k in ("accd", "accw", "acc", "al", "alday"):
                if k in o:
                    f[k] = o[k]
            n += 1
    print(f"    오늘({day}) 쌓인 30분 매집 기록 {n}곳 이어받음")


def load_ko():
    """저장소의 ko_names.json: {티커: 한국어 이름}"""
    try:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "ko_names.json"), encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def add_ko(firms):
    ko = load_ko()
    for f in firms.values():
        if f["k"] in ko:
            f["ko"] = ko[f["k"]]
        else:
            f.pop("ko", None)


def compact(x):
    """사이트 파일을 가볍게: 소수는 유효숫자 5자리(1000 이상은 정수)로 줄여요."""
    if isinstance(x, float):
        if x != x or x in (float("inf"), float("-inf")):
            return None
        if abs(x) >= 1000:
            return round(x)
        return float(f"{x:.5g}")
    if isinstance(x, dict):
        return {k: compact(v) for k, v in x.items()}
    if isinstance(x, list):
        return [compact(v) for v in x]
    return x


def write_site(data, out):
    folder = os.path.join(os.path.dirname(os.path.abspath(__file__)), out)
    os.makedirs(folder, exist_ok=True)
    data["push"] = {"app": PUSH_APP, "max": PUSH_WATCH} if PUSH_APP else None
    pwa(folder)
    wr = data.pop("_wr", None)
    js = json.dumps(compact(data), ensure_ascii=False, separators=(",", ":"))
    with open(os.path.join(folder, "data.json"), "w", encoding="utf-8") as f:
        f.write(js)  # 30분 갱신 때 이 파일을 불러와서 가격·매집 신호만 바꿔요
    path = os.path.join(folder, "index.html")
    with open(path, "w", encoding="utf-8") as f:
        f.write(TEMPLATE.replace("__ROBOTS__", head_extra()).replace("__BASE__", site_url() or "")
                .replace("__DATA__", js.replace("</", "<\\/")))
    extra = os.path.join(os.path.dirname(os.path.abspath(__file__)), "extra")  # 함께 올리는 다른 정적 사이트 (예: 내신 계산기 naesin/)
    if os.path.isdir(extra):
        import shutil
        for name in os.listdir(extra):
            src = os.path.join(extra, name)
            if os.path.isdir(src):
                shutil.copytree(src, os.path.join(folder, name), dirs_exist_ok=True)
    if re.fullmatch(r"google[0-9a-f]+\.html", GSV_FILE):  # 구글 서치 콘솔 소유 확인 파일
        with open(os.path.join(folder, GSV_FILE), "w", encoding="utf-8") as fh:
            fh.write(f"google-site-verification: {GSV_FILE}")
    try:
        if wr:
            weekly_pages(wr, folder, data)
        seo_pages(data, folder)
    except Exception as e:
        print("    ※ 검색 노출 페이지를 만들지 못했어요:", e)
    return path


# ───────────── 검색 노출용 종목별 페이지 (구글·네이버에서 "티커 공시"로 찾아오게) ─────────────
SEO_CSS = """*{box-sizing:border-box}body{margin:0;background:#fff;color:#111;font:16px/1.65 'Pretendard','Apple SD Gothic Neo','Noto Sans KR',system-ui,sans-serif}
main{max-width:760px;margin:0 auto;padding:20px max(5vw,16px) 60px}a{color:#c8102e}
header{display:flex;justify-content:space-between;align-items:center;border-bottom:3px solid #111;padding-bottom:10px}
header a{color:#111;text-decoration:none;font-weight:800;font-size:20px}header a b{color:#c8102e}
h1{font-size:clamp(26px,5vw,38px);line-height:1.15;margin:22px 0 4px;letter-spacing:-.02em}h2{font-size:20px;margin:30px 0 8px;border-top:2px solid #111;padding-top:12px}
.sub{color:#555;margin:0 0 14px}.big{font-size:34px;font-weight:800}.dn{color:#c8102e}.up{color:#0a7d32}
.chips span{display:inline-block;border:1px solid #c8102e;color:#c8102e;font-size:13px;padding:1px 7px;margin:0 6px 6px 0}
.g{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:0 18px}.g div{border-top:1px solid #ddd;padding:8px 0}.g b{display:block;font-size:13px;color:#555;font-weight:500}
ul{padding-left:20px}li{margin:4px 0}.it{border-top:1px solid #ddd;padding:10px 0}.it small{color:#555}
.cta{display:inline-block;background:#111;color:#fff;text-decoration:none;padding:12px 18px;font-weight:700;margin:18px 0}
.note{color:#666;font-size:13px;margin-top:30px}
@media(prefers-color-scheme:dark){body{background:#111;color:#eee}header{border-color:#eee}header a{color:#eee}h2{border-color:#eee}.sub,.g b,.it small,.note{color:#aaa}.g div,.it{border-color:#333}.cta{background:#eee;color:#111}}"""


def _h(x):
    return (str(x if x is not None else "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;"))


def _money(v):
    if v is None:
        return "–"
    a = abs(v)
    t = f"${a / 1e9:.2f}B" if a >= 1e9 else f"${a / 1e6:.1f}M" if a >= 1e6 else f"${a / 1e3:.0f}K"
    return ("-" if v < 0 else "") + t


def _kshares(v):
    if not v:
        return "–"
    return f"{v / 1e8:.2f}억 주" if v >= 1e8 else f"{v / 1e4:,.0f}만 주"


def _seo_page(f, items, base, upd):
    k, n = f["k"], f.get("n") or f["k"]
    ko = f.get("ko")
    its = sorted([i for i in items if i["k"] == k], key=lambda i: i["d"], reverse=True)[:8]
    flags = []
    if f.get("dl", 0) >= 2:
        flags.append("유상증자 위험 높음")
    if f.get("pl", 0) >= 2:
        flags.append("공매도 몰림")
    if f.get("s"):
        flags.append(f["s"])
    if f.get("b1"):
        flags.append("1달러 미만")
    px, chg = f.get("tpx") or f.get("px"), f.get("tchg") if f.get("tchg") is not None else f.get("dchg")
    lead = [f"{ko + '(' + n + ', ' + k + ')' if ko else n + '(' + k + ')'}의 최근 SEC 공시를 한국어로 요약하고, 유상증자·공매도·상장폐지 위험 신호를 정리했어요."]
    if its:
        lead.append(f"가장 최근 공시는 {its[0]['d'][:4]}.{its[0]['d'][4:6]}.{its[0]['d'][6:]} {its[0].get('w') or its[0]['t'].split(' · ')[0]}예요.")
    desc = " ".join(lead)
    title = f"{k} {ko or n} 공시 요약·유상증자·위험 신호 | {SITE}"
    g = [("주가", f"${px:.4g}" if px else "–"), ("시가총액", _money(f.get("cap"))),
         ("현금", _money(f.get("cash"))), ("발행주식 수", _kshares(f.get("sh"))),
         ("공매도 잔고", f"{f['sipct']:.1f}%" if f.get("sipct") is not None else "–"),
         ("최근 공모·사모가", f"${f['op']:.4g}" if f.get("op") else "–")]
    out = [f"""<!doctype html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
{head_extra()}<title>{_h(title)}</title><meta name="description" content="{_h(desc)}"><link rel="canonical" href="{base}s/{k}.html">
<meta property="og:title" content="{_h(title)}"><meta property="og:description" content="{_h(desc)}"><meta property="og:type" content="article"><meta property="og:image" content="{base}og/stocksi.png">
<script type="application/ld+json">{json.dumps({"@context": "https://schema.org", "@type": "Article", "headline": title, "description": desc, "dateModified": upd, "inLanguage": "ko"}, ensure_ascii=False)}</script>
<style>{SEO_CSS}</style></head><body><main>
<header><a href="../">스톡<b>시</b></a><a href="../#s-{k}" style="font-size:14px;font-weight:600;color:#c8102e">앱에서 보기 →</a></header>
<h1>{_h(k)} 공시 요약·위험 신호</h1><p class="sub">{_h(ko + ' · ' if ko else '')}{_h(n)} · 나스닥 · {_h(upd)} 기준</p>
<div class="big {'dn' if (chg or 0) < 0 else 'up'}">{'' if chg is None else ('+' if chg >= 0 else '') + f'{chg:.1f}%'}</div>
<p>{_h(desc)}</p>"""]
    if flags:
        out.append('<div class="chips">' + "".join(f"<span>{_h(x)}</span>" for x in flags) + "</div>")
    out.append('<div class="g">' + "".join(f"<div><b>{a}</b>{_h(b)}</div>" for a, b in g) + "</div>")
    facts = []
    if f.get("ind"):
        facts.append(f"업종: {f['ind']}")
    if f.get("run") is not None and f.get("ocf", 0) < 0:
        facts.append(f"지금 현금과 영업 현금 흐름으로 보면 약 {f['run']:.0f}개월 버틸 수 있어요" if f["run"] < 36 else "현금이 3년 넘게 버틸 만큼 있어요")
    if f.get("b1") and f.get("b1s"):
        facts.append(f"{f['b1s'][:4]}.{f['b1s'][5:7]}.{f['b1s'][8:10]}부터 주가가 1달러 미만이에요 (나스닥은 30거래일 연속 1달러 미만이면 경고를 보내요)")
    yago = (datetime.now(KST) - timedelta(days=365)).strftime("%Y-%m-%d")
    rsy = sorted([x for x in f.get("rsy") or [] if (x.get("d") or "") >= yago], key=lambda x: x["d"])
    rsx = lambda x: f"{x['d'][:10].replace('-', '.')}" + (f" ({x['r']}:1)" if x.get("r") else "")
    if rsy:
        facts.append("최근 1년 주식병합: " + ", ".join(rsx(x) for x in rsy[-3:]))
    if f.get("o12"):
        facts.append(f"최근 1년 증자 관련 서류 {f['o12']}번")
    if f.get("war"):
        facts.append(f"워런트 약 {_kshares(f['war'])}" + (f" (평균 행사가 ${f['warp']:.4g})" if f.get("warp") else "") + " — 행사되면 주식 수가 늘어요")
    if f.get("pdn"):
        facts.append(f"최근 1년 급등 후 급락 이력 {f['pdn']}번" + (f", 그중 {f['pdo']}번은 고점 근처에 증자 서류가 있었어요" if f.get("pdo") else ""))
    if facts:
        out.append(f"<h2>{_h(k)} 한눈에 보기</h2><ul>" + "".join(f"<li>{_h(x)}</li>" for x in facts) + "</ul>")
    if f.get("dr") and f.get("dl", 0) >= 2:
        out.append(f"<h2>{_h(k)} 유상증자 위험 근거</h2><ul>" + "".join(f"<li>{_h(x)}</li>" for x in f["dr"]) + "</ul>")
    if f.get("pr") and f.get("pl", 0) >= 2:
        out.append(f"<h2>{_h(k)} 공매도 신호</h2><ul>" + "".join(f"<li>{_h(x)}</li>" for x in f["pr"]) + "</ul>")
    # 자주 묻는 질문 (검색 결과에 질문·답으로 뜰 수 있게)
    nm = ko or n
    faq = []
    if f.get("dl", 0) >= 2:
        faq.append((f"{k} 유상증자 가능성이 있나요?", f"{nm}은(는) 유상증자 위험이 높게 나와요. 근거: " + "; ".join((f.get("dr") or [])[:3]) + "."))
    elif f.get("dl") is not None:
        faq.append((f"{k} 유상증자 가능성이 있나요?", f"지금 공시와 재무로 보면 {nm}은(는) 스톡시의 '유상증자 위험 높음' 기준에 들지 않아요."
                    + (f" 다만 {f['opd'][:4]}.{f['opd'][4:6]}.{f['opd'][6:]}에 주당 ${f['op']:.4g}로 주식을 팔았다는 공시가 있었어요." if f.get("op") and f.get("opd") else "")
                    + " 새 증자 서류가 나오면 30분~1시간 안에 반영돼요."))
    if f.get("b1") and f.get("b1s"):
        faq.append((f"{k} 상장폐지 위험이 있나요?", f"{nm}의 주가는 {f['b1s'][:10].replace('-', '.')}부터 1달러 미만이에요. 나스닥은 30거래일 연속 1달러 미만이면 상장요건 미달을 통지하고, 보통 180일 안에 10거래일 연속 1달러 이상을 회복해야 해요."))
    if rsy:
        faq.append((f"{k} 주식병합(역분할)을 했나요?", f"최근 1년 동안 {len(rsy)}번 했어요: " + ", ".join(rsx(x) for x in rsy[-3:]) + "."))
    if its:
        i0 = its[0]
        faq.append((f"{k} 최근 공시는 뭐예요?", f"{i0['d'][:4]}.{i0['d'][4:6]}.{i0['d'][6:]} {i0.get('w') or i0['t'].split(' · ')[0]}: {(i0.get('sm') or i0.get('e') or '')[:160]}"))
    if faq:
        out.append(f"<h2>{_h(k)} 자주 묻는 질문</h2>" + "".join(f"<h3 style='font-size:16px;margin:14px 0 2px'>{_h(q)}</h3><p style='margin:0'>{_h(a)}</p>" for q, a in faq))
        out.append('<script type="application/ld+json">' + json.dumps({"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
            {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in faq]}, ensure_ascii=False).replace("</", "<\\/") + "</script>")
    out.append(f"<h2>{_h(k)} 최근 공시 한국어 요약</h2>")
    if its:
        for i in its:
            d = f"{i['d'][:4]}.{i['d'][4:6]}.{i['d'][6:]}"
            out.append(f'<div class="it"><small>{d} · {_h(i["t"])}</small><br><b>{_h(i.get("w") or "")}</b> '
                       f'{_h(i.get("sm") or i.get("e") or "")} <a href="{_h(i["u"])}" rel="nofollow">원문</a></div>')
    else:
        out.append("<p>최근 7일 안에 주요 공시가 없어요.</p>")
    out.append(f"""<a class="cta" href="../#s-{k}">{_h(k)} 실시간 신호·알림 받기</a>
<p class="note">{SITE}는 미국 SEC 공시와 공개 시세로 만든 정보 사이트예요. 매수·매도 추천이 아니고, 신호는 근거일 뿐 미래를 예측하지 않아요.</p>
</main></body></html>""")
    return "".join(out)


def weekly_pages(wr, folder, data):
    """주간 소형주 리포트: 그 주의 큰 호재·악재 공시, ±30% 이상 움직인 종목, 유상증자 위험 높은 종목"""
    rd = os.path.join(folder, "r")
    os.makedirs(rd, exist_ok=True)
    robots = head_extra()
    names = {f["k"]: f.get("n") or "" for f in data.get("firms") or []}
    weeks = sorted(wr, reverse=True)

    def head(t, d):
        return (f'<!doctype html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
                f'{robots}<title>{_h(t)}</title><meta name="description" content="{_h(d)}"><style>{SEO_CSS}</style></head><body><main>'
                f'<header><a href="../">스톡<b>시</b></a><a href="./" style="font-size:14px;font-weight:600;color:#c8102e">주간 리포트 목록</a></header>')
    for wk in weeks:
        r = wr[wk]
        y, w = wk.split("-W")
        mon = datetime.fromisocalendar(int(y), int(w), 1)
        span = f"{mon:%m.%d}~{mon + timedelta(days=6):%m.%d}"
        it = sorted(r["it"].values(), key=lambda i: (-abs(i["p"]), i["d"]))
        neg, pos = [i for i in it if i["p"] < 0][:12], [i for i in it if i["p"] > 0][:12]
        mv = sorted(r["mv"].items(), key=lambda kv: -kv[1]["c"])
        title = f"{y}년 {int(w)}주차({span}) 나스닥 소형주 주간 리포트 | {SITE}"
        desc = (f"{span} 나스닥 소형주: 큰 악재 공시 {len(neg)}건, 큰 호재 공시 {len(pos)}건, ±30% 넘게 움직인 종목 {len(mv)}곳"
                + (f" (최대 {mv[0][0]} {mv[0][1]['c']:+.0f}%)" if mv else "") + ". 한국어 요약.")
        o = [head(title, desc), f"<h1>{int(w)}주차 소형주 리포트</h1><p class='sub'>{y}년 {span} · 시가총액 1억 달러 미만 나스닥 종목</p><p>{_h(desc)}</p>"]
        key = []  # 이번 주 핵심 세 줄
        if mv:
            key.append(f"가장 크게 오른 종목은 {mv[0][0]}({_h(mv[0][1]['n'])}) {mv[0][1]['c']:+.0f}%예요.")
            dn = [x for x in mv if x[1]["c"] < 0]
            if dn:
                key.append(f"가장 크게 내린 종목은 {dn[-1][0]} {dn[-1][1]['c']:+.0f}%예요.")
        if neg:
            key.append(f"가장 무거운 악재는 {neg[0]['k']}의 '{_h(neg[0]['w'])}'이에요.")
        if r.get("ht"):
            key.append(f"이번 주 거래 정지는 {len(r['ht'])}건이에요.")
        if key:
            o.append("<h2>이번 주 핵심</h2><ul>" + "".join(f"<li>{x}</li>" for x in key[:4]) + "</ul>")

        def lst(rows):
            return "".join(f'<div class="it"><small>{i["d"][4:6]}.{i["d"][6:]}</small> <a href="../s/{i["k"]}.html"><b>{_h(i["k"])}</b></a> '
                           f'{_h(names.get(i["k"], ""))}<br><b>{_h(i["w"])}</b> {_h(i["sm"])}</div>' for i in rows) or "<p>없어요.</p>"
        o.append("<h2>이번 주 큰 악재 공시</h2>" + lst(neg))
        o.append("<h2>이번 주 큰 호재 공시</h2>" + lst(pos))
        o.append("<h2>하루에 ±30% 넘게 움직인 종목</h2>" + ("<ul>" + "".join(
            f'<li><a href="../s/{k}.html"><b>{_h(k)}</b></a> <span class="{"up" if v["c"] >= 0 else "dn"}">{v["c"]:+.1f}%</span> '
            f'<small>({v["d"][5:].replace("-", ".")}) {_h(v["n"])}</small></li>' for k, v in mv[:30]) + "</ul>" if mv else "<p>없어요.</p>"))
        if r.get("ht"):
            o.append("<h2>이번 주 거래 정지</h2><ul>" + "".join(
                f'<li><a href="../s/{x["k"]}.html"><b>{_h(x["k"])}</b></a> <small>{_h(x["at"])}</small> {_h(x["r"])}</li>'
                for x in sorted(r["ht"].values(), key=lambda x: x["at"])[:30]) + "</ul>")
        if r.get("rs"):
            o.append("<h2>다가오는 주식병합</h2><ul>" + "".join(
                f'<li><a href="../s/{x["k"]}.html"><b>{_h(x["k"])}</b></a> {_h(x["d"][5:].replace("-", "."))} 시행 {_h(x["x"])}</li>'
                for x in r["rs"]) + "</ul>")
        if r.get("dl"):
            o.append(f"<h2>유상증자 위험 높은 종목 ({len(r['dl'])}곳)</h2><p>" + " ".join(
                f'<a href="../s/{k}.html">{_h(k)}</a>' for k in r["dl"]) + "</p>")
        o.append(f'<a class="cta" href="../">스톡시에서 실시간으로 보기</a><p class="note">{SITE}는 SEC 공시와 공개 시세로 만든 정보 사이트예요. 매수·매도 추천이 아니에요.</p></main></body></html>')
        with open(os.path.join(rd, f"{wk}.html"), "w", encoding="utf-8") as fh:
            fh.write("".join(o))
    with open(os.path.join(rd, "index.html"), "w", encoding="utf-8") as fh:
        fh.write(head(f"나스닥 소형주 주간 리포트 | {SITE}", "매주 나스닥 소형주의 큰 공시와 급등락을 한국어로 정리해요.")
                 + "<h1>주간 소형주 리포트</h1><ul>" + "".join(f'<li><a href="{wk}.html">{wk.replace("-W", "년 ")}주차</a></li>' for wk in weeks)
                 + "</ul></main></body></html>")
    print(f"    주간 리포트 {len(weeks)}주치를 만들었어요")


def seo_pages(data, folder):
    base = site_url() or "./"
    upd = (data.get("updated") or "")[:16]
    sd = os.path.join(folder, "s")
    os.makedirs(sd, exist_ok=True)
    firms, items = data.get("firms") or [], data.get("items") or []
    for f in firms:
        with open(os.path.join(sd, f"{f['k']}.html"), "w", encoding="utf-8") as fh:
            fh.write(_seo_page(f, items, base, upd))
    rows = "".join(f'<a href="{f["k"]}.html">{_h(f["k"])}</a> ' for f in sorted(firms, key=lambda f: f["k"]))
    with open(os.path.join(sd, "index.html"), "w", encoding="utf-8") as fh:
        fh.write(f"""<!doctype html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
{head_extra()}<title>나스닥 소형주 전체 목록 · 공시 요약 | {SITE}</title><meta name="description" content="시가총액 1억 달러 미만 나스닥 소형주 {len(firms)}곳의 공시 한국어 요약과 유상증자·공매도·상장폐지 위험 신호.">
<style>{SEO_CSS} .all a{{display:inline-block;margin:0 10px 6px 0}}</style></head><body><main><header><a href="../">스톡<b>시</b></a></header>
<h1>나스닥 소형주 {len(firms)}곳</h1><p class="sub">종목을 누르면 공시 한국어 요약과 위험 신호를 볼 수 있어요.</p><div class="all">{rows}</div></main></body></html>""")
    if base.startswith("http"):
        day = upd[:10].replace(".", "-")
        urls = [base, base + "s/"] + [f"{base}s/{f['k']}.html" for f in firms]
        urls += [f"{base}naesin/{x}".replace("index.html", "") for x in ("index.html", "rank.html", "average.html", "score.html")] \
            if os.path.isdir(os.path.join(folder, "naesin")) else []
        urls += [f"{base}r/{x}" for x in sorted(os.listdir(os.path.join(folder, "r")))] if os.path.isdir(os.path.join(folder, "r")) else []
        with open(os.path.join(folder, "sitemap.xml"), "w", encoding="utf-8") as fh:
            fh.write('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
                     + "".join(f"<url><loc>{u}</loc><lastmod>{day}</lastmod></url>\n" for u in urls) + "</urlset>\n")
        if ADSENSE:  # 광고 판매자 확인 파일 (사이트 맨 위 주소에 있어야 효력이 있어요)
            with open(os.path.join(folder, "ads.txt"), "w", encoding="utf-8") as fh:
                fh.write(f"google.com, {ADSENSE.replace('ca-', '')}, DIRECT, f08c47fec0942fa0\n")
        with open(os.path.join(folder, "robots.txt"), "w", encoding="utf-8") as fh:
            fh.write(f"User-agent: *\nAllow: /\nSitemap: {base}sitemap.xml\n" if PUBLIC else "User-agent: *\nDisallow: /\n")
    print(f"    검색 노출 페이지 {len(firms)}개를 만들었어요")


def pwa(folder):
    """홈 화면에 추가(아이폰 알림에 필요)와 알림용 서비스 워커 파일"""
    import shutil
    here = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")
    for name in ("icon-180.png", "icon-192.png", "icon-512.png"):
        if os.path.exists(os.path.join(here, name)):
            shutil.copy(os.path.join(here, name), os.path.join(folder, name))
    man = {"name": SITE, "short_name": SITE, "start_url": "./", "scope": "./", "display": "standalone",
           "background_color": "#111111", "theme_color": "#111111", "lang": "ko",
           "icons": [{"src": "icon-192.png", "sizes": "192x192", "type": "image/png"},
                     {"src": "icon-512.png", "sizes": "512x512", "type": "image/png"}]}
    with open(os.path.join(folder, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(man, f, ensure_ascii=False)
    with open(os.path.join(folder, "OneSignalSDKWorker.js"), "w", encoding="utf-8") as f:
        f.write('importScripts("https://cdn.onesignal.com/sdks/web/v16/OneSignalSDK.sw.js");\n')


def load_base(out):
    """지금 올라가 있는 사이트의 data.json (없으면 내 컴퓨터의 site/data.json).
    같은 실행 안에서 이어서 갱신할 때는 BASE_FILE(방금 만든 data.json)을 먼저 써요."""
    bf = os.environ.get("BASE_FILE")
    if bf and os.path.exists(bf):
        try:
            with open(bf, encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    if "/" in repo:
        owner, name = repo.split("/", 1)
        try:  # ?t= 를 붙여 캐시된 옛 파일 대신 방금 올린 파일을 받아요
            return json.loads(fetch(f"https://{owner.lower()}.github.io/{name}/data.json?t={int(time.time())}", sec=False))
        except Exception as e:
            print("    올라가 있는 사이트 데이터를 못 받았어요:", e)
    try:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), out, "data.json"), encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


CURRENT = ("https://www.sec.gov/cgi-bin/browse-edgar?action=getcurrent&datea=&dateb=&company=&type=&SIC=&State="
           "&Country=&CIK=&owner=include&accno=&start={}&count=100&output=atom")


def current_filings(since):
    """SEC '방금 올라온 공시' 목록에서 since(시각) 이후 공시를 모아요. 최신 공시부터 100건씩 넘겨요."""
    out, newest = [], since
    for start in range(0, 2000, 100):
        try:
            x = fetch(CURRENT.format(start), timeout=30)
        except Exception as e:
            print("    ※ SEC 최신 공시 목록을 받지 못했어요:", e)
            break
        entries = re.findall(r"<entry>(.*?)</entry>", x, re.S)
        if not entries:
            break
        older = False
        for e in entries:
            title = htmllib.unescape((re.search(r"<title>(.*?)</title>", e, re.S) or [None, ""])[1]).strip()
            m = re.match(r"^(.*?) - (.*) \((\d{10})\) \(([^)]+)\)$", title)
            link = re.search(r'href="([^"]+)"', e)
            upd = re.search(r"<updated>(.*?)</updated>", e)
            if not (m and link and upd):
                continue
            try:
                t = datetime.fromisoformat(upd.group(1).strip())
            except ValueError:
                continue
            if t < since:
                older = True
                continue
            newest = max(newest, t)
            acc = re.search(r"(\d{10}-\d{2}-\d{6})", link.group(1)) or re.search(r"(\d{10}-\d{2}-\d{6})", e)
            if not acc or m.group(4) not in ("Filer", "Subject"):
                continue
            summ = htmllib.unescape((re.search(r"<summary[^>]*>(.*?)</summary>", e, re.S) or [None, ""])[1])
            filed = re.search(r"Filed:\s*(?:</b>)?\s*(\d{4}-\d{2}-\d{2})", summ)
            items = ",".join(dict.fromkeys(re.findall(r"Item (\d+\.\d{2})", summ)))
            cik = str(int(m.group(3)))
            out.append({"cik": cik, "form": m.group(1).strip(), "date": filed.group(1) if filed else t.strftime("%Y-%m-%d"),
                        "file": f"edgar/data/{cik}/{acc.group(1)}.txt", "items": items})
        if older:
            break
    return out, newest


def fast_filings(data):
    """30분마다: 우리 종목의 새 공시만 골라 본문을 읽고 요약해서 data에 더해요. 새로 더한 개수를 돌려줘요."""
    fs = data.setdefault("fast", {})
    try:
        since = datetime.fromisoformat(fs["since"]) - timedelta(minutes=10)
    except Exception:
        since = datetime.now(timezone.utc) - timedelta(hours=float(os.environ.get("FAST_HOURS") or 3))
    got, newest = current_filings(since)
    firms = {f["cik"]: f for f in data["firms"]}
    have = {i["a"] for i in data["items"]}
    ours = [f for f in got if f["cik"] in firms and f["form"] not in SKIP_FORMS]
    new = [f for f in ours if acc_of(f["file"]) not in have]
    new = list({acc_of(f["file"]): f for f in new}.values())
    fs["since"] = newest.isoformat()
    print(f"    SEC 최신 공시 {len(got)}건 중 스톡시 종목 {len(ours)}건, 그중 새 공시 {len(new)}건")
    if not new:
        return 0
    meta = {}
    for c in sorted({f["cik"] for f in new}):
        part, _ = _meta_one(c)
        meta.update(part)
    for f in new:  # 방금 올라온 8-K는 등록 정보에 아직 없을 수 있어서, 목록에 적힌 항목 번호로 채워요
        acc = acc_of(f["file"])
        if not meta.get(acc, ("", ""))[0] and f.get("items"):
            meta[acc] = (f["items"], meta.get(acc, ("", ""))[1])
    texts = read_filings(new, meta)
    rows = [r for r in (add_item(firms, f, meta, texts) for f in new) if r]
    data["items"] = sorted(rows + data["items"], key=lambda r: (r["d"], r["a"]), reverse=True)
    for firm in firms.values():
        firm.pop("lsa", None)
        firm["ps"], firm["pl"], firm["pr"] = short_signal(firm)
    for r in rows:
        print(f"    새 공시 {r['k']:<6} {r['t'][:30]:<30} {r.get('p')} | {(r.get('sm') or r.get('e') or '')[:100]}")
    return len(rows)


EXT = "https://api.nasdaq.com/api/quote/{}/extended-trading?markettype={}&assetclass=stocks&time=0"
EXT_TOP = 250  # 장 밖 시간에 확인할 종목 수 (전날 거래대금 상위)


def ext_session():
    """지금이 프리마켓(pre)·애프터마켓(post)인지 (미국 동부 평일 4:00~9:30, 16:00~20:00)"""
    t = et_now()
    if t.weekday() >= 5:
        return None
    hm = (t.hour, t.minute)
    return "pre" if (4, 0) <= hm < (9, 30) else "post" if (16, 0) <= hm < (20, 0) else None


def ext_quotes(firms, kind):
    """프리·애프터마켓 마지막 체결가·거래량을 전날 거래대금 상위 종목만 받아요. f['ext'] = {s, px, chg, v, at}"""
    from concurrent.futures import ThreadPoolExecutor
    cand = sorted(firms.values(), key=lambda f: -(f.get("tvl") or 0))[:EXT_TOP]

    def one(f):
        try:
            d = json.loads(fetch(EXT.format(f["k"], kind), sec=False, timeout=12)).get("data") or {}
            row = ((d.get("infoTable") or {}).get("rows") or [{}])[0]
            px = _pf(str(row.get("consolidated") or "").replace("$", "").replace(",", ""))
            prev = _pf(re.sub(r"[^\d.]", "", str(d.get("previousInfo") or "")))
            vol = _pf(str(row.get("volume") or "").replace(",", ""))
            if px and prev:
                return f, {"s": kind, "px": px, "chg": round((px / prev - 1) * 100, 1), "v": int(vol or 0),
                           "at": datetime.now(KST).strftime("%H:%M")}
        except Exception:
            pass
        return f, None
    n = 0
    with ThreadPoolExecutor(max_workers=PRICE_WORKERS) as pool:
        for f, r in pool.map(one, cand):
            if r:
                f["ext"] = r
                n += 1
    print(f"    {'프리마켓' if kind == 'pre' else '애프터마켓'} 시세 {n}/{len(cand)}곳")
    return n


BRIEF_HOUR = 7  # 한국 시간 아침 7시대 첫 30분 갱신 때 브리핑을 만들어요 (미국 장 마감 뒤)


def briefing(data):
    """밤사이(가장 최근 미국 거래일) 요약: 상승·하락, 강한 공시, 매집 신호, 급등+유상증자 위험, 거래 정지, 오늘 일정."""
    day = session_day()
    dd = day.replace("-", "")
    F = [f for f in data["firms"] if f.get("tchg") is not None]
    up = sorted(F, key=lambda f: -f["tchg"])[:3]
    dn = sorted(F, key=lambda f: f["tchg"])[:3]
    items = [i for i in data["items"] if i["d"] >= dd and i.get("p") is not None and abs(i["p"]) >= 2]
    acc = [f for f in data["firms"] if f.get("al", 0) >= 2 and f.get("accd") == day]
    spk = [f for f in F if f.get("dl", 0) >= 2 and f["tchg"] >= 30]
    hl = [h for h in data.get("halts") or [] if h["at"][:10] >= str(datetime.strptime(day, "%Y-%m-%d").date() + timedelta(days=0))]
    today = datetime.now(KST).date()
    cal = [e for e in data.get("cal") or [] if e["d"] in (str(today), day) and e["t"] in ("earn", "rs", "pdufa", "mtg", "cat")]
    pick = lambda fs: [{"k": f["k"], "c": round(f["tchg"], 1)} for f in fs]
    b = {"day": str(today), "us": day, "up": pick(up), "dn": pick(dn),
         "neg": [{"k": i["k"], "w": i.get("w") or ""} for i in items if i["p"] < 0][:6],
         "pos": [{"k": i["k"], "w": i.get("w") or ""} for i in items if i["p"] > 0][:6],
         "acc": [f["k"] for f in acc][:8], "spk": [f["k"] for f in spk][:6],
         "halt": len(hl), "cal": [{"k": e["k"], "t": e["t"], "x": e.get("x", "")} for e in cal][:8]}
    data["brief"] = b
    print(f"    아침 브리핑: 상승 {[x['k'] for x in b['up']]}, 악재 {len(b['neg'])}, 호재 {len(b['pos'])}, 매집 {len(b['acc'])}, 일정 {len(b['cal'])}")
    if PUSH_APP and PUSH_KEY:
        parts = []
        if b["up"]:
            parts.append("상승 " + ", ".join(f"{x['k']} {x['c']:+.0f}%" for x in b["up"]))
        if b["neg"] or b["pos"]:
            parts.append(f"주요 공시 악재 {len(b['neg'])} · 호재 {len(b['pos'])}")
        if b["acc"]:
            parts.append(f"매집 신호 {len(b['acc'])}곳")
        if b["spk"]:
            parts.append("급등+유상증자 위험 " + ", ".join(b["spk"][:3]))
        if b["cal"]:
            parts.append(f"오늘 일정 {len(b['cal'])}건")
        push_send(f"스톡시 아침 브리핑 ({day[5:].replace('-', '.')} 미국장)", " · ".join(parts)[:180] or "밤사이 큰 소식이 없었어요.",
                  opt("b"), f"{site_url()}#home")


def quick(out):
    """30분 갱신: 미국 장중이면 가격·거래량·지난 30분 매집 신호를, 언제든(평일 SEC 공시 시간) 새 공시를 확인해요.
    바뀐 게 없으면 사이트를 다시 올리지 않아요."""
    is_open = market_open()
    data = load_base(out)
    if not data:
        print("기본 데이터가 없어 전체 갱신으로 바꿀게요")
        return False
    firms = {f["cik"]: f for f in data["firms"]}
    add_ko(firms)
    b = []
    closing = False
    if not is_open and data.get("open"):  # 장이 막 끝났으면 종가로 한 번 더 맞춰요
        try:
            screener()
            live = live_quotes([f["k"] for f in firms.values()])
            use_live(firms, live, data.get("cal"))
            for f in firms.values():
                q = QUOTES.get(f["k"])
                if q and q[1] is not None:
                    f.update(tpx=q[0], tchg=q[1], tabs=abs(q[1]), tlab="본장 종가 기준")
                set_volume(f, True)
            closing = True
            up = sorted([f for f in firms.values() if f.get("tchg") is not None], key=lambda f: -f["tchg"])[:5]
            print("    장 마감 종가로 맞춤 · 상승 상위: " + ", ".join(f"{f['k']} {f['tchg']:+.0f}%" for f in up))
        except Exception as e:
            print("    ※ 종가를 받지 못했어요:", e)
    if is_open:
        try:
            screener()
        except Exception as e:
            print("    ※ 현재 가격을 받지 못했어요:", e)
        live = live_quotes([f["k"] for f in firms.values()])
        use_live(firms, live, data.get("cal"))  # 실시간 시세가 충분히 오면 하루 늦은 목록 값 대신 써요
        fresh = 0
        for f in firms.values():
            q = QUOTES.get(f["k"])
            if q and q[1] is not None:
                f.update(tpx=q[0], tchg=q[1], tabs=abs(q[1]), tlab=f"장중 · 한국 시간 {datetime.now(KST):%H:%M} 기준")
                fresh += 1
            elif QUOTES:
                # 오늘 시세가 안 온 종목은 지난 거래일 변동이 순위에 섞이지 않게 비워요
                f.update(tchg=None, tabs=None, tlab="오늘 시세를 받지 못했어요")
            set_volume(f, True)
        up = sorted([f for f in firms.values() if f.get("tchg") is not None], key=lambda f: -f["tchg"])[:5]
        print(f"    장중 시세 {fresh}/{len(firms)}곳 · 상승 상위: " + ", ".join(f"{f['k']} {f['tchg']:+.0f}%" for f in up))
        b = done_buckets()
        acc_scan(firms, b[-1:] if b else [])
        hl = trade_halts({f["k"] for f in firms.values()})
        if hl is not None:
            data["halts"] = hl
    try:
        nf = fast_filings(data)
    except Exception as e:
        print("    ※ 새 공시 확인 오류:", e)
        nf = 0
    ext = ext_session()
    ne = 0
    if ext:
        try:
            ne = ext_quotes(firms, ext)
        except Exception as e:
            print("    ※ 장 밖 시세 오류:", e)
    if is_open:
        for f in firms.values():
            f.pop("ext", None)  # 정규장이 열리면 프리마켓 값은 지워요
    now_k = datetime.now(KST)
    want_brief = now_k.hour == BRIEF_HOUR and (data.get("brief") or {}).get("day") != str(now_k.date()) and now_k.weekday() <= 5
    if not is_open and not nf and not want_brief and not ne and not closing:
        print("장중이 아니고 새 공시도 없어서 이번 갱신은 사이트를 그대로 둬요")
        return True
    for f in firms.values():
        f["dz"], f["dl"], f["dr"] = dilution(f)
    data["updated"] = datetime.now(KST).strftime("%Y.%m.%d %H:%M")
    data["open"] = is_open
    data["ext"] = ext if ne else None
    data["etk"] = etk()
    if is_open:
        data["quick"] = b[-1] if b else ""
    try:
        track(data, "quick")
    except Exception as e:
        import traceback
        print("    ※ 성적표 오류:", e, traceback.format_exc()[-600:].replace("\n", " | "))
    if want_brief:
        try:
            briefing(data)
        except Exception as e:
            print("    ※ 아침 브리핑 오류:", e)
    if nf:
        push_events(data, data, "filings")
    if is_open:
        push_events(data, data, "acc")
        push_halts(data)
    path = write_site(data, out)
    if is_open:
        report_acc(data)
    print("30분 갱신 완료:", path)
    return True


TEMPLATE = r"""<!doctype html>
<html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>스톡시 · 나스닥 소형주 공시 한국어 요약·유상증자·공매도 신호</title>
<meta property="og:title" content="스톡시 · 나스닥 소형주 공시를 한국어로"><meta property="og:image" content="__BASE__og/stocksi.png"><meta name="twitter:card" content="summary_large_image"><meta property="og:description" content="공시 한국어 요약 · 유상증자 위험 · 공매도 몰림 · 급등 후 급락 이력">
__ROBOTS__
<link rel="manifest" href="manifest.json"><link rel="apple-touch-icon" href="icon-180.png">
<meta name="theme-color" content="#ffffff"><meta name="apple-mobile-web-app-capable" content="yes"><meta name="apple-mobile-web-app-title" content="스톡시">
<meta name="description" content="스톡시: 시가총액 1억 달러 미만 나스닥 기업의 공시 요약, 호재·악재, 오늘 변동, 공매도, 워런트를 한국어로 정리해요.">
<link rel="stylesheet" href="https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/dist/web/variable/pretendardvariable-dynamic-subset.min.css">
<style>
:root{color-scheme:light dark;--bg:light-dark(#fff,#0e0e0e);--ink:light-dark(#111,#f2f2f2);--mut:light-dark(#666,#9a9a9a);--line:light-dark(#e3e3e3,#2a2a2a);--red:light-dark(#e4002b,#ff4458);--pos:light-dark(#0a7a3d,#3ecf7a);--soft:light-dark(#f5f5f5,#181818);--sel:light-dark(#fff4f6,#1d0f12)}
*{box-sizing:border-box;min-width:0}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.55 "Noto Sans KR",system-ui,sans-serif;overflow-x:clip}
.band{padding-block:clamp(20px,3vw,40px);padding-left:max(4vw,16px);padding-right:max(4vw,16px)}
.wrap{max-width:1280px;margin:0 auto}
.num,h1,h2,.f{font-family:Archivo,"Noto Sans KR",system-ui,sans-serif;font-stretch:112%}
header.band{padding-block:14px;border-bottom:4px solid var(--ink)}
.hd{display:flex;justify-content:space-between;align-items:baseline;gap:12px;flex-wrap:wrap}
.logo{font:800 22px/1 Archivo,"Noto Sans KR",system-ui,sans-serif;letter-spacing:-.02em}.logo b{color:var(--red)}
.mut{color:var(--mut);font-size:14px}
h1{font-size:clamp(30px,4.4vw,46px);line-height:1.08;letter-spacing:-.02em;margin:0 0 6px;font-weight:800;word-break:keep-all}
.top{display:grid;grid-template-columns:minmax(0,1fr);gap:28px}
@media(min-width:960px){.top{grid-template-columns:minmax(0,7fr) minmax(0,5fr)}}
.figs{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));border-top:3px solid var(--ink);margin-top:16px}
@media(max-width:860px){.figs{grid-template-columns:repeat(3,minmax(0,1fr))}}@media(max-width:600px){.figs{grid-template-columns:repeat(2,minmax(0,1fr))}}
.fig{all:unset;cursor:pointer;padding:10px 8px 12px 0;border-bottom:1px solid var(--line);display:block}
.fig .num{font-size:clamp(26px,3.6vw,38px);font-weight:800;line-height:1.1;color:var(--red)}
.fig span{display:block;font-size:13px;color:var(--mut)}
.fig[aria-pressed=true]{box-shadow:inset 0 -4px 0 var(--red)}
.fig:focus-visible{outline:2px solid var(--red)}
.sec{border-top:3px solid var(--ink);padding-top:10px}.sec h2{font-size:19px;margin:0 0 8px}
.row{display:grid;grid-template-columns:9.5em minmax(0,1fr) 2.6em;gap:10px;align-items:center;font-size:14px;padding:3px 0}
.bar{height:14px;background:var(--soft)}.bar i{display:block;height:100%;background:var(--red)}.bar i.p{background:var(--pos)}
.row .n{text-align:right;font-weight:600;font-variant-numeric:tabular-nums}
.ctl{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:26px 0 12px}
.ctl input{font:16px "Noto Sans KR",system-ui,sans-serif;padding:10px 12px;border:2px solid var(--ink);background:var(--bg);color:var(--ink);width:min(280px,100%);border-radius:0}
.chip{font:600 14px "Noto Sans KR",system-ui,sans-serif;border:1px solid var(--line);background:var(--bg);color:var(--ink);padding:9px 12px;cursor:pointer;min-height:40px}
.chip[aria-pressed=true]{background:var(--ink);color:var(--bg);border-color:var(--ink)}
.chip:disabled{opacity:.4;cursor:default}
.scroll{overflow-x:auto}
table{border-collapse:collapse;width:100%;font-size:14px}
th{text-align:left;font-weight:600;color:var(--mut);border-bottom:2px solid var(--ink);padding:8px 10px 8px 0;white-space:nowrap;cursor:pointer;user-select:none}
th[aria-sort]{color:var(--ink)}th[aria-sort=ascending]:after{content:" ▲"}th[aria-sort=descending]:after{content:" ▼"}
td{border-bottom:1px solid var(--line);padding:10px 10px 10px 0;vertical-align:top}
tr.r{cursor:pointer}tr.r:hover td{background:var(--soft)}tr.open td{background:var(--sel)}
td .v{font:800 17px Archivo,system-ui,sans-serif;font-stretch:112%;white-space:nowrap;font-variant-numeric:tabular-nums}
td .v.hot{color:var(--red)}td .v.up{color:var(--pos)}td .v.dn{color:var(--red)}td small{display:block;color:var(--mut);font-size:12px;line-height:1.35}
td .tk{font:800 16px Archivo,system-ui,sans-serif;font-stretch:112%}
.ko{font:800 15px "Noto Sans KR",system-ui,sans-serif;margin-left:4px}.ko2{font:800 .55em "Noto Sans KR",system-ui,sans-serif;letter-spacing:-.01em;vertical-align:.25em}
.nm{display:flex;gap:10px;align-items:flex-start}.lg{position:relative;flex:0 0 32px;width:32px;height:32px;display:grid;place-items:center;font:800 15px Archivo,system-ui,sans-serif;color:#fff;background:hsl(var(--h) 55% 42%);overflow:hidden}
.lg img{position:absolute;inset:0;width:100%;height:100%;object-fit:contain;padding:3px;opacity:0}.lg img.ok{opacity:1;background:#fff}.lg.big2{flex-basis:56px;width:56px;height:56px;font-size:26px}
.mut2{color:var(--mut);font-size:14px}
td.sum{max-width:20em}
.st{display:block;color:var(--red);font-size:12px;font-weight:800}
.up{color:var(--pos)}.dn{color:var(--red)}
.tg{display:inline-block;font-weight:800;font-size:12px;padding:2px 7px;margin:0 6px 2px 0;background:var(--red);color:#fff;border:1px solid var(--red);white-space:nowrap}
.tg.b{background:var(--bg);color:var(--red)}.tg.n{background:var(--soft);color:var(--ink);border-color:var(--line)}.tg.ok{background:var(--bg);color:var(--mut);border:1px dashed var(--mut)}
.se{display:inline-block;font-weight:800;font-size:12px;padding:1px 7px;margin:0 6px 2px 0;white-space:nowrap;border:1px solid}
.se.neg{color:var(--red);border-color:var(--red)}.se.pos{color:var(--pos);border-color:var(--pos)}.se.mix{color:var(--ink);border-color:var(--ink)}.se.neu{color:var(--mut);border-color:var(--line)}
.pb{display:inline-block;font-weight:800;font-size:12px;padding:1px 7px;margin:0 6px 2px 0;white-space:nowrap;border:1px solid var(--line);color:var(--mut)}
.pb.p0{background:var(--red);border-color:var(--red);color:#fff}.pb.p1{color:var(--red);border-color:var(--red)}.pb.p2{color:var(--red);border-color:light-dark(#f3b3c0,#5a2530)}
.pb.p4{color:var(--pos);border-color:light-dark(#a8dcbf,#1f4d33)}.pb.p5{color:var(--pos);border-color:var(--pos)}.pb.p6{background:var(--pos);border-color:var(--pos);color:#fff}.pb.mx{color:var(--ink);border-color:var(--ink)}.pb.lk{color:var(--mut);border-style:dashed;text-decoration:none;font-weight:600}
.sig{display:inline-block;font:800 14px "Noto Sans KR",system-ui,sans-serif;padding:2px 9px;border:1px solid var(--line);white-space:nowrap}
.sig.s3{background:var(--red);border-color:var(--red);color:#fff}.sig.s2{color:var(--red);border-color:var(--red)}
.det td{padding:14px 12px 18px;border-bottom:2px solid var(--ink)}
.why{border-left:4px solid var(--red);padding:2px 0 2px 12px;margin-bottom:14px}.why ul{margin:6px 0 0;padding-left:18px}
.dg{display:grid;grid-template-columns:repeat(auto-fit,minmax(13em,1fr));gap:12px 24px;margin-bottom:12px}
.dg b{display:block;font-size:13px;color:var(--mut);font-weight:600}
.fl{list-style:none;margin:0;padding:0}.fl li{padding:9px 0;border-top:1px solid var(--line)}
.fl a,.det a{color:var(--ink);overflow-wrap:anywhere}
.sm{font-weight:600;margin-top:3px}.ez{color:var(--mut);font-size:13px;margin-top:2px}
.pg{display:flex;gap:8px;align-items:center;justify-content:center;margin:16px 0;flex-wrap:wrap}
.feed{margin-top:36px}
.feed li{display:grid;grid-template-columns:6.5em 6em minmax(0,1fr);gap:4px 14px}
@media(max-width:600px){.feed li{grid-template-columns:minmax(0,1fr)}}
@media(max-width:820px){
 thead{display:none}tr.r{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));padding:10px 0;border-bottom:1px solid var(--line)}
 tr.r td{border:0;padding:4px 8px 4px 0}tr.r td:first-child,tr.r td.sum{grid-column:1/-1;max-width:none}
 tr.r td[data-l]:before{content:attr(data-l);display:block;font-size:11px;color:var(--mut)}
 tr.det{display:block}.det td{display:block}
}
.hr{display:flex;gap:14px;align-items:center}.pro-l{font:800 14px "Noto Sans KR",system-ui,sans-serif;color:#fff;background:var(--red);padding:6px 12px;text-decoration:none}
.pro{margin-top:36px}.pg2{display:grid;grid-template-columns:minmax(0,1fr);gap:24px}@media(min-width:860px){.pg2{grid-template-columns:minmax(0,3fr) minmax(0,2fr)}}
.pl{margin:0;padding-left:20px;line-height:1.9}.pc{border:2px solid var(--ink);padding:18px}.pp{font:800 32px Archivo,"Noto Sans KR",system-ui,sans-serif;font-stretch:112%}
.pb3{display:block;width:100%;margin-top:8px;padding:11px;background:none;border:2px solid var(--ink);color:var(--ink);font:700 15px "Noto Sans KR",system-ui,sans-serif;cursor:pointer}.pb3[aria-pressed=true]{border-color:var(--red);color:var(--red)}
.tw{overflow-x:auto}.pt{border-collapse:collapse;width:100%}.pt td,.pt th{border-top:1px solid var(--line,#ddd);padding:8px 6px;text-align:left}.pt th{font-size:13px}
.pb2{display:block;text-align:center;font:800 16px "Noto Sans KR",system-ui,sans-serif;padding:13px;background:var(--red);color:#fff;text-decoration:none;border:0;width:100%}
.pb2[aria-disabled=true]{background:var(--soft);color:var(--mut);cursor:default}
nav.mn{display:flex;gap:4px;flex-wrap:wrap}nav.mn a{color:var(--ink);text-decoration:none;font-weight:600;font-size:15px;padding:7px 11px;border-bottom:3px solid transparent}
nav.mn a[aria-current=page]{border-color:var(--red)}nav.mn a.pro-l{border:0;color:#fff;padding:7px 12px}
.wb{margin-top:10px}.wb[aria-pressed=true]{background:var(--red);border-color:var(--red);color:#fff}
.alp{display:grid;grid-template-columns:minmax(0,1fr);gap:24px;margin-top:8px}@media(min-width:900px){.alp{grid-template-columns:minmax(0,6fr) minmax(0,5fr)}}
.alst{font:800 20px "Noto Sans KR",system-ui,sans-serif;margin:0 0 10px}.alst.on{color:var(--pos)}
.wl{list-style:none;padding:0;margin:0}.wl a{color:var(--ink);text-decoration:none}.wl a:hover{color:var(--red)}.wl li{display:flex;justify-content:space-between;align-items:center;gap:10px;border-bottom:1px solid var(--line);padding:8px 0}
.ios{background:var(--soft);padding:14px 16px;margin:12px 0}.ios ol{margin:6px 0 0;padding-left:1.3em}
.amsg{min-height:1.5em;color:var(--red);font-weight:600;margin:10px 0 0}
@media(max-width:820px){nav.mn{flex:1 1 100%;flex-wrap:nowrap;overflow-x:auto;scrollbar-width:none;-webkit-overflow-scrolling:touch;min-width:0;max-width:100%;mask-image:linear-gradient(90deg,#000 88%,transparent)}
 nav.mn::-webkit-scrollbar{display:none}nav.mn a{white-space:nowrap;flex:0 0 auto}}
@media(max-width:480px){nav.mn{gap:0}nav.mn a{padding:7px 9px;font-size:14px}}
.dzb{border-top:3px solid var(--ink);margin:18px 0 6px;padding-top:10px}
.dzh{display:flex;align-items:baseline;gap:10px;flex-wrap:wrap}.dzh b{font-size:19px}
.dzl{font:800 22px "Noto Sans KR",system-ui,sans-serif}.d2 .dzl,.d3 .dzl{color:var(--red)}
.dzm{display:grid;grid-template-columns:repeat(4,1fr);gap:4px;margin:8px 0 10px;max-width:420px}.dzm i{height:10px;background:var(--soft)}
.dzm i.on{background:var(--mut)}.d2 .dzm i.on{background:light-dark(#f08aa0,#a8394f)}.d3 .dzm i.on{background:var(--red)}
.dzm+div{display:grid;grid-template-columns:repeat(4,1fr);max-width:420px;font-size:12px;color:var(--mut);margin:-6px 0 8px}
.dzb ul{margin:0 0 8px;padding-left:1.2em}.dzb li{margin:2px 0}
.spk{border-left:4px solid var(--red);background:var(--sel);padding:8px 12px;margin:0 0 10px;font-size:14px}.spk b{color:var(--red)}
.dz{font-weight:800}.dz.l2,.dz.l3{color:var(--red)}
.flt{margin-top:-4px}.flt select{font:14px "Noto Sans KR",system-ui,sans-serif;padding:8px 10px;border:1px solid var(--line);background:var(--bg);color:var(--ink);min-height:40px;max-width:100%}
.flags{display:flex;flex-wrap:wrap;gap:6px;margin:10px 0 0}.flag{font:700 13px "Noto Sans KR",system-ui,sans-serif;padding:3px 9px;border:1px solid var(--line);color:var(--ink)}
.flag.r{color:var(--red);border-color:var(--red)}.flag.g{color:var(--pos);border-color:var(--pos)}
.spark{margin:14px 0 4px}.spark svg{display:block;width:100%;height:72px}.spark .lab{display:flex;justify-content:space-between;font-size:12px;color:var(--mut)}
.acts{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-top:10px}.acts .wb{margin-top:0}
.my[aria-pressed=true]{background:var(--ink);color:var(--bg);border-color:var(--ink)}
.rec{display:flex;flex-wrap:wrap;gap:6px;margin:10px 0 0}.rec a{font:700 13px Archivo,"Noto Sans KR",system-ui,sans-serif;padding:5px 10px;border:1px solid var(--line);color:var(--ink);text-decoration:none}
.terms{display:grid;grid-template-columns:repeat(auto-fit,minmax(18em,1fr));gap:4px 28px;margin:0;padding:0}.terms div{border-top:1px solid var(--line);padding:10px 0}.terms dt{font-weight:800}.terms dd{margin:2px 0 0;color:var(--mut);font-size:15px}
.sct td,.sct th{white-space:nowrap}.sct .up,.sct .dn{font-weight:800}
.brief{background:var(--soft);padding:18px 20px;margin:0 0 26px;border-left:5px solid var(--red)}.brief h2{margin:0 0 10px;font-size:20px}
.brief .bg{display:grid;grid-template-columns:repeat(auto-fit,minmax(15em,1fr));gap:10px 22px}.brief .bg div{font-size:14.5px;line-height:1.6}.brief .bg b{display:block;font-size:12.5px;color:var(--mut)}
.brief a{color:var(--ink);font-weight:700;text-decoration:none;margin-right:6px}.brief a:hover{color:var(--red)}
.hd2{display:flex;justify-content:space-between;align-items:center;gap:10px 18px;flex-wrap:wrap}
.hero{display:grid;grid-template-columns:minmax(0,1fr);gap:28px;align-items:end}@media(min-width:960px){.hero{grid-template-columns:minmax(0,6fr) minmax(0,5fr)}}
.hero h1{font-size:clamp(34px,5vw,56px);margin-bottom:12px}.lead{font-size:17px;max-width:38em;margin:0 0 18px}
.sbox{display:flex;gap:8px;flex-wrap:wrap}.sbox input{font:18px "Noto Sans KR",system-ui,sans-serif;padding:12px 14px;border:3px solid var(--ink);background:var(--bg);color:var(--ink);flex:1 1 14em;border-radius:0}
.sbox button{font:800 16px "Noto Sans KR",system-ui,sans-serif;padding:12px 20px;background:var(--ink);color:var(--bg);border:0;cursor:pointer}
.feat{list-style:none;margin:0;padding:0;border-top:3px solid var(--ink)}.feat li{display:grid;grid-template-columns:2.2em minmax(0,1fr);gap:10px;padding:10px 0;border-bottom:1px solid var(--line)}
.feat b.n{font:800 22px Archivo,system-ui,sans-serif;color:var(--red)}
.back .hero .lead,.back .hero .feat{display:none}.back .hero h1{font-size:clamp(22px,3vw,30px);margin:4px 0 0}.back .hero{gap:0}
.dzc{display:inline-block;font-size:11px;line-height:1.3;padding:0 4px;border:1px solid var(--red);color:var(--red);margin-right:4px}
.intro-t{display:none}.back .intro-t{display:inline;font-size:13px;font-weight:400;margin-left:8px;color:var(--mut)}
.hl{display:grid;grid-template-columns:repeat(auto-fit,minmax(16em,1fr));gap:24px;margin-top:34px}
.hl ol{list-style:none;margin:0;padding:0}.hl li{display:flex;justify-content:space-between;gap:10px;padding:8px 0;border-bottom:1px solid var(--line);font-size:15px}
.hl a{color:var(--ink);text-decoration:none;font-weight:800;font-family:Archivo,"Noto Sans KR",system-ui,sans-serif}.hl a:hover{color:var(--red)}
.hl small{color:var(--mut);font-size:12px;display:block;font-weight:400;font-family:"Noto Sans KR",system-ui,sans-serif}
.ac{display:inline-block;font-weight:800;font-size:12px;padding:1px 7px;margin:3px 6px 0 0;white-space:nowrap;border:1px solid var(--line);color:var(--mut)}
.ac.a3{background:var(--pos);border-color:var(--pos);color:#fff}.ac.a2{color:var(--pos);border-color:var(--pos)}
.card{border-top:4px solid var(--ink);padding-top:16px;margin-top:22px}
.ch{display:flex;justify-content:space-between;align-items:flex-end;gap:16px;flex-wrap:wrap}
@media(max-width:600px){.ch>div[style*="text-align:right"]{text-align:left!important;width:100%}}
.ch .tk2{font:800 clamp(34px,5vw,52px)/1 Archivo,system-ui,sans-serif;font-stretch:112%}
.big{font:800 clamp(40px,7vw,72px)/1 Archivo,system-ui,sans-serif;font-stretch:112%;font-variant-numeric:tabular-nums}
.cg{display:grid;grid-template-columns:repeat(auto-fit,minmax(10.5em,1fr));gap:0 22px;margin:18px 0}.card a{color:var(--ink)}
.cg>div{border-top:1px solid var(--line);padding:10px 0}.cg b{display:block;font-size:13px;color:var(--mut);font-weight:600}.cg .v2{font:800 20px Archivo,"Noto Sans KR",system-ui,sans-serif;font-stretch:112%}
.accb{border-left:4px solid var(--pos);padding:4px 0 4px 14px;margin:16px 0}.accb.none{border-color:var(--line)}
.wch{display:inline-block;font:600 12px Archivo,system-ui,sans-serif;padding:2px 6px;margin:0 4px 4px 0;border:1px solid var(--line);color:var(--mut);font-variant-numeric:tabular-nums}
.wch.w1{background:var(--soft);color:var(--ink)}.wch.w2{color:var(--pos);border-color:var(--pos);font-weight:800}.wch.w3{background:var(--pos);border-color:var(--pos);color:#fff;font-weight:800}
.tt{border-collapse:collapse;font-size:14px;margin-top:8px;width:auto}.tt td,.tt th{padding:4px 14px 4px 0;border-bottom:1px solid var(--line);cursor:default;font-variant-numeric:tabular-nums}
footer{background:var(--ink);color:var(--bg)}footer p{margin:0 0 8px;font-size:14px;max-width:80ch}
/* ───── 토스 느낌 테마: 회색 바탕 위 흰 카드, 둥근 모서리, Pretendard, 파란 포인트 ───── */
:root{--bg:light-dark(#f2f4f6,#101012);--card:light-dark(#fff,#1c1c21);--ink:light-dark(#191f28,#f2f4f6);--mut:light-dark(#6b7684,#8b95a1);--line:light-dark(#e5e8eb,#2c2c34);--red:light-dark(#f04452,#ff5c69);--pos:light-dark(#00a661,#2ecc8a);--soft:light-dark(#f2f4f6,#26262d);--sel:light-dark(#fff0f1,#2a1a1d);--acc:light-dark(#3182f6,#4c93ff);--accs:light-dark(#e8f3ff,#1b2a40)}
body,.chip,.flag,.pb2,.pb3,button,input,select{font-family:"Pretendard Variable",Pretendard,"Apple SD Gothic Neo","Noto Sans KR",system-ui,sans-serif}
body{background:var(--bg);letter-spacing:-.01em}
.num,h1,h2,.f,.logo{font-family:"Pretendard Variable",Pretendard,system-ui,sans-serif;font-stretch:normal;font-variant-numeric:tabular-nums}
h1{font-weight:800;letter-spacing:-.03em}h2{letter-spacing:-.02em}
header.band{background:color-mix(in srgb,var(--card) 92%,transparent);backdrop-filter:saturate(1.6) blur(12px);-webkit-backdrop-filter:saturate(1.6) blur(12px);border-bottom:1px solid var(--line);position:sticky;top:0;z-index:40;padding-block:10px}
.logo{font-weight:800;font-size:22px;letter-spacing:-.04em}.logo b{color:var(--acc)}
nav.mn{gap:2px;align-items:center}nav.mn a,.more summary{border:0;border-radius:10px;color:var(--mut);font-weight:600;padding:8px 12px;font-size:15px}
nav.mn a:hover,.more summary:hover{background:var(--soft);color:var(--ink)}
nav.mn a[aria-current=page]{color:var(--ink);background:var(--soft);border:0}
nav.mn a.pro-l,.sheet a.pro-l{background:var(--acc)!important;color:#fff!important;border-radius:10px}
.more{position:relative}.more summary{list-style:none;cursor:pointer}.more summary::-webkit-details-marker{display:none}.more summary::after{content:" ▾";font-size:11px}
.more[open] summary{background:var(--soft);color:var(--ink)}
.more .mm{position:absolute;right:0;top:calc(100% + 8px);background:var(--card);border:1px solid var(--line);border-radius:16px;box-shadow:0 12px 32px rgba(0,0,0,.12);padding:8px;display:grid;min-width:180px;z-index:50}
.more .mm a{padding:10px 12px;border-radius:10px;color:var(--ink)}.more .mm a.pro-l{margin-top:4px;text-align:center}
.sec,.pc{background:var(--card);border:0!important;border-radius:20px;padding:20px 20px 16px}
.sec h2{font-size:18px;font-weight:700}
.figs{border-top:0;gap:10px}.fig{background:var(--card);border-radius:16px;padding:14px 14px 12px;border-bottom:0}
.fig .num{color:var(--ink);font-weight:800}.fig[aria-pressed=true]{box-shadow:inset 0 0 0 2px var(--acc)}
.chip{border-radius:12px;border:0;background:var(--soft);font-weight:600}.chip[aria-pressed=true]{background:var(--accs);color:var(--acc)}
input,select{border-radius:12px!important}
.pb2{border-radius:14px}.pb3{border-radius:14px;border-width:1px}
.tg,.pb,.flag{border-radius:6px}
.tg{background:color-mix(in srgb,var(--red) 12%,transparent);color:var(--red);border-color:transparent}
.tg.b{background:color-mix(in srgb,var(--red) 8%,transparent);border-color:transparent}
.pb.p1,.pb.p2{background:color-mix(in srgb,var(--red) 10%,transparent);border-color:transparent}.pb.p4,.pb.p5{background:color-mix(in srgb,var(--pos) 10%,transparent);border-color:transparent}
.flag{border:0;background:var(--soft)}.flag.r{background:color-mix(in srgb,var(--red) 10%,transparent)}.flag.g{background:color-mix(in srgb,var(--pos) 10%,transparent)}
.dzc{border:0;background:color-mix(in srgb,var(--red) 10%,transparent);border-radius:6px;padding:1px 6px}
footer.band{background:var(--card);margin-top:40px}
.card{background:var(--card);border-top:0;border-radius:20px;padding:20px;margin-top:16px}
.card .chip{background:var(--soft)}
.sbox input,.ctl input,#cq{border:0!important;background:var(--card)!important;box-shadow:inset 0 0 0 1px var(--line);border-radius:14px!important;font-family:inherit!important}
.sbox input:focus,.ctl input:focus,#cq:focus{outline:0;box-shadow:inset 0 0 0 2px var(--acc)}
.sbox button{background:var(--acc);color:#fff;border-radius:14px;font-family:inherit}
.rec a{border:0;background:var(--card);border-radius:10px;font-family:inherit}
.dzb{border-top:1px solid var(--line)}
.det td{border-bottom:1px solid var(--line)}th{border-bottom:1px solid var(--line)}
.pc{border:0!important;box-shadow:0 8px 30px rgba(0,0,0,.06)}.pp{font-family:inherit;font-stretch:normal}
.pb2{background:var(--acc)}.pb3{border:0;background:var(--accs);color:var(--acc)}.pb3[aria-pressed=true]{background:var(--soft);color:var(--mut)}
.feat{border-top:0;background:var(--card);border-radius:20px;padding:6px 18px}.feat li:last-child{border-bottom:0}.feat b.n{color:var(--acc);font-family:inherit}
.tabbar,.sheet{display:none}
@media(max-width:820px){
 header.band nav.mn{display:none}
 .tabbar{display:grid;grid-template-columns:repeat(5,1fr);position:fixed;left:0;right:0;bottom:0;z-index:60;background:color-mix(in srgb,var(--card) 94%,transparent);backdrop-filter:blur(14px);-webkit-backdrop-filter:blur(14px);border-top:1px solid var(--line);padding:6px 4px calc(6px + env(safe-area-inset-bottom,0px))}
 .tabbar a,.tabbar button{display:flex;flex-direction:column;align-items:center;gap:2px;font:600 11px "Pretendard Variable",Pretendard,system-ui,sans-serif;color:var(--mut);text-decoration:none;background:none;border:0;padding:4px 0;cursor:pointer}
 .tabbar svg{width:24px;height:24px;fill:none;stroke:currentColor;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round}
 .tabbar a[aria-current=page],.tabbar button[aria-expanded=true]{color:var(--ink)}
 body{padding-bottom:calc(72px + env(safe-area-inset-bottom,0px))}
 .sheet{display:block;position:fixed;inset:0;z-index:55;background:rgba(0,0,0,.35)}.sheet[hidden]{display:none}
 .sh-in{position:absolute;left:0;right:0;bottom:0;background:var(--card);border-radius:22px 22px 0 0;padding:18px 16px calc(84px + env(safe-area-inset-bottom,0px));display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}
 .sh-t{grid-column:1/-1;font-size:17px;margin:0 4px 6px}
 .sh-in a{background:var(--soft);border-radius:14px;padding:14px;color:var(--ink);text-decoration:none;font-weight:600}
 .sec,.pc{border-radius:18px;padding:16px}
}
</style></head><body>
<header class="band"><div class="wrap hd2"><a class="logo" href="#home" style="color:inherit;text-decoration:none">스톡<b>시</b></a>
<nav class="mn" id="nav"><a href="#home">홈</a><a href="#search">검색</a><a href="#news">공시</a><a href="#acc">매집 신호</a><a href="#my">내 종목</a><a href="#alert">알림</a>
<details class="more" id="more"><summary>더보기</summary><div class="mm"><a href="#list">전체 종목</a><a href="#cal">일정</a><a href="#score">신호 성적표</a><a href="#cmp">종목 비교</a><a href="#terms">용어 사전</a><a class="pro-l" href="#pro">스톡시 Pro</a></div></details></nav></div></header>
<nav class="tabbar" aria-label="아래 메뉴"><a href="#home"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 11l8-7 8 7v8a1 1 0 0 1-1 1h-4v-6h-6v6H5a1 1 0 0 1-1-1z"/></svg>홈</a><a href="#search"><svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="6.5"/><path d="M16 16l4.5 4.5"/></svg>검색</a><a href="#news"><svg viewBox="0 0 24 24" aria-hidden="true"><rect x="4" y="4" width="16" height="16" rx="3"/><path d="M8 9h8M8 13h8M8 17h5"/></svg>공시</a><a href="#my"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 20s-7-4.4-7-10a4 4 0 0 1 7-2.6A4 4 0 0 1 19 10c0 5.6-7 10-7 10z"/></svg>내 종목</a><button type="button" id="tmore" aria-expanded="false"><svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="6" cy="12" r="1.6"/><circle cx="12" cy="12" r="1.6"/><circle cx="18" cy="12" r="1.6"/></svg>더보기</button></nav>
<div class="sheet" id="sheet" hidden><div class="sh-in"><b class="sh-t">전체 메뉴</b><a href="#acc">매집 신호</a><a href="#alert">알림 설정</a><a href="#list">전체 종목</a><a href="#cal">일정</a><a href="#score">신호 성적표</a><a href="#cmp">종목 비교</a><a href="#terms">용어 사전</a><a class="pro-l" href="#pro">스톡시 Pro</a></div></div>
<main class="band"><div class="wrap">
<section data-v="home" hidden>
 <div class="hero">
  <div><div class="mut" id="upd"></div>
   <h1>나스닥 소형주, 공시부터 한국어로<a class="intro-t" href="#" onclick="document.documentElement.classList.remove('back');return false">소개 보기</a></h1>
   <p style="margin:6px 0 0"><button type="button" class="chip shr" data-share="스톡시 · 나스닥 소형주 공시를 한국어로">친구에게 공유하기</button> <span class="mut" id="shm" style="font-size:13px"></span></p>
   <p class="lead">스톡시는 시가총액 1억 달러 미만 나스닥 기업의 공시를 매일 읽고, 한국어 한 줄 요약과 호재·악재, 오늘 변동, 공매도, 워런트, 매집 신호를 한 화면에 정리해요.</p>
  </div>
  <ul class="feat">
   <li><b class="n">1</b><div><b>공시 한 줄 요약 · 30분마다</b><div class="mut">8-K·6-K 본문을 읽고 증자, 주식병합, 상장요건, 임상 같은 핵심을 한국어로 정리해요. 미국 평일엔 30분마다 새 공시를 확인해요.</div></div></li>
   <li><b class="n">2</b><div><b>위험 근거 한눈에</b><div class="mut">유상증자 위험, 공매도·Reg SHO·결제 불이행, 상장폐지 위험($1 미만 기간·최근 병합), 급등 후 급락 이력을 종목마다 보여줘요.</div></div></li>
   <li><b class="n">3</b><div><b>일정과 알림</b><div class="mut">실적 발표·주총·주식병합·FDA·임상 일정, 거래 정지, 매집 신호를 모으고 관심 종목이면 휴대폰으로 알려줘요. 아침엔 밤사이 브리핑도 와요.</div></div></li>
  </ul>
 </div>
 <div id="brief"></div>
 <div id="mystrip"></div>
 <div class="hl" id="hl"></div>
</section>
<section data-v="search" hidden>
 <h1>종목 검색</h1>
 <form class="sbox" id="ss"><input id="sq" list="tk" placeholder="티커나 회사 이름 (한글 가능)" aria-label="종목 검색" autocomplete="off"><button type="submit">검색</button></form>
 <datalist id="tk"></datalist>
 <div class="rec" id="rec"></div>
 <div id="card"></div>
</section>
<section data-v="list" hidden>
<div class="top">
 <div>
  <h1 id="h1"></h1>
  <div class="mut" id="sub"></div>
  <div class="figs" id="figs"></div>
 </div>
 <div class="sec"><h2 id="bh"></h2><div id="bars"></div>
  <div style="margin-top:8px" id="leg"></div></div>
</div>
<div class="ctl">
 <span id="mode" style="display:flex;gap:6px"></span>
 <input id="q" type="search" placeholder="티커나 회사 이름" aria-label="검색" autocomplete="off">
 <button class="chip" id="fn" aria-pressed="false">최근 공시 있는 기업만</button>
 <span class="mut" id="cnt"></span>
</div>
<div class="ctl flt" id="flt"></div>
<div class="scroll"><table><thead><tr id="thr"></tr></thead><tbody id="tb"></tbody></table></div>
<div class="pg" id="pg"></div>
<div id="howto"></div>
</section>
<section data-v="news" hidden><div class="sec"><h1 style="margin-bottom:10px">최근 공시 요약</h1>
 <div class="ctl" style="margin:4px 0 6px" id="ff"></div>
 <ul class="fl feed" id="feed"></ul></div></section>
<section data-v="cal" hidden>
 <h1>일정</h1>
 <p class="lead">앞으로 다가오는 실적 발표 예정일, 정기보고서(10-Q·10-K·20-F) 마감일, 주주총회와 안건, 주식병합 시행일, FDA 심사 결과 예정일(PDUFA), 임상 결과 발표 예정, ClinicalTrials.gov의 임상 결과 수집 종료 예정일을 모았어요. 공시 문장에서 자동으로 뽑거나 계산한 것이라 틀릴 수 있으니 원문을 확인하세요.</p>
 <div class="ctl" id="calf" style="margin:0 0 6px"></div>
 <div id="calv"></div>
</section>
<section data-v="score" hidden>
 <h1>신호 성적표</h1>
 <p class="lead">스톡시 신호가 뜬 날의 주가를 적어 두고, 1일·1주·1달 뒤 주가와 비교해 매일 기록해요. 지난 결과일 뿐 앞으로도 같다는 뜻은 아니에요.</p>
 <div id="scv"></div>
</section>
<section data-v="my" hidden>
 <h1>내 종목</h1>
 <p class="lead">종목 카드의 <b>♡ 내 종목</b> 버튼으로 담은 종목이에요. 이 기기의 브라우저에만 저장돼요. 알림은 따로 <b>관심 종목 알림</b>(최대 5개)으로 켜요.</p>
 <div id="myv"></div>
</section>
<section data-v="cmp" hidden>
 <h1>종목 비교</h1>
 <p class="lead">티커를 2~3개 넣으면 현금, 유상증자 위험, 공매도, 상폐 위험, 내부자 거래, 최근 공시를 나란히 보여줘요.</p>
 <div class="ctl" style="margin:0 0 12px"><input id="cq" list="tk" placeholder="예: PAVS, BLNK, STAK" style="flex:1;min-width:0;font:16px 'Noto Sans KR',sans-serif;padding:10px 12px;border:2px solid var(--ink);background:var(--bg);color:var(--ink)"><button class="chip" id="cgo">비교</button></div>
 <div id="cmpv"></div>
</section>
<section data-v="terms" hidden>
 <h1>용어 사전</h1>
 <p class="lead">스톡시에 나오는 말을 쉽게 풀었어요.</p>
 <dl class="terms" id="termv"></dl>
</section>
<section data-v="acc" hidden>
 <h1>매집 신호 <span class="mut" style="font-size:16px">베타</span></h1>
 <p class="lead">미국 장중 30분마다, 오늘 많이 움직인 200개 종목에서 <b>가격은 거의 그대로인데 1분 거래량만 평소의 8배 넘게 터진 분</b>이 30분 안에 3번 이상 반복된 종목이에요(나스닥이 체결 목록을 다시 주면 같은 수량 반복 체결 기준으로 돌아가요). 칸은 한국 시간 30분 단위이고, 초록이 진할수록 신호가 강해요. 누가 샀는지는 알 수 없고 매수 권유가 아니에요.</p>
 <ul class="wl" id="accl"></ul>
</section>
<section data-v="alert" hidden>
 <h1>알림</h1>
 <p class="lead">사이트를 닫아도 휴대폰과 컴퓨터로 알림이 와요. 관심 종목은 종목 검색 카드의 <b>관심 종목 알림</b> 버튼으로 넣을 수 있어요.</p>
 <div id="alv"></div>
</section>
<section data-v="pro" hidden><div class="pro sec" style="margin-top:0"><div class="pg2">
 <div><h2>스톡시 Pro</h2><p class="mut" style="margin:0 0 10px">무료 화면은 그대로 쓸 수 있어요. Pro는 놓치기 쉬운 공시를 먼저 알려주는 기능이에요.</p>
 <ul class="pl"><li><b>호재·악재 강도 7단계</b> (강한 악재 ~ 강한 호재)와 강도 근거</li><li>강한 것만 골라 보기 필터</li><li>관심 종목 알림 5개 → 30개, 알림에도 강도 표시</li><li>유상증자 위험 근거 변화 알림 (현금·선반 등록·증자 서류가 새로 생기면)</li><li>미국 장중 더 자주 갱신</li><li>종목별 공매도 잔고·호재·악재 이력 그래프</li></ul></div>
 <div class="pc"><div class="pp" id="pp"></div><div class="mut" style="margin-bottom:4px">예정 가격 · 언제든 해지 가능하게 만들 예정이에요</div>
 <div class="mut" style="margin-bottom:12px" id="pyr"></div><div id="pbtn"></div>
 <button class="pb3" id="pnot" type="button">Pro 나오면 알림 받기</button><div class="mut" id="pmsg" style="font-size:13px;margin-top:6px"></div>
 <p class="mut" style="margin:12px 0 0;font-size:13px">Pro도 투자 권유나 종목 추천이 아니에요. 공시 정보를 더 빨리 정리해 알려주는 서비스예요.</p></div>
</div>
<h2 style="margin-top:28px">무료와 Pro 비교</h2><div class="tw"><table class="pt"><tr><th></th><th>무료</th><th>Pro</th></tr>
<tr><td>공시 한국어 요약</td><td>✓</td><td>✓</td></tr>
<tr><td>호재·악재 표시</td><td>호재·악재·중립</td><td><b>7단계 강도 + 근거</b></td></tr>
<tr><td>관심 종목 알림</td><td>5개</td><td><b>30개</b></td></tr>
<tr><td>유상증자 위험</td><td>높음 표시</td><td><b>근거가 새로 생기면 알림</b></td></tr>
<tr><td>매집 신호·급등 후 급락 이력</td><td>✓</td><td>✓</td></tr>
<tr><td>장중 갱신</td><td>약 20분마다</td><td><b>더 자주</b></td></tr>
<tr><td>공매도 잔고·호재·악재 이력 그래프</td><td>–</td><td>✓</td></tr>
<tr><td>광고</td><td>있을 수 있어요</td><td><b>없음</b></td></tr></table></div>
</div></section>
<div class="sec" style="margin-top:32px" id="how"><h2>숫자 읽는 법</h2>
<p class="mut" style="margin:0 0 6px"><b>매집 신호 (베타)</b>는 미국 장중 30분마다, 오늘 많이 움직인 상위 200개 종목의 지난 30분 체결(nasdaq.com, 나스닥 거래소 체결만)을 확인해요. 1만 주 이상이면서 천 주 단위로 딱 떨어지는 큰 체결이 3번 이상이고 3분의 2 이상이 직전 체결가보다 같거나 높은 가격이면 "매집 신호", 6번 이상이거나 같은 크기가 3번 이상 반복되면 "강한 매집 신호"예요. 또 1만 주 이상 체결이 단위와 상관없이 똑같은 수량으로 2번 반복되면 "매집 신호", 3번 이상이면 "강한 매집 신호"로 봐요(예: 13,245주가 두 번). <b>지금은 나스닥이 체결 목록을 주지 않아서</b>, 대신 1분봉으로 봐요: 가격은 1% 안쪽으로만 움직였는데 1분 거래량이 그날 보통의 8배·1만 주 이상 터진 분이 30분 안에 3번 이상(그중 3분의 2 이상이 오르거나 같은 가격으로 끝남)이면 "매집 신호", 5번 이상이면 "강한 매집 신호"예요. 종목 카드에서 오늘의 30분 칸별 기록을 볼 수 있어요. 누가 샀는지는 알 수 없고, 다른 거래소·장외 체결은 빠져 있으며, GitHub 자동 실행이 몇 분~수십 분 늦게 돌 수 있어요.</p>
<p class="mut" style="margin:0 0 6px"><b>유상증자 위험 높음</b>은 소형주에서 가장 흔한 주가 하락 원인인 유상증자(새 주식 발행) 쪽 근거가 여럿 겹친 종목에만 붙어요. 현금이 지금 쓰는 속도로 몇 개월치 남았는지와 보유 현금이 시총에 비해 얼마나 적은지, 선반 등록(S-3·F-3, 3년 안)이나 새 증자 등록(S-1·F-1, 6개월 안)이 있는지, 최근 6개월에 실제로 주식을 판 설명서(424B5)가 있는지와 최근 1년에 회사가 직접 주식을 판 횟수, 워런트가 많고 주가가 행사가보다 높은지, 최근 공시에 증자가 있는지를 함께 봐요. 주가 급등(오늘 +30% 이상 또는 최근 20거래일 +50% 이상)은 따로 "급등 중"으로 보여줘요. 관심 종목이 장중 +30% 넘게 오르는데 유상증자 위험 높음이면 알림을 보내요. 증자 예고가 아니라 공개 자료에 있는 근거를 모은 것이에요.</p>
<p class="mut" style="margin:0 0 6px"><b>공시 신호</b>는 8-K·6-K 본문과 보도자료에서 "주식병합", "증자", "상장요건 미달·회복", "FDA 승인", "수주" 같은 표현을 찾아 만든 자동 요약이에요. <b>호재·악재</b>는 내용의 종류에 규모를 더해 정해요. 무료 화면은 호재·악재·중립으로, Pro는 7단계 강도와 근거로 보여줘요. 조달 금액이 시총의 몇 %인지, 주식 수가 얼마나 늘 수 있는지, 계약·자사주 매입 금액이 시총의 몇 %인지를 따지고, 공시마다 강도 근거를 적어 둬요. 호재·악재는 그런 내용이 보통 기존 주주에게 어떤 의미인지를 뜻하고, 주가 방향 예측이 아니에요. 보도자료 끝의 면책 문구는 읽지 않지만, 문장을 잘못 읽을 수 있으니 원문을 꼭 확인하세요.</p>
<p class="mut" style="margin:0 0 6px"><b>오늘 변동</b>은 미국 장중에 갱신되면 그 시각 가격의 등락률이고, 장 마감 뒤나 주말에는 마지막 거래일 본장 종가 기준 등락률이에요. 일중 변동폭은 그날 최고가와 최저가 차이를 전날 종가로 나눈 값이에요. 장중 가격은 몇 분 늦을 수 있어요.</p>
<p class="mut" style="margin:0 0 6px"><b>PER·PBR·PSR·ROE</b>는 SEC 재무 데이터(XBRL)의 최근 연간 순이익·매출과 최근 분기말 자본을 오늘 시가총액과 나눠 계산해요. PER = 시총 ÷ 순이익(적자면 "적자"), PBR = 시총 ÷ 자본(자본이 마이너스면 "자본잠식"), PSR = 시총 ÷ 매출, ROE = 순이익 ÷ 자본이에요. 해외 기업은 대략 환율로 달러 환산했고, 회사가 데이터로 신고하지 않았으면 비어 있어요. 회사 마크는 SEC에 등록된 홈페이지의 아이콘이고, 없으면 티커 글자로 대신해요.</p>
<p class="mut" style="margin:0 0 6px"><b>시총</b>은 나스닥 사이트의 그날 값이에요. 없으면 기업이 신고한 유통시총(public float)으로 대신하고 날짜를 적어요. <b>현금</b>은 가장 최근 재무제표의 현금 및 현금성자산이에요.</p>
<p class="mut" style="margin:0 0 6px"><b>워런트</b>는 재무 데이터(XBRL)로 신고한 미행사 워런트 합계를 발행주식 수로 나눈 값이에요. 그 뒤 증자 공시에서 새 워런트를 찾으면 "최근 공시"로 따로 적어요. 종류별로만 신고한 기업은 빠지거나 적게 나올 수 있어요.</p>
<p class="mut" style="margin:0 0 6px"><b>공매도 잔고</b>는 FINRA가 한 달에 두 번 공개하는 공식 숫자로, 기준일로부터 1~2주 늦게 나와요. <b>거래 비율</b>은 최근 거래일 동안 FINRA에 보고된 거래량 중 공매도 비중이고 잔고와는 다른 숫자예요.</p>
<p class="mut" style="margin:0"><b>몰림 신호</b>는 예측이나 확률이 아니에요. 잔고 비율, 잔고 증가, 다 갚는 데 걸리는 일수, 공매도 거래 비율과 그 상승, 최근 증자 공시를 근거마다 점수로 더해 5점 이상은 높음, 3~4점은 보통, 1~2점은 낮음으로 표시해요.</p>
</div>
</div></main>
<footer class="band"><div class="wrap">
<p>스톡시는 공개된 공시와 데이터를 자동으로 정리해 보여주며 특정 종목의 매수·매도를 권유하지 않습니다. 호재·악재 표시와 빨간 강조는 정해진 규칙에 따른 표시일 뿐 투자 판단 기준이 아닙니다. 투자 판단과 그 결과의 책임은 투자자 본인에게 있으며, 원금 손실이 발생할 수 있습니다.</p>
<p><a href="#terms" style="color:inherit">용어 사전</a> · <a href="#pro" style="color:inherit">스톡시 Pro</a> · <a href="s/" style="color:inherit">전체 종목 공시 요약 목록</a> · <a href="r/" style="color:inherit">주간 리포트</a> · 단축키: <b>/</b> 누르면 종목 검색</p>
<p>출처: 미국 증권거래위원회(SEC) EDGAR, FINRA(공매도 잔고·일별 공매도 거래량), Nasdaq(상장 목록·시가총액·주가). 데이터는 지연되거나 누락·오류가 있을 수 있으니 원문을 확인하세요.</p></div></footer>
<script>
try{if(localStorage.getItem('seen'))document.documentElement.classList.add('back');localStorage.setItem('seen','1')}catch(e){}
document.addEventListener('click',async e=>{const b=e.target.closest('[data-share]');if(!b)return;const url=location.href.split('#')[0];
 try{window.goatcounter&&goatcounter.count&&goatcounter.count({path:'share',title:'공유',event:true})}catch(x){}
 try{if(navigator.share){await navigator.share({title:b.dataset.share,url});return}}catch(x){return}
 try{await navigator.clipboard.writeText(url);const m=document.getElementById('shm');if(m)m.textContent='링크를 복사했어요. 카톡에 붙여 넣어 보내세요.'}catch(x){}});
(()=>{const t=document.getElementById('tmore'),sh=document.getElementById('sheet');if(!t||!sh)return;
 t.onclick=()=>{const o=sh.hidden;sh.hidden=!o;t.setAttribute('aria-expanded',o)};
 sh.onclick=e=>{if(e.target===sh||e.target.tagName==='A'){sh.hidden=true;t.setAttribute('aria-expanded','false')}};
 const m=document.getElementById('more');document.addEventListener('click',e=>{if(m&&m.open&&!m.contains(e.target))m.open=false});
 m&&m.addEventListener('click',e=>{if(e.target.tagName==='A')m.open=false})})();
{
const D=__DATA__,T=D.th;
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const $=id=>document.getElementById(id);
const usd=v=>v==null?'–':v>=1e9?`$${(v/1e9).toFixed(1)}B`:v>=1e6?`$${(v/1e6).toFixed(v<1e7?1:0)}M`:`$${Math.round(v/1e3)}K`;
const px=v=>v==null?'–':`$${v<1?v.toFixed(3):v.toFixed(2)}`;
const nf=v=>v>=1e8?`${(v/1e8).toFixed(v>=1e9?0:1)}억`:v>=1e4?`${Math.round(v/1e4).toLocaleString()}만`:Math.round(v).toLocaleString();
const kt=hm=>{const[h,m]=String(hm||'').split(':');if(m==null)return esc(hm);return `${String((+h+(D.etk??14))%24).padStart(2,'0')}:${m.slice(0,2)}`};
const fd=d=>d&&d.length===8?`${d.slice(0,4)}.${d.slice(4,6)}.${d.slice(6)}`:esc(d||'');
const ym=d=>esc((d||'').slice(0,7));
const md=d=>{const s=String(d||'').replace(/[-\/]/g,'');return s.length===8?(s.startsWith('20')?`${+s.slice(4,6)}.${+s.slice(6)}`:`${+s.slice(0,2)}.${+s.slice(2,4)}`):esc(d||'')};
const tg=(l,w)=>w?`<span class="tg${l>=3?'':l===2?' b':l===1?' n':' ok'}">${esc(w)}</span>`:'';
const SE={neg:'부정',pos:'긍정',mix:'혼재',neu:'중립'};
const se=s=>s?`<span class="se ${s}">${SE[s]}</span>`:'';
const PL=['강한 악재','악재','약한 악재','중립','약한 호재','호재','강한 호재'];
const PRO=false; // Pro 결제·로그인이 생기면 결제한 사람만 true가 돼요. 무료는 호재·악재·중립만 보여요
const pb=(p,mix)=>p==null?'':mix&&p===0?'<span class="pb mx">혼재</span>':PRO?`<span class="pb p${p+3}">${PL[p+3]}</span>`:p<0?'<span class="pb p1">악재</span>':p>0?'<span class="pb p5">호재</span>':'<span class="pb p3">중립</span>';
const lockP='<a class="pb lk" href="#pro">강도 7단계는 Pro</a>';
const SL=['','낮음','보통','높음'];
const DL=['낮음','보통','높음','매우 높음'];
const spk=f=>f.tchg!=null&&f.tchg>=30?`오늘 ${f.tchg>=0?'+':''}${f.tchg.toFixed(0)}%`:f.chg!=null&&f.chg>=50?`최근 ${f.vd||20}거래일 +${f.chg.toFixed(0)}%`:'';
const AL=['','관찰','매집 신호','강한 매집 신호'];
const ac=f=>f.al>=2?`<span class="ac a${f.al}">${D.open?'최근':'마지막'} 30분 ${AL[f.al]}</span>`:f.alday?`<span class="ac">오늘 신호 ${f.alday}칸</span>`:'';
const wl=w=>{const[h,m]=w.split(':');return `${kt(w)}~${kt(m==='30'?String(+h+1).padStart(2,'0')+':00':h+':30')}`};
const F=D.firms,byCik={};D.items.forEach(i=>(byCik[i.cik]=byCik[i.cik]||[]).push(i));
const hot={short:f=>f.pl===3,vol:f=>f.tabs!=null&&f.tabs>=T.vol,neg:f=>f.worst!=null&&f.worst<=-2,st:f=>!!f.s,opb:f=>f.op&&f.tpx&&f.tpx<f.op};
const FIG=[['short','공매도 몰림 신호 높음'],['neg','주요 악재 공시 기업'],['vol',`오늘 ±${T.vol}% 이상 움직인 기업`],['st','나스닥 지정 기업'],['opb','최근 공모가보다 아래']];
let q='',fig='',onlyN=false,sk='cap',sd=1,page=0,open=null,ff='';const PER=50;
function head(){
 $('upd').textContent=`갱신 ${D.updated} (한국 시간)`;
 $('h1').textContent=`나스닥 소형주 ${F.length.toLocaleString()}곳`;
 $('sub').textContent=`시총 ${usd(D.max)} 미만 · 주가 ${D.open?'미국 장중':'본장 종가'} 기준 · 공시 최근 ${D.days}일 ${D.items.length.toLocaleString()}건 · 공매도 잔고 ${D.si_date?md(D.si_date)+' 파일':'없음'} · 거래 비율 ${D.short_days.length}거래일 평균`;
 $('figs').innerHTML=FIG.map(([k,l])=>`<button class="fig" data-f="${k}" aria-pressed="${fig===k}"><div class="num">${F.filter(hot[k]).length}</div><span>${l}</span></button>`).join('');
 const c={};D.items.forEach(i=>{if((i.s==='neg'||i.s==='pos')&&i.w){const x=c[i.w]=c[i.w]||{n:0,g:0};x.n++;if(i.s==='pos')x.g++}});
 const e=Object.entries(c).sort((a,b)=>b[1].n-a[1].n).slice(0,8),mx=e.length?e[0][1].n:1;
 $('bh').textContent=`최근 ${D.days}일 공시에서 많이 나온 내용`;
 $('leg').innerHTML=PRO?[-3,-2,-1,0,1,2,3].map(p=>pb(p)).join(''):[-1,0,1].map(p=>pb(p)).join('')+lockP;
 $('bars').innerHTML=e.length?e.map(([k,v])=>`<div class="row"><span>${esc(k)}</span><div class="bar"><i class="${v.g*2>v.n?'p':''}" style="width:${v.n/mx*100}%"></i></div><span class="n">${v.n}</span></div>`).join(''):'<div class="mut">해당 공시가 없어요.</div>';
}
const FL={px:'',cap:'',chg:'',vol:'',ind:'',xd:false,xs:false,xb:false,ib:false,rh:false};
const RNG={px:{'':[null,null],a:[0,1],b:[1,5],c:[5,null]},cap:{'':[null,null],a:[0,1e7],b:[1e7,5e7],c:[5e7,null]}};
const inR=(v,[lo,hi])=>lo==null&&hi==null||(v!=null&&(lo==null||v>=lo)&&(hi==null||v<hi));
const passF=f=>inR(f.tpx,RNG.px[FL.px])&&inR(f.cap,RNG.cap[FL.cap])
 &&(!FL.chg||(f.tchg!=null&&(FL.chg==='up'?f.tchg>=10:FL.chg==='dn'?f.tchg<=-10:f.tchg>=30)))
 &&(!FL.vol||(FL.vol==='m'?f.tv>=1e6:FL.vol==='x'?f.rv>=2:f.tvl>=1e6))
 &&(!FL.ind||f.ind===FL.ind)&&!(FL.xd&&f.dl>=2)&&!(FL.xs&&shorty(f))&&!(FL.xb&&bad(f))&&!(FL.ib&&!(f.itr&&f.itr.b))&&!(FL.rh&&!(f.sho||haltOf(f.k).length));
const IND=Object.entries(F.reduce((m,f)=>{if(f.ind)m[f.ind]=(m[f.ind]||0)+1;return m},{})).sort((a,b)=>b[1]-a[1]);
function fltUI(){const sel=(k,l,o)=>`<select data-k="${k}" aria-label="${l}">${o.map(([v,t])=>`<option value="${v}"${FL[k]===v?' selected':''}>${t}</option>`).join('')}</select>`;
 $('flt').innerHTML=sel('px','주가',[['','주가 전체'],['a','$1 미만'],['b','$1~5'],['c','$5 이상']])
  +sel('cap','시총',[['','시총 전체'],['a','$1천만 미만'],['b','$1천만~5천만'],['c','$5천만 이상']])
  +sel('chg','오늘 변동',[['','오늘 변동 전체'],['up','+10% 이상'],['big','+30% 이상'],['dn','-10% 이하']])
  +sel('vol','거래량',[['','거래량 전체'],['m','100만 주 이상'],['x','평소의 2배 이상'],['d','거래대금 $100만 이상']])
  +sel('ind','업종',[['','업종 전체'],...IND.map(([k,n])=>[k,`${k} (${n})`])])
  +[['xd','유상증자 위험 빼기'],['xs','공매도 많음 빼기'],['xb','최근 악재 빼기'],['ib','내부자 매수만'],['rh','거래 정지·Reg SHO만']].map(([k,l])=>`<button class="chip" data-x="${k}" aria-pressed="${FL[k]}">${l}</button>`).join('')
  +'<button class="chip" id="csv">CSV 받기</button>';
 $('flt').querySelectorAll('select').forEach(x=>x.value=FL[x.dataset.k]);}
function rows(){const s=q.trim().toLowerCase();
 let r=F.filter(f=>(!s||f.k.toLowerCase().includes(s)||f.n.toLowerCase().includes(s)||(f.ko&&f.ko.includes(q.trim())))&&(!fig||hot[fig](f))&&(!onlyN||f.nf)&&passF(f));
 return r.sort((a,b)=>{const x=a[sk],y=b[sk];if(x==null&&y==null)return 0;if(x==null)return 1;if(y==null)return -1;return(typeof x==='string'?x.localeCompare(y):x-y)*sd});
}
const hue=k=>{let h=0;for(const c of k)h=(h*31+c.charCodeAt(0))%360;return h};
const logo=f=>`<span class="lg" style="--h:${hue(f.k)}">${esc(f.k[0])}${f.web?`<img src="https://www.google.com/s2/favicons?domain=${encodeURIComponent(f.web)}&sz=64" alt="" loading="lazy" onload="if(this.naturalWidth>16)this.classList.add('ok');else this.remove()" onerror="this.remove()">`:''}</span>`;
const x2=(v,suf)=>v==null?null:`${v>=100?Math.round(v):v>=10?v.toFixed(1):v.toFixed(2)}${suf||''}`;
const C={
 k:f=>`<td><div class="nm">${logo(f)}<div><span class="tk">${esc(f.k)}</span>${f.ko?` <b class="ko">${esc(f.ko)}</b>`:''}<small>${esc(f.n)}</small>${f.ind?`<small>${esc(f.ind)}</small>`:''}${f.s?`<span class="st">나스닥 지정: ${esc(f.s)}</span>`:''}</div></div></td>`,
 tpx:f=>`<td data-l="주가"><span class="v">${px(f.tpx)}</span><small>${esc(f.tlab||'')}</small></td>`,
 tchg:f=>`<td data-l="오늘 변동">${f.tchg!=null?`<span class="v ${f.tchg>=0?'up':'dn'}">${f.tchg>=0?'+':''}${f.tchg.toFixed(1)}%</span>${f.drng!=null&&!D.open?`<small>일중 변동폭 ${f.drng.toFixed(0)}%</small>`:''}`:'<span class="v">–</span>'}${ac(f)}</td>`,
 cap:f=>`<td data-l="시총"><span class="v">${usd(f.cap)}</span><small>${f.src==='cap'?'오늘':'유통시총 '+ym(f.cd)}</small></td>`,
 per:f=>`<td data-l="PER"><span class="v">${x2(f.per,'배')||(f.perx?`<span class="mut2">${f.perx}</span>`:'–')}</span><small>${f.nid?'순이익 '+ym(f.nid):''}</small></td>`,
 pbr:f=>`<td data-l="PBR"><span class="v">${x2(f.pbr,'배')||(f.pbrx?`<span class="mut2 dn">${f.pbrx}</span>`:'–')}</span><small>${f.eqd?'자본 '+ym(f.eqd):''}</small></td>`,
 psr:f=>`<td data-l="PSR"><span class="v">${x2(f.psr,'배')||'–'}</span><small>${f.revd?'매출 '+ym(f.revd):''}</small></td>`,
 roe:f=>`<td data-l="ROE"><span class="v ${f.roe!=null?(f.roe>=0?'up':'dn'):''}">${f.roe!=null?(f.roe>0?'+':'')+(Math.abs(f.roe)>=100?Math.round(f.roe):f.roe.toFixed(1))+'%':'–'}</span></td>`,
 cashp:f=>`<td data-l="현금"><span class="v">${usd(f.cash)}</span><small>${f.cashp!=null?`시총의 ${Math.round(f.cashp)}% · `:''}${f.cashd?ym(f.cashd):'데이터 없음'}${f.fx?` · ${esc(f.fx)} 환산`:''}</small></td>`,
 warp:f=>`<td data-l="워런트">${f.warp!=null?`<span class="v${f.warp>=T.war?' hot':''}">${Math.round(f.warp)}%</span><small>${nf(f.war)}주${f.wpx?` · 행사가 $${(+f.wpx).toFixed(2)}`:''} · ${ym(f.ward)}</small>`:'<span class="v">–</span><small>신고 데이터 없음</small>'}${f.nw?`<small class="dn">+ 최근 공시 ${nf(f.nw)}주 (${md(f.nwd)})</small>`:''}</td>`,
 sipct:f=>`<td data-l="공매도">${f.sipct!=null?`<span class="v${f.sipct>=T.si?' hot':''}">${f.sipct.toFixed(1)}%</span><small>잔고 · ${md(f.sid)} 기준${f.sich!=null?` · ${f.sich>=0?'+':''}${Math.round(f.sich)}%`:''}</small>`:f.si!=null?`<span class="v">${nf(f.si)}주</span><small>잔고 · ${md(f.sid)} 기준</small>`:'<span class="v">–</span><small>잔고 데이터 없음</small>'}${f.sr!=null?`<small>거래 비율 ${Math.round(f.sr)}%${f.srp!=null?` (전 ${Math.round(f.srp)}%)`:''}</small>`:''}</td>`,
 ps:f=>`<td data-l="몰림 신호">${f.pl?`<span class="sig s${f.pl}">${SL[f.pl]}</span><small>${esc(f.pr[0])}${f.pr.length>1?` 외 ${f.pr.length-1}개`:''}</small>`:'<small>해당 없음</small>'}</td>`,
 dlst:f=>`<td data-l="상폐·급락">${delistHi(f)?'<span class="v dz l3">상폐 위험</span>':f.b1>=30?`<span class="v">$1↓ ${f.b1}일</span>`:'<span class="v">–</span>'}<small>${[f.b1>=30&&delistHi(f)?`$1 미만 ${f.b1}일`:'',f.pdn?`급락 이력 ${f.pdn}번`:'',recentRS(f).length?`병합 ${recentRS(f).length}번`:''].filter(Boolean).join(' · ')}</small></td>`,
 tv:f=>`<td data-l="거래량"><span class="v">${f.tv?nf(f.tv)+'주':'–'}</span><small>${f.tvl?usd(f.tvl):''}${f.rv?' · 평소 '+f.rv+'배':''}</small></td>`,
 dz:f=>`<td data-l="유상증자 위험">${f.dl>=2?`<span class="v dz l3">높음</span><small>${esc((f.dr||[])[0]||'')}</small>`:'<span class="v">–</span>'}</td>`,
 sg:f=>`<td data-l="호재·악재" class="sum">${f.nf?`${f.worst<0?pb(f.worst):''}${f.best>0?pb(f.best):''}${!(f.worst<0)&&!(f.best>0)?`<small>공시 ${f.nf}건</small>`:`<small>악재 ${f.neg||0} · 호재 ${f.pos||0} · 공시 ${f.nf}건</small>`}${f.ls?`<small>${esc(f.ls.length>80?f.ls.slice(0,80)+'…':f.ls)}</small>`:''}`:'<small>최근 공시 없음</small>'}</td>`,
};
const HD={k:'종목',tpx:'주가',tchg:'오늘 변동',tv:'거래량',cap:'시총',per:'PER',pbr:'PBR',psr:'PSR',roe:'ROE',cashp:'현금 (시총 대비)',warp:'워런트',sipct:'공매도',ps:'몰림 신호',dz:'유상증자 위험',dlst:'상폐·급락',sg:'호재·악재'};
const MODES={v:['가치 지표',['k','tpx','tchg','tv','cap','per','pbr','psr','roe']],r:['위험 지표',['k','tchg','dz','dlst','cashp','warp','sipct','ps','sg']]};
let mode='v';
const cols=()=>MODES[mode][1];
function cell(f){return cols().map(k=>C[k](f)).join('')}
function item(i,co){return `<li>${co?`<span class="mut">${fd(i.d)}</span><b class="f">${esc(i.k)}</b><div>`:`<div>${fd(i.d)} · `}${pb(i.p,i.s==='mix')}${tg(i.l,i.w)}<a href="${esc(i.u)}" target="_blank" rel="noopener">${esc(i.t)}</a>${i.sm?`<div class="sm">${esc(i.sm)}</div>`:''}${PRO&&i.pw&&i.pw.length?`<div class="ez">강도 근거: ${esc(i.pw.join(' · '))}</div>`:''}${i.e&&!i.sm?`<div class="ez">${esc(i.e)}</div>`:''}${co?`<div class="ez">${esc(i.c)}</div>`:''}</div></li>`}
function detail(f){
 const fl=(byCik[f.cik]||[]).map(i=>item(i,false)).join('');
 const sig=f.pl?`<div class="why"><b>공매도 몰림 신호 ${SL[f.pl]} · ${f.ps}점</b><ul>${f.pr.map(x=>`<li>${esc(x)}</li>`).join('')}</ul></div>`:'';
 return `<tr class="det"><td colspan="${cols().length}">${sig}<div class="dg">
 <div><b>가격</b>${f.tpx!=null?`${px(f.tpx)} · ${esc(f.tlab)}`:'데이터 없음'}</div>
 <div><b>공매도 잔고</b>${f.si!=null?`${nf(f.si)}주${f.sip!=null?` (직전 ${nf(f.sip)}주)`:''} · ${md(f.sid)} 기준`:'데이터 없음'}</div>
 <div><b>다 갚는 데 걸리는 일수</b>${f.dtc!=null?f.dtc.toFixed(1)+'일':'데이터 없음'}</div>
 <div><b>발행주식 수</b>${f.sh?nf(f.sh)+'주 · '+ym(f.shd):'데이터 없음'}</div>
 <div><b>원문</b><a href="https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK=${esc(f.cik)}" target="_blank" rel="noopener">SEC 공시 전체 보기</a></div>
 </div>${fl?`<ul class="fl">${fl}</ul>`:`<p class="mut" style="margin:0">최근 ${D.days}일 동안 공시가 없어요.</p>`}</td></tr>`;
}
function table(){
 $('mode').innerHTML=Object.entries(MODES).map(([k,[l]])=>`<button class="chip" data-m="${k}" aria-pressed="${mode===k}">${l}</button>`).join('');
 $('thr').innerHTML=cols().map(k=>`<th data-s="${k}">${HD[k]}</th>`).join('');
 const r=rows(),pages=Math.max(1,Math.ceil(r.length/PER));page=Math.min(page,pages-1);
 $('cnt').textContent=`${r.length.toLocaleString()}곳`;
 $('tb').innerHTML=r.length?r.slice(page*PER,page*PER+PER).map(f=>`<tr class="r${open===f.cik?' open':''}" data-c="${esc(f.cik)}" tabindex="0">${cell(f)}</tr>${open===f.cik?detail(f):''}`).join(''):`<tr><td colspan="${cols().length}" class="mut">조건에 맞는 기업이 없어요.${q?' 시총이 기준을 넘었거나 나스닥 목록에 없을 수 있어요.':''}</td></tr>`;
 $('pg').innerHTML=pages>1?`<button class="chip" data-p="-1" ${page?'':'disabled'}>이전</button><span class="mut">${page+1} / ${pages}</span><button class="chip" data-p="1" ${page<pages-1?'':'disabled'}>다음</button>`:'';
 document.querySelectorAll('th').forEach(th=>th.dataset.s===sk?th.setAttribute('aria-sort',sd>0?'ascending':'descending'):th.removeAttribute('aria-sort'));
}
const FC={dil:['유상증자·희석',['증자','전환증권','발행 가능 주식','미등록 주식','선반 등록','사모','주주 매도','증권 설명서','신주 발행']],
 lst:['상장 유지·상폐',['상장','나스닥','SEC 등록','SEC 보고','보고서 지연','파산']],rs:['주식병합',['주식병합']],bio:['임상·FDA',['임상','FDA','IND']],
 deal:['계약·제휴',['수주','제휴','인수합병','계약']],mtg:['주주총회',['주총','안건']],fin:['재무 위험',['계속기업','채무','재무제표','자산 손상']]};
let fc='',fmine=false;
const inFC=i=>{if(!fc)return true;const L=[...(i.lb||[]),i.w||''].join('|');return FC[fc][1].some(w=>L.includes(w))};
function feed(){
 $('ff').innerHTML=[['','전체'],['neg','악재'],['pos','호재'],...(PRO?[['strong','강한 것만']]:[]),['mix','혼재']].map(([k,l])=>`<button class="chip" data-s="${k}" aria-pressed="${ff===k}">${l}</button>`).join('')
  +(my.length?`<button class="chip" data-mine="1" aria-pressed="${fmine}">내 종목만</button>`:'')+'<span style="width:100%;height:0"></span>'+Object.entries(FC).map(([k,[l]])=>`<button class="chip" data-c="${k}" aria-pressed="${fc===k}">${l}</button>`).join('');
 const r=D.items.filter(i=>i.sm&&i.s&&(!ff||(ff==='strong'?Math.abs(i.p)===3:i.s===ff))&&inFC(i)&&(!fmine||my.includes(i.k))).slice(0,80);
 $('feed').innerHTML=r.length?r.map(i=>item(i,true)).join(''):'<li class="mut">해당하는 공시가 없어요.</li>';
}
$('figs').addEventListener('click',e=>{const b=e.target.closest('[data-f]');if(b){fig=fig===b.dataset.f?'':b.dataset.f;page=0;head();table()}});
$('q').addEventListener('input',e=>{q=e.target.value;page=0;table()});
$('mode').addEventListener('click',e=>{const b=e.target.closest('[data-m]');if(b){mode=b.dataset.m;if(!cols().includes(sk)){sk='cap';sd=1}open=null;table()}});
$('fn').addEventListener('click',e=>{onlyN=!onlyN;e.currentTarget.setAttribute('aria-pressed',onlyN);page=0;table()});
$('ff').addEventListener('click',e=>{const b=e.target.closest('[data-s]');if(b){ff=b.dataset.s;feed()}const c=e.target.closest('[data-c]');if(c){fc=fc===c.dataset.c?'':c.dataset.c;feed()}if(e.target.closest('[data-mine]')){fmine=!fmine;feed()}});
document.querySelector('thead').addEventListener('click',e=>{const th=e.target.closest('th');if(!th)return;const k=th.dataset.s;if(k===sk)sd=-sd;else{sk=k;sd=['k','cap','sg','per','pbr','psr','tpx'].includes(k)?1:-1}page=0;table()});
$('pg').addEventListener('click',e=>{const b=e.target.closest('[data-p]');if(b){page+=+b.dataset.p;table();scrollTo({top:$('tb').getBoundingClientRect().top+scrollY-120})}});
const tog=e=>{const tr=e.target.closest('tr.r');if(!tr||e.target.closest('a'))return;open=open===tr.dataset.c?null:tr.dataset.c;table()};
$('tb').addEventListener('click',tog);$('tb').addEventListener('keydown',e=>{if(e.key==='Enter')tog(e)});
const BY={};F.forEach(f=>BY[f.k]=f);
const P=D.push;let OS=null,ready=false,watch=[],opt='';
const ls=(k,v)=>{try{if(v===undefined)return localStorage.getItem(k);localStorage.setItem(k,v)}catch(e){return null}};
try{const x=JSON.parse(ls('sx_alert')||'{}');watch=(x.w||[]).filter(k=>BY[k]);opt=x.o||''}catch(e){}
const iOS=/iP(hone|ad|od)/.test(navigator.userAgent)||(navigator.platform==='MacIntel'&&navigator.maxTouchPoints>1);
const solo=()=>navigator.standalone===true||matchMedia('(display-mode: standalone)').matches;
const can=()=>'Notification' in window&&'serviceWorker' in navigator;
const perm=()=>can()&&Notification.permission==='granted'&&(!OS||OS.User.PushSubscription.optedIn!==false);
const say=(id,t)=>{const m=$(id);if(m)m.textContent=t};
if(P&&can()){
 window.OneSignalDeferred=window.OneSignalDeferred||[];
 const sc=document.createElement('script');sc.src='https://cdn.onesignal.com/sdks/web/v16/OneSignalSDK.page.js';sc.defer=true;document.head.appendChild(sc);
 const base=location.pathname.replace(/[^/]*$/,'');
 OneSignalDeferred.push(async O=>{try{
  await O.init({appId:P.app,serviceWorkerPath:base.slice(1)+'OneSignalSDKWorker.js',serviceWorkerParam:{scope:base},notifyButton:{enable:false}});
  OS=O;ready=true;
  const t=await O.User.getTags();
  if(t&&Object.keys(t).length){watch=[];for(let i=1;i<=P.max;i++)if(t['w'+i]&&BY[t['w'+i]])watch.push(t['w'+i]);opt=t.o||'';keep()}
  O.User.PushSubscription.addEventListener('change',()=>alertView());
 }catch(e){console.log('push init',e)}alertView()});
}
function keep(){ls('sx_alert',JSON.stringify({w:watch,o:opt}))}
async function turnOn(mid){
 if(!P){say(mid,'알림 기능은 아직 준비 중이에요.');return false}
 if(iOS&&!solo()){say(mid,'아이폰은 먼저 스톡시를 홈 화면에 추가하고, 홈 화면 아이콘으로 열어야 알림을 받을 수 있어요.');location.hash='alert';return false}
 if(!can()){say(mid,'이 브라우저는 알림을 지원하지 않아요. 크롬이나 사파리 최신 버전에서 열어 주세요.');return false}
 if(!ready){say(mid,'알림 기능을 불러오는 중이에요. 잠시 뒤 다시 눌러 주세요.');return false}
 try{await OS.Notifications.requestPermission();if(!OS.User.PushSubscription.optedIn)await OS.User.PushSubscription.optIn()}catch(e){}
 if(Notification.permission!=='granted'){say(mid,Notification.permission==='denied'?'알림이 차단돼 있어요. 주소창 왼쪽 자물쇠(사이트 설정)에서 알림을 허용으로 바꿔 주세요.':'알림 허용을 눌러야 받을 수 있어요.');return false}
 say(mid,'');return true}
async function save(){keep();if(!OS)return;const t={},rm=[];
 for(let i=1;i<=P.max;i++){if(watch[i-1])t['w'+i]=watch[i-1];else rm.push('w'+i)}
 if(opt)t.o=opt;else rm.push('o');
 try{if(Object.keys(t).length)await OS.User.addTags(t);if(rm.length)await OS.User.removeTags(rm)}catch(e){console.log('tags',e)}}
async function toggleW(k,mid){
 if(watch.includes(k)){watch=watch.filter(x=>x!==k);await save();say(mid,`${k} 알림을 껐어요.`);return}
 if(watch.length>=P.max){say(mid,`관심 종목은 ${P.max}개까지예요. 알림 메뉴에서 하나를 빼 주세요.`);return}
 if(!await turnOn(mid))return;
 watch.push(k);await save();say(mid,`${k}에 호재·악재 이상 공시나 매집 신호가 뜨면 알려 드릴게요.`)}
function alertView(){
 const on=P&&perm();
 const iosBox=iOS&&!solo()?`<div class="ios"><b>아이폰·아이패드는 이렇게 해 주세요 (iOS 16.4 이상)</b><ol><li>사파리 아래쪽 <b>공유</b> 버튼(네모에 화살표)을 눌러요.</li><li><b>홈 화면에 추가</b>를 눌러요.</li><li>홈 화면에 생긴 <b>스톡시</b> 아이콘으로 열고, 이 화면에서 알림 켜기를 눌러요.</li></ol></div>`:'';
 const wl=watch.length?`<ul class="wl">${watch.map(k=>{const f=BY[k];return `<li><span><a href="#s-${esc(k)}"><b class="f">${esc(k)}</b></a> <span class="mut">${esc(f.ko||f.n)}</span></span><button class="chip" data-rm="${esc(k)}">빼기</button></li>`}).join('')}</ul>`:'<p class="mut">아직 없어요. 종목 검색에서 종목을 찾고 <b>☆ 관심 종목 알림</b>을 눌러 보세요.</p>';
 $('alv').innerHTML=!P?'<div class="sec"><h2>준비 중이에요</h2><p class="mut">알림 서버 연결을 마치면 이 화면에서 켤 수 있어요.</p></div>':`<div class="alp">
 <div class="sec"><p class="alst${on?' on':''}">${on?'이 기기에서 알림을 받고 있어요':'이 기기는 아직 알림이 꺼져 있어요'}</p>
  ${on?'':`<button class="pb2" data-on="1" style="max-width:340px">알림 켜기</button>`}${iosBox}<p class="amsg" id="amsg"></p>
  <h2 style="margin-top:22px">관심 종목 <span class="mut">${watch.length} / ${P.max}</span></h2>${wl}
  <p class="mut">관심 종목에 <b>호재·악재 이상</b> 공시가 나오면 보통 30분~1시간 안에(SEC 공시 시간인 한국 시간 저녁~다음 날 낮), <b>매집 신호</b>가 뜨면 미국 장중 30분마다, <b>내부자 장내 매수·매도</b>나 <b>Reg SHO 지정</b>이 새로 생기면 하루 1번 알려 드려요. 장중 <b>+30% 넘게 급등</b>하는데 <b>유상증자 위험 높음</b> 종목이면 그날 1번 알려 드려요. 뉴스 대기·SEC 정지 같은 큰 사유로 <b>거래 정지</b>되면 바로 알려 드려요.</p></div>
 <div class="sec"><h2>모아 받기</h2>
  <p><button class="chip" data-o="s" aria-pressed="${opt.includes('s')}">주요 호재·악재 공시 모아 받기</button></p><p class="mut">전체 종목 중 영향이 큰 호재·악재 공시를 하루 1번 한 알림으로 모아 보내요.</p>
  <p><button class="chip" data-o="a" aria-pressed="${opt.includes('a')}">매집 신호 모아 받기</button></p><p class="mut">미국 장중 30분마다, 새 매집 신호가 뜬 종목을 한 알림으로 모아 보내요.</p>
  <p><button class="chip" data-o="b" aria-pressed="${opt.includes('b')}">아침 브리핑 받기</button></p><p class="mut">평일 아침 7시쯤, 밤사이 미국장 요약(상승·하락, 주요 공시, 매집 신호, 오늘 일정)을 한 알림으로 보내요.</p>
  <p class="mut" style="font-size:13px;margin-top:18px">알림은 정해진 규칙으로 찾은 정보일 뿐 매수·매도 권유가 아니에요. 알림을 보내려고 이 기기의 알림 주소와 관심 종목이 알림 서비스(OneSignal)에 저장돼요. 알림을 끄려면 위에서 빼거나 브라우저 설정에서 알림을 차단하면 돼요.</p></div></div>`;
}
$('tk').innerHTML=F.map(f=>`<option value="${esc(f.k)}">${esc(f.ko?f.ko+' · '+f.n:f.n)}</option>`).join('');
const chg=f=>f.tchg==null?'':`<b class="${f.tchg>=0?'up':'dn'}">${f.tchg>=0?'+':''}${f.tchg.toFixed(1)}%</b>`;
const li=(f,extra)=>{const nm=f.ko||f.n;return `<li><span><a href="#s-${esc(f.k)}">${esc(f.k)}</a><small>${esc(nm.length>22?nm.slice(0,22)+'…':nm)}</small></span><span style="text-align:right">${extra}</span></li>`};
function briefView(){const B=D.brief;if(!B){$('brief').innerHTML='';return}
 const tk=k=>`<a href="#s-${esc(k)}">${esc(k)}</a>`;
 const cell=(t,v)=>v?`<div><b>${t}</b>${v}</div>`:'';
 const calT={earn:'실적 발표',rs:'주식병합',pdufa:'FDA 심사',mtg:'주총',cat:'결과 발표'};
 $('brief').innerHTML=`<div class="brief"><h2>아침 브리핑 <span class="mut" style="font-size:14px;font-weight:600">${esc(B.us.slice(5).replace('-','.'))} 미국장 · ${esc(B.day.slice(5).replace('-','.'))} 아침</span></h2><div class="bg">
  ${cell('많이 오른 종목',B.up.map(x=>`<span style="white-space:nowrap;margin-right:8px">${tk(x.k)}<span class="up">${x.c>=0?'+':''}${x.c}%</span></span>`).join(' '))}
  ${cell('많이 내린 종목',B.dn.map(x=>`<span style="white-space:nowrap;margin-right:8px">${tk(x.k)}<span class="dn">${x.c}%</span></span>`).join(' '))}
  ${cell(`주요 공시 · 악재 ${B.neg.length} · 호재 ${B.pos.length}`,[...B.neg.map(x=>tk(x.k)),...B.pos.map(x=>tk(x.k))].join(' ')||'')}
  ${cell(`매집 신호 ${B.acc.length}곳`,B.acc.map(tk).join(' '))}
  ${cell('급등 + 유상증자 위험',B.spk.map(tk).join(' '))}
  ${cell('오늘 일정',B.cal.map(e=>`${tk(e.k)}<span class="mut">${calT[e.t]||''}</span>`).join(' '))}
  ${B.halt?cell('거래 정지',`${B.halt}건 <a href="#home" class="mut" style="font-weight:400">아래 칸에서 보기</a>`):''}
 </div></div>`}
function myStrip(){const el=$('mystrip');if(!el)return;if(!my.length){el.innerHTML='';return}
 el.innerHTML=`<div class="sec" style="margin-bottom:22px"><h2>내 종목 <a href="#my" class="mut" style="font-size:13px;font-weight:600">전체 보기</a></h2><div style="display:flex;gap:10px;overflow-x:auto;padding-bottom:4px">${my.slice(0,12).map(k=>{const f=BY[k];const n=(flags(f).match(/flag r/g)||[]).length;return `<a href="#s-${esc(k)}" style="flex:0 0 auto;min-width:118px;border:1px solid var(--line);padding:10px 12px;color:var(--ink);text-decoration:none"><b class="f">${esc(k)}</b><div class="${(f.tchg||0)>=0?'up':'dn'}" style="font-weight:800">${f.tchg!=null?(f.tchg>=0?'+':'')+f.tchg.toFixed(1)+'%':'–'}</div><small class="mut">${px(f.tpx)}${n?` · <span class="dn">주의 ${n}</span>`:''}</small></a>`}).join('')}</div></div>`}
function home(){briefView();myStrip();
 $('upd').textContent=`갱신 ${D.updated} (한국 시간) · 주가 ${D.open?'미국 장중':'본장 종가'} 기준`;
 const exl=D.ext?F.filter(f=>f.ext&&f.ext.s===D.ext):[];
 const mv=mvDir==='ext'?exl.sort((a,b)=>b.ext.chg-a.ext.chg).slice(0,6):F.filter(f=>f.tchg!=null).sort((a,b)=>mvDir==='up'?b.tchg-a.tchg:a.tchg-b.tchg).slice(0,6);
 const exN=D.ext==='pre'?'프리':'애프터';
 const vo=F.filter(f=>f.tv).sort((a,b)=>b.tv-a.tv).slice(0,6);
 const vl=F.filter(f=>f.tvl).sort((a,b)=>b.tvl-a.tvl).slice(0,6);
 const rk=F.filter(f=>bad(f)||shorty(f)||pumpy(f)||dly(f)).sort((a,b)=>(bad(b)+shorty(b)+pumpy(b)+dly(b))-(bad(a)+shorty(a)+pumpy(a)+dly(a))||(a.worst||0)-(b.worst||0)||(b.sipct||0)-(a.sipct||0)).slice(0,6);
 const sh=F.filter(f=>f.pl>=2).sort((a,b)=>b.ps-a.ps).slice(0,6);
 const dz=F.filter(f=>f.dl>=2).sort((a,b)=>b.dz-a.dz||(b.tchg??-999)-(a.tchg??-999)).slice(0,6);
 const st=D.items.filter(i=>i.p!=null&&Math.abs(i.p)>=2&&i.sm).slice(0,6);
 const box=(t,list,empty)=>`<div class="sec"><h2>${t}</h2><ol>${list||`<li class="mut">${empty}</li>`}</ol></div>`;
 const vt=D.open?'장중 지금까지':'마지막 거래일';
 $('hl').innerHTML=box(`${mvDir==='ext'?exN+'마켓 많이 오른 종목':`오늘 많이 ${mvDir==='up'?'오른':'내린'} 종목`} <span style="display:flex;gap:4px;margin-top:6px"><button class="chip" data-mv="up" aria-pressed="${mvDir==='up'}" style="min-height:30px;padding:3px 9px">상승</button> <button class="chip" data-mv="dn" aria-pressed="${mvDir==='dn'}" style="min-height:30px;padding:3px 9px">하락</button>${exl.length?` <button class="chip" data-mv="ext" aria-pressed="${mvDir==='ext'}" style="min-height:30px;padding:3px 9px">${exN}</button>`:''}</span>`,mv.map(f=>mvDir==='ext'?li(f,`<b class="${f.ext.chg>=0?'up':'dn'}">${f.ext.chg>=0?'+':''}${f.ext.chg}%</b><small>${px(f.ext.px)} · ${nf(f.ext.v)}주 · ${esc(f.ext.at)}</small>`):li(f,chg(f)+`<small>${why(f)}</small>`)).join(''),'주가 데이터가 없어요.')
  +box(`거래량 많은 종목 <small class="mut">${vt}</small>`,vo.map(f=>li(f,`<b>${nf(f.tv)}주</b><small>${f.rv?`평소의 ${f.rv>=10?Math.round(f.rv):f.rv}배 · `:''}${chg(f)||''}</small>`)).join(''),'거래량 데이터가 없어요.')
  +box('위험 주식 <small class="mut">악재·공매도·급락·상폐 위험</small>',rk.map(f=>li(f,`${bad(f)?'<span class="pb p1">악재</span>':''}${shorty(f)?'<span class="pb p1">공매도 많음</span>':''}${pumpy(f)?'<span class="pb p1">급락 이력</span>':''}${dly(f)?'<span class="pb p1">상폐 위험</span>':''}<small>${f.sipct!=null?'공매도 잔고 '+f.sipct.toFixed(0)+'%':''}</small>`)).join(''),'해당 종목이 없어요.')
  +box(`거래대금 많은 종목 <small class="mut">${vt}</small>`,vl.map(f=>li(f,`<b>${usd(f.tvl)}</b><small>${chg(f)||''}</small>`)).join(''),'거래대금 데이터가 없어요.')
  +box('최근 거래 정지 <small class="mut">한국 시간</small>',(D.halts||[]).slice(0,6).map(h=>li(BY[h.k]||{k:h.k,n:''},`<span class="pb ${h.res?'p3':'p1'}">${h.res?'재개':'정지 중'}</span><small>${esc(h.at.slice(5).replace('-','.'))} · ${esc(h.r)}</small>`)).join(''),'최근 거래 정지가 없어요.')
  +box('주요 호재·악재 공시',st.map(i=>li(BY[i.k]||{k:i.k,n:i.c},pb(i.p,false)+`<small>${fd(i.d)}</small>`)).join(''),'최근 주요 공시가 없어요.')
  +box('공매도 몰림 신호',sh.map(f=>li(f,`<span class="sig s${f.pl}">${SL[f.pl]}</span><small>${f.sipct!=null?'잔고 '+f.sipct.toFixed(0)+'%':''}${f.sr!=null?' · 거래 비율 '+Math.round(f.sr)+'%':''}</small>`)).join(''),'해당 종목이 없어요.')
  +box('유상증자 위험 높은 종목',dz.map(f=>li(f,`<span class="dz l3">위험 높음</span><small>${chg(f)||'–'}</small>`)).join(''),'해당 종목이 없어요.');
}
const bad=f=>f.worst!=null&&f.worst<=-2?1:0;
// 많이 움직인 종목 옆에, 최근 2일 안의 공시나 거래 정지를 '움직인 이유 후보'로 보여 줘요
const RECENT=(()=>{const ds=(D.items||[]).map(i=>i.d).sort();const last=ds[ds.length-1];if(!last)return '';const t=new Date(+last.slice(0,4),+last.slice(4,6)-1,+last.slice(6,8)-2);return `${t.getFullYear()}${String(t.getMonth()+1).padStart(2,'0')}${String(t.getDate()).padStart(2,'0')}`})();
const why=f=>{const z=(f.tchg||0)>=20&&(f.s1||f.atm||f.dl>=2)?`<span class="dzc" title="최근 6개월 안에 증자 등록이나 실제 주식 판매가 있었거나 유상증자 위험이 높아요. 급등 뒤에 증자가 나오는 일이 잦아요">증자 수단 있음</span> `:'';return z+why0(f)};
const why0=f=>{const it=(D.items||[]).filter(i=>i.k===f.k&&i.d>=RECENT).sort((a,b)=>b.d.localeCompare(a.d))[0];
 const h=(D.halts||[]).find(x=>x.k===f.k);
 if(it)return `<span title="움직인 이유 후보">공시 ${fd(it.d).slice(5)}: ${esc(it.w||it.t.split(' · ')[0])}</span>`;
 if(h)return `거래 정지 ${esc(h.at.slice(5).replace('-','.'))}`;
 return '<span class="mut">최근 공시 없음</span>'};
let mvDir='up';
let memos={};try{memos=JSON.parse(ls('sx_memo')||'{}')}catch(e){}
const memoOf=k=>memos[k]||'';
let my=[];try{my=JSON.parse(ls('sx_my')||'[]').filter(k=>BY[k])}catch(e){}
let recent=[];try{recent=JSON.parse(ls('sx_recent')||'[]').filter(k=>BY[k])}catch(e){}
function seen(k){recent=[k,...recent.filter(x=>x!==k)].slice(0,8);ls('sx_recent',JSON.stringify(recent));recUI()}
function recUI(){$('rec').innerHTML=recent.length?'<span class="mut" style="font-size:13px;align-self:center">최근 본 종목</span>'+recent.map(k=>`<a href="#s-${esc(k)}">${esc(k)}</a>`).join(''):''}
function flags(f){const a=[];
 if(spk(f))a.push(['급등 중 '+spk(f),'r']);
 if(f.dl>=2)a.push(['유상증자 위험 높음','r']);
 if(shorty(f))a.push(['공매도 많음','r']);
 if(bad(f))a.push(['최근 악재 공시','r']);
 if(f.best!=null&&f.best>=2)a.push(['최근 호재 공시','g']);
 if(f.al>=2)a.push([AL[f.al],'g']);
 if(f.pdn)a.push([`급등 후 급락 ${f.pdn}번 (1년)`,'r']);
 if(f.ext&&D.ext===f.ext.s)a.push([`${f.ext.s==='pre'?'프리':'애프터'}마켓 ${f.ext.chg>=0?'+':''}${f.ext.chg}% (${f.ext.at})`,f.ext.chg>=0?'g':'r']);
 const H=haltOf(f.k);if(H.length&&!H[0].res)a.push([`거래 정지 중 · ${H[0].r}`,'r']);else if(H.length)a.push([`최근 거래 정지 ${H.length}번`,'']);
 if(f.sho)a.push([`Reg SHO 지정 ${f.sho.n}일째`,'r']);
 if(delistHi(f))a.push(['상장폐지 위험 높음','r']);
 if(f.b01)a.push([`$0.10 이하 ${f.b01}거래일`,'r']);
 else if(f.b1>=30)a.push([`$1 미만 ${f.b1}거래일 연속`,'r']);
 if(recentRS(f).length)a.push([`최근 1년 주식병합 ${recentRS(f).length}번`,'']);
 if(f.itr&&f.itr.b)a.push([`내부자 매수 ${usd(f.itr.bv)}`,'g']);
 if(f.itr&&f.itr.s)a.push([`내부자 매도 ${usd(f.itr.sv)}`,'r']);
 if((f.ins||{})['144'])a.push(['내부자 매도 예정 신고','r']);
 if((f.ins||{})['13d'])a.push(['5% 대주주 신고 (13D)','']);
 if(f.sh&&f.sh<5e6)a.push(['주식 수 적음','']);
 if(f.rv!=null&&f.rv>=3)a.push([`거래량 평소의 ${f.rv>=10?Math.round(f.rv):f.rv}배`,'']);
 if(f.run!=null&&f.run>=0&&f.run<6)a.push([`현금 약 ${Math.max(1,Math.round(f.run))}개월치`,'r']);
 if(f.s)a.push(['나스닥 지정: '+f.s,'r']);
 calOf(f.k).filter(e=>(e.d>=today||e.t==='due')&&e.t!=='ctg'&&e.t!=='catq').forEach(e=>{if(e.t==='due'){const dd=Math.round((new Date(e.d)-new Date(today))/864e5);if(dd<0)a.push([`${e.x.split(' ')[0]} 마감 지남`,'r']);else if(dd<=10)a.push([`${md(e.d)} ${e.x.split(' ')[0]} 마감`,'']);return}
  a.push([`${md(e.d)} ${e.t==='rs'?'주식병합 '+e.x:e.t==='pdufa'?'FDA 심사 결과 예정':e.t==='earn'?'실적 발표'+(e.x?' '+e.x:''):e.x}`,e.t==='earn'||e.t==='mtg'?'':'r'])});
 return a.length?`<div class="flags">${a.map(([t,c])=>`<span class="flag ${c}">${esc(t)}</span>`).join('')}</div>`:''}
function spark(f){const v=f.sp;if(!v||v.length<3)return '';
 const lo=Math.min(...v),hi=Math.max(...v),w=300,h=60,r=hi-lo||1;
 const pts=v.map((y,i)=>`${(i/(v.length-1)*w).toFixed(1)},${(h-4-(y-lo)/r*(h-8)).toFixed(1)}`).join(' ');
 const up=v[v.length-1]>=v[0],col=up?'var(--pos)':'var(--red)',ch=(v[v.length-1]/v[0]-1)*100;
 return `<div class="spark"><div class="lab"><span>최근 ${v.length}거래일 종가 ${f.rsr?`<span title="주식병합 ${f.rsr}:1 반영">(병합 후 기준)</span>`:''}</span><span class="${up?'up':'dn'}" style="font-weight:800">${ch>=0?'+':''}${ch.toFixed(1)}%</span></div>
  <svg viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" role="img" aria-label="최근 종가 흐름"><polyline points="${pts}" fill="none" stroke="${col}" stroke-width="2" vector-effect="non-scaling-stroke"/></svg>
  <div class="lab"><span>${esc(md(f.spd&&f.spd[0]))} · 최저 ${px(lo)}</span><span>최고 ${px(hi)} · ${esc(md(f.spd&&f.spd[1]))}</span></div></div>`}
const SCN={neg:['악재 공시','떨어지면 맞은 쪽'],pos:['호재 공시','오르면 맞은 쪽'],dz:['유상증자 위험 높음','증자 서류가 나오면 맞은 쪽'],acc:['매집 신호 (베타)','오르면 맞은 쪽'],ib:['내부자 장내 매수','오르면 맞은 쪽'],sho:['Reg SHO 새로 지정','참고용']};
const pc=v=>v==null?'<span class="mut">–</span>':`<span class="${v>=0?'up':'dn'}">${v>=0?'+':''}${v.toFixed(1)}%</span>`;
const CALT={rs:'주식병합 시행',pdufa:'FDA 심사 결과 예정일',ph:'임상 결과 발표',phs:'임상 시작',earn:'실적 발표',due:'정기보고서 마감',mtg:'주주총회',cat:'결과 발표 예정',catq:'결과 발표 예상',ctg:'임상 종료 예정'};
const today=(()=>{const d=new Date();return `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`})();
const calTxt=e=>e.t==='ctg'?`${esc(e.x)}${e.ti?`<small class="mut" style="display:block;font-weight:400">${esc(e.ti)}</small>`:''}`:e.t==='rs'?`주식병합 시행 (${esc(e.x)})`:e.t==='pdufa'?'FDA 심사 결과 예정일':e.t==='earn'?`실적 발표${e.x?' · '+esc(e.x):''}`:e.t==='due'?esc(e.x)+' (추정)':esc(e.x||CALT[e.t]);
const calOf=k=>(D.cal||[]).filter(e=>e.k===k);
let calF='main';const CALG={main:['주요 일정',e=>!['due','ph','phs'].includes(e.t)],earn:['실적 발표',e=>e.t==='earn'],mtg:['주주총회',e=>e.t==='mtg'],bio:['FDA·임상',e=>['pdufa','cat','catq','ctg'].includes(e.t)],rs:['주식병합',e=>e.t==='rs'],due:['보고서 마감',e=>e.t==='due']};
function icsDl(evs,name){const pad=n=>String(n).padStart(2,'0');const now=new Date();const st=`${now.getUTCFullYear()}${pad(now.getUTCMonth()+1)}${pad(now.getUTCDate())}T000000Z`;
 const esc2=t=>String(t).replace(/[\\,;]/g,m=>'\\'+m).replace(/\n/g,' ');
 const lines=['BEGIN:VCALENDAR','VERSION:2.0','PRODID:-//stocksi//KO','CALSCALE:GREGORIAN'];
 evs.forEach((e,i)=>{const d=e.d.replace(/-/g,'');const [yy,mm,dd]=e.d.split('-').map(Number);const n=new Date(Date.UTC(yy,mm-1,dd+1));const d2=`${n.getUTCFullYear()}${pad(n.getUTCMonth()+1)}${pad(n.getUTCDate())}`;
  const f=BY[e.k];const t=calTxt(e).replace(/<[^>]+>/g,' ').replace(/\s+/g,' ').trim();
  lines.push('BEGIN:VEVENT',`UID:${e.k}-${e.t}-${d}-${i}@stocksi`,`DTSTAMP:${st}`,`DTSTART;VALUE=DATE:${d}`,`DTEND;VALUE=DATE:${d2}`,`SUMMARY:${esc2(e.k+' '+t)}`,`DESCRIPTION:${esc2((f?(f.ko||f.n):'')+' · 스톡시 일정 (자동 추출이라 원문 확인)')}`,'END:VEVENT')});
 lines.push('END:VCALENDAR');
 const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([lines.join('\r\n')],{type:'text/calendar'}));a.download=name;document.body.appendChild(a);a.click();a.remove()}
function calView(){$('calf').innerHTML=Object.entries(CALG).map(([k,[l]])=>`<button class="chip" data-cf="${k}" aria-pressed="${calF===k}">${l}</button>`).join('')+'<button class="chip" id="icsAll">캘린더 파일로 받기 (.ics)</button>';
 const C2=(D.cal||[]).filter(CALG[calF][1]);
 const up=C2.filter(e=>e.d>=today),past=C2.filter(e=>e.d<today).reverse();
 const row=e=>{const f=BY[e.k];const days=Math.round((new Date(e.d)-new Date(today))/864e5);return `<tr><td><b>${e.t==='catq'?esc(e.x.split(' 결과')[0]):e.t==='ctg'?esc(e.d.slice(0,7).replace('-','.')):esc(md(e.d))}</b>${e.d>=today&&e.t!=='catq'?`<small class="mut" style="display:block">${days===0?'오늘':days+'일 뒤'}</small>`:''}</td><td><a href="#s-${esc(e.k)}" style="color:inherit"><b class="f">${esc(e.k)}</b></a> <span class="mut">${esc(f?(f.ko||f.n):'')}</span></td><td><span class="flag ${e.t==='rs'||e.t==='pdufa'||(e.t==='due'&&e.d<today)?'r':e.t==='phs'?'g':''}">${calTxt(e)}</span></td><td><small class="mut">${e.src?esc(e.src):e.nct?`<a href="https://clinicaltrials.gov/study/${esc(e.nct)}" target="_blank" rel="noopener" style="color:inherit">ClinicalTrials.gov ${esc(e.nct)}</a>`:e.fd?'공시 '+esc(md(e.fd)):e.t==='earn'?'nasdaq.com 실적 캘린더':e.t==='due'?(e.d<today?'<b class="dn">마감 지남 · 미제출?</b>':'지난 보고서 기간으로 계산'):''}</small></td></tr>`};
 const tb=(rs,empty)=>rs.length?`<div class="scroll"><table class="sct"><thead><tr><th>날짜</th><th>종목</th><th>내용</th><th></th></tr></thead><tbody>${rs.map(row).join('')}</tbody></table></div>`:`<p class="mut">${empty}</p>`;
 $('calv').innerHTML=calF==='due'?`<h2>다가오는 마감 (60일)</h2>${tb(up.slice(0,200),'없어요.')}${up.length>200?`<p class="mut">외 ${up.length-200}곳</p>`:''}`
  :`<h2>다가오는 일정</h2>${tb(up,'다가오는 일정이 아직 없어요.')}`}
function scoreView(){const S=D.score;
 if(!S||!S.recent||!S.recent.length){$('scv').innerHTML='<p class="mut">기록을 막 시작했어요. 다음 전체 갱신부터 신호가 쌓이고, 하루가 지나면 1일 뒤 결과가 채워져요.</p>';return}
 const cell=r=>r?`${pc(r.avg)}<small class="mut" style="display:block">${r.n}건 · 떨어진 비율 ${r.down}%</small>`:'<span class="mut">아직 없음</span>';
 const rows=Object.entries(SCN).map(([t,[nm,hint]])=>{const r=S.by[t]||{n:0};return `<tr><td><b>${nm}</b><small class="mut" style="display:block">${hint}</small></td><td>${r.n}건</td><td>${cell(r.d1)}</td><td>${cell(r.w1)}</td><td>${cell(r.m1)}</td><td>${t==='dz'?`${r.off||0}건${r.old?`<small class="mut" style="display:block">30일 지난 ${r.old}건 중 ${r.old_off}건 (${Math.round(r.old_off/r.old*100)}%)</small>`:'<small class="mut" style="display:block">30일 지난 기록 아직 없음</small>'}`:'<span class="mut">–</span>'}</td></tr>`}).join('');
 const rec=S.recent.map(e=>{const f=BY[e.k];return `<tr><td>${esc(md(e.d))}</td><td><a href="#s-${esc(e.k)}" style="color:inherit"><b class="f">${esc(e.k)}</b></a> <span class="mut">${esc(f?(f.ko||f.n):'목록에서 빠짐')}</span></td><td>${SCN[e.t][0]}${e.lab?` <small class="mut">${esc(e.lab)}</small>`:''}</td><td>${px(e.px)}</td><td>${pc(e.d1)}</td><td>${pc(e.w1)}</td><td>${pc(e.m1)}</td><td>${e.t==='dz'?(e.off?'증자 서류 '+esc(md(e.off)):'<span class="mut">아직 없음</span>'):''}</td></tr>`}).join('');
 $('scv').innerHTML=`<p class="mut">기록 시작 ${esc(S.since||'')} · 1일 뒤 = 다음 거래일 본장 종가, 1주·1달 뒤 = 7일·30일 뒤 갱신 때 종가 · 주식병합으로 숫자가 튄 경우는 빼요 · 시총이 커져 목록에서 빠진 종목도 계속 따라가요</p>
 <div class="scroll"><table class="sct"><thead><tr><th>신호</th><th>기록</th><th>1일 뒤 평균</th><th>1주 뒤 평균</th><th>1달 뒤 평균</th><th>실제 증자 서류</th></tr></thead><tbody>${rows}</tbody></table></div>
 <h2 style="margin-top:28px">최근 기록</h2>
 <div class="scroll"><table class="sct"><thead><tr><th>날짜</th><th>종목</th><th>신호</th><th>그날 주가</th><th>1일 뒤</th><th>1주 뒤</th><th>1달 뒤</th><th></th></tr></thead><tbody>${rec}</tbody></table></div>`}
const haltOf=k=>(D.halts||[]).filter(h=>h.k===k);
const fdi=d=>{const x=String(d||'').split('-');return x.length===3?`${x[0]}.${+x[1]}.${+x[2]}`:esc(d)};
const yAgo=(()=>{const d=new Date();d.setFullYear(d.getFullYear()-1);return `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`})();
const recentRS=f=>(f.rsy||[]).filter(x=>x.d>=yAgo).sort((a,b)=>a.d<b.d?-1:1);
const delistHi=f=>(f.b01>=10)||(f.b1>=30&&recentRS(f).length>0);
function dilCalc(f){if(!f.sh||!f.tpx)return '';
 const amt=f.cap?Math.max(1e6,Math.round(f.cap*0.2/1e6)*1e6):5e6;
 return `<details class="dzb d1" style="border-top-width:1px"><summary style="cursor:pointer;font-weight:800;font-size:16px">증자 희석 계산기 <span class="mut" style="font-weight:400;font-size:13px">이 회사가 증자하면 주식이 얼마나 늘까?</span></summary>
  <div class="row" style="display:flex;flex-wrap:wrap;gap:12px;margin:10px 0" data-dc="${esc(f.k)}">
   <label class="mut" style="font-size:13px">모을 금액 ($)<br><input id="dca" type="number" min="0" step="100000" value="${amt}" style="font:16px 'Noto Sans KR',sans-serif;padding:6px 8px;width:150px;border:1px solid var(--line);background:var(--bg);color:var(--ink)"></label>
   <label class="mut" style="font-size:13px">발행 가격 ($)<br><input id="dcp" type="number" min="0" step="0.01" value="${(f.tpx*0.8).toFixed(f.tpx<1?3:2)}" style="font:16px 'Noto Sans KR',sans-serif;padding:6px 8px;width:120px;border:1px solid var(--line);background:var(--bg);color:var(--ink)"></label>
  </div><div id="dco" style="font-size:15px;line-height:1.7"></div>
  <div class="mut" style="font-size:12.5px">소형주 증자는 보통 현재가보다 10~30% 싸게 팔고 워런트를 같이 붙여요. 발행 가격 기본값은 현재가의 80%예요. 단순 계산이라 수수료·워런트 행사는 빼고 셌어요.</div></details>`}
function dcRun(){const box=document.querySelector('[data-dc]');if(!box)return;const f=BY[box.dataset.dc];const a=+$('dca').value||0,p=+$('dcp').value||0;
 if(!a||!p){$('dco').textContent='금액과 가격을 넣어 주세요.';return}
 const n=a/p,pct=n/f.sh*100;
 $('dco').innerHTML=`새 주식 약 <b>${nf(n)}주</b> → 지금 주식(${nf(f.sh)}주)의 <b class="${pct>=30?'dn':''}">${pct.toFixed(pct<10?1:0)}%</b>만큼 늘어요. 기존 주주 몫은 <b>${(100/(1+pct/100)).toFixed(0)}%</b>로 줄어요.${f.cash?` 모은 돈을 더하면 현금은 약 ${usd(f.cash+a)}가 돼요.`:''}`}
function pennyBlock(f){const I=f.ins||{},rows=[];
 const rsy=recentRS(f);
 if(f.b1){const lv=f.b1>=30?['r','30거래일 연속 $1 미만이라 나스닥 상장요건 미달 통지 기준을 넘었어요. 보통 180일씩 회복 기간이 있고, 주식병합으로 이어지는 경우가 많아요']:f.b1>=20?['','30거래일 연속이 되면 상장요건 미달 통지 기준이에요']:['',''];
  rows.push(['$1 미만 (종가)',`${f.b1s?fdi(f.b1s)+'부터 ':''}약 ${f.b1}거래일`,lv[1],lv[0]])}
 if(f.b01)rows.push(['$0.10 이하 (종가)',`${f.b01s?fdi(f.b01s)+'부터 ':''}약 ${f.b01}거래일`,f.b01>=10?'10거래일 연속 $0.10 이하라 나스닥 규정상 회복 기간 없이 상장폐지 결정 대상이 될 수 있어요':'10거래일 연속 $0.10 이하가 되면 회복 기간 없이 상장폐지 결정 대상이에요','r']);
 if(rsy.length)rows.push(['최근 1년 주식병합',rsy.map(x=>`${fdi(x.d)} ${x.r?x.r+':1':'(공시일)'}`).join(' · '),f.b1?'주식병합 뒤 1년 안에 다시 30거래일 연속 $1 미만이 되면, 2025년 바뀐 규정상 회복 기간 없이 바로 상장폐지 결정 대상이 돼요':'주식병합 뒤 1년 안에 다시 $1 미만이 오래 이어지면 회복 기간 없이 상장폐지 결정 대상이 돼요',f.b1?'r':'']);
 const H=haltOf(f.k);if(H.length)rows.push(['최근 거래 정지',`${H.length}번`,H.slice(0,3).map(h=>`${h.at.slice(5).replace('-','.')} ${h.r}${h.res?' → '+h.res+' 재개':' (정지 중)'}`).join(' · '),H.some(h=>!h.res)?'r':'']);
 if(f.sho)rows.push(['Reg SHO 지정',`${fdi(f.sho.s)}부터 ${f.sho.n}일째`,'결제 불이행(주식을 제때 못 넘긴 거래)이 5거래일 넘게 쌓인 종목이에요. 13거래일 넘게 이어지면 공매도 쪽에 강제 상환 의무가 생겨 숏 스퀴즈 이야기가 자주 나와요','r']);
 if(f.sih&&f.sih.length>=2){const S=f.sih,a=S[0][1],z=S[S.length-1][1];rows.push(['공매도 잔고 추이',`${a.toFixed(1)}% → ${z.toFixed(1)}%`,S.slice(-6).map(x=>`${fdi(x[0]).slice(5)} ${x[1].toFixed(1)}%`).join(' → ')+' (발행주식 대비, 반달마다)',z>=a*1.5&&z>=10?'r':''])}
 if(f.ftd&&f.ftd.max>=10000){const X=f.ftd;rows.push(['결제 불이행 (FTD)',`하루 최대 ${nf(X.max)}주`,`${X.per} · ${X.days}일 동안 쌓임 · 마지막 ${fdi(X.last)}${f.sh?` · 발행주식의 ${(X.max/f.sh*100).toFixed(1)}%`:''}. 판 주식을 제때 못 넘긴 양이라 공매도 압력의 단서로 보기도 해요`,f.sh&&X.max/f.sh>=0.005?'r':''])}
 if(I['144'])rows.push(['내부자 매도 예정 신고 (Form 144)',`최근 30일 ${I['144']}건`,`임원·대주주가 주식을 팔겠다고 신고했어요${I.l144?' (마지막 '+md(I.l144)+')':''}`,'r']);
 const T=f.itr;
 if(T&&T.b)rows.push(['내부자 장내 매수 (30일)',`${nf(T.b)}주 · ${usd(T.bv)}`,`${T.nb}명이 직접 샀어요. `+T.top.filter(r=>r.b).map(r=>`${r.who}${r.role?' ('+r.role+')':''}`).join(', '),'g']);
 if(T&&T.s)rows.push(['내부자 장내 매도 (30일)',`${nf(T.s)}주 · ${usd(T.sv)}`,`${T.ns}명이 팔았어요. `+T.top.filter(r=>r.s).map(r=>`${r.who}${r.role?' ('+r.role+')':''}`).join(', '),'r']);
 if(I['4']&&!(T&&(T.b||T.s)))rows.push(['내부자 거래 신고 (Form 4)',`최근 30일 ${I['4']}건`,'장내 매수·매도는 없고 주식 보상·옵션 행사 같은 신고예요','']);
 if(I['13d']||I['13g'])rows.push(['5% 이상 대주주 신고',`최근 90일 ${[I['13d']?'13D '+I['13d']+'건':'',I['13g']?'13G '+I['13g']+'건':''].filter(Boolean).join(' · ')}`,I['13d']?'13D는 경영에 관여할 수 있는 지분 신고예요':'13G는 단순 투자 목적 지분 신고예요','']);
 if(f.w52&&f.tpx){const W=f.w52;rows.push(['52주 범위 (종가)',`${px(W.l)} ~ ${px(W.h)}`,(()=>{const a=Math.round((f.tpx/W.h-1)*100),b=Math.round((f.tpx/W.l-1)*100);return `지금 주가는 최고(${fdi(W.hd)}) 대비 ${a>=0?'+':''}${a}%, 최저(${fdi(W.ld)}) 대비 ${b>=0?'+':''}${b}%`})(),''])}
 if(f.offd&&f.offd.length){const od=f.offd.slice().reverse();rows.push(['최근 1년 증자 서류',`${od.length}건`,od.slice(0,6).map(fdi).join(' · ')+(od.length>6?' …':''),od.length>=3?'r':''])}
 if(f.run!=null&&f.run>=0&&f.cashd){const e=new Date(f.cashd);e.setMonth(e.getMonth()+Math.round(f.run));const left=Math.round((e-new Date())/864e5/30.4);rows.push(['현금 소진 예상',`${e.getFullYear()}년 ${e.getMonth()+1}월쯤`,`${fdi(f.cashd)} 현금을 최근 영업현금흐름 속도로 쓰면${left<=0?' 이미 바닥났을 수 있어요 (그 사이 증자했을 가능성)':` 약 ${left}개월 남았어요`}`,left<=6?'r':''])}
 if(f.sh)rows.push(['발행주식 수',nf(f.sh)+'주',(f.sh<5e6?'주식 수가 적어 적은 돈으로도 크게 움직일 수 있어요. ':'')+(f.war?`워런트까지 다 행사되면 약 ${nf(f.sh+f.war)}주 (+${Math.round(f.war/f.sh*100)}%)`:''),f.sh<5e6?'r':'']);
 if(!rows.length)return '';
 return `<div class="dzb d1"><div class="dzh"><span class="dzl" style="color:var(--ink)">페니주 체크</span></div>
  <div class="cg" style="margin:8px 0 4px">${rows.map(([a,b,c,cl])=>`<div><b>${esc(a)}</b><span class="v2 ${cl==='r'?'dn':cl==='g'?'up':''}">${esc(b)}</span><div class="mut">${esc(c)}</div></div>`).join('')}</div></div>`}
function pdBlock(f){if(!f.pdn)return '';
 return `<div class="dzb d${f.pdn>=2?3:2}"><div class="dzh"><span class="dzl">급등 후 급락 이력</span><span class="mut">최근 1년 ${f.pdn}번${f.pdo?` · 그중 ${f.pdo}번은 급등 무렵 증자 서류`:''}</span></div>
  <div class="scroll"><table class="tt" style="margin-top:8px"><tr><th>급등</th><th>고점</th><th>급락</th><th>증자 서류</th></tr>${f.pde.slice().reverse().map(e=>`<tr><td>${esc(md(e.s))}→${esc(md(e.p))} <b class="up">+${e.up}%</b></td><td>${px(e.pk)}</td><td>~${esc(md(e.t))} <b class="dn">${e.dn}%</b></td><td>${e.off?esc(md(e.off)):'<span class="mut">없음</span>'}</td></tr>`).join('')}</table></div>
  <div class="mut" style="font-size:13px">3거래일 안에 +50% 넘게 오른 뒤 10거래일 안에 고점보다 50% 넘게 떨어진 구간이에요(종가 기준, 주식병합 반영). 흔히 '설거지'라고 부르는 모양이지만, 누가 사고팔았는지나 의도는 알 수 없어요.</div></div>`}
function cmpView(){const ks=$('cq').value.toUpperCase().split(/[\s,]+/).filter(k=>BY[k]).slice(0,3);
 if(ks.length<2){$('cmpv').innerHTML='<p class="mut">스톡시에 있는 티커를 2개 이상 넣어 주세요.</p>';return}
 const fs=ks.map(k=>BY[k]);const pc2=v=>v==null?'–':`${v>=0?'+':''}${v.toFixed(1)}%`;
 const R=[['회사',f=>esc(f.ko||f.n)],['주가 · 오늘',f=>`${px(f.tpx)} <span class="${(f.tchg||0)>=0?'up':'dn'}">${pc2(f.tchg)}</span>`],['시총',f=>usd(f.cap)],
  ['거래량',f=>f.tv?nf(f.tv)+'주'+(f.rv?` (평소 ${f.rv}배)`:''):'–'],['현금 · 소진',f=>`${usd(f.cash)}${f.run!=null&&f.run>=0?` · 약 ${Math.round(f.run)}개월치`:f.run===-1?' · 영업흑자':''}`],
  ['유상증자 위험',f=>f.dl>=2?'<b class="dn">높음</b>':'–'],['워런트',f=>f.warp!=null?Math.round(f.warp)+'%':'–'],['공매도 잔고',f=>f.sipct!=null?f.sipct.toFixed(1)+'%':'–'],
  ['몰림 신호',f=>f.pl?SL[f.pl]:'–'],['Reg SHO',f=>f.sho?f.sho.n+'일째':'–'],['$1 미만',f=>f.b1?f.b1+'거래일':'–'],['최근 1년 병합',f=>recentRS(f).length?recentRS(f).length+'번':'–'],
  ['급등 후 급락',f=>f.pdn?f.pdn+'번':'–'],['내부자 (30일)',f=>f.itr?[f.itr.b?`<span class="up">매수 ${usd(f.itr.bv)}</span>`:'',f.itr.s?`<span class="dn">매도 ${usd(f.itr.sv)}</span>`:''].filter(Boolean).join(' '):'–'],
  ['최근 공시',f=>{const i=D.items.find(x=>x.k===f.k);return i?`${pb(i.p,false)} <small>${esc((i.sm||i.e||i.t||'').slice(0,60))}</small>`:'–'}],
  ['다가오는 일정',f=>{const e=calOf(f.k).find(e=>e.d>=today&&e.t!=='due');return e?`${esc(md(e.d))} ${calTxt(e)}`:'–'}]];
 $('cmpv').innerHTML=`<div class="scroll"><table class="sct"><thead><tr><th></th>${fs.map(f=>`<th><a href="#s-${esc(f.k)}" style="color:inherit">${esc(f.k)}</a></th>`).join('')}</tr></thead><tbody>${R.map(([l,fn])=>`<tr><td><b>${l}</b></td>${fs.map(f=>`<td style="white-space:normal">${fn(f)}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`}
function myView(){
 if(!my.length){$('myv').innerHTML='<p class="mut">아직 담은 종목이 없어요. 종목 검색에서 종목을 찾고 <b>♡ 내 종목</b>을 눌러 보세요.</p>';return}
 const cs=['k','tpx','tchg','tv','cap','dz','sg'];
 $('myv').innerHTML=`<div class="scroll"><table><thead><tr>${cs.map(k=>`<th style="cursor:default">${HD[k]}</th>`).join('')}<th style="cursor:default"></th></tr></thead><tbody>${my.map(k=>{const f=BY[k];return `<tr>${cs.map(c=>C[c](f)).join('').replace(`<span class="tk">${esc(k)}</span>`,`<a href="#s-${esc(k)}" style="color:inherit"><span class="tk">${esc(k)}</span></a>`)}<td><button class="chip" data-rmmy="${esc(k)}">빼기</button></td></tr>`}).join('')}</tbody></table></div>${my.length>=2?`<p><a class="chip" href="#cmp" onclick="document.getElementById('cq').value='${my.slice(0,3).join(', ')}';setTimeout(cmpView,0)" style="text-decoration:none;display:inline-block">앞의 ${Math.min(3,my.length)}개 비교하기</a></p>`:''}`}
function csv(){const cs=[['티커',f=>f.k],['한국어 이름',f=>f.ko||''],['회사',f=>f.n],['주가',f=>f.tpx],['오늘 변동(%)',f=>f.tchg!=null?f.tchg.toFixed(2):''],['거래량',f=>f.tv!=null?Math.round(f.tv):''],['거래대금($)',f=>f.tvl!=null?Math.round(f.tvl):''],['시총($)',f=>f.cap!=null?Math.round(f.cap):''],['PER',f=>f.per!=null?f.per.toFixed(2):''],['PBR',f=>f.pbr!=null?f.pbr.toFixed(2):''],['PSR',f=>f.psr!=null?f.psr.toFixed(2):''],['ROE(%)',f=>f.roe!=null?f.roe.toFixed(1):''],['현금($)',f=>f.cash!=null?Math.round(f.cash):''],['워런트(%)',f=>f.warp!=null?Math.round(f.warp):''],['공매도 잔고(%)',f=>f.sipct!=null?f.sipct.toFixed(1):''],['유상증자 위험',f=>f.dl>=2?'높음':''],['업종',f=>f.ind||'']];
 const q2=v=>{v=v==null?'':String(v);return /[",\n]/.test(v)?'"'+v.replace(/"/g,'""')+'"':v};
 const t=[cs.map(c=>c[0]).join(','),...rows().map(f=>cs.map(c=>q2(c[1](f))).join(','))].join('\n');
 const a=document.createElement('a');a.href=URL.createObjectURL(new Blob(['\ufeff'+t],{type:'text/csv'}));a.download=`stocksi_${D.updated.slice(0,10).replace(/\./g,'')}.csv`;document.body.appendChild(a);a.click();a.remove()}
const TERMS=[
 ['시가총액(시총)','주가 × 발행주식 수. 회사 전체를 시장 가격으로 샀을 때의 값이에요. 스톡시는 1억 달러 미만만 다뤄요.'],
 ['PER','주가 ÷ 1주당 순이익. 이익에 비해 주가가 몇 배인지예요. 적자면 계산할 수 없어 "적자"로 보여요.'],
 ['PBR','주가 ÷ 1주당 자본(순자산). 1배보다 낮으면 장부상 자산보다 싸게 거래된다는 뜻이에요. 자본이 마이너스면 "자본잠식"이에요.'],
 ['PSR','시총 ÷ 매출. 이익이 없는 회사를 매출로 비교할 때 써요.'],
 ['ROE','순이익 ÷ 자본. 자본으로 얼마나 벌었는지예요. 마이너스면 손실이에요.'],
 ['거래량 · 거래대금','그날 거래된 주식 수와, 주식 수 × 주가(달러). 거래대금이 클수록 돈이 많이 몰렸다는 뜻이에요.'],
 ['평소의 ○배','오늘 거래량 ÷ 최근 20거래일 하루 평균 거래량이에요.'],
 ['워런트','정해진 가격(행사가)에 새 주식을 살 수 있는 권리예요. 행사되면 주식 수가 늘어나요.'],
 ['유상증자','회사가 새 주식을 팔아 돈을 모으는 것. 주식 수가 늘어 1주의 가치가 묽어지고, 소형주는 주가가 크게 떨어지는 일이 많아요.'],
 ['선반 등록 (S-3·F-3)','앞으로 3년 동안 필요할 때마다 정해진 한도까지 주식을 팔 수 있게 미리 해 두는 등록이에요.'],
 ['ATM (시장가 증자)','선반 등록을 해 둔 회사가 시장에서 조금씩 주식을 파는 방식이에요. 424B5 설명서로 알려요.'],
 ['S-1 · F-1','새로 주식을 발행하려고 SEC에 내는 등록 신청서예요. F-1은 해외 기업용이에요.'],
 ['424B','실제로 주식을 팔 때 내는 최종 설명서예요. 공모 가격과 수량이 나와요.'],
 ['8-K · 6-K','중요한 일이 생기면 내는 수시 공시예요. 6-K는 해외 기업용이에요.'],
 ['10-Q · 10-K','분기·연간 보고서예요. 해외 기업은 20-F를 내요.'],
 ['주식병합 (역분할)','여러 주를 1주로 합치는 것. 주가는 그 배수만큼 오르지만 회사 가치는 그대로예요. 상장 유지($1 이상)를 위해 하는 경우가 많아요.'],
 ['상장요건 미달 통지','나스닥 기준(주가 $1 이상, 자본 등)을 못 맞췄다는 통지예요. 기한 안에 못 고치면 상장폐지로 갈 수 있어요.'],
 ['공매도 잔고','빌려서 판 뒤 아직 갚지 않은 주식 수예요. 한 달에 두 번 발표돼요.'],
 ['공매도 거래 비율','그날 거래 중 공매도 주문의 비율이에요. 시장 조성 거래도 섞여 있어 높게 나오는 편이에요.'],
 ['다 갚는 데 걸리는 일수','공매도 잔고 ÷ 하루 평균 거래량. 길수록 공매도가 한꺼번에 되사기(숏 스퀴즈) 어려워요.'],
 ['매집 신호 (베타)','1만 주 이상이면서 천 주 단위로 딱 떨어지는 큰 체결이 30분 안에 반복되거나, 1만 주 이상 체결이 똑같은 수량(예: 13,245주)으로 2번 이상 반복된 것을 표시해요. 체결 목록을 못 받을 때는 가격은 그대로인데 1분 거래량만 크게 터진 분이 30분 안에 반복된 것을 봐요. 누가 샀는지는 알 수 없어요.'],
 ['프리마켓 · 애프터마켓','미국 정규장(한국 시간 밤 11시 30분~새벽 6시, 서머타임엔 1시간 빠름) 앞뒤의 거래 시간이에요.'],
 ['$1 미만 연속','나스닥은 종가가 30거래일 연속 $1 미만이면 상장요건 미달 통지를 보내요. 보통 180일 안에 10거래일 연속 $1 이상으로 회복해야 하고, 못 하면 주식병합이나 상장폐지로 이어져요. $0.10 이하가 10거래일 연속이면 바로 상장폐지 결정 대상이에요.'],
 ['Form 144','회사 임원이나 대주주가 주식을 팔 계획이라고 내는 신고예요. 실제로 판 건 Form 4로 알려요.'],
 ['13D · 13G','어떤 투자자가 회사 지분 5% 이상을 갖게 되면 내는 신고예요. 13D는 경영 참여 가능, 13G는 단순 투자예요.'],
 ['거래 정지','뉴스 발표 대기(T1), 나스닥 정보 요청(T12), SEC 정지(H10) 같은 사유로 거래가 멈춘 것이에요. 변동성 일시정지(LULD)는 짧게 자주 걸리는 5분 정지예요.'],
 ['Reg SHO 지정','결제 불이행(판 주식을 제때 넘기지 못한 거래)이 5거래일 연속 일정 규모를 넘은 종목 목록이에요. 13거래일 넘게 이어지면 강제 상환 의무가 생겨요.'],
 ['결제 불이행 (FTD)','판 쪽이 정해진 날까지 주식을 넘기지 못한 양이에요. SEC가 반달마다 발표해서 한두 주 늦게 나와요. 많이 쌓이면 무차입 공매도 논란이나 숏 스퀴즈 이야기가 나오기도 해요.'],
 ['급등 후 급락 이력','3거래일 안에 +50% 넘게 오른 뒤 10거래일 안에 고점보다 50% 넘게 떨어진 구간이에요. 흔히 \'설거지\'라고 부르는 모양이에요. 고점 무렵 증자 서류가 있었는지도 같이 보여줘요.'],
 ['나스닥 지정','나스닥이 붙이는 상태 표시예요. 보고서 지연, 상장요건 미달 같은 문제가 있으면 표시돼요.'],
];
const shorty=f=>f.pl===3||(f.sipct!=null&&f.sipct>=T.si)||(f.sho&&f.sho.n>=5)?1:0;
const pumpy=f=>f.pdn>=2?1:0;
const dly=f=>delistHi(f)?1:0;
function accPage(){
 const r=F.filter(f=>f.al>=2||f.alday||(f.accw&&f.accw.some(w=>w.lvl>=2))).sort((a,b)=>(b.al||0)-(a.al||0)||(b.alday||0)-(a.alday||0));
 $('accl').innerHTML=r.length?r.map(f=>{const ws=f.accw||[];return `<li><div><a href="#s-${esc(f.k)}"><b class="f">${esc(f.k)}</b></a> <span class="mut">${esc(f.ko||f.n)}</span><div style="margin-top:4px">${ws.map(w=>`<span class="wch w${w.lvl}" title="큰 체결 ${w.n}건">${kt(w.w)}</span>`).join('')}</div></div><div style="text-align:right">${ac(f)}<small class="mut" style="display:block">${chg(f)||''}${f.acc?' · '+wl(f.acc.w):''}</small></div></li>`}).join('')
  :`<li class="mut">${D.open?'지금은 매집 신호가 뜬 종목이 없어요.':'미국 장이 열리면(한국 시간 밤 11시 30분, 서머타임엔 10시 30분) 30분마다 새로 확인해요. 지금은 오늘 쌓인 신호가 없어요.'}</li>`;
}
function find(v){v=String(v||'').trim();if(!v)return null;const u=v.toUpperCase(),l=v.toLowerCase();return BY[u]||F.find(f=>(f.ko&&f.ko.includes(v))||f.n.toLowerCase().includes(l))}
function card(f,v){
 if(!f){$('card').innerHTML=v?`<p class="mut" style="margin-top:18px">'${esc(v)}'는 스톡시 대상 종목에 없어요. 시총이 1억 달러를 넘었거나, 나스닥 상장 목록에 없거나, 시총 정보가 없을 수 있어요.</p>`:'<p class="mut" style="margin-top:18px">티커나 회사 이름을 넣어 보세요.</p>';return}
 const a=f.acc,fl=(byCik[f.cik]||[]).map(i=>item(i,false)).join('');
 const ws=f.accw||[];
 const tl=ws.length?`<div style="margin:8px 0 4px">${ws.map(w=>`<span class="wch w${w.lvl}" title="큰 체결 ${w.n}건">${kt(w.w)}</span>`).join('')}</div>`:'';
 const isV=a&&a.kind==='v';
 const accb=a?`<div class="accb${a.lvl>=2?'':' none'}"><b>${a.lvl>=2?AL[a.lvl]:(isV?'조용한 거래량 급증 ':'큰 정수 체결 ')+a.n+(isV?'분':'건')+' (매집 신호 기준 미만)'} · ${esc(wl(a.w))} <span class="mut">(베타)</span></b>
  ${isV?`<div class="mut">한국 시간 · 1분봉 기준 · 가격은 1% 안쪽으로만 움직였는데 거래량이 오늘 보통(1분 ${(a.base||0).toLocaleString()}주)의 8배·1만 주 이상 터진 분 ${a.n}번 · 합계 ${a.sum.toLocaleString()}주 · 오르거나 같은 가격으로 끝난 분 ${a.up}% · 그 30분 거래량 ${a.all.toLocaleString()}주 중</div>`:`<div class="mut">한국 시간 · 1만 주 이상 큰 체결 ${a.n}건 · 합계 ${a.sum.toLocaleString()}주 · 직전보다 같거나 높은 가격 ${a.up}% · 같은 크기 ${a.rep[0].toLocaleString()}주 ${a.rep[1]}번${a.same?` · <b>똑같은 수량 ${a.same[0].toLocaleString()}주 ${a.same[1]}번 반복</b>`:''} · 그 30분 체결 ${a.all}건 중</div>`}
  ${tl}<div class="mut" style="font-size:12px">칸 색: 초록 진함 = 강한 매집 신호, 초록 테두리 = 매집 신호, 회색 = 큰 체결 적음, 흰색 = 없음 · 오늘 신호 ${f.alday||0}칸</div>
  <table class="tt"><tr><th>시각</th><th>${isV?'1분 종가':'가격'}</th><th>${isV?'1분 거래량':'주수'}</th></tr>${a.ex.map(x=>`<tr><td>${kt(x[0])}${String(x[0]).length>5?String(x[0]).slice(5):''}</td><td>${px(x[1])}</td><td>${x[2].toLocaleString()}</td></tr>`).join('')}</table></div>`
  :`<div class="accb none"><b>매집 신호 없음 <span class="mut">(베타)</span></b>${tl}<div class="mut">${ws.length?'확인한 30분 칸에서 큰 정수 체결을 찾지 못했어요.':f.tabs!=null?'오늘 많이 움직인 상위 200개에 들지 않아 확인하지 않았거나, 체결 기록을 받지 못했어요.':'주가 데이터가 없어 확인하지 않았어요.'}</div></div>`;
 $('card').innerHTML=`<div class="card"><div class="ch"><div class="nm">${logo(f).replace('class="lg"','class="lg big2"')}<div><div class="tk2">${esc(f.k)}${f.ko?` <span class="ko2">${esc(f.ko)}</span>`:''}</div><div class="mut">${esc(f.n)}${f.ind?' · '+esc(f.ind):''}${f.s?` · <b class="dn">나스닥 지정: ${esc(f.s)}</b>`:''}</div></div></div>
  <div style="text-align:right"><div class="big ${f.tchg>=0?'up':'dn'}">${f.tchg!=null?(f.tchg>=0?'+':'')+f.tchg.toFixed(1)+'%':'–'}</div><div class="mut">${px(f.tpx)} · ${esc(f.tlab||'주가 데이터 없음')}${f.drng!=null&&!D.open?` · 일중 변동폭 ${f.drng.toFixed(0)}%`:''}</div></div></div>
  ${flags(f)}
  <div class="mut" style="margin-top:6px">실시간이 아니라 ${esc(D.updated)} (한국 시간) 갱신 기준이에요.</div>
  <div class="acts"><button class="chip my" data-my="${esc(f.k)}" aria-pressed="${my.includes(f.k)}">${my.includes(f.k)?'♥ 내 종목':'♡ 내 종목'}</button>${P?`<button class="chip wb" data-w="${esc(f.k)}" aria-pressed="${watch.includes(f.k)}">${watch.includes(f.k)?'★ 알림 받는 중':'☆ 관심 종목 알림'}</button>`:''}<button class="chip" data-cp="${esc(f.k)}">링크 복사</button>${calOf(f.k).some(e=>e.d>=today&&e.t!=='catq')?`<button class="chip" data-ics="${esc(f.k)}">일정을 캘린더에</button>`:''}</div><div class="amsg" id="cmsg"></div>
  ${spark(f)}
  <div style="margin-top:12px"><label for="memo" class="mut" style="font-size:13px;font-weight:700">내 메모 <span style="font-weight:400">(이 기기에만 저장돼요)</span></label>
  <textarea id="memo" data-k="${esc(f.k)}" rows="2" placeholder="예: 12/15 병합 후 다시 보기, 2달러 위에서는 조심" style="width:100%;margin-top:4px;font:15px 'Noto Sans KR',system-ui,sans-serif;padding:8px 10px;border:1px solid var(--line);background:var(--bg);color:var(--ink);resize:vertical">${esc(memoOf(f.k))}</textarea></div>
  ${accb}
  ${f.dl>=2?`<div class="dzb d3"><div class="dzh"><span class="dzl">유상증자 위험 높음</span></div>
   <ul>${(f.dr||[]).map(x=>`<li>${esc(x)}</li>`).join('')}</ul>
   ${spk(f)?`<div class="spk"><b>급등 중</b> ${spk(f)} · 유상증자 위험이 높은 종목은 급등 직후 증자 공시가 나오는 일이 많아요</div>`:''}
   <div class="mut" style="font-size:13px">현금이 얼마나 남았는지, 증자할 수단(선반 등록·증자 서류)이 있는지, 워런트 물량이 많은지를 보고 근거가 여럿 겹친 종목에만 표시해요. 증자를 한다는 예고가 아니에요.</div></div>`
   :spk(f)?`<div class="spk" style="margin-top:14px"><b>급등 중</b> ${spk(f)}</div>`:''}
  ${pdBlock(f)}
  ${pennyBlock(f)}
  ${dilCalc(f)}
  <div class="cg">
   <div><b>PER</b><span class="v2">${x2(f.per,'배')||f.perx||'–'}</span><div class="mut">${f.ni!=null?'순이익 '+(f.ni<0?'-':'')+usd(Math.abs(f.ni))+' · '+ym(f.nid):'데이터 없음'}</div></div>
   <div><b>PBR</b><span class="v2">${x2(f.pbr,'배')||f.pbrx||'–'}</span><div class="mut">${f.eq!=null?'자본 '+(f.eq<0?'-':'')+usd(Math.abs(f.eq))+' · '+ym(f.eqd):'데이터 없음'}</div></div>
   <div><b>PSR</b><span class="v2">${x2(f.psr,'배')||'–'}</span><div class="mut">${f.rev!=null?'매출 '+usd(f.rev)+' · '+ym(f.revd):'데이터 없음'}</div></div>
   <div><b>ROE</b><span class="v2">${f.roe!=null?f.roe.toFixed(1)+'%':'–'}</span><div class="mut">최근 연간 순이익 ÷ 자본</div></div>
   <div><b>거래량</b><span class="v2">${f.tv?nf(f.tv)+'주':'–'}</span><div class="mut">${f.tvl?'거래대금 '+usd(f.tvl):''}${f.rv?' · 평소의 '+f.rv+'배':''}</div></div>
   <div><b>시총</b><span class="v2">${usd(f.cap)}</span><div class="mut">${f.src==='cap'?'오늘':'유통시총 '+ym(f.cd)}</div></div>
   <div><b>현금</b><span class="v2">${usd(f.cash)}</span><div class="mut">${f.cashp!=null?`시총의 ${Math.round(f.cashp)}% · `:''}${f.cashd?ym(f.cashd):'데이터 없음'}</div></div>
   <div><b>워런트</b><span class="v2">${f.warp!=null?Math.round(f.warp)+'%':'–'}</span><div class="mut">${f.warp!=null?nf(f.war)+'주 · '+ym(f.ward):'신고 데이터 없음'}${f.nw?` · 최근 공시 +${nf(f.nw)}주`:''}</div></div>
   ${(()=>{const o=(D.items||[]).filter(i=>i.k===f.k&&i.op).sort((a,b)=>b.d.localeCompare(a.d))[0]||(f.op?{op:f.op,d:f.opd}:null);if(!o)return '';const g=f.tpx?(f.tpx/o.op-1)*100:null;
    return `<div><b>최근 공모·사모가</b><span class="v2">$${o.op<1?o.op.toFixed(4).replace(/0+$/,''):o.op.toFixed(2)}</span><div class="mut">${fd(o.d).slice(5)} 공시${g!=null?` · 지금 주가는 공모가보다 <b class="${g>=0?'up':'dn'}">${g>=0?'+':''}${g.toFixed(0)}%</b>`:''}</div></div>`})()}
   <div><b>공매도 잔고</b><span class="v2">${f.sipct!=null?f.sipct.toFixed(1)+'%':'–'}</span><div class="mut">${f.si!=null?md(f.sid)+' 기준':'데이터 없음'}${f.sr!=null?` · 거래 비율 ${Math.round(f.sr)}%`:''}</div></div>
   <div><b>공매도 몰림 신호</b><span class="v2">${f.pl?SL[f.pl]:'해당 없음'}</span><div class="mut">${f.pl?esc(f.pr.join(' · ')):''}</div></div>
   <div><b>호재·악재</b><span class="v2">${f.nf?`악재 ${f.neg||0} · 호재 ${f.pos||0}`:'공시 없음'}</span><div class="mut">최근 ${D.days}일</div></div>
  </div>
  <div class="sec"><h2>최근 공시</h2>${fl?`<ul class="fl">${fl}</ul>`:`<p class="mut">최근 ${D.days}일 동안 공시가 없어요.</p>`}
  <p class="mut"><a href="https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK=${esc(f.cik)}" target="_blank" rel="noopener">SEC 공시 전체 보기</a> · <a href="https://www.nasdaq.com/market-activity/stocks/${esc(f.k.toLowerCase())}" target="_blank" rel="noopener">nasdaq.com</a> · <a href="https://www.tradingview.com/symbols/NASDAQ-${esc(f.k)}/" target="_blank" rel="noopener">트레이딩뷰 차트</a> · <a href="https://finviz.com/quote.ashx?t=${esc(f.k)}" target="_blank" rel="noopener">Finviz</a></p></div></div>`;
}
const go=v=>{const f=find(v);location.hash=f?'s-'+f.k:'search';if(!f)card(null,v)};
$('ss').addEventListener('submit',e=>{e.preventDefault();go($('sq').value)});
$('howto').appendChild($('how'));
function route(){
 const h=location.hash.replace('#','')||'home';let v=h.startsWith('s-')?'search':h;
 if(!['home','search','list','news','acc','cal','score','my','cmp','terms','alert','pro'].includes(v))v='home';
 document.querySelectorAll('[data-v]').forEach(s=>s.hidden=s.dataset.v!==v);
 document.querySelectorAll('#nav a,.tabbar a').forEach(a=>a.getAttribute('href')==='#'+v?a.setAttribute('aria-current','page'):a.removeAttribute('aria-current'));
 try{$('more').open=false;$('sheet').hidden=true;$('tmore').setAttribute('aria-expanded','false')}catch(e){}
 const cur=document.querySelector('#nav a[aria-current=page]');if(cur&&$('nav').scrollWidth>$('nav').clientWidth){try{cur.scrollIntoView({block:'nearest',inline:'center'})}catch(e){}}
 if(h.startsWith('s-')){const f=BY[h.slice(2).toUpperCase()];$('sq').value=f?f.k:'';card(f,h.slice(2));if(f)seen(f.k)}else if(v==='search')recUI();else if(v==='search'&&!$('card').innerHTML)card(null,'');
 scrollTo(0,0);
}
addEventListener('hashchange',route);
$('pp').textContent=D.pro.price;$('pyr').textContent=D.pro.year?`1년 결제는 ${D.pro.year}`:'';
const proNote=()=>{const on=opt.includes('p');$('pnot').setAttribute('aria-pressed',on);$('pnot').textContent=on?'Pro 출시 알림 신청됨 ✓':'Pro 나오면 알림 받기'};proNote();
$('pnot').onclick=async()=>{try{window.goatcounter&&goatcounter.count&&goatcounter.count({path:'pro-interest',title:'Pro 관심',event:true})}catch(e){}
 if(!opt.includes('p')){if(!await turnOn('pmsg'))return;opt=(opt+'p').split('').sort().join('');await save();$('pmsg').textContent='Pro가 나오면 알림으로 알려 드릴게요.'}
 else{opt=opt.replace('p','');await save();$('pmsg').textContent='Pro 출시 알림을 껐어요.'}proNote()};
$('pbtn').innerHTML=D.pro.url?`<a class="pb2" href="${esc(D.pro.url)}" target="_blank" rel="noopener">Pro 신청하기</a>`:'<span class="pb2" aria-disabled="true">준비 중이에요</span>';
$('card').addEventListener('click',async e=>{const b=e.target.closest('[data-w]');if(!b)return;await toggleW(b.dataset.w,'cmsg');const f=BY[b.dataset.w];b.setAttribute('aria-pressed',watch.includes(f.k));b.textContent=watch.includes(f.k)?'★ 알림 받는 중':'☆ 관심 종목 알림'});
$('alv').addEventListener('click',async e=>{const b=e.target.closest('button');if(!b)return;
 if(b.dataset.on){await turnOn('amsg')}else if(b.dataset.o){const x=b.dataset.o;if(!opt.includes(x)&&!await turnOn('amsg'))return;opt=opt.includes(x)?opt.replace(x,''):(opt+x).split('').sort().join('');await save()}else if(b.dataset.rm){await toggleW(b.dataset.rm,'amsg')}
 alertView()});
F.forEach(f=>{f.dlst=(delistHi(f)?10000:0)+(f.b1||0)+(f.pdn||0)*5||null});
fltUI();
$('cgo').addEventListener('click',cmpView);$('cq').addEventListener('keydown',e=>{if(e.key==='Enter')cmpView()});
$('card').addEventListener('input',e=>{if(e.target.id==='dca'||e.target.id==='dcp')dcRun();if(e.target.id==='memo'){const k=e.target.dataset.k,v=e.target.value.slice(0,500);if(v)memos[k]=v;else delete memos[k];ls('sx_memo',JSON.stringify(memos))}});
$('calf').addEventListener('click',e=>{const b=e.target.closest('[data-cf]');if(b){calF=b.dataset.cf;calView()}
 if(e.target.id==='icsAll'){const ev=(D.cal||[]).filter(CALG[calF][1]).filter(x=>x.d>=today&&x.t!=='catq').slice(0,300);if(ev.length)icsDl(ev,'stocksi_일정.ics')}});
$('hl').addEventListener('click',e=>{const b=e.target.closest('[data-mv]');if(b){mvDir=b.dataset.mv;home()}});
$('flt').addEventListener('change',e=>{const k=e.target.dataset.k;if(k){FL[k]=e.target.value;page=0;table()}});
$('flt').addEventListener('click',e=>{const b=e.target.closest('[data-x]');if(b){FL[b.dataset.x]=!FL[b.dataset.x];b.setAttribute('aria-pressed',FL[b.dataset.x]);page=0;table()}if(e.target.id==='csv')csv()});
$('card').addEventListener('toggle',e=>{if(e.target.tagName==='DETAILS')dcRun()},true);
$('card').addEventListener('click',async e=>{const m=e.target.closest('[data-my]');if(m){const k=m.dataset.my;my=my.includes(k)?my.filter(x=>x!==k):[k,...my];ls('sx_my',JSON.stringify(my));m.setAttribute('aria-pressed',my.includes(k));m.textContent=my.includes(k)?'♥ 내 종목':'♡ 내 종목';myView();myStrip();feed()}
 const ic=e.target.closest('[data-ics]');if(ic){icsDl(calOf(ic.dataset.ics).filter(x=>x.d>=today&&x.t!=='catq'),`stocksi_${ic.dataset.ics}.ics`)}
 const c=e.target.closest('[data-cp]');if(c){const u=location.href.split('#')[0]+'#s-'+c.dataset.cp;try{await navigator.clipboard.writeText(u);say('cmsg','링크를 복사했어요.')}catch(_){say('cmsg','복사가 막혀 있어요. 주소창의 주소를 복사해 주세요: '+u)}}});
$('myv').addEventListener('click',e=>{const b=e.target.closest('[data-rmmy]');if(b){my=my.filter(x=>x!==b.dataset.rmmy);ls('sx_my',JSON.stringify(my));myView()}});
addEventListener('keydown',e=>{if(e.key==='/'&&!/INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName)){e.preventDefault();location.hash='search';setTimeout(()=>$('sq').focus(),50)}});
$('termv').innerHTML=TERMS.map(([t,d])=>`<div><dt>${esc(t)}</dt><dd>${esc(d)}</dd></div>`).join('');
head();table();feed();home();accPage();calView();scoreView();myView();alertView();route();
}
</script></body></html>
"""

if __name__ == "__main__":
    main()
