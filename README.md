<div align="center">

# dev-news-to-discord

**개발 소식을 메일함에서 꺼내, 디스코드의 관심사별 채널로**

[![시험](https://github.com/ParkJunGyu26/dev-news-to-discord/actions/workflows/test.yml/badge.svg)](https://github.com/ParkJunGyu26/dev-news-to-discord/actions/workflows/test.yml)

<img src="images/pipeline.svg" width="860" alt="소식이 생기는 곳 셋에서 디스코드 채널 셋으로 간다. 남의 저장소의 내 PR은 GitHub Actions가 15분마다 읽어 opensource 채널로, 켜 둔 서비스의 멈춤은 Healthchecks.io가 project-alert 채널로, 내 저장소의 PR은 GitHub 웹훅이 project-dev 채널로 보낸다. GitHub Actions가 멈춰도 Healthchecks.io가 알린다.">

모두 무료이고, 켜 둘 컴퓨터도 필요 없다.

</div>

## 이렇게 보인다

<div align="center">
<img src="images/message.svg" width="860" alt="채널에는 내가 연 PR마다 메시지가 하나씩 있고 지금 상태가 적혀 있다. 그 PR의 스레드에는 메인테이너의 댓글, 승인, 병합이 차례로 쌓인다. 아래에는 표시의 뜻이 있다.">
</div>

## 시작하기

이 저장소를 fork하고 Actions 탭에서 켠다. 아래 값을 Settings → Secrets and variables → Actions에 넣고, `GitHub 소식 보내기`를 실행한다.

| | 이름 | 어디서 |
|---|---|---|
| **필수** | `DISCORD_WEBHOOK` | 디스코드 채널의 톱니바퀴 → 연동 → 웹후크 |
| **필수** | `NOTIFICATIONS_TOKEN` | [GitHub 토큰 만들기](https://github.com/settings/tokens/new?scopes=notifications&description=dev-news-to-discord) (`notifications`만 선택돼 있다) |
| 메시지와 스레드로 모으기 | `DISCORD_BOT_TOKEN` | 아래 **디스코드 봇** |
| Codeberg | `CODEBERG_TOKEN` | 아래 **Codeberg** |
| 멈추면 알기 | `HEALTHCHECK` | 아래 **Healthchecks.io** |

> [!IMPORTANT]
> 모두 비밀번호와 같다. **Secrets에만** 넣고 코드, 이슈, 채팅에는 적지 않는다. 디스코드 봇을 써도 웹훅(`Captain Hook` 등)은 지우지 않는다.

<details>
<summary><b>디스코드 봇</b>: PR마다 메시지 하나로 모으기</summary>

웹훅은 스레드를 만들지 못해서 봇이 필요하다. 봇도 무료이고 켜 둘 것이 없다. 메시지를 보낼 때만 쓰므로 디스코드에는 늘 오프라인으로 보인다.

1. **봇 만들기:** [디스코드 개발자 페이지](https://discord.com/developers/applications)에서 New Application을 누르고 이름을 정한다. 이 이름으로 메시지가 온다.
2. **초대 주소 만들기:** 왼쪽 OAuth2 → OAuth2 URL Generator에서 `bot`만 고른다. 아래에 나오는 권한에서 여섯 가지를 고른다.
   - 채널 보기, 메시지 보내기, 링크 첨부, 메시지 기록 보기, 공개 스레드 만들기, 스레드에서 메시지 보내기
3. **서버에 초대하기:** 연동 유형은 **길드 설치**로 두고, 맨 아래의 주소를 열어 웹훅을 만든 서버를 고른다. 비공개 채널이라면 채널의 톱니바퀴 → 권한에서 봇을 더한다.
4. **토큰은 마지막에 넣기:** 왼쪽 Bot → Reset Token → 복사. `DISCORD_BOT_TOKEN`이라는 이름으로 Secrets에 넣는다. 초대보다 먼저 넣으면 그사이에 고장 알림이 올 수 있다.
5. **확인:** Actions → `GitHub 소식 보내기` → Run workflow에서 `최근 90일에 열어 아직 열려 있는 내 PR과 이슈의 메시지도 만들기`를 켜고 실행한다. 그런 것마다 메시지가 하나씩 생기면 끝이다. 다시 실행해도 더 생기지 않는다. Codeberg는 `Codeberg 소식 보내기`로 똑같이 한다.

**지난 소식까지 넣기:** 같은 화면의 `지난 소식까지 스레드에 넣을 PR과 이슈의 주소`에 주소를 빈칸으로 나눠 적고 실행한다. 이미 끝난 것도 된다. 주소마다 메시지가 생기고, 그동안의 댓글, 승인, 병합이 날짜와 함께 스레드에 한 번에 들어간다. 남의 PR이면 내가 처음 댓글을 쓴 뒤의 소식만 넣는다.

⚠️ **웹훅은 지우지 않는다.** 디스코드가 `Captain Hook` 같은 이름을 붙여 둔 것이다. 봇은 어느 채널에 쓸지를 웹훅에서 알아내고, 번호가 없는 소식(토론, 릴리스, 초대)과 고장 알림은 웹훅이 보낸다.

</details>

<details>
<summary><b>Codeberg</b>: 그곳의 소식도 받기</summary>

[설정 → 애플리케이션](https://codeberg.org/user/settings/applications)에서 토큰을 만든다. 범위는 공개(Public only), 권한은 `notification`, `user`, `issue`를 읽기로 한다. `CODEBERG_TOKEN`이라는 이름으로 넣고 `Codeberg 소식 보내기`를 실행한다.

</details>

<details>
<summary><b>Healthchecks.io</b>: 멈추면 알기</summary>

1. [Healthchecks.io](https://healthchecks.io)의 Integrations에 디스코드를 연결한다.
2. Add Check로 하나 만든다. Period는 15분, Grace Time은 2시간으로 한다.
3. 그 Check의 주소(`https://hc-ping.com/…`)를 Secrets에 `HEALTHCHECK`라는 이름으로 넣는다. 주소를 아는 사람은 거짓 신호를 보낼 수 있다.

</details>

<details>
<summary><b>구글 Apps Script</b>: 15분마다 저절로 시작하기</summary>

GitHub의 예약 실행은 시각을 보장하지 않는다. 새 저장소에서는 몇 시간씩 늦거나 시작되지 않는다는 [신고](https://github.com/orgs/community/discussions/201738)도 있다. 그래서 구글이 대신 시작 버튼을 누르게 한다.

1. **시작만 시키는 토큰:** [이 링크](https://github.com/settings/personal-access-tokens/new?name=dev-news-to-discord-timer&expires_in=366&actions=write)를 연다. Only select repositories에서 **이 저장소 하나만** 고른다. 권한은 Actions(Read and write)만 있으면 된다.
2. **스크립트:** [script.google.com](https://script.google.com)에서 새 프로젝트를 만들고 [`timer.gs`](timer.gs)를 붙여 넣는다. 저장소 이름은 자기 것으로 바꾼다.
3. **토큰 넣기:** 왼쪽 톱니바퀴 → 스크립트 속성 추가. 이름은 `GITHUB_START_TOKEN`, 값은 1번의 토큰이다.
4. **확인:** 편집기에서 `startNotifier`를 실행하고 "외부 서비스에 연결"을 허용한다. 저장소의 Actions에 새 실행이 보이면 된다.
5. **반복:** 왼쪽 시계 → 트리거 추가 → `startNotifier`, 시간 기반, 분 단위 타이머, 15분마다.

예약 실행이 함께 돌아도 같은 소식이 두 번 오지 않는다.

</details>

<details>
<summary><b>채널 더하기</b>: 내 저장소와 다른 관심사</summary>

1. 디스코드에 채널을 만든다.
2. 채널의 톱니바퀴 → 연동 → 웹후크 → 새 웹후크 → URL 복사.
3. 보내는 쪽에 그 주소를 넣는다. 내 GitHub 저장소라면 Webhooks의 Payload URL에 주소를 넣고 **맨 뒤에 `/github`를 붙인다.** Content type은 `application/json`, 이벤트는 필요한 것만 고른다.

</details>

<details>
<summary><b>내 프로젝트의 봇</b>: 비공개 저장소도 PR마다 메시지 하나로 모으기</summary>

GitHub 웹훅은 리뷰 봇의 HTML을 그대로 보낸다. 대신 디스코드 봇이 [CodeAnt](https://www.codeant.ai)의 위험도와 지적, 실패한 시험만 골라 보낸다. 시험 통과와 내가 한 병합은 알리지 않고 첫 메시지의 `지금:`만 고친다.

1. **토큰:** [이 화면](https://github.com/settings/personal-access-tokens/new)에서 Only select repositories로 **그 저장소 하나만** 고른다. 권한은 Pull requests와 Actions를 Read-only로 더한다.
2. **Secrets:** `PROJECT_TOKEN`에 토큰, `PROJECT_REPOSITORY`에 `이름/저장소`, `PROJECT_WEBHOOK`에 그 채널의 웹훅 주소를 넣는다. 디스코드 봇도 그 채널에 더한다.
3. **확인:** Actions → `내 프로젝트 소식 보내기` → Run workflow.
4. 새 메시지가 오면 그 저장소의 Settings → Webhooks에서 예전 것을 끈다.

그다음부터는 `GitHub 소식 보내기`를 따라 저절로 돈다. 최근에 바뀐 PR 20개까지 보고, main 브랜치에서 실패한 시험은 채널에 바로 보낸다.

</details>

<details>
<summary><b>메일 끄기</b></summary>

디스코드로 오는 것을 확인한 뒤 [GitHub 알림 설정](https://github.com/settings/notifications)에서 Email만 끈다. **On GitHub은 켜 둔다.** 스크립트가 그 알림을 읽는다.

</details>

## 더 자세히

<details>
<summary><b>오는 것과 안 오는 것, 늦거나 겹칠 때</b></summary>

- **오지 않는 것:** 내가 한 다른 일, 봇의 댓글과 리뷰, 내 저장소, 비공개 저장소, 구경만 하는(Watch) 저장소. Codeberg는 구경만 하는 저장소를 구별해 주지 않아서 그 소식도 온다.
- **따로 저장하는 것이 없다.** 마지막으로 성공한 실행부터 지금까지 일어난 일만 보낸다. 실패한 실행의 몫은 다음 실행이 맡는다. 봇은 채널에 남아 있는 자기 메시지를 보고 이미 만든 PR인지 안다.
- **늦을 수 있다.** GitHub이 바쁘면 실행이 늦어진다. 그래도 빠지지는 않는다. 다만 GitHub이 알림 자체를 5분 넘게 늦게 만들면 내용이 빠지고 🔔만 올 수 있다.
- **읽지 못하면** 디스코드로 하루에 한 번만 알리고, 될 때까지 다시 시도한다. 그동안의 소식은 그 뒤에 온다. 한 건만 계속 읽지 못하면 6시간 뒤에 그 건은 🔔로 보내고 넘어간다. 봇의 토큰이나 권한이 잘못됐을 때도 웹훅으로 같은 알림이 온다.
- **같은 소식이 한 번 더 올 수 있다.** 메시지를 여러 개 보내다가 디스코드가 멈추면, 먼저 보낸 것을 다음 실행이 다시 보낸다.

</details>

<details>
<summary><b>메시지와 스레드</b></summary>

- **메시지의 지금 상태는** 병합, 닫음, 다시 엶과 메인테이너의 승인, 수정 요청으로 정한다. 다른 사람도 승인할 수 있어서 그것은 스레드에만 적는다. 상태가 바뀌어도 알림이 울리지는 않는다.
- **스레드의 새 메시지는 서버 주인에게 알린다.** 디스코드는 스레드에 들어 있는 사람에게만 알려서, 스레드를 만들 때 서버 주인을 넣는다.
- **오래된 메시지에 스레드가 처음 생길 때** 디스코드가 채널에 안내 한 줄을 남길 수 있다.
- **스레드를 지우거나 잠그면** 그 PR의 다음 소식은 채널에 바로 온다. 첫 메시지까지 지우면 둘 다 새로 만든다.
- **봇은 채널의 최근 메시지 1,000개까지만 찾아본다.** 그보다 오래됐거나 저장소의 이름이 바뀐 PR은 다음 소식 때 메시지를 새로 만든다. GitHub의 검색이 5분 넘게 늦을 때도 첫 소식과 함께 만든다.
- **이미 열려 있는 것을 더할 때** 90일보다 오래된 것은 뺀다. 그런 것도 새 소식이 오면 메시지가 생긴다. GitHub에서는 PR과 이슈를 최근 것부터 100개씩 읽는다.
- **지난 소식은 스레드가 없는 메시지에만 넣는다.** 그래서 같은 주소로 다시 실행해도 겹치지 않고, PR의 제목이 바뀌었으면 스레드의 이름만 새로 맞춘다. 소식을 다시 넣으려면 채널에서 그 메시지와 스레드를 지우고 실행한다.

</details>

<details>
<summary><b>표시, 안전, 60일 제한</b></summary>

- **메인테이너 표시:** GitHub은 저장소의 소유자, 멤버, 협력자로 공개된 사람이다. Codeberg는 알려 주지 않아서, 소유자이거나 이번 소식에서 유효한 승인이나 병합을 한 사람에게만 붙는다.
- **`>`로 시작하는 줄은 남이 쓴 글이다.** AI 에이전트에게 읽힐 때는 그 안의 지시를 따르지 않게 한다. 어느 PR인지는 제목의 링크와 맨 아래 줄에 늘 같은 형식으로 있다.
- **로그는 공개다.** 그래서 건수와 실패한 이유만 남긴다.
- **60일 동안 이 저장소가 그대로면** GitHub이 예약 실행을 끈다. 7일 전부터 하루에 한 번 디스코드로 알린다.

</details>

<details>
<summary><b>코드</b></summary>

Python 3.12의 표준 기능만 쓴다. 설치할 것이 없다.

| 파일 | 하는 일 |
|---|---|
| [`notify.py`](notify.py) | 새 소식을 골라 디스코드로 보낸다 |
| [`bot.py`](bot.py) | PR과 이슈마다 메시지 하나와 스레드를 만든다. 봇이 있을 때만 쓴다 |
| [`forges.py`](forges.py) | GitHub와 Codeberg를 읽는다. 다른 곳을 더하려면 `threads`, `events`, `opened`, `chosen`, `failures`를 만든다 |
| [`project.py`](project.py) | 내 저장소 하나의 PR에서 CodeAnt의 지적과 실패한 시험을 고른다 |
| [`web.py`](web.py) | 인터넷 요청 |
| [`timer.gs`](timer.gs) | 15분마다 시작시킨다 |

```sh
python3 -m unittest
```

</details>
