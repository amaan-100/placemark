"""PDF extraction fixtures: single-column, two-column sidebars, and tables."""

import fitz

from app.tools import extract_pdf, extract_skills


def _save(doc, path):
    doc.save(str(path))
    doc.close()


def _two_column_pdf(path):
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((72, 60), "AARAV SHARMA", fontsize=16)
    page.insert_text((72, 78), "aarav.sharma@example.com | Bengaluru, India", fontsize=10)

    left = [
        (110, "EXPERIENCE"),
        (128, "Software Development Intern"),
        (142, "Halcyon Labs, Bengaluru"),
        (156, "Built internal React dashboards"),
        (170, "using Python and SQL."),
        (196, "PROJECTS"),
        (214, "REST API for a notes service"),
        (228, "Python, FastAPI, PostgreSQL, Docker"),
    ]
    right = [
        (110, "SKILLS"),
        (128, "Python, JavaScript, TypeScript"),
        (142, "React, Node.js, SQL, PostgreSQL"),
        (156, "Docker, Git, Figma"),
        (190, "EDUCATION"),
        (208, "B.Tech, Computer Science"),
        (222, "NIT Surathkal, 2021-2026"),
    ]
    for (left_y, left_text), (right_y, right_text) in zip(left, right):
        page.insert_text((72, left_y), left_text, fontsize=10)
        page.insert_text((330, right_y), right_text, fontsize=10)
    for left_y, left_text in left[len(right):]:
        page.insert_text((72, left_y), left_text, fontsize=10)
    _save(doc, path)


def _table_pdf(path):
    doc = fitz.open()
    page = doc.new_page()
    rows = [
        ("Skill", "Level"),
        ("Python", "Advanced"),
        ("SQL", "Advanced"),
        ("React", "Intermediate"),
        ("Docker", "Intermediate"),
    ]
    for index, (left, right) in enumerate(rows):
        y = 72 + index * 18
        page.insert_text((72, y), left)
        page.insert_text((240, y), right)
    _save(doc, path)


def test_two_column_resume_is_read_column_by_column(tmp_path):
    path = tmp_path / "two-col.pdf"
    _two_column_pdf(path)

    text = extract_pdf(str(path))

    assert "AARAV SHARMA" in text
    # The columns must not be interleaved row by row.
    assert "EXPERIENCE\nSKILLS" not in text
    assert text.index("EXPERIENCE") < text.index("Software Development Intern")
    assert text.index("Software Development Intern") < text.index("SKILLS")
    assert text.index("SKILLS") < text.index("Python, JavaScript, TypeScript")
    assert text.index("Python, JavaScript, TypeScript") < text.index("EDUCATION")

    skills = extract_skills(text)
    for skill in (
        "python",
        "javascript",
        "typescript",
        "react",
        "node.js",
        "sql",
        "postgresql",
        "docker",
        "git",
        "figma",
        "fastapi",
    ):
        assert skill in skills, skill


def test_single_column_resume_order_is_unchanged(tmp_path):
    path = tmp_path / "one-col.pdf"
    doc = fitz.open()
    page = doc.new_page()
    lines = [
        "Test Candidate",
        "Skills: Python, SQL, Linux, Networking, React",
        "Experience: Built a Flask API and analyzed network logs for a SOC project.",
    ]
    for index, line in enumerate(lines):
        page.insert_text((72, 72 + index * 16), line, fontsize=11)
    _save(doc, path)

    text = extract_pdf(str(path))
    extracted = [line for line in text.splitlines() if line.strip()]
    assert extracted == lines


def test_table_rows_still_extract_all_cells(tmp_path):
    path = tmp_path / "table.pdf"
    _table_pdf(path)

    text = extract_pdf(str(path))
    for cell in ("Skill", "Level", "Python", "Advanced", "SQL", "React", "Docker", "Intermediate"):
        assert cell in text
