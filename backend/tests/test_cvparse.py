"""Rules-based CV import (app/cvparse.py): a typical CV's text becomes sections without AI."""
import re

from app.cvdoc import cv_text
from app.cvparse import found_sections, parse_cv

# Shaped like a real Bangladeshi student CV as pdfplumber extracts it: wrapped lines have no
# bullet marker, project heads carry "| tech" and a "Live Demo" link label, no dates on projects.
SAMPLE = """Rahim Uddin
Dhaka, Bangladesh | +880 1700 000000 | rahim.uddin@example.com
LinkedIn | GitHub | Portfolio
SUMMARY
Final-year CSE student seeking an internship in software engineering or AI/ML. A quick learner who
turns ideas into working products, from web apps to machine learning models; two accepted papers
and 200+ problems solved.
PROJECTS
ShopNest: Online Marketplace | Next.js, FastAPI, PostgreSQL Live Demo
• Built a marketplace with buyer, seller and admin portals, email-OTP sign-in,
payments with PDF receipts and order tracking.
• Built a recommendation engine and a support chatbot; UI in 3 languages.
CropPlan: NASA Space Apps 2026 | Python, Machine Learning Live Demo
• Built crop-rotation plans for farmers from NASA Earth data, combining sentence-
embedding similarity with soil records.
• Made every recommendation explainable, in English and Bangla.
Library System | C#, WinForms, SQL Server Source Code
• Built a desktop library app: 30 screens on a 20-table database.
• Added fines, reservations and email reminders.
SKILLS
Programming Languages: C++, Python, JavaScript, SQL
Web Development: React, Next.js, FastAPI, REST APIs
AI / ML: PyTorch, scikit-learn, spaCy, NLP
Languages: English, Bangla
EDUCATION
Example University of Bangladesh (EUB) 2023 – 2027 (Expected)
B.Sc. in Computer Science and Engineering; CGPA 3.90/4.00
Dhaka College 2022
Higher Secondary Certificate (HSC), Science; GPA 5.00/5.00
RESEARCH PAPERS (ACCEPTED)
• Explainable Fake News Detection with Classical Machine Learning ICCIT 2026
• A Lightweight Framework for Leaf Disease Detection ICRPSET 2026
ACHIEVEMENTS & ACTIVITIES
• Hackathons: NASA Space Apps 2026, CSE Fest 2026.
• Activities: Computer Club (R&D) member; Gaming Fest volunteer.
"""


def by_heading(data, heading):
    return next(s for s in data.sections if s.heading == heading)


def test_header():
    header = parse_cv(SAMPLE).header
    assert header.name == "Rahim Uddin"
    assert header.email == "rahim.uddin@example.com"
    assert header.phone == "+880 1700 000000"
    assert header.location == "Dhaka, Bangladesh"
    assert header.links == ["LinkedIn", "GitHub", "Portfolio"]


def test_sections_in_order():
    data = parse_cv(SAMPLE)
    assert [(s.type, s.heading) for s in data.sections] == [
        ("summary", "Summary"),
        ("projects", "Projects"),
        ("skills", "Skills"),
        ("education", "Education"),
        ("custom", "Research Papers (Accepted)"),
        ("custom", "Achievements & Activities"),
    ]


def test_summary_is_one_paragraph():
    text = by_heading(parse_cv(SAMPLE), "Summary").items[0].text
    assert text.startswith("Final-year CSE student") and text.endswith("200+ problems solved.")
    assert "\n" not in text


def test_projects_split_and_bullets_joined():
    items = by_heading(parse_cv(SAMPLE), "Projects").items
    assert [i.title for i in items] == ["ShopNest: Online Marketplace", "CropPlan: NASA Space Apps 2026", "Library System"]
    assert items[0].org == "Next.js, FastAPI, PostgreSQL"
    assert [len(i.bullets) for i in items] == [2, 2, 2]
    assert items[0].bullets[0].endswith("payments with PDF receipts and order tracking.")
    assert "sentence-embedding similarity" in items[1].bullets[0]  # hyphen at the line end repaired


def test_skills_groups():
    items = by_heading(parse_cv(SAMPLE), "Skills").items
    assert [(i.title, i.text) for i in items][:3] == [
        ("Programming Languages", "C++, Python, JavaScript, SQL"),
        ("Web Development", "React, Next.js, FastAPI, REST APIs"),
        ("AI / ML", "PyTorch, scikit-learn, spaCy, NLP"),
    ]


def test_education_entries_with_dates():
    items = by_heading(parse_cv(SAMPLE), "Education").items
    assert [(i.org, i.start, i.end) for i in items] == [
        ("Example University of Bangladesh (EUB)", "2023", "2027 (Expected)"),
        ("Dhaka College", "", "2022"),
    ]
    assert items[0].title == "B.Sc. in Computer Science and Engineering; CGPA 3.90/4.00"


def test_unknown_headings_keep_their_bullets():
    papers = by_heading(parse_cv(SAMPLE), "Research Papers (Accepted)").items[0].bullets
    assert papers[0] == "Explainable Fake News Detection with Classical Machine Learning ICCIT 2026"


