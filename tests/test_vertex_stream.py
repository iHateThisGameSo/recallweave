import io
import json
import unittest

from recallweave import providers as p


def stream(events, status=b"HTTP/2 200", content_type=b"text/event-stream"):
    head = status + b"\r\nContent-Type: " + content_type + b"; charset=utf-8\r\n\r\n"
    frames = [b"data: " + json.dumps(event).encode() + b"\r\n\r\n" for event in events]
    return io.BytesIO(head + b"".join(frames))


def event(parts, reason=None, model=p.VERTEX_MODEL):
    candidate = {"content": {"parts": parts}}
    if reason:
        candidate["finishReason"] = reason
    return {"modelVersion": model, "candidates": [candidate]}


class VertexStreamingTests(unittest.TestCase):
    def test_text_deltas_preserve_boundaries_and_omit_thoughts(self):
        source = stream([event([{"text": "thinking", "thought": True}, {"text": "North"}]),
                         event([{"text": " harbor"}], "STOP")])
        deltas = []
        self.assertEqual(p._read_vertex_stream(source, p.VERTEX_MODEL, deltas.append), "North harbor")
        self.assertEqual(deltas, ["North", " harbor"])

    def test_truncation_after_first_delta_and_blocked_finish_are_not_success(self):
        for last in ([], [event([{"text": " hidden"}], "SAFETY")]):
            deltas = []
            with self.assertRaises(ValueError):
                p._read_vertex_stream(stream([event([{"text": "part"}]), *last]), p.VERTEX_MODEL, deltas.append)
            self.assertEqual(deltas, ["part"])

    def test_redirect_wrong_model_and_non_sse_are_rejected_before_first_delta(self):
        events = [event([{"text": "other"}], "STOP")]
        for source in (stream(events, b"HTTP/1.1 307 Redirect"), stream(events, content_type=b"text/plain"),
                       stream([event([{"text":"other"}], "STOP", "unknown")])):
            with self.assertRaises(ValueError):
                p._read_vertex_stream(source, p.VERTEX_MODEL, lambda _: self.fail("unexpected text"))
