"""Sends what happens around my work in other people's public repositories, or in one repository of my own, to a Discord channel. See README.md.

    python3 notify.py github|codeberg|project

The logs of a public repository are public: only counts and reasons of failures are printed, never a title, a name or an address.
"""
from datetime import timedelta
from functools import partial
import json
import os
import re
import sys

from bot import Bot
from forges import APPROVED, BLUE, BOT, CHANGES, CLOSED, KOREA, MAINTAINER, MERGED, REOPENED, TALK, Codeberg, GitHub, moment
from project import Project
from web import GONE, Problem, call

FORGES = {'github': (GitHub, 'NOTIFICATIONS_TOKEN'), 'codeberg': (Codeberg, 'CODEBERG_TOKEN'), 'project': (Project, 'PROJECT_TOKEN', 'PROJECT_REPOSITORY')}
WEBHOOK = r'https://(?:(?:canary|ptb)\.)?discord(?:app)?\.com/api/(?:v\d+/)?webhooks/\d+/[\w-]+'
RECENT = timedelta(days=90)  # What was opened earlier and is still open has mostly been forgotten.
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


def frame(forge, thread, lines, color=BLUE):
    place = thread.repo + (f'#{thread.number}' if thread.number else '')
    return dict(title=f'{place} {thread.title}'.replace('](', '] (')[:200], url=thread.url, description='\n'.join(lines), color=color, footer=dict(text=f'{forge.name} · {place}'))


def told(forge, events, after, until):
    return sorted((e for e in events if after < e.at <= until and e.who != forge.me and not (e.role == BOT and e.what in TALK)), key=lambda e: e.at)


def write(events, dated=False):
    lines, length = [], 0
    for index, e in enumerate(events):
        who = f' · {e.role} **{plain(e.who, 40)}**'.replace('  ', ' ') if e.who else f' ({plain(e.role, 60)})'
        line = (f'{e.at.astimezone(KOREA):%Y-%m-%d} ' if dated else '') + f'{e.what}{who} · [보기]({e.link})' + (f'\n> {words}' if (words := plain(e.words)) else '')
        length += len(line) + 1
        if length > 3000:
            lines.append(f'… 외 {len(events) - index}건')
            break
        lines.append(line)
    return lines


def state(events, until):
    """How things stand after these events, or None if they do not say. Everybody can approve, so only a maintainer's review counts."""
    found = [e for e in events if e.at <= until and ((e.what, e.color) in (MERGED, CLOSED, REOPENED) or (e.what, e.color) in (APPROVED, CHANGES) and e.role == MAINTAINER)]
    last = max(found, key=lambda e: (e.what == MERGED[0], e.at), default=None)
    return last and (f'{last.what} ({last.at.astimezone(KOREA):%Y-%m-%d})', last.color)


def card(forge, thread, events, after, until):
    """What Discord shows of one thread, or None. Every event belongs to exactly one run, by its own time."""
    new = told(forge, events, after, until)
    lines = write(new)
    if not new:
        if thread.reason is None or not after < thread.updated <= until or any(thread.updated - LAG <= e.at <= thread.updated for e in events):
            return None  # Told by another run, or my own action.
        lines = [f'🔔 {thread.reason or "새 소식"}']
    return frame(forge, thread, lines, next((e.color for e in reversed(new) if e.color != BLUE), BLUE))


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
        yield thread, card(forge, thread, events, after, until), thread.now or state([e for e in events if after < e.at], until)
    for thread, event in failed.values():
        yield thread, card(forge, thread, [event], after, until), None


def opened(forge, after, until, existing):
    """Like an event, every opening belongs to one run. existing: also what I opened lately and is still open."""
    threads = {t.url: t for t in [t for t in forge.opened(after) if after < t.updated <= until] + ([t for t in forge.opened() if t.updated > until - RECENT] if existing else [])}
    return [frame(forge, t, [f'🌱 {t.reason}']) for t in sorted(threads.values(), key=lambda t: t.updated)]


def history(forge, addresses, after, until):
    """For each address: its message, what earlier runs would have told as one card, and how things stand. Of somebody else's, only what came after my first word."""
    for thread in sorted(forge.chosen(addresses), key=lambda t: t.updated):
        events = forge.events(thread, thread.updated - LAG)
        start = thread.updated - LAG if thread.reason.startswith('내가 연') else min((e.at for e in events if e.who == forge.me), default=until)
        old = told(forge, events, start, after)
        yield frame(forge, thread, [f'🌱 {thread.reason}']), old and frame(forge, thread, write(old, dated=True)), state(events, until)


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


