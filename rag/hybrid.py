"""Small-corpus bilingual retrieval. No rewriting service or hosted reranker."""
import math
import re
from collections import Counter

import numpy as np


TERMS = {
    "general practitioner|family doctor": "gp",
    "documents?|paperwork|materials?": "理赔材料",
    "receipts?": "收据 付款凭证",
    "invoices?": "发票",
    "submit|lodge|file": "提交",
    "claims?": "理赔",
    "reimbursement|payout|cap|limit": "给付 上限 金额",
    "specialists?": "专科",
    "referrals?": "转诊",
    "dental cleaning|teeth cleaning": "洗牙",
    "over.the.counter": "非处方药",
    "waiting period": "等待期",
    "direct billing|direct settlement": "直接结算",
    "gap|out.of.pocket": "自付差额",
    "cancel|cancellation": "取消预约",
    "reschedule|change appointment": "改期",
    "appointment|book": "预约",
    "nearby|near me": "附近医生",
    "login|sign in": "登录",
    "expired": "过期",
}


def rewrite(query):
    text = query.casefold()
    for pattern, term in TERMS.items():
        text = re.sub(r"\b(?:" + pattern + r")\b", term, text)
    return re.sub(r"\b(oshc|standard|essential|plus|plan)\b|请问|怎么|如何|什么|可以|需要|我的|是否|保险|保单", " ", text)


def tokens(text):
    terms = []
    for word in re.findall(r"[a-z0-9]+|[\u3400-\u9fff]+", text.lower()):
        if word.isascii():
            if word in {"gp", "faq"}:
                terms.append(word)
        else:
            terms.extend(word[i:i+2] for i in range(len(word)-1))
    return Counter(terms)


def lexical_ranks(docs, query, local_dense):
    """BM25 (k1=1.5, b=.75) and offline latent semantic analysis on the filtered corpus."""
    counts = [tokens(d.page_content) for d in docs]
    df = Counter(term for row in counts for term in row)
    n = len(docs)
    weights = {t: math.log(1 + (n - freq + .5) / (freq + .5)) for t, freq in df.items()}
    terms = set(tokens(rewrite(query))) & df.keys()
    if not terms or terms <= {"理赔", "门诊", "保障", "费用", "预约", "医生", "诊所"}:
        return []
    avg = sum(row.total() for row in counts) / n
    scores = []
    for row in counts:
        length = 1.5 * (.25 + .75 * row.total() / avg)
        scores.append(sum(weights[t] * row[t] * 2.5 / (row[t] + length) for t in terms))
    order = sorted(range(n), key=lambda i: -scores[i])
    ranks = [[i for i in order if scores[i] > 0]]
    if local_dense:
        # Factor the small document Gram matrix; no neural model download.
        matrix = np.array([[math.log1p(row[t]) * weights[t] for t in df] for row in counts])
        query_vector = np.array([weights[t] if t in terms else 0 for t in df])
        matrix /= np.maximum(np.linalg.norm(matrix, axis=1, keepdims=True), 1e-12)
        _, vectors = np.linalg.eigh(matrix @ matrix.T)
        basis = vectors[:, -min(8, n):]
        dense = basis @ (basis.T @ (matrix @ query_vector))
        ranks.append(np.argsort(-dense).tolist())
    return ranks


def fuse(ranks, candidate_k, constant):
    scores = Counter()
    for rank in ranks:
        for position, index in enumerate(rank[:candidate_k], 1):
            scores[index] += 1 / (constant + position)
    # Require textual evidence before emitting a citation.
    return [idx for idx, _ in scores.most_common() if idx in ranks[0]]
