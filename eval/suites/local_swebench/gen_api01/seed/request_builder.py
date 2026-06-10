def build_url(base_url, params):
    query = "&".join(f"{k}={v}" for k, v in params.items())
    sep = "&" if "?" in base_url else "?"
    return f"{base_url}{sep}{query}"
