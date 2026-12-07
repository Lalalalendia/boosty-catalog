import unittest
from discover_public import extract_links

class CatalogTests(unittest.TestCase):
    def test_public_links_only(self):
        cats,creators=extract_links('<a href="/creator-catalog/literature">Books</a><a href="/test.blog"><span>200 subscribers</span></a><a href="https://boosty.to/test2">test2</a><a href="https://other.example/no">15 subscribers</a><a href="/app">app</a><a href="/privacy">privacy</a><a href="/some/link">10 subscribers</a>')
        self.assertEqual(cats,{"/creator-catalog/literature"})
        self.assertEqual(creators,{"test.blog","test2"})
    def test_duplicate_links(self):
        cats,creators=extract_links('<a href="/x">x</a><a href="/x">10 subscribers</a>')
        self.assertEqual(creators,{"x"})
