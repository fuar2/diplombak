
import re
from functools import lru_cache
from transformers import pipeline



class ReviewAnalyzer:
    def __init__(self):
        self.sentiment_analyzer = pipeline(
            "sentiment-analysis",
            model="blanchefort/rubert-base-cased-sentiment",
            device=-1
        )

        self.category_classifier = pipeline(
            "zero-shot-classification",
            model="MoritzLaurer/mDeBERTa-v3-base-mnli-xnli",
            device=-1
        )

        self.category_candidates = [
            "качество образования и учебный процесс",
            "преподаватели и их отношение к студентам",
            "общежитие и условия проживания",
            "администрация и организация учебного процесса",
            "студенческая жизнь и внеучебная активность"
        ]

        self.category_to_db = {
            "качество образования и учебный процесс": "predmety",
            "преподаватели и их отношение к студентам": "prepodavateli",
            "общежитие и условия проживания": "obshaga",
            "администрация и организация учебного процесса": "administraciya",
            "студенческая жизнь и внеучебная активность": "stud_life"
        }

        self.keyword_categories = {
            "predmety": ["предмет", "курс", "лекци", "семинар", "учебн"],
            "prepodavateli": ["препод", "преподавател", "профессор"],
            "obshaga": ["общаг", "общежит", "комнат"],
            "administraciya": ["деканат", "администрац", "документ"],
            "stud_life": ["мероприят", "клуб", "студенческ"]
        }

        self.positive = ["отличн", "прекрасн", "замечательн", "хорош"]
        self.negative = ["плох", "ужасн", "кошмар", "проблем"]

    
    def analyze_review(self, text: str):
        sentences = self._split_sentences(text)
        scores = {k: [] for k in self.category_to_db.values()}

        for s in sentences:
            cat = self._detect_category(s)
            if not cat:
                continue

            score = self._sentiment_score(s)
            scores[cat].append(score)

        result = {}
        overall = []

        for cat, vals in scores.items():
            if vals:
                avg = sum(vals) / len(vals)
                result[cat] = round(avg, 2)
                overall.append(avg)
            else:
                result[cat] = None

        result["overall"] = round(sum(overall) / len(overall), 2) if overall else self._sentiment_score(text)
        return result

    @lru_cache(maxsize=2048)
    def _detect_category(self, sentence: str):
        s = sentence.lower()

        for cat, keys in self.keyword_categories.items():
            if any(k in s for k in keys):
                return cat

        try:
            r = self.category_classifier(sentence, self.category_candidates)
            if r["scores"][0] >= 0.75:
                return self.category_to_db.get(r["labels"][0])
        except Exception:
            return None

        return None

    
    def _sentiment_score(self, sentence: str):
        s = sentence.lower()

        if any(w in s for w in self.positive):
            return 4.5
        if any(w in s for w in self.negative):
            return 1.5

        try:
            r = self.sentiment_analyzer(sentence)[0]
            conf = r["score"]

            if "positive" in r["label"].lower():
                return min(5.0, 3.5 + conf)
            if "negative" in r["label"].lower():
                return max(1.0, 2.5 - conf)
            return 3.0
        except Exception:
            return 3.0

    
    def _split_sentences(self, text):
        return [s.strip() for s in re.split(r"[.!?]+", text) if len(s.strip()) > 5]



analyzer = ReviewAnalyzer()

def analyze_review(text: str):
    return analyzer.analyze_review(text)
