"""Sends what happens around my work in other people's public repositories to a Discord channel. See README.md.

    python3 notify.py github|codeberg

The logs of a public repository are public: only counts and reasons of failures are printed, never a title, a name or an address.
"""
from datetime import timedelta
import os
import re
import sys

from forges import BLUE, BOT, TALK, Codeberg, GitHub, moment
from web import GONE, Problem, call

FORGES = {'github': (GitHub, 'NOTIFICATIONS_TOKEN'), 'codeberg': (Codeberg, 'CODEBERG_TOKEN')}
WEBHOOK = r'https://(?:(?:canary|ptb)\.)?discord(?:app)?\.com/api/(?:v\d+/)?webhooks/\d+/[\w-]+'
LAG = timedelta(minutes=5)  # A notification appears a little after its event.
TAGS = r'</?(?:a|b|blockquote|br|code|details|div|em|h\d|hr|i|img|kbd|li|ol|p|picture|pre|source|span|strong|sub|summary|sup|table|tbody|td|th|thead|tr|ul)\b[^>]{0,500}>'


class Runs:
    """The earlier runs of this workflow are the memory: nothing else has to be stored."""

    def __init__(self, env):
        self.headers = {'Authorization': f'Bearer {env["GITHUB_TOKEN"]}'}
        self.repository = f'{GitHub.api}/repos/{env["GITHUB_REPOSITORY"]}'
        self.this, _ = call('this run', f'{self.repository}/actions/runs/{env["GITHUB_RUN_ID"]}', self.headers)

    def before(self, status):
        found, _ = call('earlier runs', f'{self.repository}/actions/workflows/{self.this["workflow_id"]}/runs?status={status}&per_page=30', self.headers)
        return [r for r in found['workflow_runs'] if moment(r['created_at']) < moment(self.this['created_at'])]

    def window(self):
        """From the last run that succeeded to this one. So the next run sends what a failed one could not."""
        until = moment(self.this['created_at'])
        return max((moment(r['created_at']) for r in self.before('success')), default=until - timedelta(hours=1)) - LAG, until - LAG

    def untold(self):
        """The first failure in a row, and once a day after that."""
        last = max(self.before('completed'), key=lambda r: moment(r['created_at']), default=None)
        return not last or last['conclusion'] != 'failure' or moment(last['created_at']).date() < moment(self.this['created_at']).date()

    def days_left(self, now):
        """GitHub switches the schedule of a public repository off after 60 days without a change."""
        return 60 - (now - moment(call('repository', self.repository, self.headers)[0]['pushed_at'])).days


def plain(text, length=200):
    """Somebody else wrote it: no hidden links, no pictures, no quotes, no formatting."""
    text = re.sub(r'<!--.*?(?:-->|\Z)', ' ', (text or '')[:20000], flags=re.S)
    text = re.sub(r'^\s*>.*$', ' ', text, flags=re.M)
    text = ' '.join(re.sub(TAGS, ' ', re.sub(r'!?\[([^\[\]]{0,300})\]\([^()\s]{0,1000}\)', r'\1', text), flags=re.I).split())
    return re.sub(r'https?://[\w./?=&%#:~+@-]+|[\\`*_~|<>\[\]]|^[#-]', lambda m: m[0] if m[0].startswith('http') else '\\' + m[0], text if len(text) <= length else text[:length - 1] + '…')


def card(forge, thread, events, after, until):
    """What Discord shows of one thread, or None. Every event belongs to exactly one run, by its own time."""
    new = sorted((e for e in events if after < e.at <= until and e.who != forge.me and not (e.role == BOT and e.what in TALK)), key=lambda e: e.at)
    lines, length = [], 0
    for index, e in enumerate(new):
        who = f' · {e.role} **{plain(e.who, 40)}**'.replace('  ', ' ') if e.who else f' ({plain(e.role, 60)})'
        line = f'{e.what}{who} · [보기]({e.link})' + (f'\n> {words}' if (words := plain(e.words)) else '')
        length += len(line) + 1
        if length > 3000:
            lines.append(f'… 외 {len(new) - index}건')
            break
        lines.append(line)
    if not new:
        if thread.reason is None or not after < thread.updated <= until or any(thread.updated - LAG <= e.at <= thread.updated for e in events):
            return None  # Told by another run, or my own action.
        lines = [f'🔔 {thread.reason or "새 소식"}']
    place = thread.repo + (f'#{thread.number}' if thread.number else '')
    color = next((e.color for e in reversed(new) if e.color != BLUE), BLUE)
    return dict(title=f'{place} {thread.title}'.replace('](', '] (')[:200], url=thread.url, description='\n'.join(lines), color=color, footer=dict(text=f'{forge.name} · {place}'))


