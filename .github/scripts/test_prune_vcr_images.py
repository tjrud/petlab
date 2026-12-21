"""prune_vcr_images.py 테스트: 이미지 선택 규칙과 API 재시도.

실행: python3 -m unittest discover -s .github/scripts -p "test_*.py"
"""

from __future__ import annotations

import io
import sys
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent))

import prune_vcr_images as prune


def sha(n: int) -> str:
    return f"{n:012x}" + "a" * 28


def image(n: int, tags: list[str] | None = None) -> dict:
    return {
        "id": f"image_{n}",
        "createdAt": f"2026-11-{n:02d}T00:00:00.000Z",
        "tags": [sha(n)[:12]] if tags is None else tags,
    }


def kept(plan: prune.Plan) -> list[tuple[str, str]]:
    return [(item["id"], reason) for item, reason in plan.keep]


def deleted(plan: prune.Plan) -> list[str]:
    return [item["id"] for item in plan.delete]


class MakePlanTest(unittest.TestCase):
    def test_keeps_newest_and_deletes_the_rest(self):
        plan = prune.make_plan([image(n) for n in range(1, 7)], sha(6), [], keep_count=2)
        self.assertEqual(kept(plan), [("image_6", prune.PRODUCTION), ("image_5", prune.RECENT)])
        self.assertEqual(deleted(plan), ["image_4", "image_3", "image_2", "image_1"])

    def test_production_image_outside_newest_is_kept(self):
        plan = prune.make_plan([image(n) for n in range(1, 7)], sha(2), [], keep_count=2)
        self.assertEqual(
            kept(plan),
            [
                ("image_6", prune.RECENT),
                ("image_5", prune.RECENT),
                ("image_2", prune.PRODUCTION),
            ],
        )
        self.assertEqual(deleted(plan), ["image_4", "image_3", "image_1"])

    def test_rollback_images_outside_newest_are_kept(self):
        plan = prune.make_plan(
            [image(n) for n in range(1, 7)], sha(6), [sha(6), sha(1)], keep_count=2
        )
        self.assertEqual(
            kept(plan),
            [
                ("image_6", prune.PRODUCTION),
                ("image_5", prune.RECENT),
                ("image_1", prune.ROLLBACK),
            ],
        )
        self.assertEqual(deleted(plan), ["image_4", "image_3", "image_2"])

    def test_missing_rollback_image_is_ignored(self):
        plan = prune.make_plan([image(n) for n in range(2, 5)], sha(4), [sha(1)], keep_count=1)
        self.assertEqual(kept(plan), [("image_4", prune.PRODUCTION)])
        self.assertEqual(deleted(plan), ["image_3", "image_2"])

    def test_missing_production_image_aborts(self):
        with self.assertRaises(prune.PruneError):
            prune.make_plan([image(n) for n in range(1, 4)], sha(9), [sha(1)], keep_count=1)

    def test_untagged_images_are_pruned_by_age(self):
        images = [image(1, tags=[]), image(2), image(3, tags=[])]
        plan = prune.make_plan(images, sha(2), [], keep_count=1)
        self.assertEqual(kept(plan), [("image_3", prune.RECENT), ("image_2", prune.PRODUCTION)])
        self.assertEqual(deleted(plan), ["image_1"])

    def test_image_with_several_tags_matches_any(self):
        images = [image(1, tags=[sha(7)[:12], sha(8)[:12]]), image(2), image(3)]
        plan = prune.make_plan(images, sha(8), [], keep_count=1)
        self.assertEqual(kept(plan), [("image_3", prune.RECENT), ("image_1", prune.PRODUCTION)])

    def test_short_or_unrelated_tags_do_not_match(self):
        images = [image(1, tags=["latest", sha(9)[:4]]), image(2)]
        with self.assertRaises(prune.PruneError):
            prune.make_plan(images, sha(9), [], keep_count=5)


class Response:
    def __init__(self, body: bytes):
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self) -> bytes:
        return self.body


def http_error(status: int) -> urllib.error.HTTPError:
    return urllib.error.HTTPError("url", status, "message", {}, io.BytesIO(b'{"error":"e"}'))


class RequestTest(unittest.TestCase):
    def setUp(self):
        self.vercel = prune.Vercel("token", "team", "project", "backend")
        sleep = mock.patch.object(prune.time, "sleep")
        sleep.start()
        self.addCleanup(sleep.stop)

    def urlopen(self, *results):
        """urlopen이 차례로 results를 돌려주거나(bytes) 던지게(예외) 한다."""
        effects = [r if isinstance(r, Exception) else Response(r) for r in results]
        patcher = mock.patch.object(prune.urllib.request, "urlopen", side_effect=effects)
        opened = patcher.start()
        self.addCleanup(patcher.stop)
        return opened

    def test_retries_transient_errors_then_succeeds(self):
        opened = self.urlopen(http_error(503), urllib.error.URLError("reset"), b'{"ok": 1}')
        self.assertEqual(self.vercel.request("GET", "/x"), {"ok": 1})
        self.assertEqual(opened.call_count, 3)

    def test_does_not_retry_client_errors(self):
        opened = self.urlopen(http_error(403))
        with self.assertRaises(prune.ApiError) as raised:
            self.vercel.request("GET", "/x")
        self.assertEqual(raised.exception.status, 403)
        self.assertEqual(opened.call_count, 1)

    def test_gives_up_after_all_attempts(self):
        opened = self.urlopen(*[http_error(429)] * prune.ATTEMPTS)
        with self.assertRaises(prune.ApiError) as raised:
            self.vercel.request("GET", "/x")
        self.assertEqual(raised.exception.status, 429)
        self.assertEqual(opened.call_count, prune.ATTEMPTS)

    def test_empty_body_is_empty_dict(self):
        self.urlopen(b"")
        self.assertEqual(self.vercel.request("DELETE", "/x"), {})

    def test_delete_treats_404_after_retry_as_done(self):
        opened = self.urlopen(TimeoutError("timed out"), http_error(404))
        self.vercel.delete_image("image_1")
        self.assertEqual(opened.call_count, 2)

    def test_delete_raises_other_errors(self):
        self.urlopen(http_error(403))
        with self.assertRaises(prune.ApiError):
            self.vercel.delete_image("image_1")

    def test_list_images_follows_cursor(self):
        opened = self.urlopen(
            b'{"images": [{"id": "a"}], "nextCursor": "c1"}',
            b'{"images": [{"id": "b"}]}',
        )
        self.assertEqual(self.vercel.list_images(), [{"id": "a"}, {"id": "b"}])
        self.assertIn("cursor=c1", opened.call_args_list[1].args[0].full_url)


if __name__ == "__main__":
    unittest.main()
