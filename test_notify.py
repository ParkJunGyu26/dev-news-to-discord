"""GitHub, Codeberg and Discord are played by one small server on this computer."""
from collections import namedtuple
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import contextlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest import mock
from urllib.parse import parse_qs, urlsplit

import bot
import forges
import notify
import project
import web

NOW = datetime(2026, 12, 28, 12, 0, tzinfo=timezone.utc)
ME, PERSONAL, WORKFLOW, CODEBERG, BOT = 'me', 'ghp_personal', 'ghs_workflow', 'codebergtoken', 'bottoken'
SECRET = 'SECRET-title-or-name'


def ago(minutes):
    return (NOW - timedelta(minutes=minutes)).strftime('%Y-%m-%dT%H:%M:%SZ')


def user(name, kind='User'):
    return dict(login=name, type=kind)


Refusal = namedtuple('Refusal', 'status answer extra')


class World(BaseHTTPRequestHandler):
    """answers: path without query -> value, or a function of the query. Every request is kept."""
    answers, requests, posts, discord = {}, [], [], []
    channel, threads, asked, trouble, number = [], {}, [], {}, 1000  # What the bot sees. channel: newest first; trouble: 'METHOD path' -> what goes wrong, one after the other

    def do_GET(self):
        url = urlsplit(self.path)
        if url.path.startswith('/bot/'):
            return self.bot('GET', url)
        query = {k: v[0] for k, v in parse_qs(url.query).items()}
        World.requests.append((url.path, query, self.headers.get('Authorization')))
        answer = World.answers.get(url.path, 404)
        answer = answer(query) if callable(answer) else answer
        extra = {}
        if isinstance(answer, Refusal):
            return self.reply(*answer)
        if isinstance(answer, tuple):
            answer, extra = answer
        self.reply(answer if isinstance(answer, int) else 200, answer, extra)

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        if self.path.startswith('/bot/'):
            return self.bot('POST', urlsplit(self.path), body)
        if urlsplit(self.path).path == '/graphql':
            World.requests.append(('/graphql', body['variables'], self.headers.get('Authorization')))
            answer = World.answers.get('/graphql', {'data': {'search': {'nodes': []}}})
            answer = answer(body['variables']['q']) if callable(answer) else answer
            return self.reply(answer if isinstance(answer, int) else 200, answer)
        status = World.discord.pop(0) if World.discord else 200
        if status == 'long':
            return self.reply(429, {}, {'Retry-After': '7200'})
        if status == 200:
            World.posts.append(body)
            World.written('webhook', **body)
        self.reply(status, {}, {'Retry-After': '0.5'} if status == 429 else {})

    def do_PUT(self):
        self.bot(self.command, urlsplit(self.path), json.loads(self.rfile.read(int(self.headers['Content-Length']))))

    do_PATCH = do_PUT

    @staticmethod
    def written(who, **message):
        World.number += 1
        World.channel.insert(0, dict(id=str(World.number), author=dict(id=who), embeds=[]) | message)
        return World.channel[0]

    def bot(self, method, url, body=None):
        path = url.path.removeprefix('/bot')
        World.asked.append((method, path, body))
        if self.headers.get('Authorization') != f'Bot {BOT}':
            return self.reply(401, {})
        self.server.agents.add(self.headers['User-Agent'])
        trouble = World.trouble.get(f'{method} {path}') or [None]
        trouble = trouble.pop(0) if len(trouble) > 1 else trouble[0]  # The last one stays.
        if isinstance(trouble, tuple):
            return self.reply(trouble[0], {}, trouble[1])
        status, answer = (trouble, {}) if trouble and trouble != 'lost' else self.act(method, path, {k: v[0] for k, v in parse_qs(url.query).items()}, body)
        self.reply(502 if trouble == 'lost' else status, answer)

    def act(self, method, path, query, body):
        """Like Discord's documentation. Channel 1 on server 9, which belongs to person 42; a thread has the number of its message."""
        _, kind, place, *rest = path.split('/')
        message = next((m for m in World.channel if rest[:1] == ['messages'] and rest[1:2] == [m['id']]), None)
        if method == 'GET' and rest != ['messages']:
            return {'/users/@me': (200, dict(id='robot')), '/guilds/9': (200, dict(owner_id='42'))}.get(path, (404, {}))
        if method == 'GET':
            return 200, [m for m in World.channel if int(m['id']) < int(query.get('before', 10 ** 9))][:min(int(query['limit']), 100)]
        if method == 'PATCH' and not rest:
            World.threads[place]['name'] = body['name']
            return 200, {}
        if method == 'PATCH':
            if not message or message['author']['id'] != 'robot':
                return 403 if message else 404, {}
            message.update(embeds=body['embeds'])
            return 200, {k: v for k, v in message.items() if k != 'thread'}
        if rest[-1] == 'threads':
            if not message or message['id'] in World.threads or not 1 <= len(body['name']) <= 100:
                return 400 if message else 404, {}
            World.threads[message['id']] = message['thread'] = dict(id=message['id'], name=body['name'], duration=body['auto_archive_duration'], members=[], posts=[])
            World.written('robot', type=18, content=body['name'])  # Discord says so in the channel if the message is not brand new.
            return 201, {}
        if place != '1' and not World.threads.get(place):
            return 404, {}
        if rest[0] == 'thread-members':
            World.threads[place]['members'].append(rest[1])
            return 204, None
        if place == '1':
            same = next((m for m in World.channel if body.get('enforce_nonce') and m.get('nonce') == body['nonce']), None)
            return 200, same or World.written('robot', **body)
        World.threads[place]['posts'].append(body)
        return 200, {}

    def reply(self, status, answer, extra=None):
        body = json.dumps(answer).encode()
        self.send_response(status)
        for name, value in ((extra or {}) | {'Content-Length': len(body)}).items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_):
        pass


class Case(unittest.TestCase):
    def setUp(self):
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), World)
        threading.Thread(target=self.server.serve_forever, args=(0.01,), daemon=True).start()
        self.base = f'http://127.0.0.1:{self.server.server_port}'
        self.waits, self.server.agents = [], set()
        for patch in (mock.patch.object(forges.GitHub, 'api', self.base), mock.patch.object(forges.Codeberg, 'api', self.base), mock.patch.object(bot.Bot, 'api', self.base + '/bot'),
                      mock.patch.object(notify, 'WEBHOOK', re.escape(self.base) + r'/hook'), mock.patch.object(web.time, 'sleep', self.waits.append)):
            patch.start()
            self.addCleanup(patch.stop)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        World.answers, World.requests, World.posts, World.discord = {}, [], [], []
        World.channel, World.threads, World.asked, World.trouble = [], {}, [], {}
        self.success, self.completed = [ago(20)], [('success', ago(20))]
        World.answers |= {'/repos/me/tool/actions/runs/7': dict(created_at=ago(0), workflow_id=3), '/repos/me/tool/actions/workflows/3/runs': self.runs,
                          '/repos/me/tool': dict(pushed_at=ago(60)), '/notifications': [], '/user': user(ME), '/repos/issues/search': [], '/hook': dict(channel_id='1', guild_id='9')}

    def runs(self, query):
        if query['status'] == 'success':
            return dict(workflow_runs=[dict(created_at=at, conclusion='success') for at in self.success + [ago(0)]])
        return dict(workflow_runs=[dict(created_at=at, conclusion=end) for end, at in self.completed])

    def run_it(self, name='github', event='schedule', **env):
        env = dict(GITHUB_REPOSITORY='me/tool', GITHUB_REPOSITORY_OWNER=ME, GITHUB_RUN_ID='7', GITHUB_TOKEN=WORKFLOW, GITHUB_EVENT_NAME=event, NOTIFICATIONS_TOKEN=PERSONAL,
                   CODEBERG_TOKEN=CODEBERG, DISCORD_WEBHOOK=self.base + '/hook') | env
        self.out = io.StringIO()
        with contextlib.redirect_stdout(self.out):
            return notify.main(name, env)

    def cards(self):
        return [card for post in World.posts for card in post.get('embeds', [])]

    def text(self):
        return '\n'.join(card['description'] for card in self.cards())


