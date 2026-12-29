"""One repository of my own, which may be private: what the reviewing robot CodeAnt found in each pull request, and failed tests.

CodeAnt writes for GitHub's page, with HTML, tables and buttons. Discord shows all of that as text, so only what matters is taken out of it.
"""
from functools import cached_property
import re

from forges import APPROVED, BLUE, BOT, CHANGES, CLOSED, COMMENT, FAILED, GREEN, KOREA, LINES, MERGED, RED, REVIEW, Event, GitHub, Thread, event, login, moment
from web import Problem

YELLOW = 0xBF8700
ROBOT = 'codeant-ai'
RISKS = {'High': ('🔴 위험 높음', RED), 'Medium': ('🟡 위험 중간', YELLOW), 'Low': ('🟢 위험 낮음', GREEN)}
SERIOUS, FOUND = ('🚨 심각한 지적', RED), ('⚠️ 지적', YELLOW)
BROKEN, FINE = ('failure', 'timed_out', 'startup_failure'), ('success', 'skipped', 'neutral')
PERSON = 'author{login __typename}'
QUERY = '''query($owner:String!,$name:String!){repository(owner:$owner,name:$name){pullRequests(first:20,orderBy:{field:UPDATED_AT,direction:DESC}){nodes{
number title url state createdAt updatedAt mergedAt closedAt headRefOid ''' + PERSON + '''
comments(last:50){nodes{''' + PERSON + ''' body createdAt url}}
reviews(last:50){nodes{''' + PERSON + ''' state body submittedAt url}}
reviewThreads(last:100){nodes{isResolved path line originalLine comments(first:1){nodes{''' + PERSON + ''' body createdAt url}}}}}}}}'''


def risk(body):
    """(how high, why) from the robot's comment about the whole pull request, or None."""
    found = re.search(r'\b(High|Medium|Low) Risk\*\*\s*(?:- )?([^\n]*)', body)
    return found and (RISKS[found[1]], found[2])