def test_nothing_lost():
    data = parse_cv(SAMPLE)
    h = data.header
    fields = [f for s in data.sections for i in s.items for f in (i.title, i.org, i.location, i.start, i.end, i.text)]
    kept = " ".join([cv_text(data, visible_only=False), *fields, h.name, h.email, h.phone, h.location, *h.links])
    words = lambda t: set(re.findall(r"[a-z0-9+#]+", t.lower().replace("-\n", "-")))  # noqa: E731
    assert words(SAMPLE) - words(kept) - {"live", "demo", "source", "code"} == set()


def test_no_headings_gives_few_sections():
    prose = "I am a developer from Dhaka.\nI like Python and building web apps.\nContact me any time."
    assert found_sections(parse_cv(prose)) < 2


def test_odd_input_never_raises():
    for text in ("", "   ", "SKILLS", "SKILLS\n:", "• lone bullet", "EXPERIENCE\n2020 - 2021"):
        parse_cv(text)


# The other common layout: degree and dates first, then "institution | grade"; two-column
# skills that pdfplumber puts on one line; "Name – subtitle" project heads with a tech line.
SAMPLE_2 = """KARIM HASAN
B.Sc. in Computer Science & Engineering
karim@example.com • House 5, Road 2, Dhaka-1212 • 01700000000
PROFESSIONAL SUMMARY
Hardworking web developer. Always willing to learn new skills.
EDUCATION
B.Sc. in Computer Science and Engineering (CSE) 2023 – 2027 (Expected)
Example University of Bangladesh (EUB) | CGPA: 3.90 / 4.00
Secondary School Certificate (Science) 2020
Example Government High School | Dhaka Board | GPA: 5.00 / 5.00
TECHNICAL SKILLS
Frontend: HTML, CSS, JavaScript Backend: TypeScript
Languages: C, C++, Java SQL Microsoft Tools: Word, Excel
PROJECTS
SkillHub – Learning Platform Jan 2026 – Apr 2026 (4 months)
React, Node.js, Express, MongoDB
● Built a full-stack learning platform using the MERN stack.
Zoo Management System Feb 2025 – May 2025 (4 months)
C#, ASP.NET, SQL Server
● Built a web application for zoo operations.
HONORS & AWARDS
● Dean’s Award, EUB • IT Essentials, Cisco Networking Academy
"""


def test_layout_2_header():
    header = parse_cv(SAMPLE_2).header
    assert (header.name, header.headline) == ("KARIM HASAN", "B.Sc. in Computer Science & Engineering")
    assert header.location == "House 5, Road 2, Dhaka-1212" and header.phone == "01700000000"
    assert [s.heading for s in parse_cv(SAMPLE_2).sections][0] == "Professional Summary"  # no "Other" section


def test_layout_2_education_degree_then_institution():
    items = by_heading(parse_cv(SAMPLE_2), "Education").items
    assert [(i.title, i.org, i.start, i.end) for i in items] == [
        ("B.Sc. in Computer Science and Engineering (CSE)", "Example University of Bangladesh (EUB)", "2023",
         "2027 (Expected)"),
        ("Secondary School Certificate (Science)", "Example Government High School", "", "2020"),
    ]
    assert items[0].text == "CGPA: 3.90 / 4.00"


def test_layout_2_two_column_skills_split():
    items = by_heading(parse_cv(SAMPLE_2), "Technical Skills").items
    assert [(i.title, i.text) for i in items] == [
        ("Frontend", "HTML, CSS, JavaScript"), ("Backend", "TypeScript"),
        ("Languages", "C, C++, Java SQL"), ("Microsoft Tools", "Word, Excel"),
    ]


def test_layout_2_projects_keep_dash_titles_and_tech_line():
    items = by_heading(parse_cv(SAMPLE_2), "Projects").items
    assert [(i.title, i.org, i.start, i.end) for i in items] == [
        ("SkillHub – Learning Platform (4 months)", "React, Node.js, Express, MongoDB", "Jan 2026", "Apr 2026"),
        ("Zoo Management System (4 months)", "C#, ASP.NET, SQL Server", "Feb 2025", "May 2025"),
    ]


def test_inline_bullet_separators_split():
    bullets = by_heading(parse_cv(SAMPLE_2), "Honors & Awards").items[0].bullets
    assert bullets == ["Dean’s Award, EUB", "IT Essentials, Cisco Networking Academy"]


# --- found in the whole-branch review ------------------------------------------


def test_entries_without_full_stops_are_not_merged():
    text = "Asha Rahman\nPROJECTS\nChat App | React\n• Built chat with websockets and\nmessage history in MongoDB\n" \
           "Task Tracker\n• Wrote a task tracker\nEXPERIENCE\nIntern, Acme 2024 - 2025\n• Built REST APIs in Django\n" \
           "Weather Dashboard\n• Pulled forecasts from an API"
    projects, experience = parse_cv(text).sections
    assert [i.title for i in projects.items] == ["Chat App", "Task Tracker"]
    assert projects.items[0].bullets == ["Built chat with websockets and message history in MongoDB"]
    assert len(experience.items) == 2 and experience.items[0].bullets == ["Built REST APIs in Django"]


