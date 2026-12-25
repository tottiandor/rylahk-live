"""python test_stories.py"""
import unittest
from datetime import datetime, timezone
from unittest import mock
import lineups_thread as lt
import stories

AT = datetime(2026, 12, 28, 19, tzinfo=timezone.utc)


class Stories(unittest.TestCase):
    def go(self, f, *args, answer=None, enabled=True, frame=None):
        self.asked, self.drawn = [], []

        def buffer(q, tries):
            self.assertEqual(tries, 1)
            self.asked.append(q)
            if isinstance(answer, Exception):
                raise answer
            return {'createPost': answer or {'post': {'id': 's1'}}}
        with mock.patch.multiple(lt, buffer=buffer, upload=lambda p, o: 'pic'), mock.patch.dict(stories.OPTS, enabled=enabled, minutesAfter=5), \
                mock.patch.object(stories, 'frame', frame or (lambda p, w, path: self.drawn.append(p))):
            return f(*args)

    def test_video(self):
        self.assertEqual(self.go(stories.video, 'c', 'vid', 50.4, AT), ', and in the Story 5 minutes later')
        for part in ('type: story', 'dueAt: "2026-12-28T19:05:00.000Z"', 'video: {id: "vid"}', 'schedulingType: automatic'):
            self.assertIn(part, self.asked[0])

    def test_slides(self):
        self.go(stories.slides, 'o', 'c', [('%d.png' % i, 'alt') for i in range(12)], 'words', AT)
        self.assertEqual((len(self.drawn), self.asked[0].count('image:')), (10, 10))

    def test_draft(self):
        self.go(stories.video, 'c', 'vid', 50.4)
        self.assertIn('saveToDraft: true', self.asked[0])
        self.assertNotIn('dueAt', self.asked[0])

    def test_off(self):
        self.assertEqual(self.go(stories.video, 'c', 'vid', 50.4, AT, enabled=False), '')
        self.assertEqual(self.asked, [])

    def test_never_raises(self):
        self.assertIn('longer than 60', self.go(stories.video, 'c', 'vid', 64.8, AT))
        self.assertEqual(self.asked, [])
        for bad in ({'message': 'no'}, lt.Refused('no'), RuntimeError('TimeoutError'), KeyError('x')):
            self.assertIn('not in the Story', self.go(stories.video, 'c', 'vid', 50, AT, answer=bad))
        self.assertIn('not in the Story', self.go(stories.slides, 'o', 'c', [('a', 'b')], 'w', AT, frame=mock.Mock(side_effect=RuntimeError('empty'))))


if __name__ == '__main__':
    unittest.main()
