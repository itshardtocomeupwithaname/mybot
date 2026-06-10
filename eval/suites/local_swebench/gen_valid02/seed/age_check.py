def validate_age(age):
    if not isinstance(age, int):
        return False
    if age >= 0 and age <= 150:
        return True
    return False


def age_category(age):
    if not validate_age(age):
        return "invalid"
    if age < 18:
        return "minor"
    if age < 65:
        return "adult"
    return "senior"
