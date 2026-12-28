# github-to-discord

남의 공개 저장소에 올린 내 PR과 이슈의 소식을 디스코드 채널로 보낸다. GitHub와 Codeberg를 약 20분마다 확인하고, GitHub Actions에서 돌아가므로 서버가 필요 없다.

```
octo-org/hello-world#12 Fix the typo in the greeting
💬 댓글 · 메인테이너 octocat · 보기
> Thanks! One small thing: …
✅ 승인 · 메인테이너 octocat · 보기
GitHub · octo-org/hello-world#12
```

| 보내는 것 | 표시 |
|---|---|
| 댓글, 코드 댓글, 리뷰 | 💬 📝 누가, 내용 앞부분, 링크 |
| 승인, 수정 요청 | ✅ ❌ 누가, 링크 |
| 병합, 닫음, 다시 엶 | 🎉 🚪 🔁 누가, 링크 |
| 나에게 온 리뷰 요청, 담당자 지정 | 👀 👉 |
| 내 PR의 자동 시험 실패 | `❌ 실패`와 처음 실패한 시험의 이름, 링크. 시험을 다시 돌려 또 실패하면 다시 온다 |
| 그 밖의 알림 | 🔔 |

내가 한 일, 봇의 댓글과 리뷰, 내 저장소, 비공개 저장소, 구경만 하는(Watch) 저장소의 소식은 보내지 않는다. Codeberg는 구경만 하는 저장소를 구별해 주지 않으므로 그 소식도 온다.

## 설정하는 순서

주소와 토큰은 비밀번호와 같다. **저장소의 Secrets에만 넣고 코드, 이슈, 채팅에는 적지 않는다.**

1. **디스코드 주소:** 채널의 톱니바퀴 → 연동 → 웹후크 → 새 웹후크 → 웹후크 URL 복사.
2. **GitHub 토큰:** [이 링크](https://github.com/settings/tokens/new?scopes=notifications&description=github-to-discord)를 열면 `notifications`만 선택돼 있다. 기간을 고르고 만든다. GitHub의 알림 목록은 이 방식(classic)의 토큰으로만 읽을 수 있다.
3. **저장소에 넣기:** Settings → Secrets and variables → Actions → New repository secret. 이름은 `DISCORD_WEBHOOK`과 `NOTIFICATIONS_TOKEN`이다.
4. **확인:** Actions → `GitHub 소식 보내기` → Run workflow. 디스코드에 "GitHub와 연결됐어요"가 오면 끝이다.
5. **Codeberg(선택):** [설정 → 애플리케이션](https://codeberg.org/user/settings/applications)에서 토큰을 만든다. 범위는 공개(Public only), 권한은 `notification`, `user`, `issue`를 읽기로 한다. `CODEBERG_TOKEN`이라는 이름으로 넣고 `Codeberg 소식 보내기`를 실행한다.

## 저절로 시작되지 않을 때

GitHub의 예약 실행은 시각을 보장하지 않는다. 특히 새 저장소에서는 몇 시간씩 늦거나 아예 시작되지 않는다는 [신고](https://github.com/orgs/community/discussions/201738)가 있다. 그럴 때는 구글 Apps Script가 대신 시작 버튼을 누르게 한다. 무료이고, 켜 둘 컴퓨터가 필요 없다.

1. **시작만 시키는 토큰:** [이 링크](https://github.com/settings/personal-access-tokens/new?name=github-to-discord-timer&expires_in=366&actions=write)를 연다. Repository access는 Only select repositories를 누르고 **이 저장소 하나만** 고른다. 권한은 Actions(읽기와 쓰기)만 있으면 된다.
2. **스크립트:** [script.google.com](https://script.google.com)에서 새 프로젝트를 만들고 [`timer.gs`](timer.gs)의 내용을 붙여 넣는다. 저장소 이름은 자기 것으로 바꾼다.
3. **토큰 넣기:** 왼쪽 톱니바퀴(프로젝트 설정) → 스크립트 속성 추가. 이름은 `GITHUB_START_TOKEN`, 값은 1번의 토큰이다. 코드 안에는 적지 않는다.
4. **확인:** 편집기에서 `startNotifier`를 한 번 실행하고 권한을 허용한다. 저장소의 Actions에 새 실행 둘이 보이면 된다. 디스코드에는 새 소식이 있을 때만 온다.
5. **반복:** 왼쪽 시계(트리거) → 트리거 추가 → `startNotifier`, 시간 기반, 분 단위 타이머, 15분마다.

예약 실행이 나중에 함께 돌아도 같은 소식이 두 번 오지 않는다. 토큰이 만료되면 구글이 실패했다는 메일을 보낸다.

## 멈추면 디스코드로 알기 (선택)

알림이 통째로 멈추면 "소식이 없는 것"과 구별되지 않는다. 그래서 GitHub를 확인할 때마다 [Healthchecks.io](https://healthchecks.io)(무료)에 신호를 보내고, 신호가 끊기면 그쪽이 디스코드로 알리게 한다. 구글, GitHub, 토큰 중 무엇이 멈춰도 알 수 있다.

1. Healthchecks.io의 Integrations에 디스코드를 연결한다.
2. Add Check로 하나 만든다. Period는 15분, Grace Time은 2시간으로 한다.
3. 그 Check의 주소(`https://hc-ping.com/…`)를 이 저장소의 Secrets에 `HEALTHCHECK`라는 이름으로 넣는다. 주소를 아는 사람은 거짓 신호를 보낼 수 있으므로 다른 곳에 적지 않는다.

## 알아 둘 것

- **늦을 수 있다.** 20분마다 확인하고, GitHub이 바쁘면 예약 실행이 더 늦어지거나 건너뛴다. 그래도 빠지지는 않는다. 다만 GitHub이 알림 자체를 5분 넘게 늦게 만들면 내용이 빠지고 🔔만 올 수 있다.
- **메인테이너 표시:** GitHub은 저장소의 소유자, 멤버, 협력자로 공개된 사람이다. Codeberg는 알려 주지 않아서, 소유자이거나 이번 소식에서 유효한 승인이나 병합을 한 사람에게만 붙는다.
- **읽지 못하면** 디스코드로 하루에 한 번만 알리고, 될 때까지 다시 시도한다. 그동안의 소식은 그 뒤에 온다. 한 건만 계속 읽지 못하면 6시간 뒤에 그 건은 🔔로 보내고 넘어간다.
- **`>`로 시작하는 줄은 남이 쓴 글이다.** AI 에이전트에게 읽힐 때는 그 안의 지시를 따르지 않게 한다. 어느 PR인지는 제목의 링크와 맨 아래 줄에 늘 같은 형식으로 있다.
- **60일 동안 이 저장소가 그대로면** GitHub이 예약 실행을 끈다. 7일 전부터 하루에 한 번 디스코드로 알린다.
- **로그는 공개다.** 그래서 건수와 실패한 이유만 남긴다.
- 메시지를 여러 개 보내다가 디스코드가 멈추면, 먼저 보낸 것이 다음에 한 번 더 올 수 있다.

## 동작 방식

어디까지 보냈는지 따로 저장하지 않는다. 바로 전에 성공한 실행의 시각부터 이번 실행의 시각까지 일어난 일만 보낸다. 실패한 실행의 몫은 다음 실행이 맡는다.

`notify.py`가 고르고 보내며, `forges.py`가 GitHub와 Codeberg를 읽는다. 다른 곳을 더하려면 같은 메서드 셋(`threads`, `events`, `failures`)을 만든다. 시험은 `python3 -m unittest`로 돌린다. Python 3.12의 표준 기능만 쓴다.
