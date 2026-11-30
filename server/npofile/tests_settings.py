from pathlib import Path

from django.test import SimpleTestCase

from npofile.settings import dev_db_slug


class DevDbSlugTests(SimpleTestCase):
    """LK-75：本機每棵工作樹的資料庫代號，要和 scripts/dev-db.sh 算出來的一樣。"""

    def test_worktree(self):
        self.assertEqual(dev_db_slug(Path("/repo/.claude/worktrees/LK-75")), "lk_75")
        self.assertEqual(dev_db_slug(Path("/repo/.claude/worktrees/merge-LK71")), "merge_lk71")

    def test_main_checkout(self):
        self.assertEqual(dev_db_slug(Path("/srv/npofile")), "main")

    def test_non_ascii_name(self):
        self.assertEqual(dev_db_slug(Path("/repo/.claude/worktrees/票-1")), "__1")
