import re

TECHNOS_CONNUES = [
    "Python", "Django", "Flask", "FastAPI", "Celery", "Pandas",
    "PHP", "Symfony", "Laravel", "Java", "Spring",
    "JavaScript", "TypeScript", "React", "Vue.js", "Angular", "Node.js",
    "SQL", "MySQL", "PostgreSQL", "MongoDB", "Redis",
    "Docker", "Kubernetes", "AWS", "Azure", "GCP",
    "Git", "Linux", "GraphQL", "CI/CD",
]

# (?<!\w) et (?!\w) : le mot doit être isolé ("SQL" ne matche pas dans "MySQL",
# "Java" ne matche pas dans "JavaScript")
_PATTERNS = [
    (nom, re.compile(rf"(?<!\w){re.escape(nom)}(?!\w)", re.IGNORECASE))
    for nom in TECHNOS_CONNUES
]


def detecter_technos(texte):
    """Renvoie les technos connues présentes dans le texte."""
    return [nom for nom, pattern in _PATTERNS if pattern.search(texte)]