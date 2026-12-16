"""
Word-level diff between an original CV line and the AI's proposed one, for the review list.

Ported from roybipro/resume-tailor (MIT, Copyright (c) 2026 Roy Bipro), backend/app/tailor/diff.py. Tokens keep
punctuation and whitespace, so the ops are lossless: "equal" + "delete" texts give the original back, "equal" +
"insert" give the proposed text.
"""
import re
from difflib import SequenceMatcher

_TOKEN = re.compile(r"\w+|\s+|[^\w\s]")


def diff_words(original: str, proposed: str) -> list[dict]:
    """Ops ({"op": "equal"|"insert"|"delete", "text"}) turning `original` into `proposed`.

    Whitespace between two changed spans is folded into the change, so a rewritten phrase shows as one deletion
    and one insertion instead of word-by-word confetti."""
    a, b = _TOKEN.findall(original), _TOKEN.findall(proposed)
    segments = [  # [is_equal, original text, proposed text]
        [tag == "equal", "".join(a[i1:i2]), "".join(b[j1:j2])]
        for tag, i1, i2, j1, j2 in SequenceMatcher(None, a, b, autojunk=False).get_opcodes()
    ]
    for k in range(1, len(segments) - 1):
        if segments[k][0] and not segments[k - 1][0] and not segments[k + 1][0] and not segments[k][1].strip():
            segments[k][0] = False
    merged: list[list] = []
    for seg in segments:
        if merged and merged[-1][0] == seg[0]:
            merged[-1][1] += seg[1]
            merged[-1][2] += seg[2]
        else:
            merged.append(list(seg))
    ops: list[dict] = []
    for equal, old, new in merged:
        if equal:
            ops.append({"op": "equal", "text": old})
            continue
        if old:
            ops.append({"op": "delete", "text": old})
        if new:
            ops.append({"op": "insert", "text": new})
    return ops
