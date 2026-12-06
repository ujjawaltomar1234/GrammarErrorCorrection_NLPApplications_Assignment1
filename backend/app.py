import logging, os, time
from flask import Flask, jsonify, request
from flask_cors import CORS
from nlp import GrammarEngine
MAX_TEXT_LENGTH=int(os.getenv('MAX_TEXT_LENGTH','10000'))
ALLOWED_ORIGINS=[x.strip() for x in os.getenv('ALLOWED_ORIGINS','*').split(',') if x.strip()]
USE_LANGUAGETOOL=os.getenv('USE_LANGUAGETOOL','false').lower()=='true'
logging.basicConfig(level=os.getenv('LOG_LEVEL','INFO')); logger=logging.getLogger('grammar-api')
def create_app(engine=None):
 app=Flask(__name__); CORS(app,resources={r'/*':{'origins':'*' if ALLOWED_ORIGINS==['*'] else ALLOWED_ORIGINS}})
 grammar_engine=engine or GrammarEngine(use_languagetool=USE_LANGUAGETOOL)
 @app.after_request
 def headers(r):
  r.headers['X-Content-Type-Options']='nosniff';r.headers['X-Frame-Options']='DENY';r.headers['Cache-Control']='no-store';return r
 @app.get('/')
 def root():return jsonify(service='Grammar Correction API',version='1.0.0',status='online',endpoints={'health':'GET /health','correct':'POST /correct'})
 @app.get('/health')
 def health():return jsonify(status='ok',engine='hybrid-rules-languagetool',language_tool_enabled=USE_LANGUAGETOOL,language_tool_available=grammar_engine.tool is not None)
 @app.post('/correct')
 def correct():
  started=time.perf_counter()
  if not request.is_json:return jsonify(error='Content-Type must be application/json.'),415
  data=request.get_json(silent=True)
  if not isinstance(data,dict):return jsonify(error='Request body must be a JSON object.'),400
  text=data.get('text','')
  if not isinstance(text,str):return jsonify(error='The text field must be a string.'),400
  text=text.strip()
  if not text:return jsonify(error='Please enter text to check.'),400
  if len(text)>MAX_TEXT_LENGTH:return jsonify(error=f'Text exceeds the {MAX_TEXT_LENGTH:,}-character limit.'),413
  try:results=grammar_engine.correct(text)
  except Exception:
   logger.exception('Grammar analysis failed');return jsonify(error='The grammar engine could not process the request.'),500
  return jsonify(original_text=text,corrected_text=' '.join(x['corrected'] for x in results),results=results,summary={'sentences':len(results),'sentences_with_errors':sum(not x['is_correct'] for x in results),'total_edits':sum(len(x['edits']) for x in results),'processing_ms':round((time.perf_counter()-started)*1000,2)})
 @app.errorhandler(404)
 def not_found(_):return jsonify(error='Endpoint not found.'),404
 @app.errorhandler(405)
 def method_not_allowed(_):return jsonify(error='Method not allowed.'),405
 return app
app=create_app()
if __name__=='__main__':app.run(host='0.0.0.0',port=int(os.getenv('PORT','5000')),debug=os.getenv('FLASK_DEBUG')=='1')
