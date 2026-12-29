"""What happened on GitHub and on Codeberg, both in the same form. Another place only needs the same five methods."""
from collections import namedtuple
from datetime import datetime, timedelta, timezone
import re

from web import GONE, Problem, call

Thread = namedtuple('Thread', 'repo number title url updated reason now', defaults=[None])  # number: only of issues and pull requests; reason None: only worth a card if something is found; now: how things stand, if the place says it itself
Event = namedtuple('Event', 'at who role what words link color')
GREEN, RED, BLUE = 0x2DA44E, 0xCF222E, 0x0969DA
KOREA = timezone(timedelta(hours=9))
MAINTAINER, BOT = '메인테이너', '봇'
COMMENT, LINES, REVIEW, APPROVED, CHANGES = ('💬 댓글', BLUE), ('💬 코드 댓글', BLUE), ('📝 리뷰', BLUE), ('✅ 승인', GREEN), ('❌ 수정 요청', RED)
MERGED, CLOSED, REOPENED, ASK_ME, ASSIGN_ME, FAILED = ('🎉 병합', GREEN), ('🚪 닫음', RED), ('🔁 다시 엶', BLUE), ('👀 나에게 리뷰 요청', BLUE), ('👉 나를 담당자로 지정', BLUE), ('❌ 실패', RED)
TALK = {what for what, _ in (COMMENT, LINES, REVIEW, APPROVED, CHANGES)}


def moment(text):
    return datetime.fromisoformat(text.replace('Z', '+00:00'))


def utc(at):
    return at.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def login(user):
    return (user or {}).get('login') or '?'


def event(at, who, role, what, words, link):
    return Event(moment(at), who, role, what[0], words, link, what[1])


def failure(repo, pull, url, link, failed):
    """failed: (time, name) of every failed test. The first one counts, so that the same commit is told once."""
    at, name = min(failed, key=lambda f: moment(f[0]))
    return Thread(repo, str(pull['number']), pull['title'], url, moment(at), ''), event(at, None, name, FAILED, None, link)


def chosen(me, page, read, addresses):
    """The pull requests and issues at these addresses. Those of another place are left to its own workflow."""
    for repo, number in dict.fromkeys(re.findall(re.escape(page) + r'/([\w.-]+/[\w.-]+)/(?:pulls?|issues)/(\d+)', addresses)):
        try:
            found = read(f'/repos/{repo}/issues/{number}')
        except Problem as problem:
            if problem.status not in GONE:
                raise
            print('An address was not found:', problem.status)
            continue
        whose = '연' if login(found['user']).lower() == me.lower() else '참여한'
        yield Thread(repo, number, found['title'], found['html_url'], moment(found['created_at']), f'내가 {whose} {"PR" if found.get("pull_request") else "이슈"}')


def pages(read):
    """All parts of a list, also if the server does not care about the wanted size."""
    seen, page = {}, 1
    while True:
        part = read(page)
        new = {item['id']: item for item in part if item['id'] not in seen}
        seen |= new
        if len(part) < 50 or not new:
            return list(seen.values())
        page += 1


