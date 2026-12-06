# Backend
`app.py` is the API layer. `nlp/engine.py` is the complete NLP implementation and `nlp/__init__.py` exports it. The optional Colab notebook is under `notebooks`; it imports the same NLP module but is not part of production.

Run: `pip install -r requirements.txt`, then `python app.py`. Test: `python -m pytest -q`.
