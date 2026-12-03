
import json
import time
import re
import threading
import urllib.request
import urllib.parse
import xml.etree.ElementTree as ET
import os

from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from pathlib import Path
from email.utils import parsedate_to_datetime
from datetime import datetime, timezone, timedelta
from concurrent.futures import ThreadPoolExecutor

os.chdir(Path(__file__).parent)

IST = timezone(timedelta(hours=5, minutes=30))

lock = threading.Lock()
cache = {}
TTL = 60

QUERIES = [
    '"Rahul Gandhi" when:1d',
    '"Congress" "BJP" India when:1d',
    '"Rahul Gandhi" Parliament when:1d',
    '"Congress" opposition India when:1d',
    '"Rahul Gandhi" statement when:1d'
]


def fetch(query):

    url = (
        'https://news.google.com/rss/search?'
        + urllib.parse.urlencode({
            'q': query,
            'hl': 'en-IN',
            'gl': 'IN',
            'ceid': 'IN:en'
        })
    )

    request = urllib.request.Request(
        url,
        headers={'User-Agent': 'PoliticalNewsTracker/2.0'}
    )

    with urllib.request.urlopen(
        request, timeout=12
    ) as response:

        root = ET.fromstring(response.read())

    return root.findall('./channel/item')


def safe_fetch(query):

    try:
        return fetch(query), None
    except Exception as error:
        return [], str(error)


def update():

    global cache

    with lock:

        now = time.time()
        today = datetime.now(IST).date()

        if cache and now - cache['checked'] < TTL:
            return cache

        events = []
        seen = set()
        errors = []
        successful = 0

        with ThreadPoolExecutor(max_workers=5) as pool:
            results = list(pool.map(safe_fetch, QUERIES))

        for items, error in results:

            if error:
                errors.append(error)
                continue

            successful += 1

            for item in items:

                title = item.findtext('title', '')
                source = item.findtext('source', '')
                date = item.findtext('pubDate', '')
                link = item.findtext('link', '')

                try:
                    published = parsedate_to_datetime(date)
                    timestamp = published.timestamp()
                    published_ist = published.astimezone(IST)
                    minutes = int((now - timestamp) / 60)

                except Exception:
                    continue

                if published_ist.date() != today:
                    continue

                if timestamp > now:
                    continue

                if not re.search(
                    r'rahul gandhi|congress',
                    title,
                    re.I
                ):
                    continue

                key = re.sub(
                    r'[^a-z0-9 ]',
                    '',
                    title.lower().rsplit(' - ', 1)[0]
                )

                words = frozenset(key.split())

                if not words:
                    continue

                if any(
                    len(words & old) /
                    max(1, len(words | old)) > 0.65
                    for old in seen
                ):
                    continue

                seen.add(words)

                if minutes < 15:
                    freshness = 'BREAKING'
                elif minutes < 60:
                    freshness = 'JUST IN'
                else:
                    freshness = 'TODAY'

                events.append({
                    'title': title,
                    'source': source,
                    'date': published_ist.strftime(
                        '%I:%M %p IST'
                    ),
                    'url': link,
                    'timestamp': timestamp,
                    'minutes': minutes,
                    'freshness': freshness,
                    'points': 0
                })

        events.sort(
            key=lambda event: event['timestamp'],
            reverse=True
        )

        if not successful:

            old_events = cache.get('events', [])

            valid_events = []

            for event in old_events:

                timestamp = event.get('timestamp')

                if timestamp is None:
                    continue

                if datetime.fromtimestamp(
                    timestamp, IST
                ).date() != today:
                    continue

                minutes = max(
                    0, int((now - timestamp) / 60)
                )

                valid_events.append({
                    **event,
                    'minutes': minutes,
                    'freshness': (
                        'BREAKING' if minutes < 15
                        else 'JUST IN' if minutes < 60
                        else 'TODAY'
                    )
                })

            return {
                'checked': cache.get('checked'),
                'score': None,
                'events': valid_events[:8],
                'errors': errors,
                'stale': True
            }

        events = events[:8]

        cache = {
            'checked': time.time(),
            'score': None,
            'events': events,
            'breaking': sum(
                e['minutes'] < 15 for e in events
            ),
            'errors': errors,
            'stale': False
        }

        return cache


class Handler(SimpleHTTPRequestHandler):

    def do_GET(self):

        if self.path.split('?')[0] == '/api/news':

            data = json.dumps(update()).encode()

            self.send_response(200)
            self.send_header(
                'Content-Type',
                'application/json'
            )
            self.send_header(
                'Cache-Control',
                'no-store'
            )
            self.end_headers()
            self.wfile.write(data)

        else:
            super().do_GET()


if __name__ == '__main__':

    port = int(os.environ.get('PORT', '8000'))

    ThreadingHTTPServer(
        ('0.0.0.0', port),
        Handler
    ).serve_forever()
