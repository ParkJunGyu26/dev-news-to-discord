"""One message in the channel for each pull request and issue, and its news in the thread of that message. A webhook cannot start a thread, so this needs a bot."""
from functools import cached_property
import hashlib

from forges import MERGED
from web import Problem, call

PAGES = 10  # Of 100 messages each: how far back the message of a pull request or issue is looked for.
WEEK = 10080  # Minutes until Discord folds a quiet thread away. The next news brings it back.


def short(card):
    """Beside the channel Discord shows about 30 letters of a thread's name. The names of repositories are long and alike, so the number comes first."""
    return ('#' + card['title'].split('#', 1)[1])[:90]


class Bot:
    name, api = 'Discord bot', 'https://discord.com/api/v10'

    def __init__(self, env, webhook):
        """The webhook knows its channel and its server, so nobody has to look for their numbers."""
        self.headers = {'Authorization': f'Bot {env["DISCORD_BOT_TOKEN"].strip()}', 'User-Agent': f'DiscordBot (https://github.com/{env["GITHUB_REPOSITORY"]}, 1)'}
        place, _ = call('Discord', webhook)
        self.channel, self.server = place['channel_id'], place.get('guild_id')
        self.me = self.ask('/users/@me')['id']
        self.first, self.made = {}, 0  # first: address of a pull request or issue -> its message

    def ask(self, path, body=None, method=None):
        return call(self.name, self.api + path, self.headers, body, method)[0]

    def post(self, place, **message):
        return self.ask(f'/channels/{place}/messages', message | dict(allowed_mentions=dict(parse=[])))

    def read(self, wanted):
        """Nothing is stored: the bot's own messages in the channel show what is there already. If there are two, the newer one counts."""
        before = ''
        for _ in range(PAGES):
            part = self.ask(f'/channels/{self.channel}/messages?limit=100{before}')
            for m in part:
                if m['author']['id'] == self.me and m.get('embeds'):
                    self.first.setdefault(m['embeds'][0].get('url'), m)
            if len(part) < 100 or wanted <= self.first.keys():
                break
            before = f'&before={part[-1]["id"]}'
        if not part and not before:
            try:  # Without the permission to read the history the list is empty too. Only this question, for a message that does not exist, is refused then.
                self.ask(f'/channels/{self.channel}/messages/{self.channel}')
            except Problem as problem:
                if problem.status != 404:
                    raise

    def open(self, card):
        """The message of a pull request or issue; a new one if there is none. The nonce: if Discord's answer is lost and call() asks again, it stays one."""
        url = card['url']
        if url not in self.first:
            self.first[url] = self.post(self.channel, embeds=[card], nonce=hashlib.sha256(url.encode()).hexdigest()[:25], enforce_nonce=True)
            self.made += 1
        return self.first[url]

    @cached_property
    def owner(self):
        return self.ask(f'/guilds/{self.server}')['owner_id']

    def mark(self, url, now, color):
        """Writes into the message how things stand. An edit tells nobody. The news is out already, so a failure only leaves the old state."""
        message = self.first[url]
        shown = message['embeds'][0]
        if f'지금: {MERGED[0]}' in (shown.get('description') or '') or f'지금: {now}' in (shown.get('description') or '').split('\n'):
            return  # It says so already, or it is merged: nothing comes after that, also not a late approval.
        lines = [line for line in (shown.get('description') or '').split('\n') if line and not line.startswith('지금: ')]
        card = {k: v for k, v in shown.items() if k in ('title', 'url')} | dict(description='\n'.join([*lines, f'지금: {now}']), color=color, footer=dict(text=shown['footer']['text']))
        try:
            self.first[url] = self.ask(f'/channels/{self.channel}/messages/{message["id"]}', dict(embeds=[card], allowed_mentions=dict(parse=[])), 'PATCH')
        except Problem as problem:
            print('The state of a message was not changed:', problem.status)

    def rename(self, card):
        """A thread that is there gets the title of today."""
        thread = self.first[card['url']]['thread']
        if thread['name'] != short(card):
            try:
                self.ask(f'/channels/{thread["id"]}', dict(name=short(card)), 'PATCH')
            except Problem as problem:
                print('A thread was not renamed:', problem.status)

    def thread(self, card):
        """The number of the thread for this card, which is also the number of its message. Discord only tells those who are in a thread, so the owner is added to a new one."""
        message = self.open({k: v for k, v in card.items() if k not in ('description', 'color')})
        if thread := message.get('thread'):
            if thread.get('thread_metadata', {}).get('locked'):
                raise Problem(self.name, 404)  # For the bot that is the same as deleted.
            return message['id']
        try:
            self.ask(f'/channels/{self.channel}/messages/{message["id"]}/threads', dict(name=short(card), auto_archive_duration=WEEK))
        except Problem as problem:
            if problem.status != 400:
                raise  # 400: it has had one before. Posting shows whether that is still there.
        try:
            self.ask(f'/channels/{message["id"]}/thread-members/{self.owner}', {}, 'PUT')
        except Problem as problem:
            print('The owner was not added to a thread:', problem.status)
        return message['id']
