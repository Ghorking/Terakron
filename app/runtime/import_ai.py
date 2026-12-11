"""Personal, optional import classifier. No network or third-party dependency."""
import math
import re
import unicodedata
from collections import Counter, defaultdict


class ImportAI:
    @staticmethod
    def install(db):
        db.execute('CREATE TABLE IF NOT EXISTS import_ai_settings(actor_id INTEGER PRIMARY KEY, enabled INTEGER NOT NULL CHECK(enabled IN (0,1)))')
        db.execute('CREATE TABLE IF NOT EXISTS import_ai_examples(actor_id INTEGER NOT NULL, example_id TEXT NOT NULL, description TEXT NOT NULL, category_id INTEGER NOT NULL, PRIMARY KEY(actor_id,example_id))')

    @staticmethod
    def enabled(db, actor):
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='import_ai_settings' AND type='table'").fetchone():
            return False
        row = db.execute('SELECT enabled FROM import_ai_settings WHERE actor_id=?', (actor,)).fetchone()
        return bool(row and row[0])

    @classmethod
    def configure(cls, db, actor, enabled):
        if type(enabled) is not bool:
            raise ValueError('Informe se a IA está ativada.')
        cls.install(db)
        db.execute('INSERT INTO import_ai_settings VALUES(?,?) ON CONFLICT(actor_id) DO UPDATE SET enabled=excluded.enabled', (actor, int(enabled)))

    @staticmethod
    def tokens(text):
        text = ''.join(c for c in unicodedata.normalize('NFKD', text.casefold()) if not unicodedata.combining(c))
        return re.findall(r'[a-z]{3,}', text[:2048])

    @classmethod
    def confirm(cls, db, actor, example_id, description, category_id):
        # Caller must derive identity and category from an authorized confirmed row.
        if not cls.enabled(db, actor):
            return False
        if not isinstance(description, str) or not description.strip() or len(description)>2048:
            raise ValueError('Descrição inválida para aprendizado.')
        if type(category_id) is not int or category_id<=0 or not isinstance(example_id,str) or not 1<=len(example_id)<=128:
            raise ValueError('Exemplo inválido.')
        db.execute('INSERT INTO import_ai_examples VALUES(?,?,?,?) ON CONFLICT(actor_id,example_id) DO UPDATE SET description=excluded.description,category_id=excluded.category_id', (actor,example_id,description,category_id))
        return True

    @classmethod
    def model(cls, db, actor):
        if not cls.enabled(db, actor):
            return {}
        counts, documents = defaultdict(Counter), Counter()
        # Bounded personal model; never load examples from another actor.
        for text, category in db.execute('SELECT description,category_id FROM import_ai_examples WHERE actor_id=? ORDER BY rowid DESC LIMIT 2000', (actor,)):
            counts[category].update(cls.tokens(text))
            documents[category]+=1
        return {c:v for c,v in counts.items() if documents[c]>=3}

    @classmethod
    def suggest(cls, db, actor, description, allowed_categories, *, model=None):
        if not cls.enabled(db,actor):
            return None
        return cls.predict(cls.model(db,actor) if model is None else model,description,allowed_categories)

    @staticmethod
    def predict(model, description, allowed_categories):
        """Infer from an already authorized request-local model without SQL."""
        counts={c:v for c,v in model.items() if c in allowed_categories}
        if len(counts)<2:
            return None
        vocabulary=set().union(*(set(v) for v in counts.values()))
        terms=Counter(t for t in ImportAI.tokens(description) if t in vocabulary)
        if len(terms)<2:
            return None
        totals={c:sum(v.values())+len(vocabulary) for c,v in counts.items()}
        scores={c:sum(n*math.log((v[t]+1)/totals[c]) for t,n in terms.items()) for c,v in counts.items()}
        ranked=sorted(scores,key=scores.get,reverse=True)
        if scores[ranked[0]]-scores[ranked[1]]<math.log(4):
            return None
        return {'category_id':ranked[0], 'source':'personal_text_classifier', 'requires_review':True}