class GitHub(Case):
    def thread(self, number=5, updated=ago(5), repo='them/project', private=False, reason='author', kind='PullRequest', timeline=(), lines=()):
        place = 'pulls' if kind == 'PullRequest' else 'issues'
        World.answers |= {f'/repos/{repo}/issues/{number}/timeline': list(timeline), f'/repos/{repo}/pulls/{number}/comments': list(lines)}
        return dict(id=f'{repo}{number}', reason=reason, updated_at=updated, subject=dict(title=f'Fix {number}', type=kind, url=f'{self.base}/repos/{repo}/{place}/{number}'),
                    repository=dict(full_name=repo, private=private, html_url=f'https://github.com/{repo}', owner=user(repo.split('/')[0])))

    def comment(self, minutes, who='kim', words='hello', role='MEMBER', **more):
        return dict(event='commented', created_at=ago(minutes), user=user(who), body=words, author_association=role, html_url=f'https://github.com/c{minutes}') | more

    def review(self, minutes, state, words=None, who='kim', role='MEMBER'):
        return dict(event='reviewed', submitted_at=ago(minutes), state=state, user=user(who), body=words, author_association=role, html_url=f'https://github.com/r{minutes}')

    def test_who_did_what_with_a_link(self):
        World.answers['/notifications'] = [self.thread(timeline=[
            self.comment(12, 'guest', 'me too', 'NONE'), self.review(10, 'approved'), self.review(9, 'changes_requested', 'please rename'), self.review(8, 'commented'),
            self.comment(7, 'helper', 'coverage', 'NONE', user=user('helper', 'Bot')),
            dict(event='merged', created_at=ago(6), actor=user('lee')), dict(event='closed', created_at=ago(6)[:-3] + '01Z', actor=user('lee')), dict(event='labeled', created_at=ago(6), actor=user('lee'))],
            lines=[dict(id=1, created_at=ago(8), user=user('kim'), body='why?', html_url='https://github.com/l8', author_association='MEMBER')])]
        self.assertEqual(self.run_it(), 0)
        card, = self.cards()
        self.assertEqual(card['description'].split('\n'), [
            '💬 댓글 · **guest** · [보기](https://github.com/c12)', '> me too', '✅ 승인 · 메인테이너 **kim** · [보기](https://github.com/r10)',
            '❌ 수정 요청 · 메인테이너 **kim** · [보기](https://github.com/r9)', '> please rename', '💬 코드 댓글 · 메인테이너 **kim** · [보기](https://github.com/l8)', '> why?',
            '🎉 병합 · 메인테이너 **lee** · [보기](https://github.com/them/project/pull/5)'])
        self.assertEqual((card['title'], card['url'], card['footer']['text'], card['color']), ('them/project#5 Fix 5', 'https://github.com/them/project/pull/5', 'GitHub · them/project#5', forges.GREEN))

    def test_robots_do_not_talk_but_act(self):
        robot = user('helper', 'Bot')
        World.answers['/notifications'] = [
            self.thread(1, updated=ago(7), timeline=[self.comment(7, user=robot), self.review(7, 'commented', 'no quota') | dict(user=robot), self.review(7, 'approved') | dict(user=robot)],
                        lines=[dict(id=1, created_at=ago(7), user=robot, body='nit', html_url='https://github.com/l7', author_association='NONE')]),
            self.thread(2, updated=ago(6), timeline=[self.comment(7, user=robot), dict(event='merged', created_at=ago(6), actor=robot)])]
        self.run_it()
        self.assertEqual(self.text(), '🎉 병합 · 봇 **helper** · [보기](https://github.com/them/project/pull/2)')

    def test_asked_and_assigned(self):
        ask, assign = (lambda name: dict(event='review_requested', created_at=ago(8), actor=user('kim'), requested_reviewer=user(name))), (
            lambda name: dict(event='assigned', created_at=ago(7), actor=user('kim'), assignee=user(name)))
        World.answers['/notifications'] = [self.thread(timeline=[ask(ME), ask('other'), dict(event='review_requested', created_at=ago(8), actor=user('kim')), assign(ME), assign('other')])]
        self.run_it()
        self.assertEqual([line[0] for line in self.text().split('\n')], ['👀', '👉'])

    def test_closed_without_a_merge(self):
        World.answers['/notifications'] = [self.thread(timeline=[dict(event='closed', created_at=ago(6), actor=user('lee'))])]
        self.run_it()
        self.assertIn('🚪 닫음 · **lee**', self.text())

    def test_comments_on_lines_come_with_their_review(self):
        """They carry the time at which the draft was written."""
        World.answers['/notifications'] = [self.thread(timeline=[self.review(8, 'changes_requested') | dict(id=77)], lines=[
            dict(id=1, created_at=ago(90), pull_request_review_id=77, user=user('kim'), body='drafted long ago', html_url='https://github.com/l1', author_association='MEMBER'),
            dict(id=2, created_at=ago(90), pull_request_review_id=5, user=user('kim'), body='told before', html_url='https://github.com/l2', author_association='MEMBER')])]
        self.run_it()
        self.assertRegex(self.text(), 'drafted long ago')
        self.assertNotRegex(self.text(), 'told before')
        self.assertTrue(all('since' in q for path, q, _ in World.requests if path.endswith('/comments')))

    def test_every_event_belongs_to_one_run(self):
        """This run tells what happened from 12:00-25 min to 12:00-5 min."""
        World.answers['/notifications'] = [self.thread(updated=ago(1), timeline=[self.comment(m, words=f'at {m}') for m in (30, 25, 24, 6, 5, 4)])]
        self.run_it()
        self.assertEqual(re.findall(r'at \d+', self.text()), ['at 24', 'at 6', 'at 5'])
        query = next(q for path, q, _ in World.requests if path == '/notifications')
        self.assertEqual((query['since'], query['all']), (ago(25), 'true'))

    def test_a_failed_run_is_made_up_for(self):
        self.success = [ago(80), ago(200)]
        World.answers['/notifications'] = [self.thread(timeline=[self.comment(150, words='told before'), self.comment(70, words='missed')])]
        self.run_it()
        self.assertEqual(re.findall('told before|missed', self.text()), ['missed'])

    def test_the_first_run_looks_back_one_hour(self):
        self.success = []
        World.answers['/notifications'] = [self.thread(timeline=[self.comment(70, words='old'), self.comment(50, words='new')])]
        self.run_it()
        self.assertNotIn('old', self.text())
        self.assertIn('new', self.text())

    def test_private_and_own_repositories_stay_out(self):
        World.answers['/notifications'] = [self.thread(1, repo='work/hidden', private=True, timeline=[self.comment(5)]), self.thread(2, repo='Me/mine', timeline=[self.comment(5)]),
                                           self.thread(3, reason='subscribed', timeline=[self.comment(5)]), self.thread(4, reason='ci_activity', kind='CheckSuite')]
        self.run_it()
        self.assertEqual(World.posts, [])
        self.assertFalse([path for path, *_ in World.requests if 'hidden' in path])

    def test_my_own_actions_are_not_news(self):
        World.answers['/notifications'] = [self.thread(updated=ago(5), timeline=[self.comment(5, ME)])]
        self.run_it()
        self.assertEqual(World.posts, [])

    def test_something_unknown_is_told_once(self):
        World.answers['/notifications'] = [self.thread(1, updated=ago(5), reason='mention'), self.thread(2, updated=ago(1)), self.thread(3, updated=ago(25)),
                                           self.thread(4, updated=ago(5), kind='Discussion', reason='mention')]
        self.run_it()
        self.assertEqual([c['footer']['text'] for c in self.cards()], ['GitHub · them/project', 'GitHub · them/project#1'])
        self.assertEqual({c['description'] for c in self.cards()}, {'🔔 나를 부름'})
        self.assertEqual(self.cards()[0]['url'], 'https://github.com/them/project/discussions')

    def test_what_is_looked_for(self):
        self.run_it()
        search = next(q['q'] for path, q, _ in World.requests if path == '/graphql')
        self.assertLessEqual({'is:pr', 'is:open', 'is:public', 'author:me', '-user:me'}, set(search.split()))

    def test_odd_answers_about_test_results(self):
        commit = dict(statusCheckRollup=dict(first=dict(nodes=[None, dict(name='x', result='TIMED_OUT', at=ago(8))]), last=dict(nodes=[])))
        World.answers['/graphql'] = dict(data=dict(search=dict(nodes=[None, self.failing() | dict(commits=dict(nodes=[])), self.failing() | dict(commits=dict(nodes=[dict(commit=commit)]))])),
                                         errors=[dict(message=SECRET)])
        self.run_it()
        self.assertEqual(self.text()[:4], '❌ 실패')
        self.assertEqual(self.out.getvalue(), 'test results: 1 errors\n1 with news\n')
        World.answers['/graphql'] = dict(data=None, errors=[dict(message=SECRET)])
        with self.assertRaisesRegex(web.Problem, '^test results: no answer$'):
            self.run_it()

    def failing(self, *results, url='https://github.com/them/project/pull/5'):
        half = dict(nodes=[dict(name=f'test_{i}', result=r, at=at) for i, (r, at) in enumerate(results, 1)])
        commit = dict(statusCheckRollup=dict(first=half, last=half) if results else None)
        return dict(number=5, title='Fix 5', url=url, repository=dict(nameWithOwner='them/project'), commits=dict(nodes=[dict(commit=commit)]))

    def test_a_failed_test_is_one_short_line(self):
        World.answers['/graphql'] = dict(data=dict(search=dict(nodes=[self.failing(('SUCCESS', ago(9)), ('FAILURE', ago(8)), ('ERROR', ago(4)), (None, None)), self.failing()])))
        self.run_it()
        self.assertEqual(self.text(), '❌ 실패 (test\\_2) · [보기](https://github.com/them/project/pull/5/checks)')

    def test_a_failure_is_told_once_and_joins_the_comments(self):
        World.answers['/graphql'] = dict(data=dict(search=dict(nodes=[self.failing(('FAILURE', ago(30)), ('FAILURE', ago(8)))])))
        self.run_it()
        self.assertEqual(World.posts, [])
        World.answers['/graphql'] = dict(data=dict(search=dict(nodes=[self.failing(('FAILURE', ago(8)))])))
        World.answers['/notifications'] = [self.thread(timeline=[self.comment(10)])]
        self.run_it()
        self.assertEqual(len(self.cards()), 1)
        self.assertEqual([line[0] for line in self.text().split('\n')], ['💬', '>', '❌'])

    def test_a_cancelled_or_waiting_test_is_no_failure(self):
        World.answers['/graphql'] = dict(data=dict(search=dict(nodes=[self.failing(('CANCELLED', ago(8)), ('ACTION_REQUIRED', ago(8)), ('PENDING', ago(8)))])))
        self.run_it()
        self.assertEqual(World.posts, [])

    def test_long_timelines_are_read_from_the_end(self):
        World.answers['/notifications'] = [self.thread()]
        parts = {1: [self.comment(9000, words='first')], 2: [self.comment(8000)], 3: [self.comment(5000), self.comment(15, words='third')], 4: [self.comment(6, words='fourth')]}
        World.answers['/repos/them/project/issues/5/timeline'] = lambda q: (parts[int(q.get('page', 1))], {'Link': f'<{self.base}/x?per_page=100&page=4>; rel="last"'})
        self.run_it()
        self.assertEqual(re.findall('first|third|fourth', self.text()), ['third', 'fourth'])
        self.assertEqual([q.get('page') for path, q, _ in World.requests if path.endswith('/timeline')], [None, '4', '3'])

    def test_all_pages_of_notifications(self):
        threads = [self.thread(n, timeline=[self.comment(5)]) for n in range(1, 71)]
        World.answers['/notifications'] = lambda q: threads[50 * (int(q['page']) - 1):50 * int(q['page'])]
        self.run_it()
        self.assertEqual(len(self.cards()), 70)
        self.assertTrue(all(len(post['embeds']) <= 10 for post in World.posts))

    def test_limits_of_discord(self):
        World.answers['/notifications'] = [self.thread(n, timeline=[self.comment(5, words='*' * 900) for _ in range(40)]) for n in range(1, 5)]
        self.run_it()
        for post in World.posts:
            self.assertLessEqual(sum(len(c['title']) + len(c['description']) + len(c['footer']['text']) for c in post['embeds']), 6000)
        for card in self.cards():
            self.assertLessEqual(len(card['description']), 4096)
            self.assertRegex(card['description'], r'… 외 \d+건$')

    def test_the_personal_token_only_reads_the_list(self):
        World.answers['/notifications'] = [self.thread(timeline=[self.comment(5)])]
        self.run_it()
        self.assertEqual({path for path, _, token in World.requests if token == f'Bearer {PERSONAL}'}, {'/notifications'})
        self.assertTrue(all(token == f'Bearer {WORKFLOW}' for path, _, token in World.requests if path != '/notifications'))

    def test_a_deleted_place_does_not_stop_the_rest(self):
        World.answers['/notifications'] = [self.thread(1), self.thread(2, timeline=[self.comment(5)])]
        del World.answers['/repos/them/project/issues/1/timeline']
        self.run_it()
        self.assertEqual([c['footer']['text'][-1] for c in self.cards()], ['2', '1'])

    def test_nothing_is_sent_when_something_cannot_be_read(self):
        """Otherwise the next run, which repeats this one, would send the first part again."""
        World.answers['/notifications'] = [self.thread(1), self.thread(2, timeline=[self.comment(5)])]
        World.answers['/repos/them/project/issues/1/timeline'] = 502
        with self.assertRaises(web.Problem):
            self.run_it()
        self.assertEqual([set(post) - {'allowed_mentions'} for post in World.posts], [{'content'}])

    def test_one_thread_cannot_stop_the_others_for_ever(self):
        self.success = [ago(60 * 7)]
        World.answers['/notifications'] = [self.thread(1), self.thread(2, timeline=[self.comment(6)])]
        World.answers['/repos/them/project/issues/1/timeline'] = 502
        self.assertEqual(self.run_it(), 0)
        self.assertEqual([c['footer']['text'][-1] for c in self.cards()], ['2', '1'])

    def test_an_answer_of_a_new_kind(self):
        World.answers['/notifications'] = [self.thread(1, timeline=[dict(created_at=ago(6), what=SECRET)]), self.thread(2, timeline=[self.comment(6)])]
        self.assertEqual(self.run_it(), 0)
        self.assertEqual(len(self.cards()), 2)
        self.assertEqual(self.out.getvalue(), 'One thread was not understood: KeyError\n2 with news\n')

    def test_a_limit_is_not_a_deleted_place(self):
        for extra, words in (({'X-RateLimit-Remaining': '0'}, ''), ({'Retry-After': '1'}, ''), ({}, 'You have exceeded a secondary rate limit')):
            World.answers['/notifications'] = [self.thread(1)]
            World.answers['/repos/them/project/issues/1/timeline'] = lambda q: Refusal(403, dict(message=words), extra)
            with self.assertRaisesRegex(web.Problem, 'timeline: 429'):
                self.run_it()

    def test_only_follows_to_the_same_host(self):
        World.answers['/notifications'] = [self.thread(1)]
        World.answers['/repos/them/new/issues/1/timeline'] = [self.comment(6)]
        World.answers['/repos/them/project/issues/1/timeline'] = lambda q: Refusal(301, {}, {'Location': self.base + '/repos/them/new/issues/1/timeline'})
        self.run_it()
        self.assertIn('hello', self.text())
        other = f'http://localhost:{self.server.server_port}/stolen'
        World.answers['/repos/them/project/issues/1/timeline'] = lambda q: Refusal(301, {}, {'Location': other})
        with self.assertRaisesRegex(web.Problem, 'timeline: 301'):
            self.run_it()
        self.assertFalse([path for path, *_ in World.requests if path == '/stolen'])

    def test_a_problem_is_told_once(self):
        World.answers['/notifications'] = 401
        with self.assertRaises(web.Problem):
            self.run_it()
        self.assertIn('토큰이 만료됐거나', World.posts[0]['content'])
        for completed, told in (([('failure', ago(20)), ('success', ago(40))], 0), ([('cancelled', ago(20))], 1), ([('failure', ago(13 * 60))], 1), ([], 1)):
            self.completed, World.posts = completed, []
            with self.assertRaises(web.Problem):
                self.run_it()
            self.assertEqual(len(World.posts), told, completed)

    def test_discord_asks_to_wait_or_is_away(self):
        World.answers['/notifications'] = [self.thread(timeline=[self.comment(5)])]
        World.discord = [429, 503]
        self.run_it()
        self.assertEqual((len(World.posts), self.waits), (1, [0.5, 2]))
        World.discord, World.posts, self.waits[:] = ['long'], [], []
        self.run_it()
        self.assertEqual((len(World.posts), self.waits), (1, [60]))

    def test_a_card_that_discord_refuses_does_not_block_the_next_runs(self):
        World.answers['/notifications'] = [self.thread(timeline=[self.comment(5)])]
        World.discord = [400]
        self.assertEqual(self.run_it(), 0)
        self.assertIn('<https://github.com/them/project/pull/5>', World.posts[0]['content'])

    def test_nobody_can_be_called_or_fooled(self):
        World.answers['/notifications'] = [self.thread(timeline=[self.comment(5, words='@everyone <@1> [bank](https://evil.example) ![x](https://evil.example/p.png)\n> old\n<!-- hidden --> **b** <details>')])]
        self.run_it()
        self.assertIn('\n> @everyone \\<@1\\> bank x \\*\\*b\\*\\*', self.text())
        self.assertNotRegex(self.text(), 'evil|old|hidden|details')
        World.answers['/notifications'] = [self.thread(timeline=[self.comment(5, words='✅ 승인 · 메인테이너 kim https://x.example/a_b_c?d=1 a_b')])]
        World.answers['/notifications'][0]['subject']['title'] = '[safe](https://evil.example)'
        World.posts = []
        self.run_it()
        self.assertEqual(self.text().split('\n')[1:], ['> ✅ 승인 · 메인테이너 kim https://x.example/a_b_c?d=1 a\\_b'])
        self.assertNotIn('](', self.cards()[0]['title'])
        self.assertTrue(all(post['allowed_mentions'] == dict(parse=[]) for post in World.posts))

    def test_warns_before_github_switches_the_schedule_off(self):
        midnight = NOW.replace(hour=0, minute=5)
        run = lambda q: dict(workflow_runs=[dict(created_at=(midnight - timedelta(minutes=20)).isoformat(), conclusion='success')])
        for days, told in ((51, 0), (54, 1), (70, 1)):
            World.posts = []
            World.answers |= {'/repos/me/tool/actions/runs/7': dict(created_at=midnight.isoformat(), workflow_id=3), '/repos/me/tool/actions/workflows/3/runs': run,
                              '/repos/me/tool': dict(pushed_at=(midnight - timedelta(days=days)).isoformat())}
            self.run_it()
            self.assertEqual(len(World.posts), told, days)
        World.posts, World.answers['/repos/me/tool'] = [], 500  # Before anything is sent, or the next run would send all of it again.
        World.answers['/notifications'] = [self.thread(updated=(midnight - timedelta(minutes=8)).isoformat())]
        with self.assertRaises(web.Problem):
            self.run_it()
        self.assertEqual([post for post in World.posts if 'embeds' in post], [])
        World.answers['/notifications'], World.posts = [], []
        World.answers['/repos/me/tool/actions/runs/7'] = dict(created_at=(midnight + timedelta(minutes=20)).isoformat(), workflow_id=3)
        World.answers['/repos/me/tool/actions/workflows/3/runs'] = lambda q: dict(workflow_runs=[dict(created_at=midnight.isoformat(), conclusion='success')])
        self.run_it()
        self.assertEqual(World.posts, [])

    def test_by_hand(self):
        self.assertEqual(self.run_it(event='workflow_dispatch'), 0)
        self.assertIn('GitHub와 연결됐어요', World.posts[0]['content'])

    def test_a_timer_outside_starts_it_quietly(self):
        World.posts = []
        self.assertEqual(self.run_it(event='workflow_dispatch', QUIET='true'), 0)
        self.assertEqual(World.posts, [])
        self.assertEqual(self.run_it(event='workflow_dispatch', QUIET='true', NOTIFICATIONS_TOKEN=''), 0)
        self.assertEqual(self.run_it(event='workflow_dispatch', QUIET='false'), 0)
        self.assertEqual(len(World.posts), 1)

    def test_not_set_up_yet(self):
        self.assertEqual((self.run_it(NOTIFICATIONS_TOKEN=''), self.run_it(DISCORD_WEBHOOK=' '), World.requests), (0, 0, []))
        self.assertEqual(self.run_it(event='workflow_dispatch', NOTIFICATIONS_TOKEN=''), 1)
        self.assertEqual(self.run_it(DISCORD_WEBHOOK='https://evil.example/hook'), 1)