def show(post, group):
    try:
        post(embeds=group)
    except Problem as problem:
        if problem.status != 400:
            raise
        post(content='표시하지 못한 소식이 있어요.\n' + '\n'.join(f'<{c["url"]}>' for c in group))


def gather(bot, past, mine, new):
    """A message for each pull request and issue, its news in the thread. Returns what the channel has to take, because a thread was deleted for example."""
    left = []
    there = [p for p in past if bot.first.get(p[0]['url'], {}).get('thread')]  # A thread has its history already, or it began without one.
    for first, *_ in there:
        bot.rename(first)
    past = [p for p in past if p not in there]
    for url, first, news, now in [(p[0]['url'], *p) for p in past] + [(c['url'], c, None, None) for c in mine] + [(url, None, c, now) for url, c, now in new]:
        try:
            if first:
                bot.open(first)
            if news:
                show(partial(bot.post, bot.thread(news)), [news])
            if now and url in bot.first:  # My own merge is no news, but the message shows it.
                bot.mark(url, *now)
        except Problem as problem:
            if problem.status not in (400, 404):
                raise
            left.append(news or first)
    return left


def wanted(env):
    """The addresses typed in at the start by hand. They are read from the file of the event, because the log shows every variable."""
    if env.get('GITHUB_EVENT_NAME') != 'workflow_dispatch' or not env.get('GITHUB_EVENT_PATH'):
        return ''
    with open(env['GITHUB_EVENT_PATH'], encoding='utf-8') as file:
        return (json.load(file).get('inputs') or {}).get('history') or ''


def main(name, env=os.environ):
    forge, *needed = FORGES[name]
    webhook = env.get('DISCORD_WEBHOOK', '').strip().rstrip('/').removesuffix('/github')
    by_hand = env.get('GITHUB_EVENT_NAME') == 'workflow_dispatch' and env.get('QUIET') != 'true'
    if missing := [key for key in (*needed, 'DISCORD_WEBHOOK') if not env.get(key, '').strip()]:
        print('Not set up yet, missing:', *missing)
        return int(by_hand)
    if not re.fullmatch(WEBHOOK, webhook):
        print('DISCORD_WEBHOOK is not the address of a Discord webhook.')
        return 1
    runs = Runs(env)
    try:
        forge = forge(env)
        after, until = runs.window()
        found = [(thread, c, now) for thread, c, now in news(forge, after, until) if c or now]
        new = [(thread.url, c, now) for thread, c, now in found if thread.number]
        has_bot = bool(env.get('DISCORD_BOT_TOKEN', '').strip())
        mine = opened(forge, after, until, env.get('EXISTING') == 'true') if has_bot else []
        past = list(history(forge, wanted(env), after, until)) if has_bot else []
        left = runs.days_left(until) if after.date() != until.date() else 60
        bot = Bot(env, webhook) if has_bot and (by_hand or past or mine or new) else None
        if bot:
            bot.read({c['url'] for c in [p[0] for p in past] + mine} | {url for url, *_ in new})  # Before anything is sent: here it shows whether the bot works.
        if by_hand:
            send(webhook, content=f'{forge.name}와 연결됐어요. 새 소식이 생기면 여기로 보낼게요.')
        cards = [c for thread, c, _ in found if c and not (bot and thread.number)] + (gather(bot, past, mine, new) if bot else [])
        for group in messages(cards):
            show(partial(send, webhook), group)
        if left <= 7:
            send(webhook, content=f'⚠️ {max(left, 0)}일 뒤에 이 알림이 멈춰요. GitHub은 공개 저장소가 60일 동안 그대로면 예약 실행을 꺼요. {env["GITHUB_REPOSITORY"]}의 README.md를 고쳐 저장하면 60일 늘어나요.')
    except Exception as e:
        if runs.untold():
            what, reason = f'{FORGES[name][0].name} 알림을 읽지 못했어요.', '다음 실행이 다시 시도해요.'
            if getattr(e, 'what', '') == Bot.name:
                what = f'디스코드 봇이 {FORGES[name][0].name} 소식을 보내지 못했어요.'
                if e.status in GONE + (401,):
                    reason = '봇의 토큰과 권한, 그리고 서버에 초대했는지 확인해 주세요.'
            elif getattr(e, 'status', 0) in (401, 403):
                reason = '토큰이 만료됐거나 권한이 모자라요.'
            send(webhook, content=f'❌ {what} {reason} 다시 될 때까지 하루에 한 번만 알려요.')
        raise
    print(f'{sum(bool(c) for _, c, _ in found)} with news' + (f', {bot.made} new messages' if bot else ''))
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
