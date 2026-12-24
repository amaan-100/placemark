from app.agents import _grounded_skills
from app.tools import (
    _matching_job_skills,
    deterministic_document,
    extract_skills,
    non_aspirational_text,
)


def test_extract_skills_finds_listed_skills():
    skills = extract_skills("Skills: Python, SQL, React")
    assert "python" in skills
    assert "sql" in skills
    assert "react" in skills


def test_extract_skills_ignores_aspirational_line():
    skills = extract_skills("Interested in learning Kubernetes and Go.")
    assert "kubernetes" not in skills
    assert "go" not in skills


def test_extract_skills_keeps_current_but_drops_future():
    skills = extract_skills("Aspiring to become a Java developer. Skills: Python.")
    assert "python" in skills
    assert "java" not in skills


def test_non_aspirational_text_drops_only_marked_lines():
    text = (
        "Skills: Python, SQL\n"
        "Interested in learning Kubernetes\n"
        "Built a Flask API with Python"
    )
    kept = non_aspirational_text(text)
    assert "Skills: Python, SQL" in kept
    assert "Built a Flask API with Python" in kept
    assert "Kubernetes" not in kept


def test_extract_skills_unaffected_in_normal_prose():
    skills = extract_skills("Built a Flask API with Python")
    assert "python" in skills
    assert "flask" in skills


def test_grounded_skills_rejects_substring_trap():
    result = _grounded_skills(
        {"skills": ["java"]}, "Skills: JavaScript, Python", []
    )
    assert "java" not in result


def test_grounded_skills_preserves_deterministic_list():
    result = _grounded_skills(
        {"skills": ["java"]}, "Skills: JavaScript, Python", ["python", "sql"]
    )
    assert result[:2] == ["python", "sql"]
    assert "java" not in result


def test_grounded_skills_rejects_company_name_match():
    result = _grounded_skills({"skills": ["go"]}, "Worked at Google as an intern", [])
    assert "go" not in result


def test_grounded_skills_word_boundary_keeps_cpp():
    result = _grounded_skills(
        {"skills": ["react", "c++"]}, "Skills: React, C++", []
    )
    assert "react" in result
    assert "c++" in result


def test_grounded_skills_rejects_aspirational_only_skill():
    result = _grounded_skills(
        {"skills": ["kubernetes"]}, "Interested in learning Kubernetes", []
    )
    assert "kubernetes" not in result


def test_grounded_skills_rejects_single_character():
    result = _grounded_skills({"skills": ["c"]}, "Skills: C, Python", [])
    assert "c" not in result


def test_deterministic_document_does_not_invent_skills():
    resume = "Skills: Python\nBuilt a small data project."
    job = {
        "title": "Platform Engineer",
        "company": "Acme",
        "skills": ["kubernetes", "python"],
    }
    _, cover = deterministic_document(resume, job)
    assert "kubernetes" not in cover.lower()


# --- aliases ---------------------------------------------------------------


def test_extract_skills_normalises_aliases():
    skills = extract_skills("Skills: NodeJS, k8s, Postgres, ReactJS, Golang, JS, ML")
    assert "node.js" in skills
    assert "kubernetes" in skills
    assert "postgresql" in skills
    assert "react" in skills
    assert "go" in skills
    assert "javascript" in skills
    assert "machine learning" in skills
    for alias in ("nodejs", "k8s", "postgres", "reactjs", "golang", "js", "ml"):
        assert alias not in skills


def test_extract_skills_normalises_multiword_aliases():
    skills = extract_skills(
        "Skills: object-oriented programming, data structures and algorithms, "
        "natural language processing, Amazon Web Services"
    )
    assert {"oop", "dsa", "nlp", "aws"}.issubset(skills)


def test_extract_skills_keeps_cpp_and_csharp_apart_from_c():
    skills = extract_skills("C++ developer who also writes C#")
    assert "c++" in skills
    assert "c#" in skills
    assert "c" not in skills


