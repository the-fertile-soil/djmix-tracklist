import argparse
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import djmix  # noqa: E402


def hit(t, title, artist="A"):
    return {"t": t, "artist": artist, "title": title}


class Tests(unittest.TestCase):
    def test_blend_does_not_split_a_track(self):
        found = djmix.plays([hit(0, "One"), hit(30, "Two"), hit(60, "One (Original Mix)")])
        self.assertEqual([p["title"] for p in found], ["One", "Two"])
        self.assertTrue(djmix.confirmed(found[0]))
        self.assertFalse(djmix.confirmed(found[1]))

    def test_overlapping_samples_do_not_confirm(self):
        self.assertFalse(djmix.confirmed(djmix.plays([hit(0, "One"), hit(15, "One")])[0]))

    def test_times(self):
        self.assertEqual(djmix.seconds("1:02:03"), 3723)
        self.assertEqual(djmix.clock(3723), "1:02:03")

    def test_edited_list(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "t.txt")
            with open(path, "w", encoding="utf-8") as f:
                f.write("# note\n\n1:00 | A | One\n? 2:00 | B | Two\n")
            self.assertEqual(djmix.read_tracks(path),
                             ([(60, "A", "One")], [(120, "B", "Two")]))

    def test_youtube_links(self):
        for link in ("https://www.youtube.com/watch?v=8YmXyBI1-Wk&t=930s",
                     "https://youtu.be/8YmXyBI1-Wk",
                     "youtube.com/live/8YmXyBI1-Wk?t=930s"):
            self.assertEqual(djmix.youtube_id(link), "8YmXyBI1-Wk")
        self.assertIsNone(djmix.youtube_id("https://example.com/watch?v=8YmXyBI1-Wk"))
        self.assertIsNone(djmix.youtube_id("https://youtu.be/short"))

    def test_play_choice(self):
        with tempfile.TemporaryDirectory() as folder:
            old, djmix.SETTINGS = djmix.SETTINGS, os.path.join(folder, "djmix.json")
            try:
                self.assertIsNone(djmix.saved_play())
                with open(djmix.SETTINGS, "w", encoding="utf-8") as f:
                    f.write('{"play": "backup"}')
                self.assertEqual(djmix.saved_play(), "backup")
                args = argparse.Namespace(play=None, youtube="https://youtu.be/8YmXyBI1-Wk",
                                          audio_url=None, mix="mix.mp3")
                player, _ = djmix.player_for(args)
                self.assertIn('src="mix.mp3"', player)
                args.play = "youtube"
                self.assertNotIn("<audio", djmix.player_for(args)[0])
            finally:
                djmix.SETTINGS = old

    def test_web_addresses(self):
        self.assertTrue(djmix.is_url("https://example.com/a.mp3"))
        self.assertFalse(djmix.is_url("mix.mp3"))
        self.assertEqual(djmix.url_name("https://example.com/sets/My%20Mix.flac?x=1"), "My Mix.flac")
        self.assertEqual(djmix.url_name("https://example.com/..%2F..%2Fetc"), "etc.mp3")
        self.assertEqual(djmix.url_name("https://example.com/"), "mix.mp3")
        with self.assertRaises(SystemExit):
            djmix.fetch("https://www.youtube.com/watch?v=8YmXyBI1-Wk")


if __name__ == "__main__":
    unittest.main()
