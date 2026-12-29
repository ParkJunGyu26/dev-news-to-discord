<div align="center">

# dev-news-to-discord

**개발 소식을 메일함에서 꺼내, 디스코드의 관심사별 채널로**

[![시험](https://github.com/ParkJunGyu26/dev-news-to-discord/actions/workflows/test.yml/badge.svg)](https://github.com/ParkJunGyu26/dev-news-to-discord/actions/workflows/test.yml)

<img src="images/channels.svg" width="680" alt="메일함에 섞이던 세 가지 소식이 디스코드의 채널 셋으로 나뉜다. 오픈소스 기여는 이 저장소의 스크립트가, 내 프로젝트는 GitHub 웹훅이, 켜 둔 서비스는 Healthchecks.io가 보낸다.">

</div>

개발 소식은 개인 메일과 섞이고, 서로 다른 일의 알림이 한 줄로 쌓인다. 그래서 **받는 곳은 디스코드 하나로 모으고, 채널은 관심사마다 나눈다.** 모두 무료이고, 켜 둘 컴퓨터도 필요 없다.

## 관심사마다 채널 하나

| 관심사 | 보내는 방법 |
|---|---|
| **오픈소스 기여:** 다른 사람의 저장소에 올린 내 PR과 이슈 | 이 저장소의 스크립트. GitHub와 Codeberg를 함께 읽는다 |
| **내 프로젝트:** PR과 코드 리뷰 | 내 저장소의 Settings → Webhooks |
| **켜 둔 서비스:** 멈춤과 복구 | [Healthchecks.io](https://healthchecks.io)의 디스코드 연결 |

웹훅은 저장소의 관리자만 걸 수 있다. 그래서 **다른 사람의 저장소 소식**에는 따로 스크립트가 필요하고, 이 저장소의 코드가 그 일을 한다.

<details>
<summary><b>새 관심사 더하기</b></summary>

1. 디스코드에 채널을 만든다.
2. 채널의 톱니바퀴 → 연동 → 웹후크 → 새 웹후크 → URL 복사.
3. 보내는 쪽에 그 주소를 넣는다. 내 GitHub 저장소라면 Webhooks의 Payload URL에 주소를 넣고 **맨 뒤에 `/github`를 붙인다.** Content type은 `application/json`, 이벤트는 필요한 것만 고른다.

</details>

<details>
<summary><b>메일 끄기</b></summary>

디스코드로 오는 것을 확인한 뒤 [GitHub 알림 설정](https://github.com/settings/notifications)에서 Email만 끈다. **On GitHub은 켜 둔다.** 스크립트가 그 알림을 읽는다.

</details>

## 오픈소스 소식의 모양

<div align="center">
<img src="images/message.svg" width="620" alt="디스코드에 오는 메시지의 예: 메인테이너 octocat이 댓글을 쓰고 승인했다">
</div>

**누가, 무엇을 했는지**와 **링크**만 온다.

[디스코드 봇](#더하기)을 더하면 **PR이나 이슈 하나에 메시지도 하나다.** 내가 PR이나 이슈를 열면 링크가 담긴 메시지가 채널에 오고, 그 뒤의 댓글, 승인, 병합 같은 소식은 모두 그 메시지의 스레드로 간다. 메시지에는 `지금: 🎉 병합 (2026-12-29)`처럼 지금 상태가 적힌다. 봇이 없으면 소식마다 채널에 메시지가 온다.

### 어떻게 오나

<div align="center">
<img src="images/flow.svg" width="680" alt="구글 Apps Script가 15분마다 GitHub Actions를 시작한다. GitHub Actions는 내 PR과 이슈의 새 소식만 골라 디스코드로 보내고 Healthchecks.io에 신호를 남긴다. 신호가 끊기면 Healthchecks.io가 디스코드로 알린다.">
</div>

- **따로 저장하는 것이 없다.** 마지막으로 성공한 실행부터 지금까지 일어난 일만 보낸다. 실패한 실행의 몫은 다음 실행이 맡는다. 봇은 채널에 남아 있는 자기 메시지를 보고 이미 만든 PR인지 안다.
- **멈추면 티가 난다.** 소식이 없는 것인지 고장 난 것인지 헷갈리지 않게, 신호가 끊기면 따로 알린다.

### 무엇이 오나

| 온다 | 표시 |
|---|---|
| 내가 PR이나 이슈를 엶 | 🌱 봇이 있을 때만 |
| 댓글, 코드 댓글, 리뷰 | 💬 📝 |
| 승인, 수정 요청 | ✅ ❌ |
| 병합, 닫음, 다시 엶 | 🎉 🚪 🔁 |
| 나에게 온 리뷰 요청, 담당자 지정 | 👀 👉 |
| 내 PR의 자동 시험 실패 | ❌ 처음 실패한 시험의 이름과 함께 |
| 그 밖의 알림 | 🔔 |

**오지 않는다:** 내가 한 다른 일, 봇의 댓글과 리뷰, 내 저장소, 비공개 저장소, 구경만 하는(Watch) 저장소. Codeberg는 구경만 하는 저장소를 구별해 주지 않아서 그 소식도 온다.

## 오픈소스 채널 시작하기

> [!IMPORTANT]
> 주소와 토큰은 비밀번호와 같다. **저장소의 Secrets에만** 넣고 코드, 이슈, 채팅에는 적지 않는다.

이 저장소를 fork하고 Actions 탭에서 켠 다음, 아래 셋이면 된다.

1. **디스코드 주소:** 채널의 톱니바퀴 → 연동 → 웹후크 → 새 웹후크 → URL 복사. `DISCORD_WEBHOOK`이라는 이름으로 넣는다.
2. **GitHub 토큰:** [이 링크](https://github.com/settings/tokens/new?scopes=notifications&description=dev-news-to-discord)에서 만든다. `notifications`만 선택돼 있다. `NOTIFICATIONS_TOKEN`이라는 이름으로 넣는다.
3. **확인:** Actions → `GitHub 소식 보내기` → Run workflow. 디스코드에 "GitHub와 연결됐어요"가 오면 끝이다.

넣는 곳은 Settings → Secrets and variables → Actions → New repository secret이다.

### 더하기

<details>
<summary><b>PR마다 메시지 하나로 모으기</b> (디스코드 봇)</summary>

웹훅은 스레드를 만들지 못해서 봇이 필요하다. 봇도 무료이고 켜 둘 것이 없다. 메시지를 보낼 때만 쓰므로 디스코드에는 늘 오프라인으로 보인다.

1. **봇 만들기:** [디스코드 개발자 페이지](https://discord.com/developers/applications)에서 New Application을 누르고 이름을 정한다. 이 이름으로 메시지가 온다.
2. **토큰 넣기:** 왼쪽 Bot → Reset Token → 복사. `DISCORD_BOT_TOKEN`이라는 이름으로 Secrets에 넣는다. 같은 화면의 다른 설정은 그대로 둔다.
3. **서버에 초대하기:** 왼쪽 General Information에서 Application ID를 복사한다. 아래 주소의 `애플리케이션_ID`를 그 숫자로 바꿔서 열고, 웹훅을 만든 서버를 고른다.

   ```
   https://discord.com/oauth2/authorize?client_id=애플리케이션_ID&scope=bot&permissions=309237730304
   ```

   필요한 권한 여섯 가지가 골라져 있다: 채널 보기, 메시지 보내기, 링크 첨부, 메시지 기록 보기, 공개 스레드 만들기, 스레드에서 메시지 보내기. 비공개 채널이라면 채널의 톱니바퀴 → 권한에서 봇을 더한다.
4. **확인:** Actions → `GitHub 소식 보내기` → Run workflow에서 `최근 90일에 열어 아직 열려 있는 내 PR과 이슈의 메시지도 만들기`를 켜고 실행한다. 그런 것마다 메시지가 하나씩 생기면 끝이다. 다시 실행해도 더 생기지 않는다. Codeberg는 `Codeberg 소식 보내기`로 똑같이 한다.

**지난 소식까지 넣기:** 같은 화면의 `지난 소식까지 스레드에 넣을 PR과 이슈의 주소`에 주소를 빈칸으로 나눠 적고 실행한다. 이미 끝난 것도 된다. 주소마다 메시지가 생기고, 그동안의 댓글, 승인, 병합이 날짜와 함께 스레드에 한 번에 들어간다. 남의 PR이면 내가 처음 댓글을 쓴 뒤의 소식만 넣는다.

웹훅은 그대로 둔다. 어느 채널인지 알려 주고, 번호가 없는 소식(토론, 릴리스, 초대)과 고장 알림을 보낸다.

</details>

<details>
<summary><b>Codeberg 소식도 받기</b></summary>

[설정 → 애플리케이션](https://codeberg.org/user/settings/applications)에서 토큰을 만든다. 범위는 공개(Public only), 권한은 `notification`, `user`, `issue`를 읽기로 한다. `CODEBERG_TOKEN`이라는 이름으로 넣고 `Codeberg 소식 보내기`를 실행한다.

</details>

<details>
<summary><b>15분마다 저절로 시작하기</b> (구글 Apps Script)</summary>

GitHub의 예약 실행은 시각을 보장하지 않는다. 새 저장소에서는 몇 시간씩 늦거나 시작되지 않는다는 [신고](https://github.com/orgs/community/discussions/201738)도 있다. 그래서 구글이 대신 시작 버튼을 누르게 한다.

1. **시작만 시키는 토큰:** [이 링크](https://github.com/settings/personal-access-tokens/new?name=dev-news-to-discord-timer&expires_in=366&actions=write)를 연다. Only select repositories에서 **이 저장소 하나만** 고른다. 권한은 Actions(Read and write)만 있으면 된다.
2. **스크립트:** [script.google.com](https://script.google.com)에서 새 프로젝트를 만들고 [`timer.gs`](timer.gs)를 붙여 넣는다. 저장소 이름은 자기 것으로 바꾼다.
3. **토큰 넣기:** 왼쪽 톱니바퀴 → 스크립트 속성 추가. 이름은 `GITHUB_START_TOKEN`, 값은 1번의 토큰이다.
4. **확인:** 편집기에서 `startNotifier`를 실행하고 "외부 서비스에 연결"을 허용한다. 저장소의 Actions에 새 실행이 보이면 된다.
5. **반복:** 왼쪽 시계 → 트리거 추가 → `startNotifier`, 시간 기반, 분 단위 타이머, 15분마다.

예약 실행이 함께 돌아도 같은 소식이 두 번 오지 않는다.

</details>

<details>
<summary><b>멈추면 알기</b> (Healthchecks.io)</summary>

1. [Healthchecks.io](https://healthchecks.io)의 Integrations에 디스코드를 연결한다.
2. Add Check로 하나 만든다. Period는 15분, Grace Time은 2시간으로 한다.
3. 그 Check의 주소(`https://hc-ping.com/…`)를 Secrets에 `HEALTHCHECK`라는 이름으로 넣는다. 주소를 아는 사람은 거짓 신호를 보낼 수 있다.

</details>

## 알아 둘 것

<details>
<summary>늦거나 빠질 때, 메인테이너 표시, 스레드, 60일 제한, 공개 로그</summary>

- **늦을 수 있다.** GitHub이 바쁘면 실행이 늦어진다. 그래도 빠지지는 않는다. 다만 GitHub이 알림 자체를 5분 넘게 늦게 만들면 내용이 빠지고 🔔만 올 수 있다.
- **메인테이너 표시:** GitHub은 저장소의 소유자, 멤버, 협력자로 공개된 사람이다. Codeberg는 알려 주지 않아서, 소유자이거나 이번 소식에서 유효한 승인이나 병합을 한 사람에게만 붙는다.
- **읽지 못하면** 디스코드로 하루에 한 번만 알리고, 될 때까지 다시 시도한다. 그동안의 소식은 그 뒤에 온다. 한 건만 계속 읽지 못하면 6시간 뒤에 그 건은 🔔로 보내고 넘어간다. 봇의 토큰이나 권한이 잘못됐을 때도 웹훅으로 같은 알림이 온다.
- **스레드의 새 메시지는 서버 주인에게 알린다.** 디스코드는 스레드에 들어 있는 사람에게만 알려서, 스레드를 만들 때 서버 주인을 넣는다.
- **스레드가 생길 때** 디스코드가 채널에 안내 한 줄을 남길 수 있다.
- **스레드를 지우거나 잠그면** 그 PR의 다음 소식은 채널에 바로 온다. 첫 메시지까지 지우면 둘 다 새로 만든다.
- **봇은 채널의 최근 메시지 1,000개까지만 찾아본다.** 그보다 오래됐거나 저장소의 이름이 바뀐 PR은 다음 소식 때 메시지를 새로 만든다. GitHub의 검색이 5분 넘게 늦을 때도 첫 소식과 함께 만든다.
- **메시지의 지금 상태는** 병합, 닫음, 다시 엶과 메인테이너의 승인, 수정 요청으로 정한다. 다른 사람도 승인할 수 있어서 그것은 스레드에만 적는다. 상태가 바뀌어도 알림이 울리지는 않는다.
- **지난 소식은 스레드가 없는 메시지에만 넣는다.** 그래서 같은 주소로 다시 실행해도 겹치지 않는다. 다시 넣으려면 채널에서 그 메시지와 스레드를 지우고 실행한다.
- **이미 열려 있는 것을 더할 때** 90일보다 오래된 것은 뺀다. 그런 것도 새 소식이 오면 메시지가 생긴다. GitHub에서는 PR과 이슈를 최근 것부터 100개씩 읽는다.
- **`>`로 시작하는 줄은 남이 쓴 글이다.** AI 에이전트에게 읽힐 때는 그 안의 지시를 따르지 않게 한다. 어느 PR인지는 제목의 링크와 맨 아래 줄에 늘 같은 형식으로 있다.
- **60일 동안 이 저장소가 그대로면** GitHub이 예약 실행을 끈다. 7일 전부터 하루에 한 번 디스코드로 알린다.
- **로그는 공개다.** 그래서 건수와 실패한 이유만 남긴다.
- 메시지를 여러 개 보내다가 디스코드가 멈추면, 먼저 보낸 것이 다음에 한 번 더 올 수 있다.

</details>

## 코드

Python 3.12의 표준 기능만 쓴다. 설치할 것이 없다.

| 파일 | 하는 일 |
|---|---|
| [`notify.py`](notify.py) | 새 소식을 골라 디스코드로 보낸다 |
| [`bot.py`](bot.py) | PR과 이슈마다 메시지 하나와 스레드를 만든다. 봇이 있을 때만 쓴다 |
| [`forges.py`](forges.py) | GitHub와 Codeberg를 읽는다. 다른 곳을 더하려면 `threads`, `events`, `opened`, `failures`를 만든다 |
| [`web.py`](web.py) | 인터넷 요청 |
| [`timer.gs`](timer.gs) | 15분마다 시작시킨다 |

```sh
python3 -m unittest
```
