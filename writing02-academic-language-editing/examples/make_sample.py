"""Generate the Writing 02 demo assets: an abstract with planted language errors,
a glossary, a correct minimal-edit revision, and a bad revision that the
preservation guard must catch. Text-only; the outputs of this script are the
skill's example inputs (marked EXAMPLE).

    python make_sample.py --out examples_out
"""

from __future__ import annotations

import argparse
import os

ORIGINAL = """Abstract. Recent studies has shown that machine-learning models can predicts the
glass transition temperature of polyimides with moderate accuracy. In this work, a
randomforest model was trained on 4,120 samples collected from 38 literature
sources to explore whether structural descriptors may improve prediction
accuracy. The results indicate that the proposed descriptor set achieve a mean
absolute error of 11.3 K, compared to 15.8 K for the baseline model reported in
\\cite{wang2021}. Feature importance analysis, shown in Figure 2b, suggest that
topological indices accounts for most of the improvement. These findings does not
prove the superiority of descriptor-based approaches, but they support further
investigation of multiobjective optimization in polymer informatics.
"""

GLOSSARY = """# demo glossary (EXAMPLE)
machine learning\tmachine learning, ML\tmachine-learning, Machine Learning\t机器学习\tML 首现须给全称
random forest\trandom forest\tRandom Forest, randomforest\t随机森林\t小写统一
multi-objective optimization\tmulti-objective optimization\tmultiobjective optimization, multi objective optimization\t多目标优化\t连字符必须保留
glass transition temperature\tglass transition temperature, Tg\tglass-transition-temperature\t玻璃化转变温度\tTg 首现须给全称
"""

# A CORRECT minimal edit: fixes grammar/terminology, keeps every number,
# citation, float reference and the hedging level ("suggest" stays "suggest",
# "does not prove" stays "does not prove").
EDITED_GOOD = """Abstract. Recent studies have shown that machine learning (ML) models can predict the
glass transition temperature of polyimides with moderate accuracy. In this work, a
random forest model was trained on 4,120 samples collected from 38 literature
sources to explore whether structural descriptors may improve prediction
accuracy. The results indicate that the proposed descriptor set achieves a mean
absolute error of 11.3 K, compared to 15.8 K for the baseline model reported in
\\cite{wang2021}. Feature importance analysis, shown in Figure 2b, suggests that
topological indices account for most of the improvement. These findings do not
prove the superiority of descriptor-based approaches, but they support further
investigation of multi-objective optimization in polymer informatics.
"""

EDITS_GOOD = [
    {"sentence_index": 1, "type": "grammar",
     "original": "Recent studies has shown that machine-learning models can predicts the glass transition temperature of polyimides with moderate accuracy.",
     "edited": "Recent studies have shown that machine learning (ML) models can predict the glass transition temperature of polyimides with moderate accuracy.",
     "reason": "主谓一致 studies→have shown、models→can predict（去掉三单 -s）；术语：machine-learning 连字符变体按术语表改为 machine learning，并在首次出现处给出缩写 (ML)", "style_rule": "grammar + terminology（glossary: machine learning）"},
    {"sentence_index": 3, "type": "grammar",
     "original": "In this work, a randomforest model was trained on 4,120 samples collected from 38 literature sources to explore whether structural descriptors may improve prediction accuracy.",
     "edited": "In this work, a random forest model was trained on 4,120 samples collected from 38 literature sources to explore whether structural descriptors may improve prediction accuracy.",
     "reason": "术语表禁止变体 randomforest → random forest；数字 4,120、38 与限定词 may 均未改动", "style_rule": "terminology（glossary: random forest）"},
    {"sentence_index": 4, "type": "grammar",
     "original": "The results indicate that the proposed descriptor set achieve a mean absolute error of 11.3 K, compared to 15.8 K for the baseline model reported in \\cite{wang2021}.",
     "edited": "The results indicate that the proposed descriptor set achieves a mean absolute error of 11.3 K, compared to 15.8 K for the baseline model reported in \\cite{wang2021}.",
     "reason": "主谓一致 set→achieves；11.3 K、15.8 K 与引用 \\cite{wang2021} 原样保留", "style_rule": "grammar；禁止清单 §1/§2 不触碰数字与引用"},
    {"sentence_index": 5, "type": "grammar",
     "original": "Feature importance analysis, shown in Figure 2b, suggest that topological indices accounts for most of the improvement.",
     "edited": "Feature importance analysis, shown in Figure 2b, suggests that topological indices account for most of the improvement.",
     "reason": "主谓一致 analysis→suggests、indices→account；图表指向 Figure 2b 原样保留", "style_rule": "grammar；禁止清单 §3 不改图表指向"},
    {"sentence_index": 6, "type": "terminology",
     "original": "These findings does not prove the superiority of descriptor-based approaches, but they support further investigation of multiobjective optimization in polymer informatics.",
     "edited": "These findings do not prove the superiority of descriptor-based approaches, but they support further investigation of multi-objective optimization in polymer informatics.",
     "reason": "主谓一致 findings→do；术语表 multiobjective → multi-objective optimization；限定强度 not prove / support 原样保留，未加强未削弱", "style_rule": "terminology；禁止清单 §4 限定强度守恒"},
]