def test_extract_skills_does_not_read_js_out_of_library_names():
    skills = extract_skills("Built pages with Next.js and Node.js")
    assert "next.js" in skills
    assert "node.js" in skills
    assert "javascript" not in skills

    listed = extract_skills("Skills: Next.js, JS")
    assert "next.js" in listed
    assert "javascript" in listed


# --- vocabulary ------------------------------------------------------------


def test_extract_skills_finds_new_languages_and_frameworks():
    skills = extract_skills(
        "Skills: Go, Rust, Ruby, PHP, Kotlin, Swift, Scala, R, MATLAB, .NET, "
        "Spring Boot, Express, Flutter, React Native"
    )
    for skill in (
        "go",
        "rust",
        "ruby",
        "php",
        "kotlin",
        "swift",
        "scala",
        "r",
        "matlab",
        ".net",
        "spring boot",
        "express",
        "flutter",
        "react native",
    ):
        assert skill in skills, skill


def test_extract_skills_finds_new_data_and_tooling_terms():
    skills = extract_skills(
        "Skills: Spark, Kafka, Hadoop, scikit-learn, NLP, Deep Learning, "
        "Selenium, Jest, Postman, pytest, Microservices, OOP, DSA, System Design, "
        "DevOps, Nginx, Firebase"
    )
    for skill in (
        "spark",
        "kafka",
        "hadoop",
        "scikit-learn",
        "nlp",
        "deep learning",
        "selenium",
        "jest",
        "postman",
        "pytest",
        "microservices",
        "oop",
        "dsa",
        "system design",
        "devops",
        "nginx",
        "firebase",
    ):
        assert skill in skills, skill


# --- ordinary English words are only skills in a skill context -------------


def test_extract_skills_ignores_rest_in_prose():
    assert "rest" not in extract_skills("I built the rest of my projects in React.")
    assert "rest" in extract_skills("Skills: Python, REST, SQL")


def test_extract_skills_ignores_generic_words_in_prose():
    prose = (
        "Strong communication and leadership. Sales and editing experience. "
        "I will go to market and spark interest."
    )
    skills = extract_skills(prose)
    for word in ("communication", "leadership", "sales", "editing", "go", "spark"):
        assert word not in skills, word

    listed = extract_skills(
        "Skills: Communication, Leadership, Sales, Editing, Go, Spark"
    )
    for word in ("communication", "leadership", "sales", "editing", "go", "spark"):
        assert word in listed, word


def test_extract_skills_accepts_comma_list_items_as_context():
    # No "Skills:" label, but Go is a standalone item in a list.
    assert "go" in extract_skills("Python, Go, SQL")
    # And these are ordinary prose, not list items.
    assert "go" not in extract_skills("Ready to go the extra mile")


def test_extract_skills_single_letter_languages_need_a_list_context():
    # A letter in prose is not a skill: only a list item or a skills line is.
    assert extract_skills("Wrote a compiler in C during coursework") == []
    assert "r" in extract_skills("Skills: R, Python")
    assert "c" in extract_skills("Skills: C, Python")
    # Sentence-initial "C" or "R" is not a skill on its own.
    assert extract_skills("C is my favourite letter") == []
    # C++ and C# do not also report C.
    assert "c" not in extract_skills("Skills: C++, C#")


def test_extract_skills_accepts_rest_apis_phrase_in_prose():
    skills = extract_skills("Built REST APIs with Flask and SQL")
    assert "rest" in skills
    assert "flask" in skills


def test_extract_skills_collapses_information_security():
    skills = extract_skills("Skills: Information Security")
    assert "information security" in skills
    assert "security" not in skills


# --- aliases flow through the rest of the pipeline -------------------------


def test_grounded_skills_normalises_an_alias_before_checking():
    result = _grounded_skills({"skills": ["nodejs"]}, "Skills: Node.js, Python", [])
    assert "node.js" in result
    assert "nodejs" not in result


def test_matching_job_skills_matches_across_spellings():
    job = {"skills": ["node.js", "kubernetes"]}
    assert _matching_job_skills(job, "Skills: NodeJS, K8s") == ["NodeJS", "K8s"]
