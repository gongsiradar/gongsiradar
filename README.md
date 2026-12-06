# 스톡시

시가총액 1억 달러 미만 나스닥 기업의 공시를 한국어로 짧게 요약하고(호재·악재 강도),
주가 변동성, 현금, 워런트, 공매도 잔고와 몰림 신호를 함께 보여주는 사이트예요. 매일 자동으로 갱신돼요.

한 번 만드는 데 기업 수에 따라 10~20분쯤 걸려요 (주가와 공시 본문을 하나씩 받기 때문이에요).

## 인터넷에 올리는 방법 (GitHub Pages, 무료)

1. **github.com 가입** (만 13세 이상). 부모님께 알리고 함께 하세요.
2. 오른쪽 위 **+ → New repository**
   - Repository name: `gongsiradar`
   - **Public** 선택 (무료 계정은 공개 저장소만 사이트로 올릴 수 있어요)
   - **Create repository**
3. 파일 올리기
   - **uploading an existing file** 링크를 눌러 `radar.py`, `README.md`를 끌어다 놓고 **Commit changes**
   - **Add file → Create new file**을 누르고, 이름 칸에 `.github/workflows/update.yml`을 그대로 입력
     (`/`를 치면 폴더가 자동으로 만들어져요). 아래 칸에 `update.yml` 내용을 붙여넣고 **Commit changes**
4. 이메일 숨겨서 넣기: **Settings → Secrets and variables → Actions → New repository secret**
   - Name: `SEC_UA`
   - Secret: `Stocksi 내이메일@gmail.com`
   - 여기 넣은 값은 다른 사람에게 보이지 않아요. 코드에는 이메일을 절대 적지 마세요.
5. **Settings → Pages → Build and deployment → Source**를 **GitHub Actions**로 바꾸기
6. **Actions** 탭 → **스톡시 업데이트** → **Run workflow** → 초록색 버튼
7. 10분쯤 뒤 초록 체크가 뜨면 완료. 주소는 `https://내아이디.github.io/gongsiradar/`

이후에는 한국 시간 화~토 오후 3시 17분(본장 종가 뒤)에 전체 갱신, 미국 장중에는 30분마다 가격·매집 신호 갱신이 자동으로 돌아가요.

## 사이트를 닫아도 오는 알림 켜기 (OneSignal, 무료)

1. onesignal.com 가입 (이용약관상 나이 조건이 있으면 부모님 계정으로) → **New App/Website** → 이름 `스톡시` → **Web** 선택
2. **Typical Site**를 고르고 Site Name `스톡시`, Site URL `https://gongsiradar.github.io` (뒤에 `/gongsiradar`는 빼요)
3. Auto Resubscribe 켜기, Default Icon은 비워 둬도 돼요 → 저장. 코드 붙여넣기 화면은 건너뛰어도 돼요(이미 들어 있어요)
4. **Settings → Keys & IDs**에서 두 값을 복사해 GitHub Secrets에 넣기
   - Name `ONESIGNAL_APP_ID` = App ID
   - Name `ONESIGNAL_KEY` = **Add Key**로 만든 REST API 키 (`os_v2_`로 시작)
5. Actions에서 **Run workflow** 한 번 → 사이트 메뉴에 **알림**이 켜져요

- 관심 종목(최대 5개): 호재·악재 이상 공시는 하루 1번, 매집 신호는 장중 30분마다
- 모아 받기: 강한 호재·악재 공시 요약(하루 1번), 매집 신호 요약(30분마다)
- 아이폰은 사파리에서 **공유 → 홈 화면에 추가**한 뒤 그 아이콘으로 열어야 받을 수 있어요 (iOS 16.4 이상)
- 알림을 처음 켠 날은 이미 지난 공시로 알림이 쏟아지지 않게 기록만 하고, 다음 날부터 새 공시를 보내요

## 실패했을 때

Actions 탭에서 빨간 X를 누르고 **사이트 만들기** 단계를 열면 오류 메시지가 보여요.
그 메시지를 복사해서 물어보세요. (이메일이 보이면 가리고요)

로그에 `※ 오늘 시가총액을 받지 못해`나 `※ 주가를 받지 못했어요`가 보이면 nasdaq.com이 GitHub 서버의 접속을 막은 거예요.
이때는 해외 기업과 변동성이 빠지니 알려 주세요.

## 데이터 출처와 주의

- SEC EDGAR: 공시 목록, 재무 데이터(XBRL). 공공 데이터예요.
- FINRA: 공매도 잔고(한 달에 두 번)와 일별 공매도 거래량. FINRA 데이터는 비상업적 이용 기준으로 안내돼 있어요.
- Nasdaq: 상장 목록, 시가총액, 과거 주가. nasdaq.com 데이터는 이용약관이 있어서, 유료·상업 서비스로 운영하려면 정식 시세 데이터 계약이 필요해요.
- 공시 요약과 긍정·부정 표시는 단어·문장 패턴으로 자동으로 만든 것이라 틀릴 수 있어요.
- 투자 권유가 아니에요. 숫자는 지연·누락·오류가 있을 수 있어요.