def test_hostile_text_parses_quickly():
    import time

    spaces = " " * 200_000
    for text in (f"A\nEXPERIENCE\nJan 2020{spaces}x", f"A\nSKILLS\nA: b{spaces}c", f"A\n{'a' * 200_000}",
                 f"A\nEXPERIENCE\n{'x | ' * 50_000}"):
        start = time.perf_counter()
        parse_cv(text)
        assert time.perf_counter() - start < 2, text[:40]


def test_caps_lines_inside_education_are_not_headings():
    text = "Asha Rahman\nEDUCATION\nBRAC UNIVERSITY\nB.SC. IN CSE 2018 - 2022\nSSC\nDhaka College\nSKILLS\nPython"
    sections = parse_cv(text).sections
    assert [s.type for s in sections] == ["education", "skills"]
    assert len(sections[0].items) >= 1 and "BRAC UNIVERSITY" in sections[0].items[0].org


def test_a_wrapped_line_with_a_capital_stays_in_its_bullet():
    text = "Asha Rahman\nRESEARCH EXPERIENCE\n• Abstract published: “Using Chatbots for Learning: A Case\nStudy,” NBHRC, 2025.\n" \
           "• Paper presented: “Deepfake Detection in\nUniversities,” ICIS 2025.\n• Poster on NLP"
    research = parse_cv(text).sections[0]
    assert len(research.items) == 1 and len(research.items[0].bullets) == 3
    assert research.items[0].bullets[0].endswith("Case Study,” NBHRC, 2025.")


def test_link_words_get_their_addresses_back():
    # A PDF's "LinkedIn" and "Live Demo" are links whose address isn't in the text; without the
    # addresses, the imported CV printed dead words.
    links = [
        ("rahim.uddin@example.com", "mailto:rahim.uddin@example.com"),
        ("LinkedIn", "https://www.linkedin.com/in/rahim/"),
        ("GitHub", "https://github.com/rahim"),
        ("Live Demo", "https://shopnest.example.app/"),
        ("Live Demo", "https://cropplan.example.app"),
        ("Source Code", "https://github.com/rahim/library"),
    ]
    data = parse_cv(SAMPLE, links=links)
    assert data.header.links == ["linkedin.com/in/rahim", "github.com/rahim", "Portfolio"]  # no link: kept as is
    projects = by_heading(data, "Projects").items
    assert [p.text for p in projects] == [
        "Live Demo: shopnest.example.app", "Live Demo: cropplan.example.app", "Source Code: github.com/rahim/library",
    ]
    assert projects[0].org == "Next.js, FastAPI, PostgreSQL"  # the label still leaves the tech line


def test_without_links_nothing_changes():
    data = parse_cv(SAMPLE)
    assert data.header.links == ["LinkedIn", "GitHub", "Portfolio"]
    assert all(not p.text for p in by_heading(data, "Projects").items)


def test_entries_in_an_unknown_section_keep_title_tech_and_date():
    text = """Asha Rahman
asha@example.com
HACKATHONS AND COMPETITIONS
NASA Space Apps Challenge 2026: Field Shift | Next.js, Python Oct 2026
• Built crop-rotation recommendations from NASA Earth data.
Other Competitions
• Datathon 2026; 100+ problems solved.
"""
    items = by_heading(parse_cv(text), "Hackathons and Competitions").items
    assert (items[0].title, items[0].org, items[0].end) == ("NASA Space Apps Challenge 2026: Field Shift",
                                                            "Next.js, Python", "Oct 2026")
    assert items[0].bullets == ["Built crop-rotation recommendations from NASA Earth data."]
    assert items[1].title == "Other Competitions" and items[1].bullets == ["Datathon 2026; 100+ problems solved."]


RAW_TEXT = """Asha Rahman
Dhaka, Bangladesh | +880 1700 000000 | asha@example.com
SUMMARY
Final-year CSE student who builds web apps.
PROJECTS
ShopLite | React, FastAPI 2025
• Built a shop with a FastAPI backend and React pages.
• Added PDF receipts.
SKILLS
Languages: Python, JavaScript
EDUCATION
BRAC University 2022 – 2026
B.Sc. in Computer Science and Engineering"""


def test_a_cv_left_in_one_block_of_text_is_split_into_sections():
    from app.cvdoc import CVData, Header, from_raw_text
    from app.cvparse import is_raw, split_raw

    raw = from_raw_text(RAW_TEXT)
    raw.header = Header(name="Asha R.")  # typed by the person: it wins over the text
    assert is_raw(raw)
    split = split_raw(raw)
    assert [s.type for s in split.sections] == ["summary", "projects", "skills", "education"]
    project = split.sections[1].items[0]
    assert project.title.startswith("ShopLite") and len(project.bullets) == 2
    assert split.header.name == "Asha R." and split.header.email == "asha@example.com"
    # A CV already in sections, or text the rules can't sort, is left alone.
    assert split_raw(split) is None and not is_raw(split)
    assert split_raw(from_raw_text("just a few words")) is None
    assert split_raw(CVData()) is None