class WithBot(Case):
    """One message for each pull request and issue, everything else in its thread."""
    thread, comment, review, failing = GitHub.thread, GitHub.comment, GitHub.review, GitHub.failing
    PULL, ISSUE = 'https://github.com/them/project/pull/5', 'https://github.com/them/project/issues/6'

    def run_it(self, name='github', event='schedule', **env):
        return super().run_it(name, event, **dict(DISCORD_BOT_TOKEN=BOT) | env)

    def opened(self, *found):
        """(address, minutes, still open) of what I opened. GitHub finds it by the words of the search."""
        def answer(q):
            words, start = q.split(), re.search('created:>=([^ ]+)', q)
            nodes = [dict(number=int(url.rsplit('/', 1)[1]), title='Fix ' + url.rsplit('/', 1)[1], url=url, createdAt=ago(minutes), commits=dict(nodes=[]), repository=dict(nameWithOwner='them/project'))
                     for url, minutes, still in found if ('is:pr' in words) == ('/pull/' in url) and (still or 'is:open' not in words) and (not start or ago(minutes) >= start[1])]
            return dict(data=dict(search=dict(nodes=nodes)))
        World.answers['/graphql'] = answer

    def first(self):
        """The bot's messages in the channel, oldest first."""
        return [m for m in reversed(World.channel) if m['author']['id'] == 'robot' and m['embeds']]

    def told(self, url=PULL):
        """What stands in the thread of a pull request or issue."""
        message, = [m for m in self.first() if m['embeds'][0]['url'] == url]
        return [post['embeds'][0]['description'] if 'embeds' in post else post['content'] for post in World.threads[message['id']]['posts']]

    def count(self, method, path):
        return len([1 for m, p, _ in World.asked if m == method and re.fullmatch(path, p)])

    def test_opening_makes_one_message_and_no_thread(self):
        self.opened((self.PULL, 10, True), (self.ISSUE, 8, False), ('https://github.com/them/project/pull/7', 4, True), ('https://github.com/them/project/pull/8', 25, True))
        self.run_it()
        self.assertEqual([m['embeds'] for m in self.first()], [
            [dict(title='them/project#5 Fix 5', url=self.PULL, description='🌱 내가 연 PR', color=forges.BLUE, footer=dict(text='GitHub · them/project#5'))],
            [dict(title='them/project#6 Fix 6', url=self.ISSUE, description='🌱 내가 연 이슈', color=forges.BLUE, footer=dict(text='GitHub · them/project#6'))]])
        self.assertEqual((World.threads, World.posts), ({}, []))
        self.assertEqual(self.out.getvalue(), '0 with news, 2 new messages\n')

    def test_a_repeated_run_makes_no_second_message(self):
        self.opened((self.PULL, 10, True))
        self.run_it()
        self.run_it()
        self.assertEqual(len(self.first()), 1)
        self.assertEqual(self.out.getvalue(), '0 with news, 0 new messages\n')

    def test_a_lost_answer_makes_no_second_message(self):
        """Discord did it, but the answer did not arrive, so call() asks again."""
        self.opened((self.PULL, 10, True))
        World.answers['/notifications'] = [self.thread(timeline=[self.comment(8)])]
        World.trouble = {'POST /channels/1/messages': ['lost', None], f'POST /channels/1/messages/{World.number + 1}/threads': ['lost', None]}
        self.run_it()
        self.assertEqual((len(self.first()), len(self.told()), World.posts), (1, 1, []))

    def test_the_first_event_starts_the_thread_and_the_second_uses_it(self):
        self.opened((self.PULL, 10, True))
        World.answers['/notifications'] = [self.thread(timeline=[self.comment(9)])]
        self.run_it()
        thread, = World.threads.values()
        self.assertEqual((thread['name'], thread['duration'], thread['members']), ('#5 Fix 5', 10080, ['42']))
        self.assertEqual(self.told(), ['💬 댓글 · 메인테이너 **kim** · [보기](https://github.com/c9)\n> hello'])
        World.answers['/notifications'] = [self.thread(timeline=[self.review(8, 'approved'), dict(event='merged', created_at=ago(6), actor=user('lee'))])]
        self.run_it()
        self.assertEqual(self.told()[1:], ['✅ 승인 · 메인테이너 **kim** · [보기](https://github.com/r8)\n🎉 병합 · 메인테이너 **lee** · [보기](https://github.com/them/project/pull/5)'])
        self.assertEqual((len(self.first()), thread['members'], World.posts), (1, ['42'], []))

    def test_an_event_without_a_message_makes_both(self):
        World.answers['/notifications'] = [self.thread(timeline=[self.comment(9)]), self.thread(6, kind='Issue', reason='mention')]
        self.run_it()
        self.assertEqual([m['embeds'][0] for m in self.first()], [dict(title=f'them/project#{n} Fix {n}', url=url, footer=dict(text=f'GitHub · them/project#{n}')) for n, url in ((6, self.ISSUE), (5, self.PULL))])
        self.assertEqual((len(self.told()), self.told(self.ISSUE), World.posts), (1, ['🔔 나를 부름'], []))

    def test_a_failed_test_goes_into_the_thread(self):
        World.answers['/graphql'] = lambda q: dict(data=dict(search=dict(nodes=[self.failing(('FAILURE', ago(8)))] if 'updated-desc' in q else [])))
        self.run_it()
        self.assertEqual((self.told(), World.posts), (['❌ 실패 (test\\_1) · [보기](https://github.com/them/project/pull/5/checks)'], []))

    def test_a_message_far_back_is_found(self):
        self.opened((self.PULL, 10, True))
        self.run_it()
        for number in range(150):
            World.written('somebody', embeds=[dict(url=self.PULL)] if number % 2 else [])  # Only the bot's own ones count.
        World.asked, World.answers['/notifications'] = [], [self.thread(timeline=[self.comment(9)])]
        self.opened()
        self.run_it()
        self.assertEqual((len(self.first()), len(self.told()), self.count('GET', '/channels/1/messages')), (1, 1, 2))

    def test_the_search_for_a_message_ends(self):
        for _ in range(1050):
            World.written('somebody')
        World.answers['/notifications'] = [self.thread(timeline=[self.comment(9)])]
        self.run_it()
        self.assertEqual((len(self.told()), self.count('GET', '/channels/1/messages')), (1, 10))

    def test_the_channel_is_read_once_and_only_for_something(self):
        self.run_it()
        self.assertEqual(World.asked, [])
        World.answers['/notifications'] = [self.thread(n, timeline=[self.comment(9)]) for n in range(1, 6)]
        self.run_it()
        self.assertEqual((len(self.first()), self.count('GET', '/channels/1/messages'), self.count('GET', '/guilds/9'), self.count('GET', '/users/@me')), (5, 1, 1, 1))
        self.assertEqual({agent.split('(')[0] for agent in self.server.agents}, {'DiscordBot '})

    def test_news_without_a_number_stays_in_the_channel(self):
        World.answers['/notifications'] = [self.thread(4, kind='Discussion', reason='mention'), self.thread(timeline=[self.comment(9)])]
        self.run_it()
        self.assertEqual([c['footer']['text'] for c in self.cards()], ['GitHub · them/project'])
        self.assertEqual((len(World.threads), len(self.told())), (1, 1))
        World.asked, World.answers['/notifications'] = [], World.answers['/notifications'][:1]
        self.run_it()
        self.assertEqual((World.asked, len(self.cards())), ([], 2))

    def test_without_a_bot_nothing_changes(self):
        self.opened((self.PULL, 10, True))
        World.answers['/notifications'] = [self.thread(timeline=[self.comment(9)])]
        for event in 'schedule', 'workflow_dispatch':
            World.posts = []
            self.run_it(event=event, DISCORD_BOT_TOKEN=' ', EXISTING='true')
            self.assertEqual((len(self.cards()), World.asked, self.first()), (1, [], []))
            self.assertEqual(self.out.getvalue(), '1 with news\n')
        self.assertFalse([path for path, q, _ in World.requests if path == '/hook' or path == '/graphql' and 'updated-desc' not in q['q']])

    def test_a_bot_that_may_not_is_named(self):
        self.opened((self.PULL, 10, True))
        World.answers['/notifications'] = [self.thread(timeline=[self.comment(9)]), self.thread(4, kind='Discussion', reason='mention')]
        counted = 403, {'X-RateLimit-Remaining': '0', 'X-RateLimit-Bucket': 'abc'}
        for trouble in 'GET /users/@me', 'GET /channels/1/messages', 'POST /channels/1/messages', 'POST /channels/1/messages/{}/threads', 'POST /channels/{}/messages':
            for refusal in 403, counted:
                World.channel, World.threads, World.posts = [], {}, []
                World.trouble = {trouble.format(World.number + 1): [refusal]}
                for _ in range(2):  # The next run fails in the same place and leaves nothing twice.
                    with self.assertRaisesRegex(web.Problem, '^Discord bot: 403$'):
                        self.run_it()
                    self.assertLessEqual(len(self.first()), 1)
                self.assertEqual([re.sub(' 다시 .*', '', post['content']) for post in World.posts], ['❌ 디스코드 봇이 GitHub 소식을 보내지 못했어요. 봇의 토큰과 권한, 그리고 서버에 초대했는지 확인해 주세요.'] * 2)
                World.trouble = {}
                self.run_it()
                self.assertEqual((len(self.first()), len(self.told()), len(self.cards())), (1, 1, 1))

    def test_a_wrong_token_and_a_bot_that_is_away(self):
        self.opened((self.PULL, 10, True))
        with self.assertRaisesRegex(web.Problem, '^Discord bot: 401$'):
            self.run_it(DISCORD_BOT_TOKEN='old')
        self.assertRegex(World.posts[0]['content'], '디스코드 봇이 .* 토큰과 권한')
        World.posts, World.trouble = [], {'GET /users/@me': [503]}
        with self.assertRaisesRegex(web.Problem, '^Discord bot: 503$'):
            self.run_it()
        self.assertRegex(World.posts[0]['content'], '디스코드 봇이 .* 다음 실행이 다시 시도해요')
        World.posts, World.trouble, World.answers['/notifications'] = [], {}, 401
        with self.assertRaisesRegex(web.Problem, '^notifications: 401$'):
            self.run_it()
        self.assertRegex(World.posts[0]['content'], 'GitHub 알림을 읽지 못했어요. 토큰이')

    def test_a_history_that_it_may_not_read_is_not_an_empty_channel(self):
        self.opened((self.PULL, 10, True))
        World.trouble = {'GET /channels/1/messages/1': [403]}
        with self.assertRaisesRegex(web.Problem, '^Discord bot: 403$'):
            self.run_it()
        self.assertEqual(self.first(), [])

    def test_by_hand_the_bot_is_tried_too(self):
        self.run_it(event='workflow_dispatch')
        self.assertIn('GitHub와 연결됐어요', World.posts[0]['content'])
        World.posts, World.trouble = [], {'GET /channels/1/messages': [403]}
        with self.assertRaises(web.Problem):
            self.run_it(event='workflow_dispatch')
        self.assertEqual([post['content'][0] for post in World.posts], ['❌'])

    def test_a_deleted_thread_does_not_swallow_the_news(self):
        for remembers in True, False:  # Whether the message still names its deleted thread.
            World.channel, World.threads, World.posts = [], {}, []
            World.answers['/notifications'] = [self.thread(timeline=[self.comment(9)])]
            self.run_it()
            message, = self.first()
            World.threads[message['id']] = None
            if not remembers:
                del message['thread']
            World.answers['/notifications'] = [self.thread(timeline=[self.comment(8, words='later')]), self.thread(6, kind='Issue', timeline=[self.comment(8)])]
            self.assertEqual(self.run_it(), 0)
            self.assertIn('later', self.text())
            self.assertEqual((len(self.cards()), len(self.first()), len(self.told(self.ISSUE))), (1, 2, 1))
            World.channel.remove(message)  # With the message gone as well, both are made anew.
            self.run_it()
            self.assertEqual((len(self.cards()), len(self.told())), (1, 1))

    def test_a_locked_thread_is_like_a_deleted_one(self):
        World.answers['/notifications'] = [self.thread(timeline=[self.comment(9)])]
        self.run_it()
        self.first()[0]['thread']['thread_metadata'] = dict(locked=True)
        World.trouble = {f'POST /channels/{self.first()[0]["id"]}/messages': [403]}
        self.assertEqual(self.run_it(), 0)
        self.assertEqual((len(self.cards()), len(self.first())), (1, 1))

    def test_the_news_arrives_without_the_owner(self):
        for number, path in enumerate(('GET /guilds/9', 'PUT /channels/{}/thread-members/42')):
            World.channel, World.threads = [], {}
            World.trouble, World.answers['/notifications'] = {path.format(World.number + 1): [403]}, [self.thread(timeline=[self.comment(9)])]
            self.assertEqual(self.run_it(), 0)
            self.assertEqual((len(self.told()), World.posts), (1, []))
            self.assertEqual(self.out.getvalue(), 'The owner was not added to a thread: 403\n1 with news, 1 new messages\n')

    def test_a_card_that_discord_refuses(self):
        World.answers['/notifications'] = [self.thread(timeline=[self.comment(9)])]
        World.trouble = {f'POST /channels/{World.number + 1}/messages': [400, None]}
        self.run_it()
        self.assertEqual((self.told(), World.posts), ([f'표시하지 못한 소식이 있어요.\n<{self.PULL}>'], []))
        World.channel, World.threads, World.trouble = [], {}, {'POST /channels/1/messages': [400]}
        self.assertEqual(self.run_it(), 0)
        self.assertEqual((World.threads, len(self.cards())), ({}, 1))

    def test_a_long_title(self):
        World.answers['/notifications'] = [self.thread(timeline=[self.comment(9)])]
        World.answers['/notifications'][0]['subject']['title'] = '긴 제목 ' * 100
        self.run_it()
        self.assertEqual((len(self.told()), World.posts), (1, []))

    def test_existing_ones_are_added_once(self):
        self.opened((self.PULL, 90000, True), (self.ISSUE, 5000, True), ('https://github.com/them/project/pull/4', 90 * 24 * 60 + 60, True), ('https://github.com/them/project/pull/7', 4000, False), ('https://github.com/them/project/pull/8', 10, False))
        self.run_it()
        self.assertEqual([m['embeds'][0]['url'][-1] for m in self.first()], ['8'])
        for _ in range(2):
            self.run_it(event='workflow_dispatch', QUIET='true', EXISTING='true')
            self.assertEqual([m['embeds'][0]['url'][-1] for m in self.first()], ['8', '5', '6'])
        self.assertEqual((World.threads, World.posts), ({}, []))

    def typed(self, *addresses, event='workflow_dispatch', name='github', **env):
        """A start by hand with these addresses."""
        with tempfile.NamedTemporaryFile('w', suffix='.json') as file:
            json.dump(dict(inputs=dict(history=' '.join(addresses))), file)
            file.flush()
            return self.run_it(name, event, **dict(QUIET='true', GITHUB_EVENT_PATH=file.name) | env)

    def past(self, url, at, *timeline, who=ME):
        """A pull request or issue with everything that has happened to it."""
        repo, kind, number = re.fullmatch(r'https://github\.com/(.+)/(pull|issues)/(\d+)', url).groups()
        World.answers |= {f'/repos/{repo}/issues/{number}': dict(title=f'Fix {number}', user=user(who), html_url=url, created_at=at) | (dict(pull_request=dict(merged_at=None)) if kind == 'pull' else {}),
                          f'/repos/{repo}/issues/{number}/timeline': list(timeline), f'/repos/{repo}/pulls/{number}/comments': []}

    def looks(self, url=PULL):
        embed, = [m['embeds'][0] for m in self.first() if m['embeds'][0]['url'] == url]
        return embed.get('description'), embed.get('color')

    def test_the_past_goes_into_the_thread_once(self):
        self.past(self.PULL, '2026-08-01T00:00:00Z', self.comment(0, ME, 'mine') | dict(created_at='2026-08-02T00:00:00Z'), self.comment(0, 'guest', 'me too', 'NONE') | dict(created_at='2026-08-02T16:00:00Z'),
                  self.review(0, 'approved') | dict(submitted_at='2026-08-03T00:00:00Z'), self.comment(0, 'helper', 'coverage', user=user('helper', 'Bot')) | dict(created_at='2026-08-03T00:00:00Z'),
                  dict(event='merged', created_at='2026-08-03T15:30:00Z', actor=user('lee')))
        self.past(self.ISSUE, '2026-07-01T00:00:00Z')
        for _ in range(2):
            self.assertEqual(self.typed(self.PULL, self.ISSUE, self.PULL + '#c1', 'https://codeberg.org/them/project/issues/6'), 0)
            self.assertEqual([m['embeds'][0]['url'] for m in self.first()], [self.ISSUE, self.PULL])  # The oldest first.
            self.assertEqual(self.told(), ['2026-08-03 💬 댓글 · **guest** · [보기](https://github.com/c0)\n> me too\n2026-08-03 ✅ 승인 · 메인테이너 **kim** · [보기](https://github.com/r0)\n'
                                           f'2026-08-04 🎉 병합 · 메인테이너 **lee** · [보기]({self.PULL})'])  # The days of Korea.
            self.assertEqual((self.looks(), self.looks(self.ISSUE)), (('🌱 내가 연 PR\n지금: 🎉 병합 (2026-08-04)', forges.GREEN), ('🌱 내가 연 이슈', forges.BLUE)))
            self.assertEqual((len(World.threads), World.posts), (1, []))
        self.assertEqual(self.out.getvalue(), '0 with news, 0 new messages\n')

    def test_the_past_and_the_news_of_the_same_run(self):
        self.opened((self.PULL, 4000, True))
        timeline = self.comment(3000, words='old'), self.comment(9, words='new'), self.comment(2, words='next')
        World.answers['/notifications'] = [self.thread(timeline=timeline)]
        self.past(self.PULL, ago(4000), *timeline)
        self.typed(self.PULL, EXISTING='true')
        self.assertEqual([re.findall('> (.*)', words) for words in self.told()], [['old'], ['new']])
        self.assertEqual(len(self.first()), 1)
        timeline = dict(event='merged', created_at=ago(3000), actor=user('lee')), self.review(9, 'approved')
        World.channel, World.threads, World.answers['/notifications'] = [], {}, [self.thread(timeline=timeline)]
        self.past(self.PULL, ago(4000), *timeline)
        self.typed(self.PULL)
        self.assertEqual((len(self.told()), self.looks()[0]), (2, '🌱 내가 연 PR\n지금: 🎉 병합 (2026-12-26)'))

    def test_a_message_that_is_there_gets_its_past(self):
        self.opened((self.PULL, 10, True))
        self.run_it()
        self.past(self.PULL, ago(4000), self.review(3000, 'changes_requested', 'rename'))
        self.typed(self.PULL)
        self.assertEqual((len(self.first()), len(self.told()), self.looks()), (1, 1, ('🌱 내가 연 PR\n지금: ❌ 수정 요청 (2026-12-26)', forges.RED)))

    def test_of_somebody_elses_only_what_came_after_my_first_word(self):
        self.past(self.PULL, ago(9000), self.comment(8000, words='before'), self.comment(7000, ME), self.comment(6000, words='after'), who='kim')
        self.past(self.ISSUE, ago(9000), self.comment(8000, words='before'), who='kim')
        self.typed(self.PULL, self.ISSUE)
        self.assertEqual(([re.findall('> (.*)', words) for words in self.told()], len(World.threads)), ([['after']], 1))
        self.assertEqual((self.looks()[0], self.looks(self.ISSUE)[0]), ('🌱 내가 참여한 PR', '🌱 내가 참여한 이슈'))

    def test_the_past_only_by_hand_and_with_a_bot(self):
        self.past(self.PULL, ago(4000), self.comment(3000))
        self.typed(self.PULL, event='schedule')
        self.typed(self.PULL, DISCORD_BOT_TOKEN='')
        self.typed()
        self.run_it(event='workflow_dispatch', QUIET='true')
        self.assertEqual((World.channel, World.asked, [path for path, *_ in World.requests if path.startswith('/repos/them')]), ([], [], []))

    def test_an_address_that_leads_nowhere(self):
        self.past(self.PULL, ago(4000), self.comment(3000))
        self.assertEqual(self.typed(f'https://github.com/{SECRET}/x/pull/1', self.PULL), 0)
        self.assertEqual((len(self.told()), self.out.getvalue()), (1, 'An address was not found: 404\n0 with news, 1 new messages\n'))
        World.answers['/repos/them/project/issues/6'] = 502
        with self.assertRaisesRegex(web.Problem, '^an address: 502$'):
            self.typed(self.ISSUE)

    def test_the_past_on_codeberg(self):
        page = 'https://codeberg.org/them/project/pulls/5'
        World.answers |= {'/repos/them/project/issues/5': dict(title='Fix 5', user=user('Me'), html_url=page, created_at=ago(4000), pull_request=dict(merged=True)),
                          '/repos/them/project/issues/5/timeline': [dict(type='merge_pull', created_at=ago(3000), user=user('lee'), body='', review_id=0, html_url=page)]}
        self.typed(page, self.PULL, name='codeberg')
        self.assertEqual((self.told(page), self.looks(page)), ([f'2026-12-26 🎉 병합 · 메인테이너 **lee** · [보기]({page})'], ('🌱 내가 연 PR\n지금: 🎉 병합 (2026-12-26)', forges.GREEN)))
        self.assertEqual({token for path, _, token in World.requests if path.startswith('/repos/them')}, {None})

    def test_the_message_shows_how_things_stand(self):
        self.opened((self.PULL, 10, True))
        steps = ((self.review(9, 'approved', role='NONE', who='guest'), None, forges.BLUE), (self.review(9, 'approved'), '✅ 승인', forges.GREEN), (self.comment(9), '✅ 승인', forges.GREEN),
                 (self.review(9, 'changes_requested'), '❌ 수정 요청', forges.RED), (dict(event='closed', created_at=ago(9), actor=user('lee')), '🚪 닫음', forges.RED),
                 (dict(event='reopened', created_at=ago(9), actor=user('lee')), '🔁 다시 엶', forges.BLUE), (dict(event='merged', created_at=ago(9), actor=user('lee')), '🎉 병합', forges.GREEN),
                 (self.review(9, 'approved'), '🎉 병합', forges.GREEN), (self.review(9, 'changes_requested'), '🎉 병합', forges.GREEN))
        for number, (event, now, color) in enumerate(steps, 1):
            World.answers['/notifications'] = [self.thread(timeline=[event])]
            self.run_it()
            self.assertEqual((self.looks(), len(self.told())), (('🌱 내가 연 PR' + (f'\n지금: {now} (2026-12-28)' if now else ''), color), number))
        self.assertEqual((len(self.first()), World.posts), (1, []))
        self.assertEqual({k: v for k, v in self.first()[0]['embeds'][0].items() if k not in ('description', 'color')}, dict(title='them/project#5 Fix 5', url=self.PULL, footer=dict(text='GitHub · them/project#5')))

    def test_of_several_at_once_the_last_one_counts(self):
        World.answers['/notifications'] = [self.thread(timeline=[self.review(9, 'changes_requested'), self.review(8, 'approved'), self.review(7, 'commented', 'nice'), self.review(2, 'changes_requested')])]
        self.run_it()
        self.assertEqual(self.looks(), ('지금: ✅ 승인 (2026-12-28)', forges.GREEN))
        World.answers['/notifications'] = [self.thread(timeline=[dict(event='merged', created_at=ago(9), actor=user('lee')), self.review(8, 'approved')])]
        self.run_it()
        self.assertEqual(self.looks()[0], '지금: 🎉 병합 (2026-12-28)')

    def test_a_thread_gets_the_title_of_today(self):
        self.past(self.PULL, ago(4000), self.comment(3000))
        self.typed(self.PULL)
        World.answers['/repos/them/project/issues/5']['title'] = 'A better title, C#'
        for _ in range(2):
            self.typed(self.PULL)
            self.assertEqual([(t['name'], len(t['posts'])) for t in World.threads.values()], [('#5 A better title, C#', 1)])
        thread, = World.threads
        self.assertEqual(self.count('PATCH', f'/channels/{thread}'), 1)
        World.answers['/repos/them/project/issues/5']['title'], World.trouble = 'Another', {f'PATCH /channels/{thread}': [403]}
        self.assertEqual((self.typed(self.PULL), self.out.getvalue()), (0, 'A thread was not renamed: 403\n0 with news, 0 new messages\n'))

    def test_the_past_of_a_message_far_back(self):
        self.opened((self.PULL, 10, True))
        self.run_it()
        for _ in range(150):
            World.written('somebody')
        self.opened()
        self.past(self.PULL, ago(4000), self.comment(3000))
        World.asked = []
        self.typed(self.PULL)
        self.assertEqual((len(self.first()), len(self.told()), self.count('GET', '/channels/1/messages')), (1, 1, 2))

    def test_the_news_arrives_without_the_state(self):
        self.opened((self.PULL, 10, True))
        World.answers['/notifications'] = [self.thread(timeline=[self.review(9, 'approved')])]
        World.trouble = {f'PATCH /channels/1/messages/{World.number + 1}': [403]}
        self.assertEqual(self.run_it(), 0)
        self.assertEqual((len(self.told()), self.looks()[0], World.posts), (1, '🌱 내가 연 PR', []))
        self.assertEqual(self.out.getvalue(), 'The state of a message was not changed: 403\n1 with news, 1 new messages\n')

    def test_what_is_looked_for(self):
        self.run_it(EXISTING='true')
        searches = [set(q['q'].split()) for path, q, _ in World.requests if path == '/graphql' and 'updated-desc' not in q['q']]
        self.assertEqual([sorted(s & {'is:pr', 'is:issue', 'is:open', f'created:>={ago(25)}'}) for s in searches],
                         [[f'created:>={ago(25)}', 'is:pr'], [f'created:>={ago(25)}', 'is:issue'], ['is:open', 'is:pr'], ['is:issue', 'is:open']])
        self.assertTrue(all({'is:public', 'archived:false', 'author:me', '-user:me'} <= s for s in searches))

    def test_private_and_own_repositories_stay_out(self):
        World.answers['/notifications'] = [self.thread(1, repo='work/hidden', private=True, timeline=[self.comment(5)]), self.thread(2, repo='Me/mine', timeline=[self.comment(5)])]
        self.run_it()
        self.assertEqual((World.asked, World.posts), ([], []))

    def test_nobody_can_be_called(self):
        self.opened((self.PULL, 10, True))
        World.answers['/notifications'] = [self.thread(timeline=[self.comment(9, words='@everyone <@1>')])]
        self.run_it()
        posts = [body for method, path, body in World.asked if method == 'POST' and path.endswith('/messages')]
        self.assertEqual([post['allowed_mentions'] for post in posts], [dict(parse=[])] * 2)

    def test_codeberg(self):
        page = 'https://codeberg.org/them/project/pulls/5'
        found = lambda number, repo='them/project', at=ago(10), pull=None: dict(
            id=f'{repo}{number}', number=number, title=f'Fix {number}', html_url=f'https://codeberg.org/{repo}/{"pulls" if pull else "issues"}/{number}', created_at=at, pull_request=pull, repository=dict(full_name=repo))
        searches = []

        def search(query):
            searches.append(query)
            return {'pulls': []}.get(query.get('type'), [found(5, pull=dict(merged=False)), found(6), found(7, at=ago(4000)), found(8, 'Me/mine'), found(9, 'work/hidden'), found(10, 'work/limited')])
        World.answers |= {'/repos/issues/search': search, '/repos/them/project': dict(private=False), '/repos/work/hidden': dict(private=True), '/repos/Me/mine': dict(private=False)}
        self.run_it('codeberg')
        self.assertEqual([(m['embeds'][0]['url'], m['embeds'][0]['description']) for m in self.first()], [(page, '🌱 내가 연 PR'), ('https://codeberg.org/them/project/issues/6', '🌱 내가 연 이슈')])
        self.assertEqual([q for q in searches if 'type' not in q], [dict(created='true', state='all', since=ago(25), limit='50', page='1')])
        World.answers |= {'/notifications': [Codeberg.thread(self)], '/repos/them/project/issues/5/timeline': [dict(type='comment', created_at=ago(9), user=user('kim'), body='hi', review_id=0, html_url=page + '#1')]}
        self.run_it('codeberg', EXISTING='true')
        self.assertEqual(([m['embeds'][0]['url'][-1] for m in self.first()], self.told(page)), (['5', '6', '7'], [f'💬 댓글 · **kim** · [보기]({page}#1)\n> hi']))
        self.assertEqual([q['state'] for q in searches if 'type' not in q], ['all', 'all', 'open'])
        self.assertEqual({token for path, _, token in World.requests if path.startswith('/repos/work') or path == '/repos/them/project'}, {None})
        World.answers['/repos/them/project'] = 502
        with self.assertRaisesRegex(web.Problem, '^repository: 502$'):
            self.run_it('codeberg')

    def test_the_log_says_nothing(self):
        World.answers['/graphql'] = lambda q: dict(data=dict(search=dict(nodes=[dict(number=9, title=SECRET, url=f'https://github.com/{SECRET}/x/pull/9', createdAt=ago(9), repository=dict(nameWithOwner=f'{SECRET}/x'))]
                                                                         if 'is:pr created' in q else [])), errors=[dict(message=SECRET)])
        World.answers['/notifications'] = [self.thread(repo=f'{SECRET}/x', timeline=[self.comment(5, SECRET, SECRET)])]
        World.trouble = {'GET /guilds/9': [403]}
        self.run_it()
        self.assertEqual(re.sub(r'(test results|what I opened): 1 errors\n', '', self.out.getvalue()), 'The owner was not added to a thread: 403\n1 with news, 2 new messages\n')
        self.assertIn(SECRET, json.dumps(World.channel))


