import json
import unittest
from unittest.mock import MagicMock, patch
from contextlib import nullcontext, redirect_stdout
from io import StringIO
from app import batch_test as bt


def answer(k):
    return json.dumps(bt.DOCS[k][1], ensure_ascii=False)


class BatchTests(unittest.TestCase):
    def test_validation(self):
        bt.check("AB", [answer("A"), answer("B")])
        for values in ([answer("B"), answer("A")], [answer("A")],
                       [answer("A"), "bad"], [answer("A"), answer("A")]):
            with self.assertRaises(ValueError):
                bt.check("AB", values)

    def test_run(self):
        torch, tok, model = MagicMock(), MagicMock(), MagicMock()
        torch.inference_mode.return_value = nullcontext()
        torch.cuda.max_memory_allocated.return_value = 1024**3
        inputs = tok.apply_chat_template.return_value.to.return_value
        inputs.input_ids.shape = (2, 256)
        lookup = {bt.make_prompt(text): answer(k) for k, (text, _) in bt.DOCS.items()}

        def decode(*args, **kwargs):
            chats = tok.apply_chat_template.call_args.args[0]
            return [lookup[chat[0]["content"]] for chat in chats]

        tok.batch_decode.side_effect = decode
        output = StringIO()
        with patch.dict("sys.modules", torch=torch), redirect_stdout(output), \
             patch.object(bt, "load_model", return_value=(tok, model)), \
             patch.object(bt, "generate", side_effect=lambda t, m, p: (lookup[p], 1)) as gen:
            bt.main()
        self.assertEqual(tok.padding_side, "left")
        self.assertEqual(gen.call_count, 10)
        self.assertEqual(model.generate.call_count, 5)
        self.assertIn("16/16", output.getvalue())