class GitHub:
    name, api = 'GitHub', 'https://api.github.com'
    reasons = {'mention': '나를 부름', 'team_mention': '내 팀을 부름', 'review_requested': '리뷰 요청', 'assign': '담당자로 지정됨', 'security_alert': '보안 경고',
               'invitation': '초대', 'approval_requested': '배포 승인 요청'}
    places = {'Discussion': '/discussions', 'Release': '/releases'}

    def __init__(self, env):
        """The personal token is only used for the list of notifications. The one of the workflow reads the public repositories."""
        self.me = env['GITHUB_REPOSITORY_OWNER']
        self.personal, self.public = env['NOTIFICATIONS_TOKEN'].strip(), env['GITHUB_TOKEN']

    def get(self, what, path, token=None, body=None):
        return call(what, self.api + path, {'Authorization': f'Bearer {token or self.public}', 'Accept': 'application/vnd.github+json', 'X-GitHub-Api-Version': '2022-11-28'}, body)

    def threads(self, since):
        """Also those that were read, because opening GitHub's mail marks them as read. The results of tests come from failures()."""
        found = pages(lambda page: self.get('notifications', f'/notifications?all=true&per_page=50&page={page}&since={utc(since)}', self.personal)[0])
        result = []
        for t in found:
            repo, subject = t['repository'], t['subject']
            if repo.get('private') is not False or login(repo['owner']).lower() == self.me.lower() or t['reason'] in ('subscribed', 'ci_activity'):
                continue
            number = subject['url'].rsplit('/', 1)[1] if subject['type'] in ('PullRequest', 'Issue') and subject.get('url') else None
            page = f'/{"pull" if subject["type"] == "PullRequest" else "issues"}/{number}' if number else self.places.get(subject['type'], '')
            result.append(Thread(repo['full_name'], number, subject['title'], repo['html_url'] + page, moment(t['updated_at']), self.reasons.get(t['reason'], '')))
        return result

    def timeline(self, thread, since):
        """Oldest first; from the last page back to the given time."""
        path = f'/repos/{thread.repo}/issues/{thread.number}/timeline?per_page=100'
        first, headers = self.get('timeline', path)
        last = re.search(r'[?&]page=(\d+)[^>]*>; rel="last"', headers.get('Link') or '')
        found = []
        for page in range(int(last[1]) if last else 1, 0, -1):
            part = first if page == 1 else self.get('timeline', f'{path}&page={page}')[0]
            found = part + found
            if any((at := e.get('created_at') or e.get('submitted_at')) and moment(at) < since for e in part):
                break
        return found

    def events(self, thread, since):
        timeline, lines = self.timeline(thread, since), []
        if '/pull/' in thread.url:
            lines = pages(lambda page: self.get('comments on lines', f'/repos/{thread.repo}/pulls/{thread.number}/comments?per_page=50&page={page}&since={utc(since)}')[0])
        roles = {}
        for e in timeline + lines:
            user = e.get('user') or e.get('actor') or {}
            if user.get('type') == 'Bot':
                roles[login(user)] = BOT
            elif e.get('author_association') in ('OWNER', 'MEMBER', 'COLLABORATOR') or e.get('event') == 'merged':
                roles[login(user)] = MAINTAINER
        sent = {e.get('id'): e.get('submitted_at') for e in timeline if e['event'] == 'reviewed'}  # A comment on a line carries the time of its draft.
        found = [event(sent.get(c.get('pull_request_review_id')) or c['created_at'], login(c['user']), roles.get(login(c['user']), ''), LINES, c['body'], c['html_url']) for c in lines]
        merged = [moment(e['created_at']) for e in timeline if e['event'] == 'merged']
        for e in timeline:
            who, at, words = login(e.get('user') or e.get('actor')), e.get('created_at') or e.get('submitted_at'), e.get('body')
            what = {'commented': COMMENT, 'merged': MERGED, 'reopened': REOPENED}.get(e['event'])
            if e['event'] == 'closed' and not any(abs(moment(at) - m) < timedelta(minutes=1) for m in merged):
                what = CLOSED
            elif e['event'] == 'reviewed':
                what = {'approved': APPROVED, 'changes_requested': CHANGES, 'commented': REVIEW if words else None}.get(e['state'].lower())
            elif e['event'] == 'review_requested' and login(e.get('requested_reviewer')) == self.me:
                what = ASK_ME
            elif e['event'] == 'assigned' and login(e.get('assignee')) == self.me:
                what = ASSIGN_ME
            if what and at:
                found.append(event(at, who, roles.get(who, ''), what, words, e.get('html_url') or thread.url))
        return found

    def chosen(self, addresses):
        return chosen(self.me, 'https://github.com', lambda path: self.get('an address', path)[0], addresses)

    def mine(self, what, which, first, fields):
        """What I opened in other people's public repositories."""
        kind = 'PullRequest' if 'is:pr' in which else 'Issue'
        query = f'query($q:String!){{search(query:$q,type:ISSUE,first:{first}){{nodes{{... on {kind}{{number title url repository{{nameWithOwner}} {fields}}}}}}}}}'
        search = f'{which} is:public archived:false author:{self.me} -user:{self.me}'
        answer, _ = self.get(what, '/graphql', body=dict(query=query, variables=dict(q=search)))
        if errors := answer.get('errors'):
            print(f'{what}: {len(errors)} errors')
        if not (answer.get('data') or {}).get('search'):
            raise Problem(what, 'no answer')
        return filter(None, answer['data']['search']['nodes'])

    def opened(self, since=None):
        """What I opened since then. Without a time: everything of mine that is open now."""
        when = f'created:>={utc(since)} sort:created-asc' if since else 'is:open sort:created-desc'
        for kind, name in (('is:pr', 'PR'), ('is:issue', '이슈')):
            for found in self.mine('what I opened', f'{kind} {when}', 100, 'createdAt'):
                yield Thread(found['repository']['nameWithOwner'], str(found['number']), found['title'], found['url'], moment(found['createdAt']), f'내가 연 {name}')

    def failures(self):
        """The first failed test of the newest commit of each of my open pull requests."""
        checks = '{nodes{... on CheckRun{name result:conclusion at:completedAt} ... on StatusContext{name:context result:state at:createdAt}}}'
        fields = 'commits(last:1){nodes{commit{statusCheckRollup{first:contexts(first:100)' + checks + ' last:contexts(last:100)' + checks + '}}}}'
        for pull in self.mine('test results', 'is:pr is:open sort:updated-desc', 50, fields):
            checks = (pull['commits']['nodes'] or [{'commit': {}}])[0]['commit'].get('statusCheckRollup') or {}
            failed = [(c['at'], c['name']) for part in checks.values() for c in part['nodes'] if c and c.get('at') and c['result'] in ('FAILURE', 'ERROR', 'TIMED_OUT', 'STARTUP_FAILURE')]
            if failed:
                yield failure(pull['repository']['nameWithOwner'], pull, pull['url'], pull['url'] + '/checks', failed)