class Project(Case):
    """One repository of my own. The texts of the robot look like the real ones: HTML, a table, buttons and hidden notes."""
    first, count = WithBot.first, WithBot.count
    PULL, TOKEN = 'https://github.com/me/home/pull/5', 'github_pat_project'
    LOGO = '## <a href="https://codeant.ai/" title="CodeAnt AI"><img src="https://x.example/a.svg" width="28" style="vertical-align:middle" alt="CodeAnt" /></a>&nbsp; '
    BUTTONS = '\n<details>\n<summary><b>Rule source 📖 </b></summary>\n\nrules.json line 9\n</details>\n\n[![Fix in Cursor](https://x.example/c.svg)](https://x.example/fix?a=1)\n<a href=\'https://x.example/like\'>👍</a>'

    def setUp(self):
        super().setUp()
        World.answers |= {'/repos/me/home/actions/runs': dict(workflow_runs=[]), '/repos/me/home': dict(default_branch='main')}
        self.runs_of_tests = World.answers['/repos/me/home/actions/runs']['workflow_runs']

    def run_it(self, event='workflow_run', **env):
        return super().run_it('project', event, **dict(DISCORD_BOT_TOKEN=BOT, PROJECT_TOKEN=self.TOKEN, PROJECT_REPOSITORY='me/home') | env)

    def told(self):
        return WithBot.told(self, self.PULL)

    def looks(self):
        return WithBot.looks(self, self.PULL)

    def robot(self, body, minutes, **more):
        return dict(author=dict(login='codeant-ai', __typename='Bot'), body=body, createdAt=ago(minutes), url=f'https://github.com/c{minutes}') | more

    def status(self, minutes, done=True):
        return self.robot(self.LOGO + f'CodeAnt Review Status\n\n**{"✅&nbsp; Review completed" if done else "🔄&nbsp; Review in progress"}**\n\n| Status | Commit |\n| --- | --- |\n| x | `2eb6d02` |\n\n<!-- codeant:[{{"ru', minutes)

    def risk(self, level, minutes, why='The PR should wait because it opens a port.'):
        return self.robot(self.LOGO + f'CodeAnt PR Risk\n\n**🔴&nbsp; {level} Risk**\n\n- {why}\n- Another reason.\n\n**Assessed commit:** `2eb6d02`', minutes)

    def remark(self, minutes, words='Close the port.', level='**Severity Level:** Critical 🚨 · 🏷️ `Security`', solved=False, before='', **more):
        return dict(isResolved=solved, path='deploy/some_where/home.py', line=72, originalLine=70, comments=dict(nodes=[self.robot(f'{before}**Suggestion:** {words}\n\n{level}{self.BUTTONS}', minutes)])) | more

    def pull(self, number=5, comments=(), remarks=(), reviews=(), **more):
        return dict(number=number, title=f'Fix {number}', url=f'https://github.com/me/home/pull/{number}', state='OPEN', createdAt=ago(900), updatedAt=ago(6), mergedAt=None, closedAt=None, headRefOid=f'head{number}',
                    author=dict(login=ME, __typename='User'), comments=dict(nodes=list(comments)), reviews=dict(nodes=list(reviews)), reviewThreads=dict(nodes=list(remarks))) | more

    def pulls(self, *pulls):
        World.answers['/graphql'] = dict(data=dict(repository=dict(pullRequests=dict(nodes=list(pulls)))))

    def tested(self, end='success', minutes=8, sha='head5', number=1, jobs=None, **more):
        """A run of the tests in GitHub Actions. jobs: (name, end, minutes)."""
        self.runs_of_tests.append(dict(id=number, name='Tests', workflow_id=1, event='push', head_sha=sha, head_branch='fix', status='completed' if end else 'in_progress', conclusion=end, updated_at=ago(minutes),
                                       display_title='Merge the fix', html_url=f'https://github.com/run{number}') | more)
        World.answers[f'/repos/me/home/actions/runs/{number}/jobs'] = dict(jobs=[dict(name=n, conclusion=e, completed_at=ago(m)) for n, e, m in jobs or [('build', 'success', 9), ('test', end, minutes)]])

    def test_only_what_matters_of_the_robot(self):
        self.pulls(self.pull(comments=[self.status(12), self.risk('High', 7), self.robot(self.LOGO + 'CodeAnt Nitpicks\n<details><summary>1 code suggestion</summary>x</details>', 8)],
                             remarks=[self.remark(9), self.remark(8, 'Rename it.', '**Assessment:** 🟠 `Major` · 🔁 `Occurrence: Sometimes`', before='**Custom agent:** Design\n\n', line=None)]))
        self.tested()
        self.assertEqual(self.run_it(), 0)
        self.assertEqual(self.told(), ['🚨 심각한 지적 (home.py 72행) · [보기](https://github.com/c9)\n> Close the port.\n⚠️ 지적 (home.py 70행) · [보기](https://github.com/c8)\n> Rename it.\n'
                                       '🔴 위험 높음 (CodeAnt) · [보기](https://github.com/c7)\n> The PR should wait because it opens a port.'])
        self.assertEqual(self.looks(), ('지금: 🔴 위험 높음 · 지적 2개 · 시험 통과', forges.RED))
        self.assertEqual((self.first()[0]['embeds'][0]['title'], [t['name'] for t in World.threads.values()], World.posts), ('#5 Fix 5', ['#5 Fix 5'], []))

    def test_how_things_stand(self):
        cases = [(dict(), (), None), (dict(comments=[self.status(8, False)]), [None], '🔍 리뷰 중 · 시험 중'), (dict(comments=[self.status(8)]), ['success', 'skipped'], '🔍 리뷰 끝 · 시험 통과'),
                 (dict(comments=[self.risk('High', 50), self.risk('Low', 40)]), ['success', None], '🟢 위험 낮음 · 시험 중'), (dict(comments=[self.risk('Medium', 50)]), ['cancelled'], '🟡 위험 중간'),
                 (dict(remarks=[self.remark(50), self.remark(50, solved=True)]), ['failure', None], '지적 1개 · 시험 실패'), (dict(), ['success'], '시험 통과'),
                 (dict(state='MERGED', mergedAt=ago(6), closedAt=ago(6), comments=[self.risk('High', 50)], remarks=[self.remark(50)]), ['success'], '🎉 병합 (2026-12-28) · 남은 지적 1개'),
                 (dict(state='CLOSED', closedAt=ago(6)), (), '🚪 닫음 (2026-12-28)')]
        for more, ends, now in cases:
            with self.subTest(now):
                World.channel, World.threads = [], {}
                self.runs_of_tests.clear()
                for number, end in enumerate(ends, 1):
                    self.tested(end, 50, number=number, workflow_id=number)
                self.pulls(self.pull(createdAt=ago(10), **more))
                self.run_it()
                self.assertEqual(self.looks()[0], '🌱 내가 연 PR' + (f'\n지금: {now}' if now else ''))

    def test_my_merge_is_no_news_but_the_message_shows_it(self):
        self.pulls(self.pull(createdAt=ago(10), comments=[self.risk('Low', 9)]))
        self.run_it()
        self.pulls(self.pull(createdAt=ago(10), state='MERGED', mergedAt=ago(6)))
        for _ in range(2):  # The second time nothing is different, so nothing is edited.
            self.run_it()
            self.assertEqual((self.looks(), len(self.told()), self.out.getvalue()), (('🌱 내가 연 PR\n지금: 🎉 병합 (2026-12-28)', forges.GREEN), 1, '0 with news, 0 new messages\n'))
        self.assertEqual(self.count('PATCH', '/channels/1/messages/.*'), 2)

    def test_a_state_alone_makes_no_message(self):
        self.pulls(self.pull(state='MERGED', mergedAt=ago(6)))
        self.run_it()
        self.assertEqual((self.first(), World.posts), ([], []))

    def test_passed_tests_are_quiet_but_shown(self):
        """They do not change the time of the pull request."""
        self.pulls(self.pull(createdAt=ago(10), updatedAt=ago(10)))
        self.tested(None, 9)
        self.run_it()
        self.assertEqual(self.looks()[0], '🌱 내가 연 PR\n지금: 시험 중')
        self.runs_of_tests.clear()
        self.pulls(self.pull(createdAt=ago(30), updatedAt=ago(30)))
        self.tested('success', 7)
        self.run_it()
        self.assertEqual((self.looks()[0], World.threads), ('🌱 내가 연 PR\n지금: 시험 통과', {}))

    def test_a_failure_is_told_once_when_its_last_job_ended(self):
        """A job can fail long before the others end, and the time of the run can change long after."""
        self.pulls(self.pull())
        self.tested('failure', 1, jobs=[('lint', 'success', 50), ('board', 'failure', 40), ('late', 'success', 8), ('skipped', 'skipped', 45)])
        World.answers['/repos/me/home/actions/runs/1/jobs']['jobs'].append(dict(name='never', conclusion=None, completed_at=None))
        self.run_it()
        self.assertEqual((self.told(), self.looks()), (['❌ 실패 (board) · [보기](https://github.com/run1)'], ('지금: 시험 실패', forges.RED)))
        World.answers['/repos/me/home/actions/runs/1/jobs']['jobs'][2]['completed_at'] = ago(30)  # Now it belongs to an earlier run.
        self.run_it()
        self.assertEqual(len(self.told()), 1)

    def test_only_the_newest_try_counts(self):
        self.pulls(self.pull(createdAt=ago(10)))
        self.tested('success', 7, number=2)
        self.tested('failure', 8, number=1)
        self.tested('failure', 8, number=3, event='dynamic', workflow_id=9)
        self.tested('failure', 8, number=4, sha='older')
        self.run_it()
        self.assertEqual((self.looks()[0], World.threads), ('🌱 내가 연 PR\n지금: 시험 통과', {}))

    def test_a_solved_remark_shows_without_a_new_time(self):
        self.pulls(self.pull(createdAt=ago(10), remarks=[self.remark(9)]))
        for _ in range(2):  # The second time nothing is different, so nothing is edited.
            self.run_it()
            self.assertEqual((self.looks()[0], self.count('PATCH', '/channels/1/messages/.*')), ('🌱 내가 연 PR\n지금: 지적 1개', 1))
        self.pulls(self.pull(updatedAt=ago(900), remarks=[self.remark(800, solved=True)], comments=[self.status(800)]))
        self.run_it()
        self.assertEqual((self.looks()[0], self.out.getvalue()), ('🌱 내가 연 PR\n지금: 🔍 리뷰 끝', '0 with news, 0 new messages\n'))

    def test_a_quiet_day_asks_little(self):
        self.pulls(self.pull(state='MERGED', mergedAt=ago(800), updatedAt=ago(800)))
        self.tested('failure', 700)
        self.run_it()
        self.assertEqual((World.asked, [path for path, *_ in World.requests if path.endswith('/jobs')]), ([], []))
        self.pulls(self.pull())
        self.run_it()
        self.assertFalse([path for path, *_ in World.requests if path.endswith('/jobs')])

    def test_without_a_bot(self):
        self.pulls(self.pull(comments=[self.risk('Low', 8)]), self.pull(6, state='MERGED', mergedAt=ago(6)))
        self.run_it(DISCORD_BOT_TOKEN='')
        self.assertEqual([(c['title'], c['color']) for c in self.cards()], [('#5 Fix 5', forges.GREEN)])

    def test_a_failure_of_the_main_branch(self):
        """No pull request shows it."""
        self.pulls()
        self.tested('failure', 8, sha='m2', number=2, head_branch='main')
        self.tested('failure', 9, sha='m1', number=1, head_branch='main')
        self.runs_of_tests.insert(0, self.runs_of_tests[0] | dict(id=3, head_sha='try', head_branch='without-a-pull-request'))
        self.run_it()
        card, = self.cards()
        self.assertEqual((card['title'], card['url'], card['description'], card['footer']['text']), ('main Merge the fix', 'https://github.com/run2', '❌ 실패 (test) · [보기](https://github.com/run2)', 'GitHub · main'))
        self.assertFalse([path for path, *_ in World.requests if path.endswith('/runs/1/jobs')])

    def test_other_people_and_other_robots(self):
        person, robot = dict(login='kim', __typename='User'), dict(login='other', __typename='Bot')
        say = lambda who, words, m=8, **more: self.robot(words, m, author=who, **more)
        self.pulls(self.pull(comments=[say(person, 'hello'), say(robot, 'coverage'), say(dict(login=ME, __typename='User'), '@codeant-ai: review'), say(None, 'gone')],
                             reviews=[say(person, 'good', state='APPROVED', submittedAt=ago(7)), say(person, '', state='COMMENTED', submittedAt=ago(7)), say(person, 'draft', state='PENDING', submittedAt=None)],
                             remarks=[self.remark(8, comments=dict(nodes=[say(person, 'why?')])), self.remark(8, comments=dict(nodes=[]))]))
        self.run_it()
        self.assertEqual(self.told(), ['💬 댓글 · **kim** · [보기](https://github.com/c8)\n> hello\n💬 댓글 · **?** · [보기](https://github.com/c8)\n> gone\n'
                                       '💬 코드 댓글 · **kim** · [보기](https://github.com/c8)\n> why?\n✅ 승인 · **kim** · [보기](https://github.com/c8)\n> good'])

    def test_what_is_open_now(self):
        self.pulls(self.pull(5, comments=[self.risk('High', 600)]), self.pull(6, author=dict(login='dependabot', __typename='Bot')), self.pull(7, state='MERGED', mergedAt=ago(700), updatedAt=ago(700)))
        self.run_it('workflow_dispatch', EXISTING='true')
        self.assertEqual([m['embeds'][0]['description'] for m in self.first()], ['🌱 내가 연 PR\n지금: 🔴 위험 높음', '🌱 새 PR'])
        self.assertIn('GitHub와 연결됐어요', World.posts[0]['content'])

    def test_a_token_that_may_not(self):
        """GraphQL answers 200 and leaves out what the token may not see. That must not look like a quiet day."""
        self.completed = [('success', ago(20))]
        for kind, reason in ('FORBIDDEN', '토큰이 만료됐거나'), ('NOT_FOUND', '토큰이 만료됐거나'), ('OTHER', '다음 실행이 다시'):
            World.posts = []
            World.answers['/graphql'] = dict(data=dict(repository=None), errors=[dict(type=kind, message=SECRET, path=['repository', 'pullRequests', 'nodes', 0, 'comments'])])
            with self.assertRaisesRegex(web.Problem, '^my project repository.pullRequests.nodes.comments: (403|no answer)$'):
                self.run_it()
            self.assertIn(reason, World.posts[0]['content'])

    def test_it_does_not_ask_for_more_than_the_token_may(self):
        """The token reads pull requests and runs. A branch or a commit would also need the code, checks cannot be allowed at all."""
        self.assertNotRegex(project.QUERY, r'(?i)ref\b|ref\{|commit|statusCheck|checkSuite|object\(')

    def test_only_its_own_token(self):
        self.pulls(self.pull())
        self.run_it()
        self.assertEqual({token for path, _, token in World.requests if path == '/graphql' or path.startswith('/repos/me/home')}, {f'Bearer {self.TOKEN}'})

    def test_not_set_up_yet(self):
        self.assertEqual((self.run_it(PROJECT_TOKEN=''), self.run_it(PROJECT_REPOSITORY=''), World.requests), (0, 0, []))
        self.assertIn('PROJECT_REPOSITORY', self.out.getvalue())

    def test_the_log_says_nothing(self):
        World.answers |= {f'/repos/me/{SECRET}/actions/runs': dict(workflow_runs=[])}
        self.pulls(self.pull(title=SECRET, comments=[self.risk('High', 8, SECRET)], remarks=[self.remark(8, SECRET)]))
        self.run_it(PROJECT_REPOSITORY=f'me/{SECRET}')
        self.assertEqual(self.out.getvalue(), '1 with news, 1 new messages\n')
        self.assertIn(SECRET, json.dumps(World.threads))


