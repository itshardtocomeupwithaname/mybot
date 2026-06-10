import re

def sanitize_html(text):
    text = text.replace("<", "&lt;")
    text = text.replace(">", "&gt;")
    return text
