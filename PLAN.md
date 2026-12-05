# Plan

- [ ] **F001 — Remove sensitive details from provider error logs (medium).**
  Replace raw error traces in `_streamlit_app/sprache-vereinfachen.py` with safe
  details (error type, model ID, and HTTP status). Provider errors can expose
  submitted or generated text even when event logging is off. Keep the generic
  UI error and add a test confirming raw provider details stay out of logs.
