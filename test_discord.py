"""python test_discord.py"""
import contextlib, io, json, os, unittest, urllib.error
from datetime import datetime, timezone
from unittest import mock
import common

URL = 'https://discord.com/api/webhooks/123/SECRET'
AT = datetime(2026, 12, 28, 17, tzinfo=timezone.utc)


def refusal(code):
    return urllib.error.HTTPError(URL, code, 'no ' + URL, {}, None)


class Notice(unittest.TestCase):
    def go(self, answer=None, url=URL):
        out = io.StringIO()
        with mock.patch.dict(os.environ, {'DISCORD_WEBHOOK_URL': url}), mock.patch.object(common.time, 'sleep'), contextlib.redirect_stdout(out), \
                mock.patch.object(common.urllib.request, 'urlopen', mock.MagicMock(side_effect=answer)) as net:
            ok = common.discord('Team of the Week, Gameweek 17', 'instagram', AT)
        self.assertNotIn('SECRET', out.getvalue())
        return ok, net.call_args_list

    def test_what_it_says(self):
        ok, calls = self.go(url=URL + '\n')
        body = json.loads(calls[0].args[0].data)
        self.assertTrue(ok)
        self.assertEqual(calls[0].args[0].full_url, URL)
        self.assertEqual(body['content'], '\U0001f4c5 **Team of the Week, Gameweek 17** is scheduled on Instagram for <t:%d:F>.' % AT.timestamp())
        self.assertEqual(body['allowed_mentions'], {'parse': []})

    def test_a_problem_never_gets_out(self):
        for e, tries in ((refusal(404), 1), (refusal(500), 1), (refusal(429), 2), (TimeoutError(), 1), (ValueError(URL), 1)):
            ok, calls = self.go([e, e])
            self.assertEqual((ok, len(calls)), (False, tries))

    def test_busy_then_fine(self):
        self.assertEqual(self.go([refusal(429), mock.MagicMock()])[0], True)

    def test_not_connected_or_a_wrong_address(self):
        for url in ('', 'https://example.com/SECRET'):
            self.assertEqual(self.go(url=url), (False, []))


if __name__ == '__main__':
    unittest.main()
