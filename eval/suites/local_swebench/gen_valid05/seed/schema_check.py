SCHEMA = {
    "name": str,
    "age": int,
    "email": str,
}


def validate(data):
    errors = []
    for field, expected_type in SCHEMA.items():
        if field not in data:
            errors.append(f"missing: {field}")
    return errors
