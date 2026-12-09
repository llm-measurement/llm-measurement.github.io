# SPDX-License-Identifier: Apache-2.0
# Code authors: Vijay and Codex
"""Keep the heavy-hitters article's approved wording and runnable example intact."""
import hashlib
import json
from pathlib import Path
import re
import unittest

from study_checks import Document


ROOT = Path(__file__).resolve().parents[1]
TITLE = "Who used the tokens? Catching heavy hitters in 5.4 KB"
COMMAND = """git clone https://github.com/llm-measurement/llm-sketchkit && cd llm-sketchkit
python3 -m venv .venv
.venv/bin/python -m pip install llm-sketchkit==0.4.0 protobuf==6.33.5
.venv/bin/python examples/heavy-hitters/trace_sessions.py --trace traces.jsonl --out sessions-run
.venv/bin/python examples/heavy-hitters/trace_session_hours.py --trace traces.jsonl --out session-hours-run
"""


class HeavyHittersTests(unittest.TestCase):
    def setUp(self):
        self.body = (ROOT / 'pages/heavy-hitters.html').read_text()
        self.document = Document(self.body)

    def test_approved_words_are_unchanged(self):
        words = ' '.join(self.document.root.text().split())
        self.assertEqual(hashlib.sha256(words.encode()).hexdigest(),
                         'ba50907cc4540c9a89ac58f576cdf107b8186155e5154ef19903a5513c11bb70')
        self.assertEqual([node.text() for node in self.document.root.walk('code')], [COMMAND])

    def test_article_is_registered_and_discoverable(self):
        entries = [page for page in json.loads((ROOT / 'pages.json').read_text())
                   if page['slug'] == 'heavy-hitters']
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]['title'], TITLE)
        self.assertEqual(entries[0]['kind'], 'study')
        self.assertIs(entries[0]['article'], True)
        self.assertEqual(entries[0]['published'], '2026-12-09T00:00:00Z')
        for name in ('index', 'studies'):
            document = Document((ROOT / f'pages/{name}.html').read_text())
            self.assertEqual([node.text() for node in document.root.walk('a')
                              if node.attrs.get('href') == 'heavy-hitters.html'], [TITLE])
        built = Document((ROOT / 'docs/heavy-hitters.html').read_text())
        self.assertEqual([node.text() for node in built.root.walk('h1')], [TITLE])
        self.assertEqual([node.text().strip() for node in built.root.walk('article')],
                         [self.document.root.text().strip()])
        self.assertIn('https://llm-measurement.github.io/heavy-hitters.html',
                      (ROOT / 'docs/sitemap.xml').read_text())
        self.assertIn(TITLE, (ROOT / 'docs/llms.txt').read_text())

    def test_article_links_to_examples_and_colab(self):
        links = {node.attrs['href'] for node in self.document.root.walk('a')}
        self.assertTrue({
            'https://github.com/llm-measurement/llm-sketchkit',
            'https://github.com/llm-measurement/llm-sketchkit/tree/main/examples/heavy-hitters/',
            'https://colab.research.google.com/github/llm-measurement/llm-sketchkit/blob/main/examples/colab/who-burned-the-tokens.ipynb',
        } <= links)

    def test_article_public_text(self):
        self.assertIsNone(re.search(
            r'anonymous|/Users/|/home/',
            self.body, re.I))
        self.assertIn('keyed hash', self.body)


if __name__ == '__main__':
    unittest.main()