class Codeberg:
    name, api = 'Codeberg', 'https://codeberg.org/api/v1'

    def __init__(self, env):
        self.token = env['CODEBERG_TOKEN'].strip()
        self.me = login(self.get('account', '/user', True))

    def get(self, what, path, personal=False):
        return call(what, self.api + path, {'Authorization': f'token {self.token}'} if personal else None)[0]

    def threads(self, since):
        found = pages(lambda page: self.get('notifications', f'/notifications?all=true&limit=50&page={page}&since={utc(since)}', True))
        result = []
        for t in found:
            repo, subject = t['repository'], t['subject']
            if repo.get('private') is not False or login(repo['owner']).lower() == self.me.lower():
                continue
            url = subject.get('html_url') or repo['html_url']
            number = re.search(r'/(?:pulls|issues)/(\d+)$', url)
            result.append(Thread(repo['full_name'], number and number[1], subject['title'], url, moment(t['updated_at']), '' if t.get('unread', True) else None))  # Reading one there moves its time.
        return result

    def events(self, thread, since):
        """Codeberg does not say who maintains a repository. It shows in an approval that counts, in a merge and in the owner's name."""
        path, found, maintainers = f'/repos/{thread.repo}', [], {thread.repo.split('/')[0]}
        for e in self.get('timeline', f'{path}/issues/{thread.number}/timeline?since={utc(since)}') or []:
            who, words, link = login(e.get('user')), e.get('body'), e.get('html_url') or thread.url
            what = {'comment': COMMENT, 'merge_pull': MERGED, 'close': CLOSED, 'reopen': REOPENED}.get(e['type'])
            if e['type'] == 'review' and e.get('review_id'):
                review = self.get('review', f'{path}/pulls/{thread.number}/reviews/{e["review_id"]}')
                what = {'APPROVED': APPROVED, 'REQUEST_CHANGES': CHANGES, 'COMMENT': REVIEW}.get(review['state'])
                words = ' · '.join(filter(None, [f'코드 댓글 {review["comments_count"]}개' if review.get('comments_count') else '', review.get('body')]))
                if review.get('official'):
                    maintainers.add(who)
            elif e['type'] == 'merge_pull':
                maintainers.add(who)
            elif e['type'] in ('review_request', 'assignees') and login(e.get('assignee')) == self.me and not e.get('removed_assignee'):
                what = ASK_ME if e['type'] == 'review_request' else ASSIGN_ME
            if what:
                found.append(event(e['created_at'], who, '', what, words, link))
        return [e._replace(role=MAINTAINER) if e.who in maintainers else e for e in found]

    def chosen(self, addresses):
        return chosen(self.me, 'https://codeberg.org', lambda path: self.get('an address', path), addresses)

    def public(self, repo):
        """Read without the token, because the search does not say it."""
        try:
            return self.get('repository', f'/repos/{repo}')['private'] is False
        except Problem as problem:
            if problem.status not in GONE:
                raise
            return False

    def opened(self, since=None):
        """As on GitHub. The search only knows when something was changed, so older ones have to be left out here."""
        when = f'state=all&since={utc(since)}' if since else 'state=open'
        for found in pages(lambda page: self.get('what I opened', f'/repos/issues/search?created=true&{when}&limit=50&page={page}', True)):
            repo, at = found['repository']['full_name'], moment(found['created_at'])
            if repo.split('/')[0].lower() != self.me.lower() and not (since and at <= since) and self.public(repo):
                yield Thread(repo, str(found['number']), found['title'], found['html_url'], at, f'내가 연 {"PR" if found.get("pull_request") else "이슈"}')

    def failures(self):
        for pull in self.get('my pull requests', '/repos/issues/search?type=pulls&state=open&created=true&limit=50', True):
            repo = pull['repository']['full_name']
            if repo.split('/')[0].lower() == self.me.lower():
                continue
            try:
                head = self.get('pull request', f'/repos/{repo}/pulls/{pull["number"]}')['head']['sha']
                statuses = self.get('test results', f'/repos/{repo}/commits/{head}/status').get('statuses') or []
            except Problem as problem:
                if problem.status not in GONE:
                    raise
                continue  # Not public.
            failed = [(s['created_at'], s['context']) for s in statuses if s['status'] in ('failure', 'error')]
            if failed:
                yield failure(repo, pull, pull['html_url'], pull['html_url'], failed)
