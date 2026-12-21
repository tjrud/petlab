"""prune_vcr_images.py 의 이미지 선택 규칙 테스트.

실행: python3 -m unittest discover -s .github/scripts -p "test_*.py"
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import prune_vcr_images as prune  # noqa: E402


def sha(n: int) -> str:
    return f"{n:012x}" + "a" * 28


def image(n: int, tags: list[str] | None = None) -> dict:
    return {
        "id": f"image_{n}",
        "createdAt": f"2026-11-{n:02d}T00:00:00.000Z",
        "tags": [sha(n)[:12]] if tags is None else tags,
    }


def ids(images: list[dict]) -> list[str]:
    return [item["id"] for item in images]


class SelectTest(unittest.TestCase):
    def test_keeps_newest_and_deletes_the_rest(self):
        images = [image(n) for n in range(1, 7)]
        keep, delete, current = prune.select(images, sha(6), [], keep_count=2)
        self.assertEqual(ids(keep), ["image_6", "image_5"])
        self.assertEqual(ids(delete), ["image_4", "image_3", "image_2", "image_1"])
        self.assertEqual(current, {"image_6"})

    def test_production_image_outside_newest_is_kept(self):
        images = [image(n) for n in range(1, 7)]
        keep, delete, current = prune.select(images, sha(2), [], keep_count=2)
        self.assertEqual(ids(keep), ["image_6", "image_5", "image_2"])
        self.assertEqual(ids(delete), ["image_4", "image_3", "image_1"])
        self.assertEqual(current, {"image_2"})

    def test_rollback_images_outside_newest_are_kept(self):
        images = [image(n) for n in range(1, 7)]
        keep, delete, _ = prune.select(images, sha(6), [sha(6), sha(1)], keep_count=2)
        self.assertEqual(ids(keep), ["image_6", "image_5", "image_1"])
        self.assertEqual(ids(delete), ["image_4", "image_3", "image_2"])

    def test_missing_rollback_image_is_ignored(self):
        images = [image(n) for n in range(2, 5)]
        keep, delete, _ = prune.select(images, sha(4), [sha(1)], keep_count=1)
        self.assertEqual(ids(keep), ["image_4"])
        self.assertEqual(ids(delete), ["image_3", "image_2"])

    def test_missing_production_image_aborts(self):
        images = [image(n) for n in range(1, 4)]
        with self.assertRaises(ValueError):
            prune.select(images, sha(9), [sha(1)], keep_count=1)

    def test_untagged_images_are_pruned_by_age(self):
        images = [image(1, tags=[]), image(2), image(3, tags=[])]
        keep, delete, _ = prune.select(images, sha(2), [], keep_count=1)
        self.assertEqual(ids(keep), ["image_3", "image_2"])
        self.assertEqual(ids(delete), ["image_1"])

    def test_image_with_several_tags_matches_any(self):
        images = [image(1, tags=[sha(7)[:12], sha(8)[:12]]), image(2), image(3)]
        keep, _, current = prune.select(images, sha(8), [], keep_count=1)
        self.assertEqual(ids(keep), ["image_3", "image_1"])
        self.assertEqual(current, {"image_1"})

    def test_short_or_unrelated_tags_do_not_match(self):
        images = [image(1, tags=["latest", sha(9)[:4]]), image(2)]
        with self.assertRaises(ValueError):
            prune.select(images, sha(9), [], keep_count=5)


if __name__ == "__main__":
    unittest.main()