def news(forge, after, until):
    failed = {(thread.repo, thread.number): (thread, event) for thread, event in forge.failures()}
    for thread in reversed(forge.threads(after)):
        events = [event for _, event in filter(None, [failed.pop((thread.repo, thread.number), None)])]
        if thread.number:
            try:
                events += forge.events(thread, after - 2 * LAG)
            except Problem as problem:
                if problem.status not in GONE and until - after < timedelta(hours=6):
                    raise  # The next run tries again, but one thread must not stop the others for ever.
            except (AttributeError, KeyError, TypeError, ValueError) as e:
                print('One thread was not understood:', type(e).__name__)
        yield card(forge, thread, events, after, until)
    for thread, event in failed.values():
        yield card(forge, thread, [event], after, until)


def messages(cards):
    """Discord takes at most 10 cards and 6000 characters in one message."""
    group, length = [], 0
    for c in cards:
        size = len(c['title']) + len(c['description']) + len(c['footer']['text'])
        if group and (len(group) == 10 or length + size > 5500):
            yield group
            group, length = [], 0
        group.append(c)
        length += size
    if group:
        yield group


def send(webhook, **message):
    return call('Discord', f'{webhook}?wait=true', body=message | dict(allowed_mentions=dict(parse=[])))


def main(name, env=os.environ):
    forge, needed = FORGES[name]
    webhook = env.get('DISCORD_WEBHOOK', '').strip().rstrip('/').removesuffix('/github')
    by_hand = env.get('GITHUB_EVENT_NAME') == 'workflow_dispatch' and env.get('QUIET') != 'true'
    if missing := [key for key in (needed, 'DISCORD_WEBHOOK') if not env.get(key, '').strip()]:
        print('Not set up yet, missing:', *missing)
        return int(by_hand)
    if not re.fullmatch(WEBHOOK, webhook):
        print('DISCORD_WEBHOOK is not the address of a Discord webhook.')
        return 1
    runs = Runs(env)
    try:
        forge = forge(env)
        after, until = runs.window()
        cards = [c for c in news(forge, after, until) if c]
        left = runs.days_left(until) if after.date() != until.date() else 60
        if by_hand:
            send(webhook, content=f'{forge.name}와 연결됐어요. 새 소식이 생기면 여기로 보낼게요.')
        for group in messages(cards):
            try:
                send(webhook, embeds=group)
            except Problem as problem:
                if problem.status != 400:
                    raise
                send(webhook, content='표시하지 못한 소식이 있어요.\n' + '\n'.join(f'<{c["url"]}>' for c in group))
        if left <= 7:
            send(webhook, content=f'⚠️ {max(left, 0)}일 뒤에 이 알림이 멈춰요. GitHub은 공개 저장소가 60일 동안 그대로면 예약 실행을 꺼요. {env["GITHUB_REPOSITORY"]}의 README.md를 고쳐 저장하면 60일 늘어나요.')
    except Exception as e:
        if runs.untold():
            reason = '토큰이 만료됐거나 권한이 모자라요.' if getattr(e, 'status', 0) in (401, 403) else '다음 실행이 다시 시도해요.'
            send(webhook, content=f'❌ {FORGES[name][0].name} 알림을 읽지 못했어요. {reason} 다시 될 때까지 하루에 한 번만 알려요.')
        raise
    print(f'{len(cards)} with news')
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main(sys.argv[1]))
    except Problem as problem:
        sys.exit(f'Failed: {problem}')
    except Exception as e:  # Its text could contain an address or a title.
        trace = e.__traceback__
        while trace.tb_next:
            trace = trace.tb_next
        sys.exit(f'Failed: {type(e).__name__} in {os.path.basename(trace.tb_frame.f_code.co_filename)}, line {trace.tb_lineno}')