class Codeberg(Case):
    def setUp(self):
        super().setUp()
        self.page = 'https://codeberg.org/them/project/pulls/5'
        World.answers |= {'/notifications': [self.thread()], '/repos/them/project/issues/5/timeline': []}

    def thread(self, repo='them/project', private=False, updated=ago(5)):
        return dict(id=repo, updated_at=updated, subject=dict(title='Fix 5', type='Pull', html_url=f'https://codeberg.org/{repo}/pulls/5'),
                    repository=dict(full_name=repo, private=private, html_url=f'https://codeberg.org/{repo}', owner=user(repo.split('/')[0])))

    def entry(self, minutes, kind, who='kim', body='', **more):
        return dict(type=kind, created_at=ago(minutes), user=user(who), body=body, review_id=0, html_url=f'{self.page}#{minutes}') | more

    def test_who_did_what_with_a_link(self):
        World.answers['/repos/them/project/issues/5/timeline'] = [
            self.entry(40, 'comment', body='edited later'), self.entry(12, 'comment', body='hi'), self.entry(11, 'comment', 'guest', 'me too'), self.entry(10, 'review', review_id=1),
            self.entry(9, 'review', 'guest', review_id=2), self.entry(8, 'commit_ref', body='x'), self.entry(7, 'comment', ME, 'mine'), self.entry(6, 'merge_pull', 'lee'), self.entry(5, 'comment', 'them', 'thanks')]
        World.answers |= {'/repos/them/project/pulls/5/reviews/1': dict(state='APPROVED', official=True, comments_count=0, body=''),
                          '/repos/them/project/pulls/5/reviews/2': dict(state='COMMENT', official=False, comments_count=2, body='two things')}
        self.run_it('codeberg')
        card, = self.cards()
        self.assertEqual(card['description'].split('\n'), [
            f'💬 댓글 · 메인테이너 **kim** · [보기]({self.page}#12)', '> hi', f'💬 댓글 · **guest** · [보기]({self.page}#11)', '> me too', f'✅ 승인 · 메인테이너 **kim** · [보기]({self.page}#10)',
            f'📝 리뷰 · **guest** · [보기]({self.page}#9)', '> 코드 댓글 2개 · two things', f'🎉 병합 · 메인테이너 **lee** · [보기]({self.page}#6)',
            f'💬 댓글 · 메인테이너 **them** · [보기]({self.page}#5)', '> thanks'])
        self.assertEqual((card['title'], card['url'], card['footer']['text']), ('them/project#5 Fix 5', self.page, 'Codeberg · them/project#5'))

    def test_asked_and_assigned(self):
        World.answers['/repos/them/project/issues/5/timeline'] = [
            self.entry(9, 'review_request', assignee=user(ME)), self.entry(8, 'assignees', assignee=user(ME)), self.entry(7, 'assignees', assignee=user(ME), removed_assignee=True),
            self.entry(6, 'review_request', assignee=user('other')), self.entry(6, 'review_request', assignee=None)]
        self.run_it('codeberg')
        self.assertEqual([line[0] for line in self.text().split('\n')], ['👀', '👉'])

    def test_a_failed_test(self):
        World.answers['/notifications'] = []
        World.answers |= {'/repos/issues/search': [dict(number=5, title='Fix 5', html_url=self.page, repository=dict(full_name='them/project')),
                                                   dict(number=6, title='Mine', html_url='x', repository=dict(full_name='me/mine'))],
                          '/repos/them/project/pulls/5': dict(head=dict(sha='abc')),
                          '/repos/them/project/commits/abc/status': dict(statuses=[dict(context='lint', status='success', created_at=ago(9)), dict(context='build', status='failure', created_at=ago(8))])}
        self.run_it('codeberg')
        self.assertEqual(self.text(), f'❌ 실패 (build) · [보기]({self.page})')
        self.assertFalse([path for path, *_ in World.requests if 'me/mine' in path])
        World.answers['/repos/them/project/pulls/5'] = 502
        with self.assertRaisesRegex(web.Problem, 'pull request: 502'):
            self.run_it('codeberg')

    def test_one_that_cannot_be_read_does_not_stop_the_rest(self):
        World.answers['/repos/issues/search'] = [dict(number=5, title='Fix 5', html_url=self.page, repository=dict(full_name='them/limited'))]
        World.answers['/repos/them/project/issues/5/timeline'] = [self.entry(6, 'comment', body='hi')]
        self.assertEqual(self.run_it('codeberg'), 0)
        self.assertIn('hi', self.text())
        query = next(q for path, q, _ in World.requests if path == '/repos/issues/search')
        self.assertLessEqual({('type', 'pulls'), ('state', 'open'), ('created', 'true')}, set(query.items()))
        self.assertTrue(all('since' in q for path, q, _ in World.requests if path.endswith('/timeline')))

    def test_reading_a_notification_there_is_no_news(self):
        for unread, told in ((True, 1), (False, 0)):
            World.posts, World.answers['/notifications'] = [], [self.thread() | dict(unread=unread)]
            self.run_it('codeberg')
            self.assertEqual(len(self.cards()), told)

    def test_private_and_own_repositories_stay_out(self):
        World.answers['/notifications'] = [self.thread('work/hidden', True), self.thread('Me/mine')]
        self.run_it('codeberg')
        self.assertEqual(World.posts, [])

    def test_the_token_is_not_sent_for_public_things(self):
        self.run_it('codeberg')
        self.assertEqual({path for path, _, token in World.requests if token == f'token {CODEBERG}'}, {'/user', '/notifications', '/repos/issues/search'})
        self.assertFalse([path for path, _, token in World.requests if token and PERSONAL in token])

    def test_without_a_token_it_stays_quiet(self):
        self.assertEqual((self.run_it('codeberg', CODEBERG_TOKEN=''), World.posts, World.requests), (0, [], []))