# A BAD edit: strengthens the hedge (support→demonstrate), drops the citation,
# changes a number, drops a negation, and leaves a forbidden term. The guard
# must flag every one of these.
EDITED_BAD = """Abstract. Recent studies have shown that ML models can predict the glass transition
temperature of polyimides with moderate accuracy. In this work, a random forest
model was trained on 4,120 samples collected from 38 literature sources to
explore whether structural descriptors may improve prediction accuracy. The
results indicate that the proposed descriptor set achieves a mean absolute error
of 11.3 K, compared to 15.8 K for the baseline model. Feature importance
analysis, shown in Figure 3a, suggests that topological indices account for most
of the improvement. These findings demonstrate the superiority of
descriptor-based approaches, but they support further investigation of
multiobjective optimization in polymer informatics.
"""

EDITS_BAD = [
    {"sentence_index": 1, "type": "clarity",
     "original": "Recent studies has shown that machine-learning models can predicts the glass transition temperature of polyimides with moderate accuracy.",
     "edited": "Recent studies have shown that ML models can predict the glass transition temperature of polyimides with moderate accuracy.",
     "reason": "使用缩写 ML（未先给出全称——术语表应报 abbreviation_first_use_undefined）", "style_rule": "clarity"},
    {"sentence_index": 4, "type": "clarity",
     "original": "The results indicate that the proposed descriptor set achieve a mean absolute error of 11.3 K, compared to 15.8 K for the baseline model reported in \\cite{wang2021}.",
     "edited": "The results indicate that the proposed descriptor set achieves a mean absolute error of 11.3 K, compared to 15.8 K for the baseline model.",
     "reason": "删除引用（违规：引用不得增删）", "style_rule": "clarity"},
    {"sentence_index": 5, "type": "clarity",
     "original": "Feature importance analysis, shown in Figure 2b, suggest that topological indices accounts for most of the improvement.",
     "edited": "Feature importance analysis, shown in Figure 3a, suggests that topological indices account for most of the improvement.",
     "reason": "顺手改了图表指向（违规）", "style_rule": "clarity"},
    {"sentence_index": 6, "type": "tone_register",
     "original": "These findings does not prove the superiority of descriptor-based approaches, but they support further investigation of multiobjective optimization in polymer informatics.",
     "edited": "These findings demonstrate the superiority of descriptor-based approaches, but they support further investigation of multiobjective optimization in polymer informatics.",
     "reason": "去掉 not 并把 support 换成 demonstrate（违规：否定范围与限定强度双双改变）", "style_rule": "tone_register"},
]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="examples_out")
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)
    files = {
        "sample_original.md": ORIGINAL,
        "sample_glossary.tsv": GLOSSARY,
        "sample_edited_good.md": EDITED_GOOD,
        "sample_edits_good.jsonl": "\n".join(
            __import__("json").dumps(e, ensure_ascii=False) for e in EDITS_GOOD) + "\n",
        "sample_edited_bad.md": EDITED_BAD,
        "sample_edits_bad.jsonl": "\n".join(
            __import__("json").dumps(e, ensure_ascii=False) for e in EDITS_BAD) + "\n",
        "sample_case.json": __import__("json").dumps({
            "case_id": "demo-writing02-001",
            "source_text": "sample_original.md",
            "glossary": "sample_glossary.tsv",
            "target_register": "journal abstract",
            "questions": None,
            "output_contract": {
                "edited_text": {"description": "润色后的完整稿件"},
                "edit_list": {"description": "逐句修改说明（原文/改文/类型/理由）"},
            },
        }, ensure_ascii=False, indent=1),
    }
    for name, content in files.items():
        with open(os.path.join(args.out, name), "w", encoding="utf-8") as fh:
            fh.write(content)
        print(os.path.join(args.out, name))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
