import unittest

from video_shorts_mcp.core import parse_vtt, _select_candidates, validate_youtube_url


class CoreTests(unittest.TestCase):
    def test_accepts_youtube_links_and_rejects_other_hosts(self):
        self.assertEqual(validate_youtube_url("https://youtu.be/abc123"), "https://youtu.be/abc123")
        with self.assertRaises(ValueError):
            validate_youtube_url("https://youtube.com.attacker.example/watch?v=abc")
        with self.assertRaises(ValueError):
            validate_youtube_url("file:///etc/passwd")

    def test_parses_vtt_timestamps_and_caption_text(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory

        with TemporaryDirectory() as directory:
            path = Path(directory) / "captions.vtt"
            path.write_text(
                "WEBVTT\n\n00:00:01.000 --> 00:00:02.500\n<c>ciao</c> mondo\n",
                encoding="utf-8",
            )
            self.assertEqual(parse_vtt(path), [{"start": 1.0, "end": 2.5, "text": "ciao mondo"}])

    def test_selects_non_overlapping_candidate_segments(self):
        events = [
            {"start": float(index * 2), "end": float(index * 2 + 1.8), "text": "Questo è un esempio interessante perché spiega il segreto! "}
            for index in range(40)
        ]
        selected = _select_candidates(events, 3, 25)
        self.assertEqual(len(selected), 3)
        for left, right in zip(selected, selected[1:]):
            self.assertLessEqual(left["end"], right["start"])


if __name__ == "__main__":
    unittest.main()