class Project(GitHub):
    def __init__(self, env):
        """The token may only read this one repository. Its name comes from a secret too, so it is in no file and no log."""
        self.me, self.public, self.repo = env['GITHUB_REPOSITORY_OWNER'], env['PROJECT_TOKEN'].strip(), env['PROJECT_REPOSITORY'].strip()

    @cached_property
    def pulls(self):
        """The 20 that changed last, newest first."""
        owner, _, name = self.repo.partition('/')
        answer, _ = self.get('my project', '/graphql', body=dict(query=QUERY, variables=dict(owner=owner, name=name)))
        if errors := answer.get('errors'):  # A part that is missing would look like "nothing found".
            where = '.'.join(part for part in errors[0].get('path') or [] if isinstance(part, str))  # Only names out of QUERY, so the log may show them.
            raise Problem(f'my project {where}'.strip(), 403 if any(e.get('type') in ('FORBIDDEN', 'NOT_FOUND') for e in errors) else 'no answer')
        return answer['data']['repository']['pullRequests']['nodes']

    @cached_property
    def runs(self):
        """The newest run of each workflow for each commit. A token for one repository cannot read checks, but it can read these."""
        newest = {}
        for run in self.get('test results', f'/repos/{self.repo}/actions/runs?per_page=100')[0]['workflow_runs']:
            if run['event'] != 'dynamic':  # GitHub's own, not a test.
                newest.setdefault((run['head_sha'], run['workflow_id'], run['event']), run)
        return list(newest.values())

    def tests(self, pull):
        return [run for run in self.runs if run['head_sha'] == pull['headRefOid']]

    def threads(self, since):
        """The open ones every time, because solving a remark or a passed test does not always change the time of the pull request."""
        return [Thread('', str(pull['number']), pull['title'], pull['url'], moment(pull['updatedAt']), None, self.now(pull))
                for pull in self.pulls if pull['state'] == 'OPEN' or moment(pull['updatedAt']) > since]

    def now(self, pull):
        """How things stand, for the message in the channel."""
        left = sum(not thread['isResolved'] for thread in pull['reviewThreads']['nodes'])
        for what, at in (MERGED, pull['mergedAt']), (CLOSED, pull['closedAt']):
            if at:
                return f'{what[0]} ({moment(at).astimezone(KOREA):%Y-%m-%d})' + (f' · 남은 지적 {left}개' if left else ''), what[1]
        said = [comment['body'] for comment in pull['comments']['nodes'] if login(comment['author']) == ROBOT]
        level = next((found[0] for found in map(risk, reversed(said)) if found), None)
        ends = [run['conclusion'] if run['status'] == 'completed' else None for run in self.tests(pull)]
        parts = [level[0] if level else '🔍 리뷰 끝' if any('Review completed' in body for body in said) else '🔍 리뷰 중' if said else '',
                 f'지적 {left}개' if left else '',
                 '시험 실패' if any(end in BROKEN for end in ends) else '시험 중' if None in ends else '시험 통과' if ends and all(end in FINE for end in ends) else '']
        color = RED if '시험 실패' in parts else level[1] if level else BLUE
        return (' · '.join(filter(None, parts)), color) if any(parts) else None

    def events(self, thread, since):
        pull = next(pull for pull in self.pulls if pull['url'] == thread.url)
        found = [self.said(comment, COMMENT, comment['createdAt']) for comment in pull['comments']['nodes']]
        for review in pull['reviews']['nodes']:
            what = {'APPROVED': APPROVED, 'CHANGES_REQUESTED': CHANGES, 'COMMENTED': REVIEW if review['body'] else None}.get(review['state'])
            found.append(what and self.said(review, what, review['submittedAt']))
        found += [self.pointed(lines, lines['comments']['nodes'][0]) for lines in pull['reviewThreads']['nodes'] if lines['comments']['nodes']]
        found += [self.failed(run) for run in self.tests(pull) if run['conclusion'] in BROKEN and moment(run['updated_at']) > since]
        return [e for e in found if e]

    @staticmethod
    def said(comment, what, at):
        """Of the robot only the risk is news. The rest says that it is still reading, or repeats itself."""
        who = login(comment['author'])
        if who == ROBOT:
            level = risk(comment['body'])
            return level and Event(moment(at), None, 'CodeAnt', level[0][0], level[1], comment['url'], level[0][1])
        return event(at, who, BOT if comment['author'] and comment['author']['__typename'] == 'Bot' else '', what, comment['body'], comment['url'])

    def pointed(self, lines, comment):
        """A remark on lines of the code."""
        if login(comment['author']) != ROBOT:
            return self.said(comment, LINES, comment['createdAt'])
        words = re.search(r'\*\*Suggestion:\*\* ([^\n]*)', comment['body'])
        serious = re.search(r'(?:Severity Level|Assessment):\*\*\W*Critical', comment['body'])
        line = lines['line'] or lines['originalLine']
        place = lines['path'].rsplit('/', 1)[-1] + (f' {line}행' if line else '')
        return event(comment['createdAt'], None, place, SERIOUS if serious else FOUND, words[1] if words else '', comment['url'])

    def failed(self, run):
        """At the time when its last job ended. The time of the run itself can still change later, and then it would be told twice."""
        jobs = [job for job in self.get('test results', f'/repos/{self.repo}/actions/runs/{run["id"]}/jobs?per_page=100')[0]['jobs'] if job['completed_at']]
        at = max((job['completed_at'] for job in jobs), key=moment, default=run['updated_at'])
        return event(at, None, next((job['name'] for job in jobs if job['conclusion'] in BROKEN), run['name']), FAILED, None, run['html_url'])

    def opened(self, since=None):
        for pull in self.pulls:
            if moment(pull['createdAt']) > since if since else pull['state'] == 'OPEN':
                yield Thread('', str(pull['number']), pull['title'], pull['url'], moment(pull['createdAt']), '내가 연 PR' if login(pull['author']).lower() == self.me.lower() else '새 PR')

    def chosen(self, addresses):
        return []

    def failures(self):
        """Of the main branch, which has no pull request to show it. Those of pull requests are in events()."""
        broken = [run for run in self.runs if run['conclusion'] in BROKEN]
        main = broken and self.get('my project', f'/repos/{self.repo}')[0]['default_branch']  # GraphQL tells it only to a token that may read the code.
        for run in [run for run in broken if run['head_branch'] == main][:1]:
            failed = self.failed(run)
            yield Thread(main, None, run['display_title'], run['html_url'], failed.at, ''), failed