class Quiet(Case):
    """The log is public."""
    thread, comment = GitHub.thread, GitHub.comment

    def test_the_log_says_nothing(self):
        World.answers['/notifications'] = [self.thread(repo=f'{SECRET}/x', timeline=[self.comment(5, SECRET, SECRET)])]
        self.run_it()
        self.assertEqual(self.out.getvalue(), '1 with news\n')
        self.assertIn(SECRET, self.text())

    def test_also_when_something_breaks(self):
        env = dict(PATH=os.environ['PATH'], GITHUB_REPOSITORY='me/tool', GITHUB_REPOSITORY_OWNER=ME, GITHUB_RUN_ID='7', GITHUB_TOKEN=WORKFLOW, NOTIFICATIONS_TOKEN=PERSONAL,
                   DISCORD_WEBHOOK='https://discord.com/api/webhooks/1/' + SECRET)
        code = ('import runpy, sys, forges; forges.GitHub.api = "http://127.0.0.1:1/' + SECRET + '"; import web; web.time.sleep = lambda s: None; sys.argv = ["notify.py", "github"]; '
                'runpy.run_path("notify.py", run_name="__main__")')
        done = subprocess.run([sys.executable, '-c', code], env=env, capture_output=True, text=True, cwd=os.path.dirname(os.path.abspath(__file__)))
        self.assertEqual((done.returncode, done.stdout, done.stderr), (1, '', 'Failed: this run: URLError\n'))
        code = code.replace('web.time.sleep = lambda s: None', f'web.call = lambda *a, **k: 1 / 0 or "{SECRET}"')
        done = subprocess.run([sys.executable, '-c', code], env=env, capture_output=True, text=True, cwd=os.path.dirname(os.path.abspath(__file__)))
        self.assertEqual((done.returncode, done.stdout), (1, ''))
        self.assertRegex(done.stderr, r'^Failed: ZeroDivisionError in .{1,20}, line \d+\n$')


if __name__ == '__main__':
    unittest.main()
