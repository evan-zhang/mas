"""The separately adoptable rules pack must be self-contained data only."""
import re
import unittest
from pathlib import Path


class RulesPackTests(unittest.TestCase):
    def test_files_and_links_are_self_contained(self):
        root = Path(__file__).resolve().parents[1] / 'rules'
        expected = {'README.md', 'RT.md', *(f'roles/{role}/{part}.md' for role in ('front', 'planner', 'dev', 'qa') for part in ('role', 'norms', 'handbook'))}
        sources = set()
        for path in root.rglob('*'):
            self.assertFalse(path.is_symlink(), path)
            if path.is_dir():
                continue
            self.assertTrue(path.is_file(), path)
            self.assertEqual(path.suffix, '.md', path)
            self.assertFalse(path.stat().st_mode & 0o111, path)
            sources.add(path.relative_to(root).as_posix())
            for link in re.findall(r'\[[^\]]+\]\(([^)]+)\)', path.read_text()):
                target = (path.parent / link.split('#', 1)[0]).resolve()
                self.assertTrue(target.is_relative_to(root) and target.is_file(), link)
        self.assertEqual(sources, expected)
